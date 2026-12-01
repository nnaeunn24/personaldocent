import json
from functools import lru_cache

from .context_adaptation import ARTWORK_NOTES


@lru_cache(maxsize=2)
def evidence_for(artwork):
    from .generation_runtime.generator import BASE_DIR
    from .generation_runtime.selector import load_knowledge, load_relations

    metadata = json.loads((BASE_DIR / "data" / artwork / "artwork.json").read_text(encoding="utf-8-sig"))
    knowledge = load_knowledge(artwork)
    excluded = {"STAR_CU_030", "STAR_CU_031", "STAR_CU_035", "STAR_CU_042"}
    units = {unit["id"]: unit for unit in knowledge["content_units"]
             if unit["evidence"] and unit["id"] not in excluded}
    return {
        "artwork": {key: metadata[key] for key in ("title", "artist", "year", "museum")},
        "artwork_notes": ARTWORK_NOTES[artwork],
        "content_units": list(units.values()),
        "semantic_relations": [
            relation for relation in load_relations(artwork)["relations"]
            if relation["evidence"]
            and {relation["source_unit_id"], relation["target_unit_id"]} <= units.keys()
        ],
        "sources": knowledge["sources"],
    }, units
