"""Prepare fixed presentations and commit a complete questionnaire once."""

import hmac
import json
from uuid import UUID, uuid4

from .context_policy import generalize_context
from .study import (
    CONTEXT_SURVEY_VERSION, StudyError, clean_draft, initial_state, now, presentations_for,
    public_state, survey_version, validate_complete, validate_ready,
)


def read_context(body, allowed):
    value = body.get("context") if allowed else None
    if value is not None and (
        not isinstance(value, str) or len(value) > 500
        or any(ch == "\0" or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)
    ):
        raise StudyError("감상 이야기는 유효한 문자로 500자 이내로 입력해 주세요.", 422)
    return value if value and value.strip() else None


def attempt_request(store, action, body, version, *, development, hosted_context):
    allow_context = survey_version() == CONTEXT_SURVEY_VERSION and (development or hosted_context)
    try:
        attempt_id = str(UUID(body["attemptId"]))
    except (KeyError, ValueError, TypeError, AttributeError):
        raise StudyError("설문을 홈에서 다시 시작해 주세요.") from None

    def operation(name, **payload):
        row = store.operation("attempt_" + name, attempt_id=attempt_id, **payload)
        if not row or row.get("conflict"):
            raise StudyError("설문 상태가 변경되었습니다. 이 화면에서 다시 시도해 주세요.", 409)
        return row

    def state(row):
        snapshot = row.get("attempt_snapshot") or {}
        if row["status"] == "completed":
            return public_state(row)
        return public_state({**row, "draft": initial_state(), "evaluation_locked_at": None,
                             "presentations": snapshot.get("presentations", []),
                             "context_used": snapshot.get("context_used", False)})

    def fingerprint(value):
        key = getattr(store, "key", store.owner)
        return hmac.digest(key.encode(), json.dumps(value, sort_keys=True).encode(), "sha256").hex()

    def prepared_fingerprint(profile):
        supplied = body.get("preparationFingerprint")
        if isinstance(supplied, str) and len(supplied) == 64:
            return supplied
        return fingerprint([profile, read_context(body, allow_context)])

    def prepared_state(row, reset_evaluation=False):
        response = state(row)
        snapshot = row["attempt_snapshot"]
        response["preparationFingerprint"] = snapshot["fingerprint"]
        personal = next(item for item in snapshot["presentations"]
                        if item["condition"] == "personalized")
        if reset_evaluation:
            label = personal["explanation_label"]
            draft["ratings"][label] = {}
            draft["timings"][label] = {}
            response["draft"].update(ratings=draft["ratings"], timings=draft["timings"])
        if development and allow_context:
            response["contextDebug"] = {
                "contextSubmitted": response["contextUsed"],
                "adaptationRequested": response["contextUsed"] and personal.get("generation_version") is not None,
                **{key: personal.get(key) for key in (
                    "generation_status", "context_status", "fallback_used", "fallback_reason",
                )},
            }
        return response

    if action == "open_attempt":
        return state(operation("open", draft=initial_state()))
    preview = action == "preview_attempt"
    preview_values = {}
    if preview:
        raw = body.get("draft")
        if not isinstance(raw, dict):
            raise StudyError("설문 응답을 확인해 주세요.")
        previous = {**initial_state(), "consent": True, "consent_version": version}
        draft = clean_draft(raw, previous, True,
                            allow_profile_change=True, allow_context=allow_context)
        public_presentations = body.get("presentations")
        validate_complete(draft, public_presentations if isinstance(public_presentations, list) else [])
        preview_values = {
            "revision": body.get("revision"),
            "preview_fingerprint": prepared_fingerprint(draft["profile"]),
            "preview_profile_fingerprint": fingerprint(draft["profile"]),
            "preview_presentations": public_presentations,
        }
    row = operation("get", **preview_values)
    if row["status"] == "completed":
        return state(row)
    snapshot = row.get("attempt_snapshot") or {}
    raw = body.get("draft")
    if not isinstance(raw, dict):
        raise StudyError("설문 응답을 확인해 주세요.")
    if action == "prepare_attempt":
        if (body.get("consent") is not True or body.get("consentVersion") != version
                or (hosted_context and body.get("eligible") is not True)):
            raise StudyError("연구 참여 동의를 확인해 주세요.")
        previous = {**initial_state(), "consent": True, "consent_version": version,
                    "consent_at": snapshot.get("consent_at") or now()}
    else:
        if not snapshot or snapshot["consent_version"] != version:
            raise StudyError("작품 감상을 먼저 완료해 주세요.")
        previous = {**initial_state(), "consent": True, "consent_version": snapshot["consent_version"],
                    "consent_at": snapshot["consent_at"]}
    draft = clean_draft(raw, previous, action != "prepare_attempt", allow_profile_change=True,
                        allow_context=allow_context)
    validate_ready(draft)
    profile_fingerprint = fingerprint(draft["profile"])
    if action != "prepare_attempt" and profile_fingerprint != snapshot["profile_fingerprint"]:
        raise StudyError("감상 질문의 응답을 확인해 주세요.")

    if preview:
        validate_complete(draft, snapshot["presentations"])
        if (body.get("revision") != row["revision"]
                or preview_values["preview_fingerprint"] != snapshot["fingerprint"]
                or preview_values["preview_presentations"] != state(row)["presentations"]):
            raise StudyError("응답 상태가 바뀌었습니다. 현재 응답을 다시 불러와 주세요.", 409)
        return {**state(row), "personalizedLabel": next(
            item["explanation_label"] for item in snapshot["presentations"] if item["condition"] == "personalized"
        )}

    if action == "submit_attempt":
        validate_complete(draft, snapshot["presentations"])
        score = body.get("serviceIntent")
        if type(score) is not int or not 1 <= score <= 7:
            raise StudyError("서비스 이용의도 응답을 선택해 주세요.")
        if hosted_context:
            draft["eligibility_confirmed"] = True
        if type(body.get("revision")) is not int or body["revision"] != row["revision"]:
            raise StudyError("응답 상태가 바뀌었습니다. 현재 응답을 다시 불러와 주세요.", 409)
        return state(operation("submit", revision=body["revision"], fingerprint=prepared_fingerprint(draft["profile"]),
                               draft=draft, service_intent=score))

    context = read_context(body, allow_context)
    input_fingerprint = fingerprint([draft["profile"], context])
    if snapshot.get("fingerprint") == input_fingerprint:
        return prepared_state(row, reset_evaluation=body.get("revision") != row["revision"])
    if snapshot and body.get("confirmChange") is not True:
        return {"confirmationRequired": True}
    if body.get("revision") != row["revision"]:
        raise StudyError("설문 상태가 변경되었습니다. 다시 시도해 주세요.", 409)
    token = str(uuid4())
    operation("claim", revision=row["revision"], token=token)
    generalized = generalize_context(context) if hosted_context else None
    presentations = presentations_for(row["group_id"], draft["profile"], context if development else generalized)
    if snapshot:
        general = next(item for item in snapshot["presentations"] if item["condition"] == "general")
        presentations = [general if item["condition"] == "general" else item for item in presentations]
    if hosted_context and context and not generalized:
        personal = next(item for item in presentations if item["condition"] == "personalized")
        personal.update(fallback_used=True, generation_method="fallback", generation_status="unavailable",
                        fallback_reason="context_not_generalized", context_status="not_applied")
    saved = operation("prepared", revision=row["revision"], token=token, snapshot={
        "fingerprint": input_fingerprint, "profile_fingerprint": profile_fingerprint, "context_used": bool(context),
        "consent_version": version, "consent_at": previous["consent_at"], "presentations": presentations,
    })
    return prepared_state(saved, reset_evaluation=bool(snapshot))
