"""Compare two artworks with one fixed profile and synthetic context variants."""

import argparse
import json
import time
from pathlib import Path

from .context_policy import generalize_context
from .study import PERSONALIZED, generate_adaptation

CONTEXTS = (
    "최근 남자친구와 헤어졌어요. 아직 마음이 복잡하고 혼자 있는 시간이 낯설어요.",
    "시험이 끝나서 홀가분해요.",
    "새로운 시작을 앞두고 있어서 기대되면서도 걱정돼요.",
    "요즘 일상에 지쳐서 잠시 쉬고 싶어요.",
    "앞으로 어떤 진로를 선택해야 할지 고민하고 있어요.",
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
        if generalized:
            result = generate_adaptation(artwork, PROFILE, generalized, reference, capture=True)
        else:
            result = {"calls": 0, "model": None,
                      "context_status": "context_not_generalized" if context else "not_requested"}
        records.append({"case": i, "artwork": artwork, **PROFILE, "context": context,
                        "generalized": generalized, "reference": reference, **result,
                        "served_text": result.get("text", reference),
                        "elapsed_ms": round((time.perf_counter() - started) * 1000)})
        args.output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(i, result.get("failure") or result["context_status"], flush=True)


if __name__ == "__main__":
    main()
