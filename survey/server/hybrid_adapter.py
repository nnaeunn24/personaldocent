"""Survey Hybrid using the existing evidence and Gemini pipeline."""

import os
import re

VERSION = "SURVEY_HYBRID_V2"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
INTERNAL_MARKUP = re.compile(r"(?m)^(?:#+\s|[-*]\s|\d+[.)]\s)|\*\*|\x60|\b(?:BED|STAR)_(?:CU|REL)_\d+\b")
CONTACT = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?<!\d)01[016789][- .]?\d{3,4}[- .]?\d{4}(?!\d)")
PLAIN_ENDING = re.compile(r"(?<!니)다[.!?…]?$")


def generate(artwork, profile, context, reference):
    from adaptive_generation import (
        DEPTH_PLANS, WHY_PLANS, array_schema, object_schema,
        prepare_hybrid, stage,
    )
    from generator import CALL_OBSERVER, load_artwork

    model = os.getenv("SURVEY_GEMINI_MODEL", DEFAULT_MODEL)
    facts, units = prepare_hybrid(artwork, profile["what"])
    metadata, description = load_artwork(artwork)
    string = {"type": "string"}
    ids = {"type": "string", "enum": list(units)}
    sentence = object_schema(text=string, cu_ids=array_schema(ids))
    relation = {"type": "string"}
    if facts["connections"]:
        relation["enum"] = list(facts["connections"])
    schema = object_schema(
        lens=object_schema(entry=string, emphasis=string, sequence=string),
        context_status={"type": "string", "enum": ["grounded_angle", "profile_only"]},
        context_cu_ids=array_schema(ids),
        paragraphs={**array_schema({**array_schema(sentence), "minItems": 2}), "minItems": 2, "maxItems": 3},
        relation_ids=array_schema(relation),
    )
    calls = 0

    def count_call(_):
        nonlocal calls
        calls += 1

    token = CALL_OBSERVER.set(count_call)
    try:
        output, _, usage = stage(model, "survey_hybrid", {
            **profile, **facts, "artwork": metadata, "description": description,
            "visitor_context": context, "reviewed_v2_reference": reference,
            "structure": WHY_PLANS[profile["why"]],
            "depth": DEPTH_PLANS[profile["what"], profile["how"]],
        }, 0.7, schema=schema, max_attempts=1)
    except Exception as error:
        code = getattr(error, "code", None)
        reason = (
            "quota" if code == 429 else
            "timeout" if code in (408, 504) or "timeout" in type(error).__name__.lower() else
            "missing_key" if not os.getenv("GEMINI_API_KEY") else
            "invalid_structure" if isinstance(error, ValueError) and calls else "api_error"
        )
        return {"model": model, "calls": calls, "failure": reason}
    finally:
        CALL_OBSERVER.reset(token)

    try:
        validated = validate_output(output, facts, units, context)
        return {**validated, "model": model, "calls": calls,
                "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens")}
    except (ValueError, KeyError, TypeError) as error:
        return {"model": model, "calls": calls, "failure": "invalid_structure",
                "validation_issue": str(error) if type(error) is ValueError else "Invalid response shape"}


def validate_output(output, facts, units, context):
    from adaptive_generation import parse_sentences

    raw = output["paragraphs"]
    if not isinstance(raw, list) or not 2 <= len(raw) <= 3:
        raise ValueError("Expected 2–3 paragraphs")
    paragraphs = [parse_sentences(rows, units) for rows in raw]
    rows = [row for paragraph in paragraphs for row in paragraph]
    if any("\n" in row["text"] or INTERNAL_MARKUP.search(row["text"]) for row in rows):
        raise ValueError("Invalid body formatting")
    if any(PLAIN_ENDING.search(row["text"]) for row in rows):
        raise ValueError("Plain narrative ending")
    text = "\n\n".join(" ".join(row["text"] for row in paragraph) for paragraph in paragraphs)
    normalized = re.sub(r"[^\w]", "", context).lower()
    if not 400 <= len(text) <= 600:
        raise ValueError(f"Outside length guard ({len(text)} characters)")
    if not re.search("[가-힣]", text):
        raise ValueError("Missing Korean body")
    if CONTACT.search(text) or (len(normalized) >= 8 and normalized in re.sub(r"[^\w]", "", text).lower()):
        raise ValueError("Context copied into body")
    cited = {uid for row in rows for uid in row["cu_ids"]}
    if not cited.intersection(facts["core_ids"]) or len(cited) < 2:
        raise ValueError("Missing evidence")
    lens = output["lens"]
    if not isinstance(lens, dict) or any(not isinstance(lens.get(key), str) or not lens[key].strip()
                                         for key in ("entry", "emphasis", "sequence")):
        raise ValueError("Missing viewing plan")
    status = output["context_status"]
    context_ids = output["context_cu_ids"]
    if not isinstance(context_ids, list) or status not in ("grounded_angle", "profile_only"):
        raise ValueError("Invalid context evidence")
    context_ids = sorted(set(context_ids) & cited) if status == "grounded_angle" else []
    if not context_ids:
        status = "profile_only"
    relations = output["relation_ids"]
    if not isinstance(relations, list):
        raise ValueError("Invalid relations")
    relations = [
        rid for rid in dict.fromkeys(relations) if rid in facts["connections"]
        and {facts["connections"][rid][key] for key in ("source_unit_id", "target_unit_id")} <= cited
    ]
    return {"text": text, "context_status": status, "context_cu_ids": context_ids,
            "cu_ids": sorted(cited), "relation_ids": relations, "lens": lens}
