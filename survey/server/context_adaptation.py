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
CASUAL_ENDING = re.compile(r"(?:봐|보자|하자|\s해|있어|없어|것이야|거야|잖아)[.!?…]?$")
SCHEMA = {
    "type": "object",
    "required": ["paragraphs", "context_status", "adaptation_summary", "context_evidence"],
    "properties": {
        "paragraphs": {"type": "array", "items": {"type": "string"}},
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
ARTWORK_NOTES = {
    "The Bedroom": "침대는 화면 오른쪽에 있습니다. 소장처는 암스테르담의 반 고흐 미술관입니다. "
                   "붉은 이불·침대 판자의 붉은 윤곽과 노란 침대 틀을 구분하세요.",
    "The Starry Night": "밝은 천체를 금성으로 부를 때는 금성으로 해석된다고 표현하세요. "
                        "편지의 샛별 관찰은 별개의 기록이므로 화면과 관찰이 일치한다고 단정하지 마세요.",
}
VIEWING_ANGLES = {
    "relationship_change": (
        "사람이 없는 방에서 벽의 초상화가 타인의 존재를 어떻게 드러내는지, 홀로 쓰는 가구와 비교하세요. "
        "두 초상화는 침대 위쪽 벽에 보입니다. 왼쪽 벽의 거울과 혼동하지 마세요.",
        "마을의 익숙한 직선과 땅에서 하늘로 솟는 어두운 사이프러스를 비교하세요. 나무 때문에 익숙한 마을과 하늘의 관계가 처음과 어떻게 다르게 읽히는지 살피세요.",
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
        "거의 닫힌 듯 보이는 창틀에서 견고한 가구와 평평한 색면으로 시선을 좁혀 보세요. 창틀 모양만으로 실제 빛의 양, 바람, 실내 온도를 추정하지 마세요.",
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
    from .generation_runtime.generator import BASE_DIR
    from .generation_runtime.selector import load_knowledge, load_relations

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
            relations.append((len(endpoints & set(focus)),
                              f"{edge['source_unit_id']} → {edge['target_unit_id']}: {edge['description']}"))
    relations.sort(key=lambda relation: -relation[0])
    return {"artwork": {key: metadata[key] for key in ("title", "artist", "year", "museum")},
            "facts": facts, "sources": knowledge["sources"], "short_quotes": quotes,
            "connections": [description for _, description in relations[:6]]}


def normalized(text):
    return re.sub(r"[^\w]", "", text.casefold())


def exposes_context(text, context):
    private = normalized(context)
    return CONTACT.search(text) or (len(private) >= 8 and private in normalized(text))


def paragraph_body(paragraphs):
    return "\n\n".join(" ".join(p.split()) for p in paragraphs)


def register_issues(body, *, final_style=False):
    issues = []
    for index, paragraph in enumerate(re.split(r"\n(?:[ \t]*\n)+", body), 1):
        sentences = re.split(r"(?<=[.!?…])\s+", paragraph)
        for sentence in sentences:
            if PLAIN_ENDING.search(sentence):
                issues.append({"rule": "plain_ending", "paragraph": index, "text": sentence})
            elif final_style and CASUAL_ENDING.search(sentence):
                issues.append({"rule": "casual_ending", "paragraph": index, "text": sentence})
        if not final_style and not re.search(r"(?:니다|세요|지요|어요|해요|까요|예요)[.!?…]?$", paragraph):
            issues.append({"rule": "paragraph_ending", "paragraph": index, "text": sentences[-1]})
    return issues


def validate(output, reference, context, artwork, *, focus=(), capture=False, final_style=False, service=False):
    if not isinstance(output, dict):
        return {"failure": "invalid_structure"}
    status, summary = output.get("context_status"), output.get("adaptation_summary")
    if not isinstance(summary, str) or status not in ("adapted", "profile_only"):
        return {"failure": "invalid_structure"}
    if service and status == "profile_only":
        if output.get("paragraphs") != [] or output.get("context_evidence") != [] or summary.strip():
            return {"failure": "invalid_structure"}
        result = {"text": reference, "context_status": "profile_only", "adaptation_summary": ""}
        if capture:
            result["reported_context_status"] = status
        return result
    body = output.get("docent")
    if "paragraphs" in output:
        paragraphs = output["paragraphs"]
        if service and isinstance(paragraphs, str):
            paragraphs = [p for p in re.split(r"\n\s*\n", paragraphs) if p.strip()]
        if not isinstance(paragraphs, list) or not all(isinstance(p, str) and p.strip() for p in paragraphs):
            return {"failure": "invalid_structure"}
        body = paragraph_body(paragraphs)
    if not isinstance(body, str):
        return {"failure": "invalid_structure"}
    body = body.strip().replace("\r\n", "\n")
    original_body = body
    if service and artwork == "The Bedroom":
        body = re.sub(r"암스테르담\s*미술관", "암스테르담의 반 고흐 미술관", body)
    if service and artwork == "The Starry Night":
        body = re.sub(r"금성\s*주변", "금성으로 해석되는 밝은 천체 주변", body)
    summary = summary.strip()
    if exposes_context(body, context) or exposes_context(summary, context):
        return {"failure": "privacy"}
    diagnostic = {"candidate": body, "candidate_length": len(body)} if capture else {}
    if capture and body != original_body:
        diagnostic["artwork_labels_corrected"] = True
    if status == "profile_only" and not service:
        return {**diagnostic, "reported_context_status": status, "text": reference, "context_status": "profile_only"}
    if artwork == "The Bedroom" and re.search(
        r"(?:왼쪽(?:에\s*(?:있는|놓인)|의)\s*(?:나무\s*)?침대|"
        r"왼쪽\s*벽(?:(?!오른쪽|침대 위)[^.!?\n]){0,65}초상화|"
        r"암스테르담\s*미술관|붉은색\s*침대(?:와|가|는|를))", body
    ):
        return {**diagnostic, "failure": "artwork_detail"}
    if service and artwork == "The Starry Night" and re.search(
        r"(?:삼\s*분의\s*일|3\s*분의\s*1|1/3)(?:을|를)?\s*차지하는\s*(?:밤\s*)?하늘|"
        r"(?:밤\s*)?하늘[^.!?\n]{0,24}(?:삼\s*분의\s*일|3\s*분의\s*1|1/3)(?:만|을|를)?\s*차지", body
    ):
        return {**diagnostic, "failure": "artwork_detail"}
    paragraphs = re.split(r"\n(?:[ \t]*\n)+", body)
    sentences = re.split(r"(?<=[.!?…])\s+", body)
    other_titles = {"The Bedroom": ("별이 빛나는 밤", "The Starry Night"),
                    "The Starry Night": ("아를의 침실", "The Bedroom")}
    if any(title.casefold() in body.casefold() for title in other_titles[artwork]):
        return {**diagnostic, "failure": "wrong_artwork"}
    if ((not service and (len(paragraphs) != 3 if "paragraphs" in output else not 2 <= len(paragraphs) <= 3))
            or not re.search("[가-힣]", body)
            or INTERNAL_MARKUP.search(body)):
        return {**diagnostic, "failure": "invalid_style"}
    issues = register_issues(body, final_style=final_style)
    if issues:
        if capture:
            diagnostic["register_issues"] = issues
        return {**diagnostic, "failure": "invalid_register"}
    if service:
        evidence = output.get("context_evidence")
        if not isinstance(evidence, list) or not evidence or not all(
            isinstance(unit, str) and unit in focus for unit in evidence
        ):
            return {**diagnostic, "failure": "missing_context_evidence"}
        if not 250 <= len(body) <= 850:
            return {**diagnostic, "failure": "length"}
        applied = bool(context and status == "adapted" and summary and normalized(reference) != normalized(body))
        similarity = SequenceMatcher(None, normalized(reference), normalized(body), autojunk=False).ratio()
        if applied and similarity >= .83:
            return {**diagnostic, "text": reference, "context_status": "profile_only",
                    "adaptation_summary": ""}
        if capture:
            diagnostic.update(context_evidence=evidence, reported_context_status=status,
                              similarity=round(similarity, 3))
        return {**diagnostic, "text": body, "context_status": "adapted" if applied else "profile_only",
                "adaptation_summary": summary}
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


def generate(artwork, profile, context, reference, *, capture=False, model=None):
    if not is_generalized_context(context):
        return {"calls": 0, "model": None, "failure": "context_not_generalized"}
    from .generation_runtime.generator import BASE_DIR, render_template

    template = (BASE_DIR / "prompts/adaptive_context_adaptation.txt").read_text(encoding="utf-8")
    focus = focus_ids(artwork, context)
    angles = VIEWING_ANGLES.get(THEME_BY_CONTEXT[context], (None, None))
    prompt = render_template(template, {"input": {**artwork_evidence(artwork, profile["what"], focus),
                             "profile": profile, "visitor_context": context,
                             "artwork_notes": ARTWORK_NOTES[artwork],
                             "viewing_angle": angles[0 if artwork == "The Bedroom" else 1]}})
    return generate_from_prompt(artwork, context, reference, prompt, focus, capture=capture, model=model)


def parse_service_response(raw):
    text = raw.strip().lstrip("\ufeff")
    fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
    return json.loads(fence[1] if fence else text)


def generate_from_prompt(artwork, context, reference, prompt, eligible_ids, *,
                         capture=False, repair=True, model=None, final_style=False, service=False):
    from .generation_runtime.generator import CALL_OBSERVER, call_model

    model = model or os.getenv("SURVEY_GEMINI_MODEL", DEFAULT_MODEL)
    target_length = len(reference)
    schema = {**SCHEMA, "properties": {**SCHEMA["properties"], "context_evidence": {
        "type": "array", "items": {"type": "string", "enum": list(eligible_ids)},
    }}}
    calls = 0
    started = time.monotonic()
    input_tokens = output_tokens = 0
    initial_length = None
    trace = [] if capture else None

    def count_call(_):
        nonlocal calls
        calls += 1

    token = CALL_OBSERVER.set(count_call)
    try:
        for attempt in range(2 if repair else 1):
            if trace is not None:
                trace.append({"prompt": prompt})
            usage = call_model(model, prompt, temperature=.55 if attempt == 0 else .3,
                               response_schema=schema, max_attempts=1)
            input_tokens += usage.get("input_tokens") or 0
            output_tokens += usage.get("output_tokens") or 0
            try:
                output = parse_service_response(usage["text"]) if service else json.loads(usage["text"])
                result = validate(output, reference, context, artwork, focus=eligible_ids,
                                  capture=capture, final_style=final_style, service=service)
            except (KeyError, ValueError, TypeError):
                result = {"failure": "invalid_structure"}
            if trace is not None:
                trace[-1].update(response=usage["text"], validation=result.copy(), usage={
                    key: usage.get(key) for key in ("elapsed_seconds", "wait_seconds", "input_tokens", "output_tokens")
                })
            failure = result.get("failure")
            if service:
                if (attempt == 0 and time.monotonic() - started < 20 and failure in {
                    "length", "invalid_style", "invalid_structure", "invalid_register",
                    "artwork_detail", "wrong_artwork", "missing_context_evidence",
                }):
                    target_min = max(250, round(target_length * 0.9))
                    target_max = min(850, round(target_length * 1.1))
                    prompt += (f"\n\n첫 응답은 {failure} 검사에서 통과하지 못했습니다. "
                               "입력의 작품과 근거를 다시 확인하고 올바른 JSON 객체를 작성하세요. "
                               f"존댓말을 사용하고 본문 약 {target_length}자, 목표 범위 {target_min}~{target_max}자를 지향하세요. "
                               "이 범위를 조금 벗어났다는 이유만으로 의미 있는 설명을 덜어 내거나 억지로 문장을 추가하지 마세요. "
                               "맥락 연결이 어렵더라도 근거를 인용한 WHY·WHAT·HOW 기반 본문을 작성하세요.")
                    continue
                break
            if (not repair or failure not in ("length", "invalid_register") or attempt
                    or "paragraphs" not in output or time.monotonic() - started >= 15):
                break
            previous = [" ".join(p.split()) for p in output["paragraphs"]]
            initial_length = sum(map(len, previous)) + 2 * (len(previous) - 1)
            instruction = (f"짧습니다. {480 - initial_length}자 정도를 추가하세요. 기존 관찰과 연결을 유지하고, "
                           "근거에서 눈에 보이는 구체적 세부와 두 요소를 직접 비교하는 문장을 둘째 문단에 더하세요."
                           if initial_length < 400 else
                           "같은 관찰과 연결을 유지하며 반복되는 표현을 덜어 내세요." if initial_length > 600 else
                           "분량과 작품 관찰의 내용은 유지하세요.")
            prompt += (f"\n\n이전 초안의 실제 길이는 {initial_length}자입니다. {instruction} "
                       "모든 문장을 존댓말로 마무리하세요. 세 문단을 합쳐 460~530자로 맞추고 같은 JSON 형식으로 반환하세요.\n"
                       + json.dumps(previous, ensure_ascii=False))
    except Exception as error:
        status = getattr(error, "code", None)
        status = status if isinstance(status, int) and 400 <= status <= 599 else None
        kind = type(error).__name__
        reason = ("quota" if status == 429 else "timeout" if status in (408, 504) or "timeout" in kind.lower()
                  else "missing_key" if not os.getenv("GEMINI_API_KEY") else "api_error")
        result = {"failure": reason, "api_http_status": status, "api_error_type": kind}
    finally:
        CALL_OBSERVER.reset(token)
    if capture and initial_length is not None:
        result["initial_length"] = initial_length
    if trace is not None:
        result.update(trace=trace, focus_units=eligible_ids, response_schema=schema,
                      elapsed_seconds=round(time.monotonic() - started, 2))
    return {"model": model, "calls": calls, "input_tokens": input_tokens,
            "output_tokens": output_tokens, **result}
