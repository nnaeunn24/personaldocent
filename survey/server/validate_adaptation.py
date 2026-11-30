"""Validate the eight agreed synthetic cases using one Free-tier call per case."""

import argparse
import json
import time
from pathlib import Path

from .study import PERSONALIZED, generate_adaptation

CASES = [
    ("bedroom", "REFLECTION", "MEANING", "BASIC", "최근 이별을 경험했어요."),
    ("bedroom", "REFLECTION", "MEANING", "BASIC", "새로운 시작을 앞두고 있어요."),
    ("bedroom", "DISCOVERY", "VISUAL", "BASIC", "새로운 시작을 앞두고 있어요."),
    ("bedroom", "DISCOVERY", "VISUAL", "BASIC", "요즘 너무 지쳐 있어요."),
    ("starry_night", "REFLECTION", "MEANING", "ADVANCED", "앞으로의 진로가 고민돼요."),
    ("starry_night", "REFLECTION", "MEANING", "ADVANCED", "최근 이별을 경험했어요."),
    ("starry_night", "RELAXATION", "VISUAL", "BASIC", "요즘 너무 지쳐 있어요."),
    ("starry_night", "DISCOVERY", "TECHNIQUE", "ADVANCED", "그림을 그리는 방법에 관심이 있어요."),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--free-tier-confirmed", action="store_true", required=True)
    parser.add_argument("--cases", nargs="+", type=int, choices=range(1, 9))
    args = parser.parse_args()
    records = []
    for i in args.cases or range(1, 9):
        artwork, why, what, how, context = CASES[i - 1]
        profile = dict(zip(("why", "what", "how"), (why, what, how)))
        reference = PERSONALIZED[artwork, why, what, how]["docent"]
        started = time.perf_counter()
        result = generate_adaptation(artwork, profile, context, reference, capture=True)
        records.append({"case": i, "artwork": artwork, **profile, "context": context, "reference": reference,
                        "elapsed_ms": round((time.perf_counter() - started) * 1000), **result})
        args.output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(i, result.get("failure") or result["context_status"], flush=True)


if __name__ == "__main__":
    main()
