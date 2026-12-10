"""Create 12 fake invoices in samples/ and their correct answers in eval/ground_truth.json.

Usage:  python scripts/make_samples.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from invoice_extractor.samplegen import generate  # noqa: E402

if __name__ == "__main__":
    truth = generate(ROOT / "samples", ROOT / "eval" / "ground_truth.json")
    print(f"Created {len(truth)} sample invoices in samples/")
    print("Correct answers saved to eval/ground_truth.json")
