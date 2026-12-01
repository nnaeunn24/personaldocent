import itertools
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from .http import handle
from .storage import LocalStore
from .study import GENERAL, GROUPS, ITEMS, PERSONALIZED, ROOT, StudyError, consent_version, generate_existing, presentations_for


class SurveyTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "SURVEY_DEV_DB": str(Path(tmp) / "test.sqlite"), "SURVEY_MODE": "development",
            "SURVEY_HYBRID": "off", "SURVEY_CONTEXT_ADAPTATION": "off", "SURVEY_VERSION": "7",
        }))
        self.owner = "a" * 32
        self.profile = {"why": "DISCOVERY", "what": "VISUAL", "how": "BASIC"}

    def test_all_profiles_and_counterbalanced_groups(self):
        expected = set(itertools.product(
            GENERAL, ("DISCOVERY", "RELAXATION", "REFLECTION", "SOCIAL"),
            ("VISUAL", "MEANING", "TECHNIQUE", "BACKGROUND"), ("BASIC", "ADVANCED"),
        ))
        self.assertEqual(set(PERSONALIZED), expected)
        legacy = json.loads((ROOT / "server/personalized_docents_v1.4.json").read_text(encoding="utf-8"))
        keys = lambda row: tuple(row[key] for key in ("artwork_id", "why", "what", "how", "docent_id"))
        self.assertEqual({keys(row) for row in legacy}, {keys(row) for row in PERSONALIZED.values()})
        self.assertTrue(all(row["version"] == "2.0.0" and "\n\n" in row["docent"]
                            and row["character_count"] == len(row["docent"]) for row in PERSONALIZED.values()))
        for group, order in GROUPS.items():
            with patch("server.hybrid_adapter.generate") as model:
                for artwork, why, what, how in expected:
                    entries = presentations_for(group, {"why": why, "what": what, "how": how}, "")
                    self.assertEqual(tuple((e["artwork_id"], e["condition"]) for e in entries), order)
                    general = next(e for e in entries if e["condition"] == "general")
                    self.assertEqual(general["docent_text"], GENERAL[general["artwork_id"]]["docent"])
                    personal = next(e for e in entries if e["condition"] == "personalized")
                    self.assertEqual(personal["docent_text"], PERSONALIZED[personal["artwork_id"], why, what, how]["docent"])
                    self.assertEqual(personal["generation_api_calls"], 0)
                    self.assertEqual(personal["generation_method"], "precomputed")
                model.assert_not_called()

    def test_context_path_and_fallback(self):
        with patch.dict(os.environ, {"SURVEY_HYBRID": "on"}):
            called = []

            def generate(art, profile, context, reference):
                called.append(reference)
                return {"text": "가" * 239 + "\n\n" + "나" * 239, "model": "test", "calls": 1,
                        "context_status": "grounded_angle"}

            entries = presentations_for(1, self.profile, "테스트 맥락", generate=generate)
            self.assertEqual(called, [PERSONALIZED["starry_night", *self.profile.values()]["docent"]])
            self.assertEqual(entries[1]["generation_status"], "generated")
            self.assertFalse(entries[1]["fallback_used"])
            self.assertEqual(entries[1]["generation_api_calls"], 1)
            self.assertEqual(entries[1]["context_status"], "grounded_angle")
            for reason in ("invalid_structure", "quota", "timeout"):
                entries = presentations_for(2, self.profile, "테스트 맥락",
                                            generate=lambda *args: {"model": "test", "calls": 1, "failure": reason})
                fallback = entries[0]
                self.assertEqual(fallback["docent_text"], PERSONALIZED["bedroom", *self.profile.values()]["docent"])
                self.assertEqual(fallback["docent_version"], "2.0.0")
                self.assertEqual(fallback["generation_status"], "failed")
                self.assertEqual(fallback["generation_method"], "fallback")
                self.assertEqual(fallback["context_status"], "not_applied")
                self.assertEqual(fallback["fallback_reason"], reason)
                self.assertTrue(fallback["fallback_used"])

    def test_adaptation_records_delivery_and_never_sends_pilot_or_research_context(self):
        with patch.dict(os.environ, {"SURVEY_CONTEXT_ADAPTATION": "on"}):
            reference = PERSONALIZED["bedroom", *self.profile.values()]["docent"]
            with patch("server.study.generate_adaptation") as generate:
                generate.return_value = {"text": "생성됐지만 맥락이 반영되지 않은 설명입니다.", "calls": 1, "model": "test",
                                         "context_status": "profile_only"}
                unchanged = presentations_for(2, self.profile, "테스트 맥락")[0]
                self.assertEqual(unchanged["docent_text"], reference)
                self.assertEqual(unchanged["generation_method"], "fallback")
                self.assertEqual(unchanged["context_status"], "profile_only")
                self.assertEqual(unchanged["generation_status"], "generated")
                self.assertEqual(unchanged["fallback_reason"], "context_not_applied")
                self.assertTrue(unchanged["fallback_used"])
                generate.return_value = {"calls": 1, "model": "test", "failure": "api_error",
                                         "api_http_status": 503, "api_error_type": "ServerError"}
                fallback = presentations_for(2, self.profile, "테스트 맥락")[0]
                self.assertEqual(fallback["docent_text"], reference)
                self.assertEqual(fallback["api_http_status"], 503)
                self.assertEqual(fallback["api_error_type"], "ServerError")
                generate.reset_mock()
                for study_mode in ("pilot", "research"):
                    with patch.dict(os.environ, {"SURVEY_MODE": study_mode, "SURVEY_HYBRID": "on"}):
                        self.assertEqual(presentations_for(2, self.profile, "테스트 맥락")[0]["generation_api_calls"], 0)
                generate.assert_not_called()

    def test_context_attempt_generation_and_private_submission(self):
        from .context_policy import CONTEXT_THEMES
        from .generation_runtime import generator

        raw = "새로운 시작을 앞두고 있어서 설레면서도 조금 불안해요."
        profile = {**self.profile, "how": "ADVANCED"}
        base = {"session": self.owner, "attemptId": "aba1c04d-19ec-4b05-a578-45b26bc5f062"}

        def request(action, **values):
            return handle({**base, "action": action, **values}, "")

        def adapted(**values):
            prompt = values["contents"]
            self.assertIn(CONTEXT_THEMES["new_start"], prompt)
            self.assertNotIn(raw, prompt)
            for choice in profile.values():
                self.assertIn(f'": "{choice}"', prompt)
            schema = values["config"].response_json_schema
            focus = schema["properties"]["context_evidence"]["items"]["enum"]
            paragraphs = [
                "먼저 화면에서 이어지는 선의 방향을 눈으로 따라가 보세요. 한 가지 방향으로 흐르는 듯하다가 옆으로 기울어진 선이 더해지면 시선이 잠시 다른 곳에서 멈춥니다. 가까이 놓인 두 방향을 번갈아 살피면 처음에는 눈에 띄지 않던 화면의 변화가 조금씩 드러납니다.",
                "색이 갈라지는 경계에서도 같은 움직임을 찾아볼 수 있습니다. 또렷한 경계를 따라가던 눈이 주변의 넓은 색면으로 옮겨 가면, 각 부분이 따로 떨어져 보이기보다 화면의 구성을 함께 이루고 있다는 점이 눈에 들어옵니다. 서로 다른 요소가 만나는 위치를 비교해 보세요.",
                "이제 처음 시선이 머물렀던 곳과 마지막으로 바라본 곳을 비교해 보세요. 익숙해진 방향과 새로 발견한 방향이 한 화면 안에 나란히 남습니다. 멀리서 전체 구도를 한 번 더 살피면, 처음 눈에 들어온 부분과 뒤늦게 발견한 부분의 대조가 더 뚜렷하게 느껴지지 않나요?",
            ]
            return SimpleNamespace(text=json.dumps({
                "paragraphs": paragraphs, "context_status": "adapted",
                "context_evidence": focus[:1], "adaptation_summary": "서로 다른 선의 방향이 시선을 옮깁니다.",
            }), usage_metadata=None)

        with (
            patch.dict(os.environ, {"SURVEY_VERSION": "8", "SURVEY_CONSENT_VERSION": "dev-4",
                                    "SURVEY_CONTEXT_ADAPTATION": "on", "GEMINI_API_KEY": "test"}),
            patch.dict(sys.modules, {"generator": SimpleNamespace()}),
            patch.object(generator, "LAST_CALL", {}),
            patch.object(generator.time, "sleep"),
            patch.object(generator.genai, "Client") as client,
        ):
            model = client.return_value.models.generate_content
            opened = request("open_attempt", consentVersion="dev-4")
            self.assertTrue(opened["contextEnabled"])
            draft = {**opened["draft"], "step": "context", "profile": profile}
            params = {"draft": draft, "consent": True, "consentVersion": "dev-4"}
            skipped = request("prepare_attempt", **params, revision=opened["revision"], context="")
            whitespace = request("prepare_attempt", **params, revision=skipped["revision"], context="   ")
            self.assertEqual(skipped, whitespace)
            model.assert_not_called()
            with self.assertRaisesRegex(StudyError, "500자") as too_long:
                request("prepare_attempt", **params, revision=skipped["revision"], context="가" * 501)
            self.assertEqual(too_long.exception.status, 422)

            model.side_effect = adapted
            self.assertTrue(request("prepare_attempt", **params, revision=skipped["revision"],
                                    context=raw)["confirmationRequired"])
            generated = request("prepare_attempt", **params, revision=skipped["revision"], context=raw, confirmChange=True)
            self.assertNotIn("contextDebug", generated)
            same = request("prepare_attempt", **params, revision=generated["revision"], context=raw)
            self.assertEqual(same["presentations"], generated["presentations"])
            model.assert_called_once()
            row = LocalStore(self.owner).operation("get")
            snapshot = row["attempt_snapshot"]
            personal = next(item for item in snapshot["presentations"] if item["condition"] == "personalized")
            self.assertEqual(personal["context_status"], "adapted")
            self.assertEqual(personal["generation_version"], "CONTEXT_ADAPTATION_V3")
            index = personal["presentation_order"] - 1
            self.assertEqual(skipped["presentations"][1 - index], generated["presentations"][1 - index])
            self.assertNotEqual(skipped["presentations"][index], generated["presentations"][index])
            self.assertNotIn("personalizedLabel", generated)
            self.assertNotIn(raw, json.dumps([row, generated], ensure_ascii=False))

            at_limit = request("prepare_attempt", **params, revision=generated["revision"],
                               context=raw.ljust(500, "가"), confirmChange=True)
            self.assertEqual(at_limit["presentations"], generated["presentations"])
            self.assertEqual(model.call_count, 2)

            ratings = {letter: dict.fromkeys(ITEMS, 5) for letter in "AB"}
            draft["ratings"] = ratings
            model.side_effect = TimeoutError("sensitive provider error")
            mixed = "시험이 끝났어요!\n이제 좀 쉬고 싶어요 :)"
            fallback = request("prepare_attempt", **params, revision=at_limit["revision"],
                               context=mixed, confirmChange=True)
            self.assertEqual(fallback["presentations"], skipped["presentations"])
            failed_snapshot = LocalStore(self.owner).operation("get")["attempt_snapshot"]
            failed_personal = failed_snapshot["presentations"][index]
            self.assertEqual(failed_personal["generation_status"], "failed")
            self.assertEqual(failed_personal["fallback_reason"], "timeout")
            self.assertEqual(fallback["draft"]["ratings"]["AB"[index]], {})
            self.assertEqual(fallback["draft"]["ratings"]["AB"[1 - index]], ratings["AB"[1 - index]])
            self.assertNotIn(mixed, str(fallback))
            self.assertNotIn("sensitive provider error", str(fallback))

            complete = {"draft": {**draft, "step": "final", "preferred": "A"}, "revision": fallback["revision"],
                        "preparationFingerprint": fallback["preparationFingerprint"]}
            request("preview_attempt", **complete, presentations=fallback["presentations"])
            submitted = request("submit_attempt", **complete, serviceIntent=5)
            self.assertTrue(submitted["completed"])
            saved = LocalStore(self.owner).operation("get")
            self.assertIsNone(saved["context_text"])
            self.assertNotIn(mixed, json.dumps(saved, ensure_ascii=False))

    def test_context_adapter_reports_provider_and_validation_failures(self):
        from .generation_runtime import generator
        from .study import generate_adaptation

        raw = "요즘 조금 지쳐 있어요."
        reference = PERSONALIZED["bedroom", *self.profile.values()]["docent"]
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            result = generate_adaptation("bedroom", self.profile, raw, reference)
            self.assertEqual((result["failure"], result["calls"]), ("missing_key", 0))

        quota = RuntimeError("quota details")
        quota.code = 429
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test"}),
            patch.object(generator, "LAST_CALL", {}),
            patch.object(generator.time, "sleep"),
            patch.object(generator.genai, "Client") as client,
        ):
            model = client.return_value.models.generate_content
            long_input = raw.ljust(500, "가")
            for output, failure in (
                (quota, "quota"), (ConnectionError("network details"), "api_error"),
                ("not JSON", "invalid_structure"),
                (json.dumps({"paragraphs": ["# 하나", "둘"], "context_status": "adapted",
                             "adaptation_summary": "감상 관점"}), "invalid_style"),
            ):
                with self.subTest(failure=failure):
                    recoverable = not isinstance(output, Exception)
                    model.side_effect = ([SimpleNamespace(text=output, usage_metadata=None)] * 2
                                         if recoverable else [output])
                    result = generate_adaptation("bedroom", self.profile, long_input, reference)
                    self.assertEqual((result["failure"], result["calls"]), (failure, 2 if recoverable else 1))
                    self.assertNotIn(raw, model.call_args.kwargs["contents"])

    def test_adaptation_rejects_private_text_and_downgrades_copy(self):
        from .context_adaptation import validate

        reference = PERSONALIZED["bedroom", *self.profile.values()]["docent"]
        context = "최근 이별을 경험했어요."
        output = {"docent": reference, "context_status": "adapted",
                  "adaptation_summary": "작품의 색에 집중합니다."}
        result = validate(output, reference, context, "The Bedroom")
        self.assertEqual(result["context_status"], "profile_only")
        self.assertEqual(result["text"], reference)
        for leak in (context, "sample@example.com"):
            self.assertEqual(validate({**output, "adaptation_summary": leak}, reference, context,
                                      "The Bedroom"), {"failure": "privacy"})

    def test_context_generalization_keeps_free_text_local(self):
        from .context_adaptation import generate
        from .context_policy import CONTEXT_THEMES, generalize_context, is_generalized_context
        from .validate_adaptation import CONTEXTS

        themes = ("relationship_change", "relief", "new_start", "rest", "direction")
        for raw, theme in zip(CONTEXTS[:-1], themes, strict=True):
            with self.subTest(theme=theme):
                self.assertEqual(generalize_context(raw), CONTEXT_THEMES[theme])
                self.assertFalse(is_generalized_context(raw))
        self.assertEqual(generalize_context("목표를 마침내 해냈어요."), CONTEXT_THEMES["achievement"])
        self.assertEqual(generalize_context("요즘 혼자 보내는 시간이 낯설어요."), CONTEXT_THEMES["solitude"])
        for raw in ("", "전공 수업을 들었어요.", "쉬고 싶어요. test@example.invalid"):
            self.assertIsNone(generalize_context(raw))
        self.assertEqual(generate("The Bedroom", self.profile, CONTEXTS[0], ""),
                         {"calls": 0, "model": None, "failure": "context_not_generalized"})

    def test_final_prompt_targets_profile_length_and_profile_only_uses_v2(self):
        from .context_adaptation import focus_ids
        from .context_policy import CONTEXT_THEMES
        from .final_context import generate
        from .generation_runtime.generator import CALL_OBSERVER

        reference = PERSONALIZED["bedroom", *self.profile.values()]["docent"]
        context = CONTEXT_THEMES["relationship_change"]
        observed = []
        profile_only = json.dumps({
            "paragraphs": [], "context_status": "profile_only",
            "adaptation_summary": "", "context_evidence": [],
        })

        def model_response(model, prompt, **kwargs):
            observer = CALL_OBSERVER.get()
            observer({"model": model, "prompt": prompt})
            observed.append(prompt)
            return {"text": profile_only}

        with patch("server.generation_runtime.generator.call_model", side_effect=model_response):
            result = generate("The Bedroom", self.profile, context, reference, capture=True)

        self.assertIn(f"기존 V2.0 본문은 {len(reference)}자", observed[0])
        self.assertIn(context, observed[0])
        self.assertEqual(result["context_status"], "profile_only")
        self.assertEqual(result["text"], reference)
        self.assertEqual(result["calls"], 1)

    def test_service_accepts_small_length_variance_without_repair(self):
        from .context_adaptation import generate_from_prompt
        from .context_policy import CONTEXT_THEMES
        from .generation_runtime.generator import CALL_OBSERVER

        reference = PERSONALIZED["bedroom", *self.profile.values()]["docent"]
        context = CONTEXT_THEMES["relationship_change"]
        focus = ("BED_CU_035",)
        sentences = [
            "침대와 의자의 배치를 차분히 살펴봅니다.",
            "벽의 선과 가구의 관계를 함께 살펴봅니다.",
            "작품 전체의 흐름을 다시 살펴봅니다.",
        ]
        paragraphs = [" ".join([sentence] * 7) for sentence in sentences]
        generated = json.dumps({
            "paragraphs": paragraphs, "context_status": "adapted",
            "adaptation_summary": "가구와 벽의 관계가 감상 관점을 엽니다.",
            "context_evidence": list(focus),
        })

        def model_response(model, prompt, **kwargs):
            observer = CALL_OBSERVER.get()
            observer({"model": model, "prompt": prompt})
            return {"text": generated}

        with patch("server.generation_runtime.generator.call_model", side_effect=model_response):
            result = generate_from_prompt("The Bedroom", context, reference, "prompt",
                                          focus, capture=True, final_style=True, service=True)

        self.assertLessEqual(abs(len(result["text"]) - len(reference)), round(len(reference) * 0.1))
        self.assertEqual(result["context_status"], "adapted")
        self.assertEqual(result["calls"], 1)

    def test_service_does_not_apply_a_context_sentence_appended_to_the_baseline(self):
        from .context_adaptation import validate
        from .context_adaptation import focus_ids
        from .context_policy import CONTEXT_THEMES

        reference = PERSONALIZED["bedroom", *self.profile.values()]["docent"]
        context = CONTEXT_THEMES["relationship_change"]
        output = {
            "paragraphs": [reference, "익숙한 공간도 새로운 감정으로 느껴질 수 있습니다."],
            "context_status": "adapted",
            "adaptation_summary": "익숙한 공간을 다르게 바라봅니다.",
            "context_evidence": [focus_ids("The Bedroom", context)[0]],
        }

        result = validate(output, reference, context, "The Bedroom",
                          focus=focus_ids("The Bedroom", context), service=True)

        self.assertEqual(result["context_status"], "profile_only")
        self.assertEqual(result["text"], reference)

    def test_structured_adaptation_rejects_wrong_details_and_mixed_register(self):
        from .context_adaptation import validate
        from .context_policy import CONTEXT_THEMES

        output = {"paragraphs": ["가구를 함께 살펴보세요.", "벽선을 따라가 보세요.", "천천히 다시 보세요."],
                  "context_status": "adapted", "adaptation_summary": "가구와 벽의 대비를 살펴봅니다."}
        args = ("", CONTEXT_THEMES["direction"], "The Bedroom")
        self.assertEqual(validate({**output, "paragraphs": ["왼쪽의 나무 침대를 봅니다.", *output["paragraphs"][1:]]},
                                  *args)["failure"], "artwork_detail")
        mixed = [output["paragraphs"][0], "시선이 이어진다. 벽선을 확인해 보세요.", output["paragraphs"][2]]
        self.assertEqual(validate({**output, "paragraphs": mixed}, *args)["failure"], "invalid_register")
        self.assertEqual(validate({**output, "paragraphs": output["paragraphs"][:2]}, *args)["failure"], "invalid_style")

    def test_hosted_modes_skip_context_even_with_both_generators_enabled(self):
        for index, study_mode in enumerate(("pilot", "research"), 1):
            owner = str(index) * 32
            store = LocalStore(owner)
            with (
                self.subTest(mode=study_mode),
                patch.dict(os.environ, {
                    "SURVEY_MODE": study_mode, "SURVEY_CONSENT_VERSION": "approved-test",
                    "SURVEY_CONTEXT_ADAPTATION": "on", "SURVEY_HYBRID": "on",
                }),
                patch("server.http.HostedStore", return_value=store),
                patch("server.study.generate_adaptation") as adaptation,
                patch("server.study.generate_existing") as hybrid,
            ):
                opened = handle({"action": "start"}, "Bearer test")
                self.assertFalse(opened["contextEnabled"])
                opened = handle({"action": "consent", "revision": opened["revision"], "consent": True,
                                 "consentVersion": consent_version()}, "Bearer test")
                draft = {**opened["draft"], "consent": True, "profile": self.profile, "step": "how"}
                with self.assertRaises(StudyError):
                    handle({"action": "save", "revision": opened["revision"], "draft": {**draft, "step": "context"}}, "Bearer test")
                result = handle({"action": "prepare", "revision": opened["revision"], "draft": draft,
                                 "context": "외부로 전송하면 안 되는 입력"}, "Bearer test")
                self.assertEqual(result["draft"]["step"], "viewA")
                self.assertFalse(result["contextUsed"])
                self.assertNotIn("personalizedLabel", result)
                snapshot = store.operation("get")
                personal = next(item for item in snapshot["presentations"] if item["condition"] == "personalized")
                self.assertEqual(personal["generation_api_calls"], 0)
                self.assertEqual(personal["docent_version"], "2.0.0")
                self.assertNotIn("context_signature", personal)
                self.assertNotIn("외부로 전송하면 안 되는 입력", str(snapshot))
                adaptation.assert_not_called()
                hybrid.assert_not_called()

    def test_block_assignment_concurrent_and_stable(self):
        owners = [f"{i:032d}" for i in range(8)]
        with ThreadPoolExecutor(max_workers=4) as workers:
            list(workers.map(lambda owner: handle({"session": owner, "action": "start"}, ""), owners))
        results = [LocalStore(owner).operation("get")["group_id"] for owner in owners]
        self.assertTrue(all(results.count(group) == 2 for group in GROUPS))
        self.assertEqual(LocalStore(owners[0]).operation("start")["group_id"], results[0])

    def test_hosted_requests_never_use_sqlite(self):
        with patch("server.http.LocalStore") as local:
            with self.assertRaises(StudyError) as mismatch:
                handle({"action": "start", "mode": "pilot", "session": self.owner}, "")
            self.assertEqual(mismatch.exception.status, 503)
            for study_mode in ("pilot", "research"):
                with self.subTest(mode=study_mode), patch.dict(os.environ, {
                    "SURVEY_MODE": study_mode, "SURVEY_CONSENT_VERSION": "approved-test",
                    "SURVEY_SUPABASE_URL": "", "SURVEY_SUPABASE_SERVICE_ROLE_KEY": "",
                }):
                    with self.assertRaises(StudyError) as disconnected:
                        handle({"action": "start", "mode": study_mode, "session": self.owner}, "")
                    self.assertEqual(disconnected.exception.status, 503)
            local.assert_not_called()

    def test_version_eight_context_stays_private_and_preserves_fallback_snapshot(self):
        context = "  가상의 방문자는 조용한 저녁을 떠올립니다. "
        env = {
            "SURVEY_MODE": "pilot", "SURVEY_VERSION": "8", "SURVEY_CONSENT_VERSION": "dev-4",
            "SURVEY_CONTEXT_ADAPTATION": "on", "GEMINI_API_KEY": "synthetic-only",
            "SURVEY_CONTEXT_APPROVED_CONSENT_VERSION": "dev-4",
            "SURVEY_CONTEXT_RETENTION": "test", "SURVEY_CONTEXT_ACCESS": "test",
            "SURVEY_CONTEXT_PROVIDER_TERMS": "test",
        }
        with (
            patch.dict(os.environ, env),
            patch("server.http.HostedStore") as hosted,
            patch("server.study.generate_adaptation", side_effect=[
                {"model": "test", "calls": 1, "text": "새 감상 프로필 도슨트입니다.", "context_status": "profile_only"},
                {"model": "test", "calls": 1, "failure": "quota"},
            ]) as generate,
        ):
            row = {
                "group_id": 1, "revision": 2, "presentations": [], "status": "in_progress",
                "draft": {"step": "context", "consent": True, "consent_version": "dev-4",
                          "profile": {}, "ratings": {"A": {}, "B": {}}, "timings": {"A": {}, "B": {}}},
            }
            store = hosted.return_value
            store.owner = "test-owner"
            store.key = "test-server-key"
            attempt_id = "aba1c04d-19ec-4b05-a578-45b26bc5f062"
            row["attempt_id"] = attempt_id

            def operation(action, **payload):
                return LocalStore.update_attempt(row, action.removeprefix("attempt_"), payload)

            store.operation.side_effect = operation
            requested = {"action": "prepare_attempt", "attemptId": attempt_id,
                         "revision": 2, "context": context, "consent": True, "eligible": True, "consentVersion": "dev-4",
                         "draft": {**row["draft"], "profile": self.profile}}
            with patch.dict(os.environ, {"VERCEL": "1"}):
                with self.assertRaises(StudyError) as outside:
                    handle(requested, "Bearer test", "US")
                self.assertEqual(outside.exception.status, 403)
                hosted.assert_not_called()
            with patch.dict(os.environ, {"SURVEY_CONTEXT_PROVIDER_TERMS": ""}):
                with self.assertRaises(StudyError) as disabled:
                    handle(requested, "Bearer test")
                self.assertEqual(disabled.exception.status, 503)
                hosted.assert_not_called()
            with self.assertRaises(StudyError):
                handle({**requested, "eligible": False}, "Bearer test")
            generate.assert_not_called()
            result = handle(requested, "Bearer test")
            self.assertTrue(result["contextUsed"])
            self.assertNotIn(context, str(result))
            self.assertNotIn(context, str(row))
            snapshot = row["attempt_snapshot"]
            personal = next(item for item in snapshot["presentations"] if item["condition"] == "personalized")
            self.assertEqual(generate.call_args.args[2], "context_unavailable")
            self.assertTrue(personal["fallback_used"])
            self.assertEqual(personal["generation_status"], "generated")
            self.assertEqual(personal["context_status"], "profile_only")
            self.assertEqual(personal["generation_method"], "fallback")
            self.assertEqual(personal["fallback_reason"], "context_not_applied")
            self.assertEqual(personal["generation_api_calls"], 1)
            safe = {**requested, "context": "색의 대비를 보고 싶어요.", "revision": row["revision"],
                    "confirmChange": True}
            updated = handle(safe, "Bearer test")
            handle(safe, "Bearer test")
            self.assertEqual(generate.call_count, 2)
            self.assertNotEqual(generate.call_args.args[2], safe["context"])
            personal = next(item for item in row["attempt_snapshot"]["presentations"] if item["condition"] == "personalized")
            self.assertEqual(personal["fallback_reason"], "quota")
            self.assertNotIn("contextDebug", updated)
            final = {**requested, "action": "submit_attempt", "revision": updated["revision"],
                     "preparationFingerprint": updated["preparationFingerprint"], "serviceIntent": 5,
                     "draft": {**requested["draft"], "step": "final", "preferred": "A",
                               "ratings": {letter: dict.fromkeys(ITEMS, 5) for letter in "AB"}}}
            self.assertTrue(handle(final, "Bearer test")["completed"])
            self.assertNotIn("context_text", store.operation.call_args.kwargs)
            self.assertIsNone(row["context_text"])

    def test_preview_reclaims_only_the_matching_attempt_and_preserves_ratings(self):
        first_id = "aba1c04d-19ec-4b05-a578-45b26bc5f062"
        other_id = "aa17e3f5-d34c-4f03-a9dd-bef5f795155c"
        next_id = "c1e0aafe-5ae1-4f79-bbc7-f13e899443fa"
        opened = handle({
            "action": "open_attempt", "attemptId": first_id, "session": self.owner,
            "consentVersion": consent_version(),
        }, "")
        prepared = handle({
            "action": "prepare_attempt", "attemptId": first_id, "session": self.owner,
            "consentVersion": consent_version(), "consent": True, "context": "",
            "revision": opened["revision"],
            "draft": {**opened["draft"], "consent": True, "step": "how", "profile": self.profile},
        }, "")
        ratings = {letter: dict.fromkeys(ITEMS, 5) for letter in "AB"}
        draft = {**prepared["draft"], "consent": True, "step": "final", "profile": self.profile,
                 "ratings": ratings, "preferred": "A", "reason": "응답 보존 확인"}
        snapshot_before = LocalStore(self.owner).operation("get")["attempt_snapshot"]
        handle({
            "action": "open_attempt", "attemptId": other_id, "session": self.owner,
            "consentVersion": consent_version(),
        }, "")

        request = {
            "action": "preview_attempt", "attemptId": first_id, "session": self.owner,
            "consentVersion": consent_version(), "context": "", "presentations": prepared["presentations"],
            "draft": draft, "revision": prepared["revision"],
        }
        revealed = handle(request, "")
        self.assertIn(revealed["personalizedLabel"], ("A", "B"))
        row = LocalStore(self.owner).operation("get")
        self.assertEqual(row["attempt_id"], first_id)
        self.assertEqual(row["revision"], prepared["revision"])
        self.assertEqual(row["attempt_snapshot"], snapshot_before)
        self.assertEqual(draft["ratings"], ratings)

        handle({
            "action": "open_attempt", "attemptId": next_id, "session": self.owner,
            "consentVersion": consent_version(),
        }, "")
        mismatched = {**request, "presentations": [
            {**prepared["presentations"][0], "docent_text": "다른 설명"},
            prepared["presentations"][1],
        ]}
        with self.assertRaises(StudyError) as conflict:
            handle(mismatched, "")
        self.assertEqual(conflict.exception.status, 409)
        self.assertEqual(LocalStore(self.owner).operation("get")["attempt_id"], next_id)
        self.assertEqual(draft["ratings"], ratings)

    def test_replaying_a_lost_save_acknowledgement_does_not_advance_revision(self):
        opened = handle({"action": "start", "session": self.owner}, "")
        opened = handle({"action": "consent", "session": self.owner, "revision": opened["revision"],
                         "consent": True, "consentVersion": consent_version()}, "")
        first = {"action": "save", "session": self.owner, "revision": opened["revision"],
                 "draft": {**opened["draft"], "step": "what"}}
        saved = handle(first, "")
        self.assertEqual(handle(first, ""), saved)
        changed = {**first, "draft": {**first["draft"], "step": "how"}}
        with self.assertRaises(StudyError) as conflict:
            handle(changed, "")
        self.assertEqual(conflict.exception.status, 409)
        handle({**changed, "revision": saved["revision"]}, "")
        with self.assertRaises(StudyError) as stale:
            handle(first, "")
        self.assertEqual(stale.exception.status, 409)

    def test_consent_requires_current_version_and_preserves_server_timestamp(self):
        def request(action, **values):
            return handle({"session": self.owner, "action": action, **values}, "")

        with self.assertRaises(StudyError):
            request("start", consentVersion="stale")
        with self.assertRaises(StudyError) as unopened:
            LocalStore(self.owner).operation("get")
        self.assertEqual(unopened.exception.status, 404)
        opened = request("start", consentVersion=consent_version())
        self.assertFalse(opened["draft"]["consent"])
        with self.assertRaises(StudyError):
            request("save", revision=opened["revision"], draft={**opened["draft"], "step": "why", "consent": True})
        with self.assertRaises(StudyError):
            request("consent", revision=opened["revision"], consent=False, consentVersion=consent_version())
        values = dict(revision=opened["revision"], consent=True, consentVersion=consent_version())
        agreed = request("consent", **values, consent_at="client supplied")
        self.assertEqual(agreed["draft"]["step"], "why")
        timestamp = agreed["draft"]["consent_at"]
        self.assertNotEqual(timestamp, "client supplied")
        self.assertEqual(request("consent", **values), agreed)
        draft = {**agreed["draft"], "step": "what", "consent_version": "client", "consent_at": "client"}
        with patch.dict(os.environ, {"SURVEY_CONSENT_VERSION": "dev-later"}):
            saved = request("save", revision=agreed["revision"], draft=draft)
        self.assertEqual(saved["draft"]["consent_version"], values["consentVersion"])
        self.assertEqual(saved["draft"]["consent_at"], timestamp)

    def test_research_rejects_unapproved_consent(self):
        for version in ("", "dev-3", " DEV-3 "):
            with self.subTest(version=version), patch.dict(os.environ, {
                "SURVEY_MODE": "research", "SURVEY_CONSENT_VERSION": version,
            }), patch("server.http.HostedStore") as hosted:
                with self.assertRaises(StudyError) as blocked:
                    handle({"action": "start"}, "Bearer test")
                self.assertEqual(blocked.exception.status, 503)
                hosted.assert_not_called()

    def test_hybrid_paragraph_validation_and_one_call_budget(self):
        if not (ROOT.parent / "adaptive_generation.py").exists():
            self.skipTest("The development-only Hybrid experiment is outside the pilot release tree.")
        with patch.object(sys, "path", [str(ROOT.parent), *sys.path]):
            from adaptive_generation import prepare_hybrid
            from generator import CALL_OBSERVER

            facts, _ = prepare_hybrid("The Bedroom", "VISUAL")
            first, second = facts["core_ids"][:2]
            line = "푸른 벽과 짙은 색의 가구를 차례로 살펴보면 작은 방 안에 시선이 머무는 지점이 달라집니다."
            rows = [{"text": line, "cu_ids": [uid]} for uid in [first, second] * 5]
            output = {"paragraphs": [rows[:5], rows[5:]], "context_status": "grounded_angle",
                      "context_cu_ids": [first], "relation_ids": [],
                      "lens": {"entry": "벽", "emphasis": "색", "sequence": "벽에서 가구로"}}
            reference = PERSONALIZED["bedroom", *self.profile.values()]["docent"]

            def stage(model, name, values, temperature, **kwargs):
                self.assertEqual(kwargs["max_attempts"], 1)
                self.assertEqual(values["reviewed_v2_reference"], reference)
                self.assertIn("BED_01", values["description"])
                self.assertEqual(values["visitor_context"], "새로운 시작을 앞두고 있어요.")
                CALL_OBSERVER.get()({})
                return output, "", {}

            with patch("adaptive_generation.stage", side_effect=stage):
                accepted = generate_existing("bedroom", self.profile, "새로운 시작을 앞두고 있어요.", reference)
                self.assertEqual(accepted["calls"], 1)
                self.assertEqual(len(accepted["text"].split("\n\n")), 2)
                rows[0]["text"] = "푸른 벽과 가구에 시선이 머문다."
                rejected = generate_existing("bedroom", self.profile, "새로운 시작을 앞두고 있어요.", reference)
                self.assertEqual(rejected["failure"], "invalid_structure")
                self.assertEqual(rejected["validation_issue"], "Plain narrative ending")

    def test_private_draft_progress_idempotence_and_rating_validation(self):
        self.assertEqual(len(ITEMS), 6)

        def request(action, **values):
            return handle({"session": self.owner, "action": action, **values}, "")

        opened = request("start")
        opened = request("consent", revision=opened["revision"], consent=True, consentVersion=consent_version())
        draft = opened["draft"]
        draft.update(consent=True, step="context", profile=self.profile, pre={
            "art_interest": 4, "museum_visit_frequency": "1-2", "docent_experience": "yes",
            "bedroom_familiarity": "no", "starry_night_familiarity": "unsure",
        })
        opened = request("prepare", revision=opened["revision"], draft=draft, context="기록되지 않을 입력")
        self.assertNotIn("pre", opened["draft"])
        self.assertEqual(set(opened["presentations"][0]), {"explanation_label", "artwork_id", "docent_text"})
        self.assertNotIn("기록되지 않을 입력", str(LocalStore(self.owner).operation("get")))
        self.assertEqual(request("start")["presentations"], opened["presentations"])
        draft = opened["draft"]
        self.assertNotIn("personalizedLabel", opened)
        draft.update(step="final", preferred="A", reason="")
        saved = request("save", revision=opened["revision"], draft=draft)
        with self.assertRaises(StudyError):
            request("reveal", revision=saved["revision"], draft=draft)
        draft["ratings"] = {letter: dict.fromkeys(ITEMS, 6) for letter in "AB"}
        with self.assertRaises(StudyError):
            request("finish", revision=saved["revision"], serviceIntent=7)
        draft["ratings"]["A"]["PU3"] = 2
        revealed = request("reveal", revision=saved["revision"], draft=draft)
        self.assertNotIn("PU3", revealed["draft"]["ratings"]["A"])
        row = LocalStore(self.owner).operation("get")
        expected = next(item["explanation_label"] for item in row["presentations"] if item["condition"] == "personalized")
        self.assertEqual(revealed["personalizedLabel"], expected)
        self.assertEqual(request("start"), revealed)
        changed = {**draft, "preferred": "B", "step": "rateB"}
        for action in ("save", "prepare", "reveal"):
            with self.assertRaises(StudyError):
                request(action, revision=revealed["revision"], draft=changed)
        for invalid in (None, True, 0, 8):
            with self.assertRaises(StudyError):
                request("finish", revision=revealed["revision"], serviceIntent=invalid)
        finished = request("finish", revision=revealed["revision"], serviceIntent=7, draft=changed)
        self.assertTrue(finished["completed"])
        self.assertEqual(finished["surveyVersion"], "7")
        self.assertEqual(finished["draft"]["preferred"], "A")
        self.assertEqual(finished["draft"]["reason"], "")
        draft["reason"] = "중복 저장"
        self.assertEqual(request("finish", revision=1, serviceIntent=1, draft=draft), finished)
        self.assertEqual(LocalStore(self.owner).operation("get")["service_intent"], 7)
        isolated = handle({"session": "b" * 32, "action": "start"}, "")
        self.assertFalse(isolated["completed"])
        self.assertEqual(isolated["presentations"], [])

    def test_each_group_reveals_only_its_personalized_label(self):
        for group, conditions in GROUPS.items():
            with self.subTest(group=group), patch("server.storage.next_block", return_value=[group]):
                owner = str(group) * 32

                def request(action, **values):
                    return handle({"session": owner, "action": action, **values}, "")

                opened = request("start")
                opened = request("consent", revision=opened["revision"], consent=True, consentVersion=consent_version())
                draft = {**opened["draft"], "consent": True, "step": "context", "profile": self.profile}
                prepared = request("prepare", revision=opened["revision"], draft=draft)
                draft = {**prepared["draft"], "step": "final", "preferred": "similar",
                         "ratings": {letter: dict.fromkeys(ITEMS, 5) for letter in "AB"}}
                saved = request("save", revision=prepared["revision"], draft=draft)
                self.assertNotIn("personalizedLabel", saved)
                revealed = request("reveal", revision=saved["revision"], draft=draft)
                expected = "A" if conditions[0][1] == "personalized" else "B"
                self.assertEqual(revealed["personalizedLabel"], expected)

    def test_revisit_and_confirmed_profile_edit_preserve_general_evaluation(self):
        def request(action, **values):
            return handle({"session": self.owner, "action": action, **values}, "")

        initial = request("start")
        initial = request("consent", revision=initial["revision"], consent=True, consentVersion=consent_version())
        draft = {**initial["draft"], "consent": True, "step": "context", "profile": self.profile}
        with patch("server.http.presentations_for", wraps=presentations_for) as generate:
            first = request("prepare", revision=initial["revision"], draft=draft, context="개인 감상")
            draft = first["draft"]
            draft["ratings"] = {letter: dict.fromkeys(ITEMS, 6) for letter in "AB"}
            draft.update(preferred="B", reason="평가")
            revisit = request("prepare", revision=first["revision"], draft=draft, context="개인 감상")
            self.assertEqual(generate.call_count, 1)
            self.assertEqual(revisit["presentations"], first["presentations"])
            self.assertEqual(revisit["draft"]["ratings"], draft["ratings"])
            revised = {**revisit["draft"], "profile": {**self.profile, "how": "ADVANCED"}}
            self.assertTrue(request("prepare", revision=revisit["revision"], draft=revised, context="개인 감상")["confirmationRequired"])
            self.assertEqual(generate.call_count, 1)
            changed = request("prepare", revision=revisit["revision"], draft=revised, context="개인 감상", confirmChange=True)
            self.assertEqual(generate.call_count, 2)
        saved = LocalStore(self.owner).operation("get")
        general = next(item for item in saved["presentations"] if item["condition"] == "general")
        letter = general["explanation_label"]
        personal = "B" if letter == "A" else "A"
        self.assertEqual(changed["draft"]["ratings"][letter], draft["ratings"][letter])
        self.assertEqual(changed["draft"]["ratings"][personal], {})
        self.assertEqual(changed["draft"]["preferred"], "")
        self.assertEqual(changed["draft"]["reason"], "")
        self.assertEqual(changed["presentations"][general["presentation_order"] - 1],
                         first["presentations"][general["presentation_order"] - 1])
        self.assertEqual([item["artwork_id"] for item in changed["presentations"]],
                         [item["artwork_id"] for item in first["presentations"]])
