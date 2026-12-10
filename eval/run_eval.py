"""Measure how accurate the extractor is on the sample invoices.

Usage:
    python eval/run_eval.py                 # all 12 samples
    python eval/run_eval.py --limit 5       # just the first 5 (good for a first test)
    python eval/run_eval.py --no-cache      # ignore saved answers and call Gemini again

Answers are saved in .cache/, so re-running is free and instant unless you change the
model, the prompt or the files. Results are written to eval/results.md and eval/results.json.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from invoice_extractor.extractor import (  # noqa: E402
    InvoiceExtractorError, RateLimitedError, extract_file, get_model,
)
from invoice_extractor.scoring import MONEY_FIELDS, score_invoice  # noqa: E402

SAMPLES = ROOT / "samples"
TRUTH = ROOT / "eval" / "ground_truth.json"
FIELD_ORDER = [
    "invoice_number", "invoice_date", "due_date", "vendor_name", "vendor_gstin", "buyer_name",
    "buyer_gstin", *MONEY_FIELDS, "line_item_count", "line_item_amounts", "line_item_hsn_codes",
]


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.1f}%" if d else "n/a"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="Only evaluate the first N files")
    parser.add_argument("--no-cache", action="store_true", help="Call Gemini again even if a saved answer exists")
    args = parser.parse_args()

    truth = json.loads(TRUTH.read_text())
    names = list(truth)[: args.limit] if args.limit else list(truth)
    delay = float(os.getenv("EVAL_DELAY_SECONDS", "4"))
    model = get_model()
    from invoice_extractor.schema import InvoiceData  # noqa: E402

    per_file: dict[str, dict] = {}
    started = time.time()
    stopped_early = False

    for idx, name in enumerate(names, start=1):
        print(f"[{idx}/{len(names)}] {name} ... ", end="", flush=True)
        t0 = time.time()
        try:
            result = extract_file(SAMPLES / name, use_cache=not args.no_cache)
        except RateLimitedError as e:
            print(f"STOPPED: {e}")
            print("Tip: cached files are free, so just run this again later and it will pick up where it left off.")
            stopped_early = True
            break
        except InvoiceExtractorError as e:
            print(f"ERROR: {e}")
            per_file[name] = {"error": str(e), "scores": {f: False for f in FIELD_ORDER}, "flags": []}
            continue
        scores = score_invoice(result.data, truth[name])
        per_file[name] = {
            "scores": scores, "flags": result.needs_review, "seconds": round(time.time() - t0, 1),
            "from_cache": result.from_cache,
        }
        ok = sum(scores.values())
        print(f"{ok}/{len(scores)} fields correct" + ("  (cached)" if result.from_cache else ""))
        if not result.from_cache and idx < len(names):
            time.sleep(delay)  # be gentle with the free tier's per-minute limit

    if not per_file:
        print("Nothing was evaluated.")
        return

    # ---- aggregate ----
    n_files = len(per_file)
    field_totals = {f: sum(v["scores"].get(f, False) for v in per_file.values()) for f in FIELD_ORDER}
    total_ok = sum(field_totals.values())
    total_checks = n_files * len(FIELD_ORDER)
    perfect = sum(all(v["scores"].values()) for v in per_file.values())

    wrong_money = [n for n, v in per_file.items() if not all(v["scores"].get(f, True) for f in MONEY_FIELDS)]
    caught = [n for n in wrong_money if per_file[n]["flags"]]

    lines = [
        "# Evaluation results",
        "",
        f"- Model: `{model}`",
        f"- Run on: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- Files evaluated: {n_files}" + (" (stopped early: quota reached)" if stopped_early else ""),
        f"- **Overall field accuracy: {pct(total_ok, total_checks)}** ({total_ok}/{total_checks} fields)",
        f"- Invoices with every field correct: {perfect}/{n_files}",
        f"- Invoices with a wrong money value: {len(wrong_money)}; of those, flagged for review by the validators: {len(caught)}",
        "",
        "## Accuracy by field",
        "",
        "| Field | Correct | Accuracy |",
        "| --- | --- | --- |",
        *[f"| {f} | {field_totals[f]}/{n_files} | {pct(field_totals[f], n_files)} |" for f in FIELD_ORDER],
        "",
        "## Per file",
        "",
        "| File | Fields correct | Flagged for review |",
        "| --- | --- | --- |",
    ]
    for n, v in per_file.items():
        ok = sum(v["scores"].values())
        flagged = "error" if "error" in v else (f"{len(v['flags'])} warning(s)" if v["flags"] else "no")
        lines.append(f"| {n} | {ok}/{len(FIELD_ORDER)} | {flagged} |")

    worst = sorted(per_file.items(), key=lambda kv: sum(kv[1]["scores"].values()))[:3]
    lines += ["", "## Weakest files (look at these first)", ""]
    for n, v in worst:
        missed = [f for f, ok in v["scores"].items() if not ok]
        lines.append(f"- **{n}**: wrong fields: {', '.join(missed) if missed else 'none'}")

    report = "\n".join(lines) + "\n"
    (ROOT / "eval" / "results.md").write_text(report)
    (ROOT / "eval" / "results.json").write_text(json.dumps(
        {"model": model, "files": per_file, "overall": pct(total_ok, total_checks)}, indent=2))
    print("\n" + report)
    print(f"Saved to eval/results.md  (took {time.time() - started:.0f}s)")


if __name__ == "__main__":
    main()
