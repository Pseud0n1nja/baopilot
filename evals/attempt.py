"""Eval harness: does RTL feedback turn failing AI-written BIO code into passing code?

Works with any coding agent. Every attempt is logged, so results cannot be cherry-picked.

  attempt.py prompt  <workdir> [noguide]       write the prompt (guide, bio.h, all specs) to <workdir>
  attempt.py first   <label> <workdir>         score <workdir>/<task>.c for ALL tasks at once (attempt 1)
  attempt.py fix     <label> <workdir> <task>  re-score one task after a fix (attempts 2..4)
  attempt.py table                             write results/RESULTS.md

`first` needs every task's file to exist and can run once per label, so no first
attempt can benefit from feedback on another task.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from baopilot import paths, verify  # noqa: E402
from baopilot.server import GUIDE  # noqa: E402

MAX = 4
TASKS = sorted(p.name for p in (HERE / "tasks").iterdir() if p.is_dir())
RESULTS = HERE / "results"


def feedback(r: dict) -> str:
    if r.get("stage_failed") == "build":
        return "BUILD FAILED\n" + r["build"]["log_tail"][-2500:]
    out = []
    for c in r.get("cases") or [r]:
        out.append(f"case {c.get('case', 'default')}: {c['verdict']} {c.get('error', '')}")
        con = c.get("contract") or {}
        out += [f"  {'ok ' if k['pass'] else 'BAD'} {k['check']}: {k['detail']}" for k in con.get("checks", [])]
        out += [f"  violation: {v['msg']}" for v in con.get("violations", [])[:12]]
        if con.get("measured"):
            out.append("  measured: " + json.dumps(con["measured"]))
        out += [f"  sim error: {e}" for e in (c.get("sim") or {}).get("errors", [])]
    return "\n".join(out)


def score(label: str, task: str, src: Path) -> str:
    save = RESULTS / label / task
    save.mkdir(parents=True, exist_ok=True)
    n = len(list(save.glob("attempt*.c"))) + 1
    if n > MAX:
        sys.exit(f"{task}: all {MAX} attempts used")
    work = paths.build_root() / "eval" / f"{task}_{label}".replace("-", "_")
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(HERE / "tasks" / task, work)
    shutil.copy(src, work / "main.c")
    r = verify.verify(work, write_report=False)
    text = f"{task} attempt {n}: {r['verdict']}\n{feedback(r)}\n"
    shutil.copy(src, save / f"attempt{n}.c")
    (save / f"attempt{n}.txt").write_text(text)
    return text


def table() -> str:
    lines = ["| model | task | first attempt | with RTL feedback (max 4 attempts) |", "|---|---|---|---|"]
    for lab in sorted(p for p in RESULTS.iterdir() if p.is_dir()):
        first = final = 0
        for t in TASKS:
            v = [(lab / t / f"attempt{i}.txt").read_text().split("\n")[0].endswith("PASS")
                 for i in range(1, len(list((lab / t).glob("attempt*.txt"))) + 1)]
            first += v[0]
            final += any(v)
            lines.append(f"| {lab.name} | {t} | {'PASS' if v[0] else 'FAIL'} | "
                         f"{f'PASS (attempt {v.index(True) + 1})' if any(v) else f'FAIL after {len(v)}'} |")
        lines.append(f"| **{lab.name} total** | | **{first}/{len(TASKS)}** | **{final}/{len(TASKS)}** |")
    out = "\n".join(lines) + "\n"
    (RESULTS / "RESULTS.md").write_text(out)
    return out


def main() -> None:
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "prompt":
        wd = Path(args[0])
        wd.mkdir(parents=True, exist_ok=True)
        hdr = (paths.biosim_dir() / "sw/include/bio.h").read_text()
        guide = "" if "noguide" in args[1:] else GUIDE[:GUIDE.index("Workflow with this server:")]
        body = guide + f"\n# bio.h\n```c\n{hdr}\n```\n"
        for t in TASKS:
            body += f"\n\n# TASK {t}  -> write {t}.c\n{(HERE / 'tasks' / t / 'SPEC.md').read_text()}"
        (wd / "PROMPT.md").write_text(body)
    elif cmd == "first":
        label, wd = args[0], Path(args[1])
        if (RESULTS / label).exists():
            sys.exit("first attempts already scored for this label")
        missing = [t for t in TASKS if not (wd / f"{t}.c").exists()]
        if missing:
            sys.exit(f"write every first attempt before scoring; missing: {missing}")
        for t in TASKS:
            print(score(label, t, wd / f"{t}.c"))
    elif cmd == "fix":
        print(score(args[0], args[2], Path(args[1]) / f"{args[2]}.c"))
    elif cmd == "table":
        print(table())


if __name__ == "__main__":
    main()
