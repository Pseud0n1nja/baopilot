"""BaoPilot CLI.

  python -m baopilot verify drivers/ws2812      build + simulate + check contract
  python -m baopilot verify-all                 every driver under drivers/
  python -m baopilot build drivers/ws2812
  python -m baopilot mcp                        run the MCP server on stdio
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import build, paths, verify


def _print_verdict(r: dict) -> None:
    c = r.get("contract") or {}
    mark = "PASS" if r["verdict"] == "PASS" else "FAIL"
    print(f"[{mark}] {r['driver']}  ({r.get('seconds')} s)  "
          f"stage_failed={r.get('stage_failed', '-')}")
    for case in r.get("cases", []):
        print(f"  [{case['verdict']}] case {case['case']}")
        for ch in (case.get("contract") or {}).get("checks", []):
            print(f"      {'ok ' if ch['pass'] else 'BAD'} {ch['check']}: {ch['detail']}")
    if r.get("error"):
        print(f"    error: {r['error']}")
    for ch in [] if r.get("cases") else c.get("checks", []):
        print(f"    {'ok ' if ch['pass'] else 'BAD'} {ch['check']}: {ch['detail']}")
    for v in c.get("violations", [])[:8]:
        print(f"    violation: {v['msg']}")
    if c.get("violation_count", 0) > 8:
        print(f"    ... {c['violation_count'] - 8} more")
    for w in c.get("warnings", [])[:3]:
        print(f"    warning: {w['msg']}")
    if r.get("stage_failed") == "build":
        print("   ", "\n    ".join(r["build"]["log_tail"].splitlines()[-15:]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="baopilot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify")
    v.add_argument("driver")
    v.add_argument("--json", action="store_true")
    sub.add_parser("verify-all")
    b = sub.add_parser("build")
    b.add_argument("driver")
    sub.add_parser("mcp")
    a = ap.parse_args(argv)

    if a.cmd == "verify":
        r = verify.verify(a.driver)
        print(json.dumps(r, indent=1)) if a.json else _print_verdict(r)
        return 0 if r["verdict"] == "PASS" else 1
    if a.cmd == "verify-all":
        rc = 0
        for d in sorted((paths.REPO_ROOT / "drivers").iterdir()):
            if any(d.glob("contract*.yaml")):
                r = verify.verify(d)
                _print_verdict(r)
                rc |= r["verdict"] != "PASS"
        return rc
    if a.cmd == "build":
        r = build.build(a.driver)
        print(json.dumps(r.summary(), indent=1))
        return 0 if r.ok else 1
    if a.cmd == "mcp":
        from .server import main as serve
        serve()
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
