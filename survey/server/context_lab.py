"""Local-only comparison of V8 context prompts."""

import json
import os

from .context_adaptation import generate, generate_from_prompt, paragraph_body, register_issues
from .context_evidence import evidence_for
from .context_policy import generalize_context
from .hybrid_adapter import CONTACT, DEFAULT_MODEL
from .study import NAMES, PERSONALIZED, PROFILE, ROOT, StudyError


def list_models():
    from .generation_runtime.generator import MODELS, genai, types

    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise StudyError("Gemini API 키가 설정되어 있지 않습니다.", 503)
    try:
        client = genai.Client(api_key=key, http_options=types.HttpOptions(
            timeout=10_000, retry_options=types.HttpRetryOptions(attempts=1)))
        try:
            available = {item.name.removeprefix("models/") for item in client.models.list()
                         if item.name and "generateContent" in (item.supported_actions or ())}
        finally:
            client.close()
    except Exception as error:
        code = getattr(error, "code", None)
        suffix = f" (HTTP {code})" if isinstance(code, int) else ""
        raise StudyError(f"Gemini 모델 목록을 조회하지 못했습니다{suffix}.", 502) from None
    return {"models": [model for model in MODELS if model in available]}


def inspect_register(raw):
    try:
        output = json.loads(raw)
        paragraphs = output["paragraphs"]
        if not isinstance(paragraphs, list) or not paragraphs or not all(
            isinstance(p, str) and p.strip() for p in paragraphs
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise StudyError("paragraphs 배열이 포함된 Gemini 원응답 JSON을 넣어 주세요.", 422) from None
    return {"register_issues": register_issues(paragraph_body(paragraphs))}


def run(body):
    from .generation_runtime.generator import MODELS

    action = body.get("action", "generate")
    if action == "list_models":
        return list_models()
    if action == "inspect_register":
        return inspect_register(body.get("raw"))
    if action != "generate":
        raise StudyError("실험 요청을 확인해 주세요.", 422)

    variant = body.get("variant")
    artwork_id = body.get("artwork")
    profile = body.get("profile")
    value = body.get("context")
    model = body.get("model", os.getenv("SURVEY_GEMINI_MODEL", DEFAULT_MODEL))
    if model not in MODELS:
        raise StudyError("실험에 사용할 Gemini 모델을 선택해 주세요.", 422)
    if (variant not in ("A", "B", "C") or not isinstance(artwork_id, str)
            or not isinstance(profile, dict) or set(profile) != set(PROFILE)
            or not all(isinstance(profile[key], str) for key in PROFILE)
            or not isinstance(value, str) or len(value) > 500
            or any(ch == "\0" or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)
            or body.get("syntheticConfirmed") is not True or CONTACT.search(value)):
        raise StudyError("실험 조건을 확인해 주세요. 개인 정보 없이 작성한 합성 CONTEXT만 사용할 수 있습니다.", 422)
    row = PERSONALIZED.get((artwork_id, *(profile[key] for key in PROFILE)))
    if row is None:
        raise StudyError("작품과 WHY·WHAT·HOW를 확인해 주세요.", 422)
    artwork, reference = NAMES[artwork_id], row["docent"]
    context = value.strip() if variant == "C" else generalize_context(value)
    result = {"calls": 0, "failure": "context_not_generalized" if value.strip() else None}
    units = {}
    if context and variant == "A":
        result = generate(artwork, profile, context, reference, capture=True, model=model)
        if result.get("context_evidence"):
            _, units = evidence_for(artwork)
    elif context:
        from .generation_runtime.generator import render_template

        evidence, units = evidence_for(artwork)
        template = (ROOT / "server/context_lab_prompt.txt").read_text(encoding="utf-8")
        prompt = render_template(template, {"input": {
            **evidence, "profile": profile, "visitor_context": context,
        }})
        result = generate_from_prompt(artwork, context, reference, prompt, units,
                                      capture=True, repair=False, model=model)

    return {
        **result, "variant": variant, "artwork": artwork_id, "profile": profile,
        "requested_model": model,
        "delivery_method": "gemini" if result.get("context_status") == "adapted" else "v2",
        "visitor_context": context, "text": result.get("text", reference), "reference": reference,
        "context_status": result.get("context_status", "not_applied" if value.strip() else "not_requested"),
        "generation_status": ("generated" if "text" in result else
                              "failed" if result.get("calls") or (context and result.get("failure")) else
                              "unavailable" if value.strip() else "not_requested"),
        "selected_evidence": [units[unit_id] for unit_id in result.get("context_evidence", ()) if unit_id in units],
    }
