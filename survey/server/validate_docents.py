"""Run the bounded survey validation on synthetic contexts with a Free-tier key."""

import argparse
import json
import time
from pathlib import Path

from .study import PERSONALIZED, generate_existing

CASES = [
    ("bedroom", "DISCOVERY", "VISUAL", "BASIC", "새로운 시작을 앞두고 있어요."),
    ("bedroom", "RELAXATION", "MEANING", "BASIC", "요즘 너무 지쳐 있어요."),
    ("bedroom", "REFLECTION", "MEANING", "BASIC", "최근 이별을 경험했어요."),
    ("bedroom", "DISCOVERY", "TECHNIQUE", "ADVANCED", "오래된 물건과 색의 변화에 관심이 있어요."),
    ("bedroom", "SOCIAL", "BACKGROUND", "BASIC", "친구와 함께 미술관에 왔어요."),
    ("bedroom", "REFLECTION", "VISUAL", "ADVANCED", "앞으로의 진로가 고민돼요."),
    ("starry_night", "DISCOVERY", "VISUAL", "BASIC", "새로운 시작을 앞두고 있어요."),
    ("starry_night", "RELAXATION", "VISUAL", "BASIC", "요즘 너무 지쳐 있어요."),
    ("starry_night", "REFLECTION", "MEANING", "BASIC", "최근 이별을 경험했어요."),
    ("starry_night", "DISCOVERY", "TECHNIQUE", "ADVANCED", "그림을 그리는 방법에 관심이 있어요."),
    ("starry_night", "SOCIAL", "BACKGROUND", "BASIC", "친구와 함께 미술관에 왔어요."),
    ("starry_night", "REFLECTION", "MEANING", "ADVANCED", "앞으로의 진로가 고민돼요."),
    ("bedroom", "DISCOVERY", "VISUAL", "BASIC", "요즘 너무 지쳐 있어요."),
    ("starry_night", "DISCOVERY", "VISUAL", "BASIC", "최근 이별을 경험했어요."),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--free-tier-confirmed", required=True, action="store_true")
    parser.add_argument("--cases", type=int, nargs="+", choices=range(1, len(CASES) + 1))
    args = parser.parse_args()
    records = []
    for index in args.cases or range(1, len(CASES) + 1):
        artwork, why, what, how, context = CASES[index - 1]
        profile = dict(zip(("why", "what", "how"), (why, what, how)))
        reference = PERSONALIZED[artwork, why, what, how]["docent"]
        started = time.perf_counter()
        result = generate_existing(artwork, profile, context, reference)
        records.append({"case": index, "artwork": artwork, **profile, "context": context,
                        "reference": reference, "latency_ms": round((time.perf_counter() - started) * 1000),
                        **result})
        args.output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Case {index}: {result.get('failure') or result['context_status']}", flush=True)
        if result.get("failure") in ("quota", "missing_key"):
            break


if __name__ == "__main__":
    main()
