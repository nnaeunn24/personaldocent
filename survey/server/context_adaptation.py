"""One-call adaptation of a V2.0 docent using compact, scoped artwork facts."""

import json
import os
import re
from difflib import SequenceMatcher
from functools import lru_cache

from .hybrid_adapter import CONTACT, DEFAULT_MODEL, INTERNAL_MARKUP, PLAIN_ENDING

VERSION = "CONTEXT_ADAPTATION_V1"
SCHEMA = {
    "type": "object",
    "required": ["docent", "context_status", "adaptation_summary"],
    "properties": {
        "docent": {"type": "string"},
        "context_status": {"type": "string", "enum": ["adapted", "profile_only"]},
        "adaptation_summary": {"type": "string"},
    },
}


@lru_cache(maxsize=8)
def artwork_evidence(artwork, what):
    from generator import BASE_DIR
    from selector import load_knowledge, load_relations

    metadata = json.loads((BASE_DIR / "data" / artwork / "artwork.json").read_text(encoding="utf-8-sig"))
    knowledge = load_knowledge(artwork)
    units = [unit for unit in knowledge["content_units"] if unit["evidence"]]
    core = {unit["id"] for unit in units if what in unit["categories"]}
    facts, quotes = [], {}
    for unit in sorted(units, key=lambda unit: unit["id"] not in core):
        evidence = unit["evidence"][0]
        source = f"{evidence['source_id']}:{evidence['line']}"
        quote = evidence["quote"]
        if unit["id"] in core and unit["claim_type"] != "visual_observation" and len(quote) <= 220 and len(quotes) < 5:
            quotes.setdefault(source, quote)
        facts.append(f"{unit['id']} | {'core' if unit['id'] in core else 'extra'} | "
                     f"{unit['claim_type']}/{unit['scope']} | {unit['content']} [{source}]")
    ids = {unit["id"] for unit in units}
    relations = []
    for edge in load_relations(artwork)["relations"]:
        endpoints = {edge["source_unit_id"], edge["target_unit_id"]}
        if edge["grounding_type"] == "EXPLICIT" and edge["evidence"] and endpoints <= ids and endpoints & core:
            relations.append(f"{edge['source_unit_id']} → {edge['target_unit_id']}: {edge['description']}")
    return {"artwork": {key: metadata[key] for key in ("title", "artist", "year", "museum")},
            "facts": facts, "sources": knowledge["sources"], "short_quotes": quotes, "connections": relations[:6]}


def normalized(text):
    return re.sub(r"[^\w]", "", text.casefold())


def exposes_context(text, context):
    private = normalized(context)
    return CONTACT.search(text) or (len(private) >= 8 and private in normalized(text))


def validate(output, reference, context, artwork, *, capture=False):
    if not isinstance(output, dict):
        return {"failure": "invalid_structure"}
    body, status, summary = (output.get(key) for key in SCHEMA["required"])
    if not isinstance(body, str) or not isinstance(summary, str) or status not in ("adapted", "profile_only"):
        return {"failure": "invalid_structure"}
    body = body.strip().replace("\r\n", "\n")
    summary = summary.strip()
    if exposes_context(body, context) or exposes_context(summary, context):
        return {"failure": "privacy"}
    diagnostic = {"candidate": body} if capture else {}
    paragraphs = re.split(r"\n(?:[ \t]*\n)+", body)
    sentences = re.split(r"(?<=[.!?…])\s+", body)
    other_titles = {"The Bedroom": ("별이 빛나는 밤", "The Starry Night"),
                    "The Starry Night": ("아를의 침실", "The Bedroom")}
    if any(title.casefold() in body.casefold() for title in other_titles[artwork]):
        return {**diagnostic, "failure": "wrong_artwork"}
    if not 400 <= len(body) <= 600:
        return {**diagnostic, "failure": "length"}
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
    if status == "profile_only" or not summary or len(summary) > 160 or similarity >= .83 or same_middle:
        return {**diagnostics, "text": reference, "context_status": "profile_only"}
    return {**diagnostics, "text": body, "context_status": "adapted", "adaptation_summary": summary}


def generate(artwork, profile, context, reference, *, capture=False):
    from generator import BASE_DIR, CALL_OBSERVER, call_model, render_template

    model = os.getenv("SURVEY_GEMINI_MODEL", DEFAULT_MODEL)
    template = (BASE_DIR / "prompts/adaptive_context_adaptation.txt").read_text(encoding="utf-8")
    prompt = render_template(template, {"input": {**artwork_evidence(artwork, profile["what"]),
                             "profile": profile, "visitor_context": context, "v2_reference": reference}})
    calls = 0

    def count_call(_):
        nonlocal calls
        calls += 1

    token = CALL_OBSERVER.set(count_call)
    try:
        usage = call_model(model, prompt, temperature=.55, response_schema=SCHEMA, max_attempts=1)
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
    try:
        result = validate(json.loads(usage["text"]), reference, context, artwork, capture=capture)
    except (ValueError, TypeError):
        result = {"failure": "invalid_structure"}
    return {"model": model, "calls": calls, "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"), **result}
