"""Adapt a V2.0 docent using scoped artwork facts and a bounded length repair."""

import json
import os
import re
import time
from difflib import SequenceMatcher
from functools import lru_cache

from .context_policy import CONTEXT_THEMES, is_generalized_context
from .hybrid_adapter import CONTACT, DEFAULT_MODEL, INTERNAL_MARKUP, PLAIN_ENDING

VERSION = "CONTEXT_ADAPTATION_V1"
SCHEMA = {
    "type": "object",
    "required": ["docent", "context_status", "adaptation_summary", "context_evidence"],
    "properties": {
        "docent": {"type": "string"},
        "context_status": {"type": "string", "enum": ["adapted", "profile_only"]},
        "adaptation_summary": {"type": "string"},
    },
}

FOCUS_UNITS = {
    "relationship_change": ((21, 35, 36, 32), (21, 23, 27, 28)),
    "solitude": ((21, 25, 35, 32), (22, 23, 27, 21)),
    "new_start": ((13, 20, 25, 33), (8, 12, 13, 16)),
    "relief": ((11, 15, 19, 37), (11, 19, 21, 14)),
    "achievement": ((20, 24, 39, 41), (3, 6, 11, 32)),
    "rest": ((11, 15, 25, 38), (12, 13, 18, 21)),
    "direction": ((13, 21, 25, 26), (4, 23, 27, 28)),
    "color": ((19, 22, 26, 27), (12, 15, 17, 32)),
    "brushwork": ((16, 18, 24, 31), (11, 18, 19, 32)),
    "energy": ((19, 22, 27, 29), (9, 10, 11, 17)),
}
THEME_BY_CONTEXT = {phrase: theme for theme, phrase in CONTEXT_THEMES.items()}
VIEWING_ANGLES = {
    "relationship_change": (
        "사람이 없는 방에서 벽의 초상화가 타인의 존재를 어떻게 드러내는지, 홀로 쓰는 가구와 비교하세요.",
        "제자리를 지키는 마을의 수직선과 하늘까지 이어지는 사이프러스를 비교해, 같은 풍경을 잇는 방식이 달라지는 감각을 살피세요.",
    ),
    "new_start": (
        "자신이 꾸민 새 거처에서 단단한 가구와 비스듬한 벽이 주는 서로 다른 감각을 살피세요.",
        "짙은 하늘에서 밝아지는 지평선으로 시선을 옮겨 보세요. 이미 보이는 밝은 단서와 아직 어두운 부분이 함께 있는 구도에 집중하세요.",
    ),
    "relief": (
        "침대 판자의 또렷한 윤곽에서 그림자 없는 넓은 색면으로 시선을 옮기며 밀도 차이가 주는 여유를 살피세요.",
        "하늘의 촘촘한 짧은 붓질에서 언덕의 사선 붓질과 집들의 차분한 직선으로 이동하며 리듬이 풀리는 전환을 살피세요.",
    ),
    "rest": (
        "거의 닫힌 듯한 창틀에서 견고한 가구와 평평한 색면으로 시선을 천천히 좁혀 오래 머물 수 있는 지점을 찾아보세요.",
        "소용돌이와 마을 불빛의 비교 대신, 지평선의 밝은 띠나 달 주변의 원형 붓질 중 한 곳에 시선을 오래 머물게 해 보세요.",
    ),
    "direction": (
        "실제 방을 따라 비스듬히 놓인 벽선을 따라가다가, 다른 방향으로 눈을 이끄는 창틀이나 벽의 사물을 비교하세요.",
        "마을의 첨탑과 전경 사이프러스 중 어디에서 출발하느냐에 따라 시선이 하늘로 향하는 길이 어떻게 다른지 비교하세요.",
    ),
}


def focus_ids(artwork, context):
    bedroom = artwork == "The Bedroom"
    prefix = "BED" if bedroom else "STAR"
    numbers = FOCUS_UNITS[THEME_BY_CONTEXT[context]][0 if bedroom else 1]
    return tuple(f"{prefix}_CU_{number:03d}" for number in numbers)


@lru_cache(maxsize=80)
def artwork_evidence(artwork, what, focus):
    from generator import BASE_DIR
    from selector import load_knowledge, load_relations

    metadata = json.loads((BASE_DIR / "data" / artwork / "artwork.json").read_text(encoding="utf-8-sig"))
    knowledge = load_knowledge(artwork)
    units = [unit for unit in knowledge["content_units"] if unit["evidence"]]
    core = {unit["id"] for unit in units if what in unit["categories"]}
    selected = (core | set(focus)) - {"STAR_CU_030", "STAR_CU_031", "STAR_CU_035", "STAR_CU_042"}
    facts, quotes = [], {}
    by_id = {unit["id"]: unit for unit in units}
    for unit_id in dict.fromkeys((*focus, *sorted(selected))):
        unit = by_id[unit_id]
        evidence = unit["evidence"][0]
        source = f"{evidence['source_id']}:{evidence['line']}"
        quote = evidence["quote"]
        if unit["id"] in core and unit["claim_type"] != "visual_observation" and len(quote) <= 220 and len(quotes) < 5:
            quotes.setdefault(source, quote)
        role = "+".join(role for role, ids in (("core", core), ("context", focus)) if unit_id in ids)
        facts.append(f"{unit_id} | {role} | "
                     f"{unit['claim_type']}/{unit['scope']} | {unit['content']} [{source}]")
    relations = []
    for edge in load_relations(artwork)["relations"]:
        endpoints = {edge["source_unit_id"], edge["target_unit_id"]}
        if edge["grounding_type"] == "EXPLICIT" and edge["evidence"] and endpoints <= selected:
            relations.append(f"{edge['source_unit_id']} → {edge['target_unit_id']}: {edge['description']}")
    return {"artwork": {key: metadata[key] for key in ("title", "artist", "year", "museum")},
            "facts": facts, "sources": knowledge["sources"], "short_quotes": quotes, "connections": relations[:6]}


def normalized(text):
    return re.sub(r"[^\w]", "", text.casefold())


def exposes_context(text, context):
    private = normalized(context)
    return CONTACT.search(text) or (len(private) >= 8 and private in normalized(text))


def validate(output, reference, context, artwork, *, focus=(), capture=False):
    if not isinstance(output, dict):
        return {"failure": "invalid_structure"}
    body, status, summary = (output.get(key) for key in ("docent", "context_status", "adaptation_summary"))
    if not isinstance(body, str) or not isinstance(summary, str) or status not in ("adapted", "profile_only"):
        return {"failure": "invalid_structure"}
    body = body.strip().replace("\r\n", "\n")
    summary = summary.strip()
    if exposes_context(body, context) or exposes_context(summary, context):
        return {"failure": "privacy"}
    diagnostic = {"candidate": body, "candidate_length": len(body)} if capture else {}
    if status == "profile_only":
        return {**diagnostic, "reported_context_status": status, "text": reference, "context_status": "profile_only"}
    paragraphs = re.split(r"\n(?:[ \t]*\n)+", body)
    sentences = re.split(r"(?<=[.!?…])\s+", body)
    other_titles = {"The Bedroom": ("별이 빛나는 밤", "The Starry Night"),
                    "The Starry Night": ("아를의 침실", "The Bedroom")}
    if any(title.casefold() in body.casefold() for title in other_titles[artwork]):
        return {**diagnostic, "failure": "wrong_artwork"}
    if (not 2 <= len(paragraphs) <= 3 or not re.search("[가-힣]", body)
            or INTERNAL_MARKUP.search(body) or any(PLAIN_ENDING.search(sentence) for sentence in sentences)
            or not all(re.search(r"(?:니다|세요|지요|어요|해요|까요|예요)[.!?…]?$", p) for p in paragraphs)):
        return {**diagnostic, "failure": "invalid_style"}
    candidate = normalized(body)
    baseline = normalized(reference)
    similarity = SequenceMatcher(None, baseline, candidate, autojunk=False).ratio()
    old_middle = re.split(r"(?<=[.!?…])\s+", reference)[1:-1]
    new_middle = sentences[1:-1]
    same_middle = bool(old_middle) and normalized("".join(old_middle)) == normalized("".join(new_middle))
    diagnostics = {**diagnostic, "reported_context_status": status, "similarity": round(similarity, 3)}
    if not summary or len(summary) > 160 or similarity >= .83 or same_middle:
        return {**diagnostics, "text": reference, "context_status": "profile_only"}
    evidence = output.get("context_evidence")
    matched = [unit for unit in focus if isinstance(evidence, list) and unit in evidence]
    if capture:
        diagnostics["context_evidence"] = matched
        diagnostics["reported_evidence"] = evidence
    if focus and not matched:
        return {**diagnostics, "failure": "missing_context_evidence"}
    if not 400 <= len(body) <= 600:
        return {**diagnostics, "failure": "length"}
    return {**diagnostics, "text": body, "context_status": "adapted", "adaptation_summary": summary}


def generate(artwork, profile, context, reference, *, capture=False):
    if not is_generalized_context(context):
        return {"calls": 0, "model": None, "failure": "context_not_generalized"}
    from generator import BASE_DIR, CALL_OBSERVER, call_model, render_template

    model = os.getenv("SURVEY_GEMINI_MODEL", DEFAULT_MODEL)
    template = (BASE_DIR / "prompts/adaptive_context_adaptation.txt").read_text(encoding="utf-8")
    focus = focus_ids(artwork, context)
    schema = {**SCHEMA, "properties": {**SCHEMA["properties"], "context_evidence": {
        "type": "array", "items": {"type": "string", "enum": list(focus)},
    }}}
    angles = VIEWING_ANGLES.get(THEME_BY_CONTEXT[context], (None, None))
    prompt = render_template(template, {"input": {**artwork_evidence(artwork, profile["what"], focus),
                             "profile": profile, "visitor_context": context,
                             "viewing_angle": angles[0 if artwork == "The Bedroom" else 1],
                             "v2_reference": reference}})
    calls = 0
    started = time.monotonic()
    input_tokens = output_tokens = 0
    initial_length = None

    def count_call(_):
        nonlocal calls
        calls += 1

    token = CALL_OBSERVER.set(count_call)
    try:
        for attempt in range(2):
            usage = call_model(model, prompt, temperature=.55 if attempt == 0 else .3,
                               response_schema=schema, max_attempts=1)
            input_tokens += usage.get("input_tokens") or 0
            output_tokens += usage.get("output_tokens") or 0
            try:
                output = json.loads(usage["text"])
                result = validate(output, reference, context, artwork, focus=focus, capture=capture)
            except (ValueError, TypeError):
                result = {"failure": "invalid_structure"}
            if result.get("failure") != "length" or attempt or time.monotonic() - started >= 15:
                break
            initial_length = len(output["docent"].strip().replace("\r\n", "\n"))
            instruction = (f"짧습니다. {480 - initial_length}자 정도를 추가하세요. 기존 관찰과 연결을 유지하고, "
                           "근거에서 눈에 보이는 구체적 세부와 두 요소를 직접 비교하는 문장을 둘째 문단에 더하세요."
                           if initial_length < 400 else
                           "깁니다. 같은 관찰과 연결을 유지하며 반복되는 표현을 덜어 내세요.")
            prompt += (f"\n\n이전 초안은 공백과 문장부호를 포함해 {initial_length}자로 {instruction} "
                       "세 문단을 합쳐 460~530자가 되도록 고친 뒤 같은 JSON 형식으로 반환하세요.\n"
                       + json.dumps(output["docent"], ensure_ascii=False))
    except Exception as error:
        status = getattr(error, "code", None)
        status = status if isinstance(status, int) and 400 <= status <= 599 else None
        kind = type(error).__name__
        reason = ("quota" if status == 429 else "timeout" if status in (408, 504) or "timeout" in kind.lower()
                  else "missing_key" if not os.getenv("GEMINI_API_KEY") else "api_error")
        return {"model": model, "calls": calls, "failure": reason,
                "api_http_status": status, "api_error_type": kind}
    finally:
        CALL_OBSERVER.reset(token)
    if capture and initial_length is not None:
        result["initial_length"] = initial_length
    return {"model": model, "calls": calls, "input_tokens": input_tokens,
            "output_tokens": output_tokens, **result}
