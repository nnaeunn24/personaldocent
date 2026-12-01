"""Survey rules shared by development and hosted storage."""

import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from .context_policy import UNMAPPED_CONTEXT, context_for_generation, is_generalized_context
from .final_context import VERSION as ADAPTATION_VERSION
from .hybrid_adapter import DEFAULT_MODEL, VERSION as HYBRID_VERSION

ROOT = Path(__file__).resolve().parents[1]
GENERAL = json.loads((ROOT / "server/general_docents.json").read_text(encoding="utf-8"))
PERSONALIZED = {
    (row["artwork_id"], row["why"], row["what"], row["how"]): row
    for row in json.loads((ROOT / "server/personalized_docents_v2.0.json").read_text(encoding="utf-8"))
}
NAMES = {"bedroom": "The Bedroom", "starry_night": "The Starry Night"}
GROUPS = {
    1: (("bedroom", "general"), ("starry_night", "personalized")),
    2: (("bedroom", "personalized"), ("starry_night", "general")),
    3: (("starry_night", "general"), ("bedroom", "personalized")),
    4: (("starry_night", "personalized"), ("bedroom", "general")),
}
PROFILE = ("why", "what", "how")
ITEMS = ("PP1", "PP2", "PP3", "PU1", "CON1", "SAT1")
STEPS = ("consent", "why", "what", "how", "context", "viewA", "rateA", "viewB", "rateB", "final")
SESSION_ID = re.compile(r"[a-zA-Z0-9_-]{32,100}")
CURRENT_SURVEY_VERSION = "7"
CONTEXT_SURVEY_VERSION = "8"


class StudyError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat()


def mode():
    return os.getenv("SURVEY_MODE", "development")


def survey_version():
    return os.getenv("SURVEY_VERSION", CURRENT_SURVEY_VERSION)


def consent_version():
    default = "dev-4" if survey_version() == CONTEXT_SURVEY_VERSION else "dev-3"
    return os.getenv("SURVEY_CONSENT_VERSION", default).strip()


def initial_state():
    return {"step": "consent", "consent": False, "profile": {},
            "ratings": {"A": {}, "B": {}}, "timings": {"A": {}, "B": {}},
            "preferred": "", "reason": ""}


def clean_draft(raw, previous, prepared, *, allow_profile_change=False, allow_context=True):
    draft = initial_state()
    step = raw.get("step")
    if (step not in STEPS or (step == "context" and not allow_context)
            or (not prepared and STEPS.index(step) > STEPS.index("context"))):
        raise StudyError("설문 단계를 확인해 주세요.")
    draft["step"] = step
    draft["consent"] = previous.get("consent") is True
    draft["consent_version"] = previous.get("consent_version") if draft["consent"] else None
    if draft["consent"] and previous.get("consent_at"):
        draft["consent_at"] = previous["consent_at"]
    if step != "consent" and not draft["consent"]:
        raise StudyError("참여 동의를 먼저 확인해 주세요.")
    supplied_profile = raw.get("profile", {})
    draft["profile"] = {key: supplied_profile[key] for index, key in enumerate(PROFILE, 1)
                        if key in supplied_profile and isinstance(supplied_profile[key], str)
                        and any(entry[index] == supplied_profile[key] for entry in PERSONALIZED)}
    if prepared and not allow_profile_change:
        draft["profile"] = previous["profile"]
    for letter in ("A", "B"):
        draft["ratings"][letter] = {key: score for key, score in raw.get("ratings", {}).get(letter, {}).items()
                                     if key in ITEMS and type(score) is int and 1 <= score <= 7}
        for key in ("view_started", "view_ended", "rating_started", "rating_ended"):
            timestamp = raw.get("timings", {}).get(letter, {}).get(key)
            if type(timestamp) is int and 0 <= timestamp <= int(time.time() * 1000) + 300_000:
                draft["timings"][letter][key] = timestamp
        for key in ("view_started", "rating_started"):
            if key in previous["timings"][letter]:
                draft["timings"][letter][key] = previous["timings"][letter][key]
    draft["preferred"] = raw.get("preferred") if raw.get("preferred") in ("A", "B", "similar") else ""
    reason = raw.get("reason")
    draft["reason"] = reason[:2000] if isinstance(reason, str) else ""
    return draft


def validate_ready(draft):
    if not draft["consent"] or set(draft["profile"]) != set(PROFILE):
        raise StudyError("참여 동의와 감상 질문을 모두 확인해 주세요.")


def validate_complete(draft, presentations):
    validate_ready(draft)
    if len(presentations) != 2 or any(set(scores) != set(ITEMS) for scores in draft["ratings"].values()):
        raise StudyError("두 설명의 평가 문항을 모두 선택해 주세요.")
    if not draft["preferred"]:
        raise StudyError("최종 비교 응답을 선택해 주세요.")


def generator_path():
    import sys

    bundled = ROOT / ("runtime" if mode() == "development" else "server/generation_runtime")
    if not bundled.exists() and not (ROOT.parent / "adaptive_generation.py").exists():
        bundled = ROOT / "server/generation_runtime"
    repository = Path(os.getenv("SURVEY_GENERATOR_ROOT", str(bundled if bundled.exists() else ROOT.parent)))
    if str(repository) not in sys.path:
        sys.path.insert(0, str(repository))


def generate_existing(artwork, profile, context, reference):
    generator_path()
    from .hybrid_adapter import generate

    return generate(NAMES[artwork], profile, context, reference)


def generate_adaptation(artwork, profile, context, reference, **options):
    if mode() == "development" and context != UNMAPPED_CONTEXT and not is_generalized_context(context):
        context = context_for_generation(context)
    if mode() != "development" and not hosted_context_disclosure():
        return {"calls": 0, "model": None, "failure": "context_not_generalized"}
    from .final_context import generate

    return generate(NAMES[artwork], profile, context, reference, **options)


def hosted_context_disclosure():
    if (mode() not in ("pilot", "research") or survey_version() != CONTEXT_SURVEY_VERSION
            or os.getenv("SURVEY_CONTEXT_ADAPTATION") != "on"
            or os.getenv("SURVEY_CONTEXT_APPROVED_CONSENT_VERSION") != consent_version()):
        return None
    policy = {key: os.getenv(f"SURVEY_CONTEXT_{key.upper()}", "").strip()
              for key in ("retention", "access", "provider_terms")}
    return policy if all(policy.values()) else None


def context_generator():
    if mode() != "development" or os.getenv("VERCEL"):
        if hosted_context_disclosure():
            return generate_adaptation, ADAPTATION_VERSION, "context_adaptation"
        return None, None, None
    if os.getenv("SURVEY_CONTEXT_ADAPTATION") == "on":
        return generate_adaptation, ADAPTATION_VERSION, "context_adaptation"
    if survey_version() != CONTEXT_SURVEY_VERSION and os.getenv("SURVEY_HYBRID") == "on":
        return generate_existing, HYBRID_VERSION, "hybrid"
    return None, None, None


def presentations_for(group, profile, context, generate=None):
    results = []
    configured, generation_version, generation_method = context_generator() if context else (None, None, None)
    for order, (artwork, condition) in enumerate(GROUPS[group], 1):
        row = GENERAL[artwork] if condition == "general" else PERSONALIZED[
            (artwork, *(profile[key] for key in PROFILE))
        ]
        text = row["docent"]
        model = None
        fallback = False
        latency = None
        method = "museum_translation" if condition == "general" else "precomputed"
        status = "not_requested"
        calls = 0 if condition == "personalized" else None
        failure = http_status = error_type = None
        context_status = "not_requested" if condition == "personalized" else None
        if condition == "personalized" and context:
            start = time.perf_counter()
            if configured:
                model = os.getenv("SURVEY_GEMINI_MODEL", DEFAULT_MODEL)
                try:
                    result = (generate or configured)(artwork, profile, context, row["docent"])
                    calls, model = result["calls"], result["model"]
                    failure = result.get("failure")
                    http_status, error_type = result.get("api_http_status"), result.get("api_error_type")
                    if not failure:
                        context_status = result["context_status"]
                        status = "generated"
                        if context_status == "profile_only":
                            failure = "context_not_applied"
                            fallback = True
                            method = "fallback"
                        else:
                            text = result["text"]
                            method = generation_method if text != row["docent"] else "precomputed"
                except Exception:
                    text = row["docent"]
                    failure = "generator_error"
                if failure and status != "generated":
                    status = "failed"
            else:
                status, failure = "unavailable", "disabled"
            latency = round((time.perf_counter() - start) * 1000)
            if status == "generated" and context_status == "profile_only":
                fallback = True
            elif status != "generated":
                fallback = True
                method, context_status = "fallback", "not_applied"
        results.append({
            "presentation_order": order, "explanation_label": "AB"[order - 1],
            "artwork_id": artwork, "condition": condition, "docent_id": row["docent_id"],
            "docent_version": generation_version if method in ("hybrid", "context_adaptation") else row["version"],
            "docent_text": text, "docent_character_count": len(text),
            "generation_method": method, "generation_model": model, "generation_status": status,
            "fallback_used": fallback, "generation_latency_ms": latency,
            "generation_version": generation_version if condition == "personalized" else None,
            "generation_api_calls": calls, "context_status": context_status, "fallback_reason": failure,
            "api_http_status": http_status, "api_error_type": error_type,
        })
    return results


def public_state(row):
    presentations = [{key: item[key] for key in ("explanation_label", "artwork_id", "docent_text")}
                     for item in row["presentations"]]
    reveal = {}
    if row.get("evaluation_locked_at"):
        reveal["personalizedLabel"] = next(item["explanation_label"] for item in row["presentations"]
                                           if item["condition"] == "personalized")
    return {"draft": row["draft"], "presentations": presentations, "revision": row["revision"],
            **reveal,
            "contextUsed": bool(row.get("context_used")),
            "completed": row["status"] == "completed", "mode": mode(),
            "surveyVersion": survey_version(),
            "consentVersion": consent_version(),
            "contextEnabled": survey_version() == CONTEXT_SURVEY_VERSION,
            "contextDisclosure": hosted_context_disclosure()}


def next_block():
    groups = list(GROUPS)
    secrets.SystemRandom().shuffle(groups)
    return groups
