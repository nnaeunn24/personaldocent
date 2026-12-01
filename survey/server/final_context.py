"""Prompt-led generation for the participant survey."""

from pathlib import Path
from functools import lru_cache

from .context_adaptation import focus_ids, generate_from_prompt
from .context_evidence import evidence_for
from .context_policy import UNMAPPED_CONTEXT, is_generalized_context

VERSION = "CONTEXT_ADAPTATION_V3"


@lru_cache(maxsize=2)
def prompt_evidence(artwork):
    evidence, units = evidence_for(artwork)
    artwork_notes = evidence["artwork_notes"]
    if artwork == "The Bedroom":
        artwork_notes += " 소장처를 언급하면 ‘암스테르담의 반 고흐 미술관’이라는 정확한 명칭을 사용하세요."
    else:
        artwork_notes += " 하늘은 화면의 위쪽 약 3분의 2를 채웁니다."
    return {
        **evidence,
        "artwork_notes": artwork_notes,
        "content_units": [
            {**{key: unit[key] for key in ("id", "categories", "claim_type", "scope", "content")},
             "sources": [f"{item['source_id']}:{item['line']}" for item in unit["evidence"]]}
            for unit in units.values()
        ],
        "semantic_relations": [
            {key: edge[key] for key in ("source_unit_id", "target_unit_id", "grounding_type", "description")}
            for edge in evidence["semantic_relations"]
        ],
    }, tuple(units)


def generate(artwork, profile, context, reference, *, capture=False):
    mapped = is_generalized_context(context)
    if not mapped and context != UNMAPPED_CONTEXT:
        return {"calls": 0, "model": None, "failure": "context_not_generalized"}

    from .generation_runtime.generator import render_template

    evidence, units = prompt_evidence(artwork)
    template = Path(__file__).with_name("final_context_prompt.txt").read_text(encoding="utf-8")
    prompt = render_template(template, {
        "target_length": len(reference),
        "input": {
        "profile": profile, "visitor_context": context if mapped else None,
        **evidence,
    }})
    eligible_ids = focus_ids(artwork, context) if mapped else tuple(units)
    return generate_from_prompt(artwork, context if mapped else "", reference, prompt, eligible_ids,
                                capture=capture, final_style=True, service=True)
