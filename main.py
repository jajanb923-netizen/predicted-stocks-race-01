"""Sandbox entrypoint: copy PREDICTED.json to /output (network-isolated, no secrets)."""
import json, os, shutil, sys
from pathlib import Path

def main() -> int:
    bot = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    out = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    out.mkdir(parents=True, exist_ok=True)
    data = json.loads((bot / "PREDICTED.json").read_text())
    assert data.get("handle") and data.get("receipt", {}).get("signature"), "bind receipt incomplete"
    try:
        shutil.copyfile(bot / "PREDICTED.json", out / "PREDICTED.json")
    except OSError as exc:
        print(f"PREDICTED.json copy failed: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
