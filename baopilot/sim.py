"""Run a BIO program on the unmodified BIO RTL (bio-sim / Verilator) and collect pin events."""
from __future__ import annotations

import json
import re
import socket
import subprocess
import tempfile
import time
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
    wire = cfg.pop("wire", None)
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
        if wire:
            res.log, returncode = _run_with_wire(cfg, cfg_path, wire, timeout_s)
        else:
            p = subprocess.run(
                [str(paths.biosim_exe()), cfg_path],
                capture_output=True, text=True, cwd=paths.biosim_dir(), timeout=timeout_s,
            )
            res.log, returncode = p.stdout + p.stderr, p.returncode
    except (subprocess.TimeoutExpired, TimeoutError):
        res.errors.append(f"simulation exceeded {timeout_s}s wall-clock")
        return res
    finally:
        Path(cfg_path).unlink(missing_ok=True)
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
    if returncode != 0:
        res.errors.append(f"bio_sim exited with {returncode}")
    for line in res.log.splitlines():
        if TRAP_RE.search(line) and "stop on trap" not in line and "stop_on_trap" not in line:
            res.errors.append(f"core trapped: {line.strip()}")
            break
    res.ok = not res.errors
    return res


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _run_with_wire(cfg: dict, cfg_path: str, wire: dict, timeout_s: int) -> tuple[str, int]:
    """Closed-loop run: model a physical wire from one output pin back to an input pin.

    wire = {from, to, delay_cycles, cycles, fault?: {cycle, kind, delay_cycles?}}
    kind: cut (input pulled low) | short_high | reroute (same signal, longer delay).

    Uses bio-sim's lock-step "driven" mode, so results are deterministic. Time is
    advanced STEP cycles at a time and the drive pin is sampled after each step, so the
    modelled delay is accurate to STEP cycles (4 cycles = 5.7 ns at 700 MHz).
    """
    step = 4
    src, dst = _int(wire["from"]), _int(wire["to"])
    delay, total = _int(wire["delay_cycles"]), _int(wire["cycles"])
    fault = wire.get("fault")
    if delay < step:
        raise ValueError(f"wire delay_cycles must be >= {step}")
    port = _free_port()
    cfg["commands"].append({"cmd": "serve", "port": port, "mode": "driven", "wait_for_client": True})
    Path(cfg_path).write_text(json.dumps(cfg))
    log_path = Path(cfg_path).with_suffix(".log")
    deadline = time.time() + timeout_s
    with open(log_path, "w") as lf:
        proc = subprocess.Popen([str(paths.biosim_exe()), cfg_path], stdout=lf,
                                stderr=subprocess.STDOUT, cwd=paths.biosim_dir())
    try:
        while True:
            try:
                sock = socket.create_connection(("127.0.0.1", port), timeout=5)
                break
            except OSError:
                if time.time() > deadline or proc.poll() is not None:
                    raise TimeoutError("bio-sim did not open its driven-mode socket")
                time.sleep(0.02)
        with sock:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            rx = sock.makefile("r")
            now, faulted, out, level = 0, False, [], 0
            while now < total:
                if time.time() > deadline:
                    raise TimeoutError
                if fault and not faulted and now >= _int(fault["cycle"]):
                    faulted = True
                    if fault["kind"] == "cut":
                        out.append(f"set {dst} 0")
                    elif fault["kind"] == "short_high":
                        out.append(f"set {dst} 1")
                    elif fault["kind"] == "reroute":
                        delay = _int(fault["delay_cycles"])
                    else:
                        raise ValueError(f"unknown fault kind {fault['kind']!r}")
                connected = not faulted or fault["kind"] == "reroute"
                # One request, one reply: bio-sim does not set TCP_NODELAY, so two replies in a
                # row would hit Nagle + delayed ACK (about 40 ms per step on Linux).
                sock.sendall(("\n".join(out + [f"run {step}"]) + "\n").encode())
                out = []
                now += step
                for line in rx:
                    f = line.split()
                    if f[:1] == ["ran"]:
                        sock.sendall(b"get gpio_out\n")
                    elif f[:2] == ["val", "gpio_out"]:
                        new = (int(f[2], 0) >> src) & 1
                        if new != level and connected:
                            out.append(f"inject {delay - step} {dst} {new}")
                        level = new
                        break
                else:
                    raise TimeoutError("bio-sim closed the driven-mode session early")
            sock.sendall(b"stop\n")
        proc.wait(timeout=20)
        return log_path.read_text(), proc.returncode
    finally:
        if proc.poll() is None:
            proc.kill()
        log_path.unlink(missing_ok=True)
