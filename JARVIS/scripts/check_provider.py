"""CLI check to verify the configured JARVIS AI provider connection."""

from __future__ import annotations

import json
import sys

from app.providers import check_provider_connection


def main() -> int:
    result = check_provider_connection()
    print(json.dumps(result, indent=2))
    if result.get("ok"):
        print("\n[PASS] AI provider responded successfully.")
        return 0
    print("\n[FAIL] Could not verify AI provider connection.")
    if result.get("hint"):
        print(f"Hint: {result['hint']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
