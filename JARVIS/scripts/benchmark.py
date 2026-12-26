"""Multi-bug benchmark suite.

    python -m scripts.benchmark --reference   # validate the harness with known-good fixes (no LLM)
    python -m scripts.benchmark               # score the configured AI provider
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from app.config import PROJECT_ROOT, load_settings
from app.engine import run_repair_workflow
from app.projects import BENCHMARK_DIR, import_example, list_examples
from app.sandbox import run_project_tests

SOLUTIONS_DIR = BENCHMARK_DIR.parent / "solutions"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", action="store_true", help="check cases against known fixes")
    parser.add_argument("cases", nargs="*", help="subset of case names (default: all)")
    args = parser.parse_args()
    base = load_settings()
    results = []

    with tempfile.TemporaryDirectory() as tmp:
        # Isolated DB and workspaces: a benchmark never touches your history or projects.
        cfg = replace(base, sqlite_db_path=Path(tmp) / "bench.db", workspaces_override=Path(tmp) / "ws")
        for case in args.cases or list_examples():
            project = import_example(case, cfg)
            if args.reference:
                fixed = {p: (SOLUTIONS_DIR / case / p).read_text(encoding="utf-8")
                         for p in project.files if (SOLUTIONS_DIR / case / p).is_file()}
                before = run_project_tests(project, None, cfg)
                after = run_project_tests(project, fixed, cfg)
                if "DOCKER_UNAVAILABLE" in (before.status, after.status):
                    print(f"{case}: {before.error or after.error}")
                    return 2
                ok = not before.passed and after.passed
                results.append({"case": case, "language": project.language, "solved": ok,
                                "baseline": before.status, "fixed": after.status})
                if not ok:
                    print(after.stdout[-2000:], after.stderr[-2000:])
            else:
                run = run_repair_workflow(settings=cfg, project_id=case)
                results.append({"case": case, "language": project.language,
                                "solved": run["status"] == "AWAITING_APPROVAL", "status": run["status"],
                                "iterations": run.get("iteration", 0), "candidates": len(run["candidates"])})
            print(f"{case:16} {project.language:11} {'PASS' if results[-1]['solved'] else 'FAIL'}")

    solved = sum(r["solved"] for r in results)
    print(f"\nScore: {solved}/{len(results)}")
    if not args.reference:
        out = PROJECT_ROOT / "exports" / f"benchmark_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps({"provider": base.ai_provider, "model": base.ai_model,
                                   "results": results}, indent=2), encoding="utf-8")
        print(f"Report: {out}")
    return 0 if solved == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
