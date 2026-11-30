"""Compare two artworks with one fixed profile and synthetic context variants."""

import argparse
import json
import time
from pathlib import Path

from .context_policy import generalize_context
from .study import GROUPS, PERSONALIZED, generate_adaptation, presentations_for

CONTEXTS = (
    "최근 연인과 헤어져 혼자 있는 시간이 낯설어요.",
    "시험이 끝나서 홀가분해요.",
    "새로운 시작을 앞두고 있어요.",
    "요즘 일상에 지쳐 있어요.",
    "진로에 대한 고민이 많아요.",
    "",
)
PROFILE = {"why": "RELAXATION", "what": "MEANING", "how": "BASIC"}
CASES = [(artwork, context) for artwork in ("bedroom", "starry_night") for context in CONTEXTS]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--free-tier-confirmed", action="store_true", required=True)
    parser.add_argument("--cases", nargs="+", type=int, choices=range(1, len(CASES) + 1))
    args = parser.parse_args()
    records = []
    for i in args.cases or range(1, len(CASES) + 1):
        artwork, context = CASES[i - 1]
        generalized = generalize_context(context)
        reference = PERSONALIZED[artwork, *PROFILE.values()]["docent"]
        started = time.perf_counter()
        result = {}

        def capture(*values):
            result.update(generate_adaptation(*values, capture=True))
            return result

        group = next(group for group, entries in GROUPS.items() if (artwork, "personalized") in entries)
        personal = next(item for item in presentations_for(group, PROFILE, generalized, generate=capture)
                        if item["condition"] == "personalized")
        records.append({"case": i, "artwork": artwork, **PROFILE, "context": context,
                        "generalized": generalized, "reference": reference, **result,
                        "presentation": personal, "served_text": personal["docent_text"],
                        "elapsed_ms": round((time.perf_counter() - started) * 1000)})
        args.output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(i, personal["fallback_reason"] or personal["context_status"], flush=True)


if __name__ == "__main__":
    main()
