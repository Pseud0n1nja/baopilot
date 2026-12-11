"""build -> simulate on the BIO RTL -> check the timing contract, as one step.

A driver directory contains:
  main.c           the BIO program (C, compiled for one PicoRV32 BIO core)
  testbench.jsonc  bio-sim config: clocks, FIFO writes, monitors, run length
  contract.yaml    what the pins must do (see contract.py)
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import build as _build
from . import contract as _contract
from . import paths
from . import sim as _sim


def verify(driver_dir: str | Path, write_report: bool = True) -> dict:
    d = Path(driver_dir).resolve()
    t0 = time.time()
    out: dict = {"driver": d.name, "verdict": "FAIL"}

    b = _build.build(d)
    out["build"] = b.summary()
    if not b.ok:
        out["stage_failed"] = "build"
        return _finish(d, out, t0, write_report)

    tb = d / "testbench.jsonc"
    if not tb.exists():
        out["stage_failed"] = "testbench"
        out["error"] = f"{tb} missing"
        return _finish(d, out, t0, write_report)
    s = _sim.run(_sim.load_config(tb), b.bin_path, d.name)
    out["sim"] = s.summary(max_events=12)
    if not s.ok:
        out["stage_failed"] = "simulation"
        return _finish(d, out, t0, write_report)

    cpath = d / "contract.yaml"
    c = _contract.load(cpath)
    rep = _contract.check(c, s.events)
    out["contract"] = rep.to_dict()
    out["verdict"] = "PASS" if rep.passed else "FAIL"
    if not rep.passed:
        out["stage_failed"] = "contract"
    return _finish(d, out, t0, write_report)


def _finish(d: Path, out: dict, t0: float, write: bool) -> dict:
    out["seconds"] = round(time.time() - t0, 2)
    if write:
        rdir = paths.build_root() / d.name
        rdir.mkdir(parents=True, exist_ok=True)
        (rdir / "report.json").write_text(json.dumps(out, indent=2))
        (rdir / "report.md").write_text(render_markdown(out))
        out["report"] = str(rdir / "report.md")
    return out


def render_markdown(r: dict) -> str:
    lines = [f"# BaoPilot verification: `{r['driver']}`", "",
             f"**Verdict: {r['verdict']}**  ({r.get('seconds', '?')} s, simulated on the unmodified BIO RTL)", ""]
    b = r.get("build", {})
    if b:
        lines += [f"- Build: {'ok' if b.get('ok') else 'FAILED'}; code RAM {b.get('code_ram_used')}",
                  f"- Rust macro for Xous: `{b.get('rust_macro')}`"]
    if r.get("stage_failed") in ("build", "simulation", "testbench"):
        lines += ["", f"Failed at **{r['stage_failed']}**:", "```",
                  json.dumps(r.get("build" if r["stage_failed"] == "build" else "sim", {}).get("errors")
                             or r.get("error"), indent=1),
                  "```"]
        return "\n".join(lines) + "\n"
    s = r.get("sim", {})
    lines += [f"- Simulation: {s.get('event_count')} pin events; waveform `{s.get('waveform')}`", ""]
    c = r.get("contract")
    if c:
        lines += ["## Contract checks", "", "| check | result | detail |", "|---|---|---|"]
        for ch in c["checks"]:
            lines.append(f"| {ch['check']} | {'✅' if ch['pass'] else '❌'} | {ch['detail']} |")
        if c.get("measured"):
            lines += ["", "## Measured", "", "```json", json.dumps(c["measured"], indent=1), "```"]
        if c["violations"]:
            lines += ["", f"## Violations ({c['violation_count']})", ""]
            lines += [f"- {v['msg']}" for v in c["violations"]]
        if c["warnings"]:
            lines += ["", f"## Warnings ({c['warning_count']})", ""]
            lines += [f"- {w['msg']}" for w in c["warnings"]]
        if c.get("decoded"):
            lines += ["", "## Decoded frames", "", "```json", json.dumps(c["decoded"], indent=1), "```"]
    return "\n".join(lines) + "\n"
