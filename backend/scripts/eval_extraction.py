"""Run the hand-written order test set and print extraction accuracy.

    python -m scripts.eval_extraction              # Claude if ANTHROPIC_API_KEY is set, else rules
    python -m scripts.eval_extraction --rules      # rule-based baseline only
    python -m scripts.eval_extraction --show-all   # print every case, not just failures

Each Claude run costs real tokens (50 short calls). The script prints the total.
"""

import argparse
import statistics
import sys

from app.config import get_settings
from app.evaluation import Summary, grade, load_cases
from app.extraction import ClaudeExtractor, RuleExtractor

# Rough USD per 1M tokens (input, output). Check the current price list before quoting numbers.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
USD_TO_INR = 84.0  # update to today's rate


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", action="store_true", help="use the rule-based extractor")
    ap.add_argument("--show-all", action="store_true")
    args = ap.parse_args()

    s = get_settings()
    if args.rules or not s.anthropic_api_key:
        if not args.rules:
            print("ANTHROPIC_API_KEY not set -> running the rule-based baseline\n")
        extractor, label = RuleExtractor(), "rules"
    else:
        import anthropic

        client = anthropic.Anthropic(api_key=s.anthropic_api_key)
        extractor = ClaudeExtractor(s.llm_model, client=client, effort=s.llm_effort)
        label = f"{s.llm_model} (effort={s.llm_effort})"

    cases = load_cases()
    results, latencies, tok_in, tok_out, errors = [], [], 0, 0, 0
    for case in cases:
        try:
            res = extractor.extract(case["text"])
        except Exception as e:
            errors += 1
            print(f"#{case['id']:>2} ERROR {type(e).__name__}: {e}")
            continue
        latencies.append(res.latency_ms)
        tok_in += res.input_tokens
        tok_out += res.output_tokens
        r = grade(case, res.extraction)
        results.append(r)
        if args.show_all or not r.perfect:
            mark = "OK  " if r.perfect else "FAIL"
            print(f"#{case['id']:>2} {mark} [{case['lang']}] {case['text']!r}")
            for p in r.problems:
                print(f"       - {p}")

    if not results:
        print("No results.")
        return 1

    summ = Summary(results)
    by_lang: dict[str, list] = {}
    for r in results:
        by_lang.setdefault(r.case["lang"], []).append(r)

    print(f"\n=== {label}: {len(results)} cases ===")
    print(f"Item extraction accuracy : {summ.item_accuracy:6.1%}   (target 90%+)")
    print(f"Order / not-order correct: {summ.order_flag_accuracy:6.1%}")
    print(f"Cases fully correct      : {summ.perfect_rate:6.1%}")
    print(f"Extra (invented) items   : {summ.extra_items}")
    if errors:
        print(f"Errors                   : {errors}")
    for lang, rs in sorted(by_lang.items()):
        print(f"  {lang:<9} {Summary(rs).item_accuracy:6.1%}  ({len(rs)} cases)")

    if tok_in:
        p_in, p_out = PRICES.get(s.llm_model, (0, 0))
        usd = (tok_in * p_in + tok_out * p_out) / 1e6
        print(f"\nMedian latency : {statistics.median(latencies)} ms")
        print(f"Tokens         : {tok_in} in / {tok_out} out")
        if p_in:
            per_order_inr = usd / len(results) * USD_TO_INR
            print(f"Cost           : ${usd:.4f} total, ~₹{per_order_inr:.3f} per order (target < ₹0.50)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
