"""Run a BIO program on the unmodified BIO RTL (bio-sim / Verilator) and collect pin events."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

MON_RE = re.compile(r"\[mon\] cyc=(\d+) \((\d+) ps\)\s+(\w+)(?:\[(\d+)\])?: (\S+) -> (\S+)")
TRAP_RE = re.compile(r"trap", re.I)


@dataclass
class Event:
    cycle: int
    ps: int
    signal: str
    bit: int | None
    old: int
    new: int


@dataclass
class SimResult:
    ok: bool
    events: list[Event] = field(default_factory=list)
    fifo_lines: list[str] = field(default_factory=list)
    trace_path: str | None = None
    log: str = ""
    errors: list[str] = field(default_factory=list)

    def summary(self, max_events: int = 60) -> dict:
        return {
            "ok": self.ok,
            "event_count": len(self.events),
            "first_events": [e.__dict__ for e in self.events[:max_events]],
            "fifo_output": self.fifo_lines[:50],
            "waveform": self.trace_path,
            "errors": self.errors,
            "log_tail": self.log[-2000:],
        }


def _strip_jsonc(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return "\n".join(re.sub(r'(?<!:)//.*$', "", line) for line in text.splitlines())


def load_config(path: str | Path) -> dict:
    return json.loads(_strip_jsonc(Path(path).read_text()))


def _int(v) -> int:
    return int(v, 0) if isinstance(v, str) else int(v)


def run(config: dict, bin_path: str | Path, module: str, timeout_s: int = 120) -> SimResult:
    """Run bio-sim with `config` (bio-sim JSONC schema), loading `bin_path` on core 0 unless
    the config has its own `load` commands. Pin edges are captured via `monitor` commands."""
    cfg = json.loads(json.dumps(config))  # deep copy
    cfg.pop("sw", None)
    out_dir = paths.build_root() / module
    out_dir.mkdir(parents=True, exist_ok=True)
    trace = out_dir / f"{module}.fst"
    cfg["trace"] = {"file": str(trace)}
    cmds = cfg.setdefault("commands", [])
    if not any(c.get("cmd") == "load" for c in cmds):
        cmds.insert(0, {"cmd": "load", "core": _int(cfg.pop("load_core", 0)), "bin": str(bin_path)})
    else:
        for c in cmds:
            if c.get("cmd") == "load" and c.get("bin") in ("$BIN", None):
                c["bin"] = str(bin_path)

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, dir=out_dir) as f:
        json.dump(cfg, f, indent=1)
        cfg_path = f.name

    res = SimResult(ok=False, trace_path=str(trace))
    try:
        p = subprocess.run(
            [str(paths.biosim_exe()), cfg_path],
            capture_output=True, text=True, cwd=paths.biosim_dir(), timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        res.errors.append(f"simulation exceeded {timeout_s}s wall-clock")
        return res
    res.log = p.stdout + p.stderr
    for line in res.log.splitlines():
        m = MON_RE.search(line)
        if m:
            cyc, ps, sig, bit, old, new = m.groups()
            res.events.append(Event(int(cyc), int(ps), sig, int(bit) if bit is not None else None,
                                    _int(old), _int(new)))
        elif "[fifo" in line or "rxf" in line.lower():
            res.fifo_lines.append(line.strip())
    if "-> PASS" not in res.log:
        res.errors.append("bio-sim self-test did not pass; simulator/RTL build problem")
    if p.returncode != 0:
        res.errors.append(f"bio_sim exited with {p.returncode}")
    for line in res.log.splitlines():
        if TRAP_RE.search(line) and "stop on trap" not in line and "stop_on_trap" not in line:
            res.errors.append(f"core trapped: {line.strip()}")
            break
    res.ok = not res.errors
    return res
