import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from .context_lab import run
from .study import StudyError


class ContextLabTests(unittest.TestCase):
    def setUp(self):
        self.inputs = {
            "artwork": "bedroom",
            "profile": {"why": "RELAXATION", "what": "MEANING", "how": "BASIC"},
            "context": "가까운 사람과 헤어져서 슬퍼요. 물건은 그대로인데 그 사람이 곁에 없어요.",
            "syntheticConfirmed": True,
        }

    def test_variant_comparison_uses_the_same_experimental_prompt_and_settings(self):
        from .generation_runtime.generator import CALL_OBSERVER

        def model_response(*args, **kwargs):
            CALL_OBSERVER.get()(None)
            # Force a length failure so the test also checks the experiment's single-call limit.
            return {"text": json.dumps({
                "paragraphs": ["벽에 두 초상화가 걸려 있습니다.", "가구는 제자리에 있습니다.", "방을 다시 보세요."],
                "context_status": "adapted",
                "adaptation_summary": "방에 타인의 얼굴이 남아 있습니다.",
                "context_evidence": ["BED_CU_035"],
            })}

        with patch("server.generation_runtime.generator.call_model", side_effect=model_response) as model:
            baseline = run({**self.inputs, "variant": "A"})
            self.assertEqual(baseline["calls"], 2)
            model.reset_mock()
            generalized = run({**self.inputs, "variant": "B"})
            synthetic = run({**self.inputs, "variant": "C"})

        self.assertEqual(model.call_count, 2)
        self.assertEqual(model.call_args_list[0].kwargs, model.call_args_list[1].kwargs)
        self.assertEqual(model.call_args_list[0].args[0], model.call_args_list[1].args[0])
        self.assertEqual(generalized["visitor_context"], baseline["visitor_context"])
        self.assertEqual(synthetic["visitor_context"], self.inputs["context"])
        self.assertNotIn(self.inputs["context"], generalized["trace"][0]["prompt"])
        self.assertIn(self.inputs["context"], synthetic["trace"][0]["prompt"])
        self.assertEqual(generalized["trace"][0]["prompt"].replace(
            generalized["visitor_context"], synthetic["visitor_context"]), synthetic["trace"][0]["prompt"])
        self.assertGreater(len(generalized["focus_units"]), len(baseline["focus_units"]))
        for result in (generalized, synthetic):
            self.assertEqual(result["calls"], 1)
            self.assertEqual(result["failure"], "length")
            self.assertEqual(result["text"], result["reference"])
            self.assertEqual(result["selected_evidence"][0]["id"], "BED_CU_035")

    def test_empty_unmapped_and_unconfirmed_context(self):
        with patch("server.generation_runtime.generator.call_model") as model:
            for variant in "ABC":
                result = run({**self.inputs, "variant": variant, "context": "  "})
                self.assertEqual(result["context_status"], "not_requested")
            result = run({**self.inputs, "variant": "B", "context": "시계가 멈췄어요."})
            self.assertEqual(result["failure"], "context_not_generalized")
            with self.assertRaises(StudyError):
                run({**self.inputs, "variant": "C", "syntheticConfirmed": False})
            with self.assertRaises(StudyError):
                run({**self.inputs, "variant": "C", "context": "sample@example.com"})
        model.assert_not_called()

    def test_model_catalog_filters_supported_generate_content_models(self):
        model = "gemini-3.8-flash"
        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "test"}),
            patch("server.generation_runtime.generator.genai.Client") as client,
        ):
            client.return_value.models.list.return_value = [
                SimpleNamespace(name=f"models/{model}", supported_actions=["generateContent"]),
                SimpleNamespace(name="models/gemini-3.5-flash-lite", supported_actions=["countTokens"]),
                SimpleNamespace(name="models/unrelated", supported_actions=["generateContent"]),
            ]
            self.assertEqual(run({"action": "list_models"}), {"models": [model]})
            client.return_value.models.generate_content.assert_not_called()
            client.return_value.close.assert_called_once()

    def test_exact_register_failures_are_visible_without_a_model_call(self):
        paragraphs = ["방에는 침대가 있다. 색이 눈에 들어옵니다.", "방은 생각보다 고요하군요.", "방을 살펴보세요."]
        issues = [
            {"paragraph": 1, "rule": "plain_ending", "text": "방에는 침대가 있다."},
            {"paragraph": 2, "rule": "paragraph_ending", "text": "방은 생각보다 고요하군요."},
        ]
        raw = json.dumps({"paragraphs": paragraphs, "context_status": "adapted",
                          "adaptation_summary": "방의 색을 살핍니다.", "context_evidence": ["BED_CU_035"]})
        with patch("server.generation_runtime.generator.call_model") as model:
            self.assertEqual(run({"action": "inspect_register", "raw": raw}), {"register_issues": issues})
            model.assert_not_called()
            model.return_value = {"text": raw, "input_tokens": 120, "output_tokens": 50,
                                  "elapsed_seconds": 1.2}
            result = run({**self.inputs, "variant": "B", "model": "gemini-3.8-flash"})
            self.assertEqual(model.call_args.args[0], "gemini-3.8-flash")
        self.assertEqual(result["failure"], "invalid_register")
        self.assertEqual(result["register_issues"], issues)
        self.assertEqual(result["delivery_method"], "v2")
        self.assertEqual(result["trace"][0]["response"], raw)
        self.assertEqual(result["input_tokens"], 120)
        self.assertEqual(result["output_tokens"], 50)

    def test_final_register_allows_natural_endings_and_flags_informal_speech(self):
        from .context_adaptation import register_issues

        polite = "침실입니다. 색을 살핍니다. 여기가 눈에 띄지요. 침대도 있어요. 같이 봐 볼까요? 살펴보세요. 고요하지 않나요? 고요하군요."
        self.assertEqual(register_issues(polite, final_style=True), [])
        self.assertEqual(register_issues("고요하군요.", final_style=False)[0]["rule"], "paragraph_ending")
        issues = register_issues("가구를 살펴봐. 침대가 있다. 고요하지 않나요?", final_style=True)
        self.assertEqual([issue["rule"] for issue in issues], ["casual_ending", "plain_ending"])
