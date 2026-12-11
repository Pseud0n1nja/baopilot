"""Timing contracts: a machine-checkable spec of what a pin must do, checked against
cycle-exact edges captured from the BIO RTL simulation.

A contract is YAML. Two families of checks are supported:

* `encoding` + `frames`: pulse-width-coded serial protocols (WS2812, DShot, ...).
  Every high pulse is measured, classified as a 0 or 1 bit by its width, low
  times are checked, frames are split on long idle gaps, and the decoded words
  are compared with what the test bench asked the driver to send.
* `assertions`: behavioural properties over cycle windows (a pin stays at a level,
  an edge happens within N cycles of a stimulus, a pin keeps toggling).

The report is written for an AI agent to act on: each violation says which
edge, what was measured, and what the contract allows.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .sim import Event


@dataclass
class Report:
    protocol: str
    passed: bool = True
    checks: list[dict] = field(default_factory=list)
    violations: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    measured: dict = field(default_factory=dict)
    decoded: list = field(default_factory=list)

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.checks.append({"check": name, "pass": ok, "detail": detail})
        if not ok:
            self.passed = False

    def violate(self, msg: str, **ctx) -> None:
        self.violations.append({"msg": msg, **ctx})
        self.passed = False

    def warn(self, msg: str, **ctx) -> None:
        self.warnings.append({"msg": msg, **ctx})

    def to_dict(self, max_items: int = 25) -> dict:
        return {
            "protocol": self.protocol,
            "verdict": "PASS" if self.passed else "FAIL",
            "checks": self.checks,
            "violations": self.violations[:max_items],
            "violation_count": len(self.violations),
            "warnings": self.warnings[:max_items],
            "warning_count": len(self.warnings),
            "measured": self.measured,
            "decoded": self.decoded,
        }


def load(path: str | Path) -> dict:
    return yaml.safe_load(Path(path).read_text())


def _edges(events: list[Event], signal: str, pin: int) -> list[Event]:
    return sorted((e for e in events if e.signal == signal and e.bit == pin), key=lambda e: e.ps)


def _rng(v) -> tuple[float, float] | None:
    return (float(v[0]), float(v[1])) if v is not None else None


def _in(x: float, r) -> bool:
    return r is not None and r[0] <= x <= r[1]


def _fmt(r) -> str:
    return f"{r[0]:g}-{r[1]:g} ns"


def _stat(xs: list[float]) -> dict | None:
    if not xs:
        return None
    return {"n": len(xs), "min_ns": round(min(xs), 1), "max_ns": round(max(xs), 1),
            "mean_ns": round(sum(xs) / len(xs), 1)}


def _dshot_validate(words: list[int], rep: Report, frame_idx: int) -> list[dict]:
    out = []
    for w in words:
        value, crc = w >> 4, w & 0xF
        exp = (value ^ (value >> 4) ^ (value >> 8)) & 0xF
        d = {"word": f"0x{w:04x}", "throttle": value >> 1, "telemetry": value & 1,
             "crc": crc, "crc_expected": exp}
        if crc != exp:
            rep.violate(f"frame {frame_idx}: DShot CRC 0x{crc:x} != expected 0x{exp:x} for value {value}",
                        frame=frame_idx)
        out.append(d)
    return out


def check_encoding(c: dict, events: list[Event], rep: Report) -> None:
    enc = c["encoding"]
    fr = c.get("frames", {})
    sig, pin = c.get("signal", "gpio_out"), int(c["pin"])
    edges = _edges(events, sig, pin)
    b0h, b1h = _rng(enc["bit0_high_ns"]), _rng(enc["bit1_high_ns"])
    b0l, b1l = _rng(enc.get("bit0_low_ns")), _rng(enc.get("bit1_low_ns"))
    per = _rng(enc.get("bit_period_ns"))
    gap_ns = float(enc.get("frame_gap_ns", 50_000))
    low_sev = enc.get("low_severity", "error")
    bpw = int(fr.get("bits_per_word", 8))

    rises = [i for i, e in enumerate(edges) if e.new == 1]
    rep.check("pin activity", len(rises) > 0, f"{len(rises)} high pulses on {sig}[{pin}]")
    if not rises:
        return

    # Build pulses: (start_ps, high_ns, low_ns_or_None)
    pulses = []
    for i in rises:
        if i + 1 >= len(edges):
            break  # pulse still high when the sim ended
        r, f = edges[i], edges[i + 1]
        nxt = edges[i + 2] if i + 2 < len(edges) else None
        high = (f.ps - r.ps) / 1000.0
        low = (nxt.ps - f.ps) / 1000.0 if nxt is not None else None
        pulses.append((r, high, low))

    frames: list[list[tuple]] = [[]]
    for p in pulses:
        frames[-1].append(p)
        if p[2] is None or p[2] > gap_ns:
            frames.append([])
    frames = [f for f in frames if f]

    highs = {0: [], 1: []}
    lows = {0: [], 1: []}
    periods = []
    decoded_frames = []
    for fi, frame in enumerate(frames):
        bits = []
        for bi, (r, high, low) in enumerate(frame):
            last = bi == len(frame) - 1
            if _in(high, b0h):
                bit = 0
            elif _in(high, b1h):
                bit = 1
            else:
                mid0, mid1 = sum(b0h) / 2, sum(b1h) / 2
                bit = 0 if abs(high - mid0) < abs(high - mid1) else 1
                rep.violate(
                    f"frame {fi} bit {bi}: high time {high:.1f} ns is outside both bit0 "
                    f"({_fmt(b0h)}) and bit1 ({_fmt(b1h)}); nearest is bit{bit}",
                    frame=fi, bit=bi, cycle=r.cycle, high_ns=round(high, 1))
            bits.append(bit)
            highs[bit].append(high)
            if not last and low is not None:
                lows[bit].append(low)
                lr = b0l if bit == 0 else b1l
                if lr is not None and not _in(low, lr):
                    msg = (f"frame {fi} bit {bi} (a {bit}): low time {low:.1f} ns outside "
                           f"bit{bit}_low {_fmt(lr)}")
                    (rep.violate if low_sev == "error" else rep.warn)(
                        msg, frame=fi, bit=bi, cycle=r.cycle, low_ns=round(low, 1))
                if per is not None:
                    periods.append(high + low)
                    if not _in(high + low, per):
                        rep.violate(f"frame {fi} bit {bi}: bit period {high + low:.1f} ns outside {_fmt(per)}",
                                    frame=fi, bit=bi, cycle=r.cycle)
        words = [int("".join(map(str, bits[k:k + bpw])), 2) for k in range(0, len(bits) - bpw + 1, bpw)]
        decoded_frames.append({"bits": len(bits), "words": words,
                               "partial_bits": len(bits) % bpw, "start_cycle": frame[0][0].cycle})

    rep.measured = {
        "bit0_high": _stat(highs[0]), "bit1_high": _stat(highs[1]),
        "bit0_low": _stat(lows[0]), "bit1_low": _stat(lows[1]),
        "bit_period": _stat(periods), "frames_seen": len(decoded_frames),
    }

    # A trailing frame cut off by the end of simulation is not an error.
    complete = [d for d in decoded_frames if d["partial_bits"] == 0]
    if decoded_frames and decoded_frames[-1]["partial_bits"] and len(decoded_frames) > 1:
        rep.warn("last frame is partial (simulation ended mid-frame); ignored")
    for d in decoded_frames:
        if d["partial_bits"] and d is not decoded_frames[-1]:
            rep.violate(f"frame starting at cycle {d['start_cycle']} has {d['bits']} bits, "
                        f"not a multiple of {bpw}")

    min_frames = int(fr.get("min_frames", 1))
    rep.check("frame count", len(complete) >= min_frames,
              f"{len(complete)} complete frame(s), need >= {min_frames}")

    expect = fr.get("expect_words")
    if expect is not None and complete:
        exp = [int(str(x), 0) for x in expect]
        # which frame(s) must carry the payload: the steady-state last frame by
        # default (drivers often refresh before the host has queued data)
        match = fr.get("match", "last")
        if match == "first":
            cands = [(0, complete[0])]
        elif match == "all":
            cands = list(enumerate(complete))
        else:
            cands = [(len(complete) - 1, complete[-1])]
        if match == "any":
            hit = next((i for i, d in enumerate(complete) if d["words"] == exp), None)
            rep.check("payload", hit is not None,
                      f"expected {[hex(x) for x in exp]} " + (f"found in frame {hit}" if hit is not None
                                                              else "in no frame"))
        else:
            for fi, d in cands:
                got = d["words"]
                rep.check(f"frame {fi} payload", got == exp,
                          f"sent {[hex(x) for x in got]}, expected {[hex(x) for x in exp]}")

    validator = fr.get("validator")
    for fi, d in enumerate(complete):
        entry = {"frame": fi, "start_cycle": d["start_cycle"], "words": [hex(w) for w in d["words"]]}
        if validator == "dshot":
            entry["dshot"] = _dshot_validate(d["words"], rep, fi)
        rep.decoded.append(entry)
    rep.decoded = rep.decoded[:8]
    n_bad = sum(1 for v in rep.violations if "high time" in v["msg"] or "period" in v["msg"]
                or "low time" in v["msg"])
    n_bits = sum(d["bits"] for d in decoded_frames)
    n_lowwarn = sum(1 for w in rep.warnings if "low time" in w["msg"])
    rep.check("all pulse timings within contract", n_bad == 0,
              f"{n_bits - n_bad}/{n_bits} bits in spec" + (f", {n_lowwarn} low-time warnings"
                                                           if n_lowwarn else ""))


def check_assertions(c: dict, events: list[Event], rep: Report) -> None:
    for a in c.get("assertions", []):
        kind = a["kind"]
        sig, pin = a.get("signal", "gpio_out"), int(a["pin"])
        name = a.get("name", f"{kind} {sig}[{pin}]")
        edges = _edges(events, sig, pin)
        if kind == "level_during":
            lo, hi, want = int(a["from_cycle"]), int(a["to_cycle"]), int(a["value"])
            level = int(a.get("initial", 0))
            for e in edges:
                if e.cycle <= lo:
                    level = e.new
            bad = [e for e in edges if lo < e.cycle <= hi and e.new != want]
            ok = level == want and not bad
            rep.check(name, ok, f"{sig}[{pin}] must stay {want} for cycles {lo}..{hi}; "
                      + ("ok" if ok else f"level at start {level}, first bad edge at cycle "
                         f"{bad[0].cycle if bad else lo}"))
        elif kind == "edge_within":
            after, within, to = int(a["after_cycle"]), int(a["within_cycles"]), int(a["to"])
            hits = [e for e in edges if after <= e.cycle <= after + within and e.new == to]
            lat = hits[0].cycle - after if hits else None
            ok = bool(hits)
            rep.check(name, ok, f"{sig}[{pin}] -> {to} within {within} cycles after cycle {after}: "
                      + (f"yes, after {lat} cycles" if ok else "no edge seen"))
            if ok:
                rep.measured.setdefault("latencies_cycles", {})[name] = lat
        elif kind == "activity":
            lo, hi, n = int(a["from_cycle"]), int(a["to_cycle"]), int(a["min_edges"])
            cnt = sum(1 for e in edges if lo <= e.cycle <= hi)
            rep.check(name, cnt >= n, f"{cnt} edges on {sig}[{pin}] in cycles {lo}..{hi}, need >= {n}")
        else:
            rep.warn(f"unknown assertion kind {kind!r}")


def check(contract: dict, events: list[Event]) -> Report:
    rep = Report(protocol=contract.get("protocol", "unnamed"))
    if "encoding" in contract:
        check_encoding(contract, events, rep)
    if "assertions" in contract:
        check_assertions(contract, events, rep)
    return rep
