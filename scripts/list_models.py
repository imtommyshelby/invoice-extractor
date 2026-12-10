"""Show which Gemini models your API key can use.

Usage:  python scripts/list_models.py
Then put one of the names (a 'flash' model is a good choice) into MODEL= in your .env file.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from invoice_extractor.extractor import InvoiceExtractorError, get_client, get_model  # noqa: E402


def main() -> None:
    try:
        client = get_client()
        names = []
        for m in client.models.list():
            actions = getattr(m, "supported_actions", None) or []
            if "generateContent" in actions:
                names.append(m.name.removeprefix("models/"))
    except InvoiceExtractorError as e:
        print(f"Error: {e}")
        sys.exit(1)
    except Exception as e:  # network problems, bad key, etc.
        print(f"Could not list models: {e}")
        sys.exit(1)

    print(f"Models available to your key (currently MODEL={get_model()}):\n")
    for n in sorted(names):
        print(f"  {n}" + ("    <- fast, good starting choice" if "flash" in n and "lite" not in n else ""))


if __name__ == "__main__":
    main()
