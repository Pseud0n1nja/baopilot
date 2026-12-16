"""Mutation tests: the verifier must PASS known-good drivers and FAIL each injected bug.

Each mutation copies a driver to drivers/_mut_<name>, applies a text edit to one
file, verifies it on the RTL, and checks the expected failure is reported.
Run: python -m pytest tests/ -q   (or python tests/test_mutations.py)
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from baopilot import verify  # noqa: E402

MUTATIONS = [
    # (id, driver, file, old, new, substring expected in a failing check/violation)
    ("ws2812_no_snap", "ws2812_ref", "testbench.jsonc",
     '{ "cmd": "io_config", "snap_outputs": 0 },', "", "outside both bit0"),
    ("dshot_no_snap", "dshot600", "testbench.jsonc",
     '{ "cmd": "io_config", "snap_outputs": 0 },', "", "outside"),
    ("dshot_bad_crc", "dshot600", "main.c",
     "(value ^ (value >> 4) ^ (value >> 8)) & 0xF", "(value ^ (value >> 4)) & 0xF", "CRC"),
    ("dshot_short_one", "dshot600", "main.c",
     "wait_quantum(); wait_quantum(); wait_quantum();\n                wait_quantum(); wait_quantum(); wait_quantum();",
     "wait_quantum(); wait_quantum(); wait_quantum();\n                wait_quantum(); wait_quantum();", "outside"),
    ("dshot_blocking_fifo", "dshot600", "main.c",
     "while (event_status() & have_data) {\n            frame = dshot_frame(pop_fifo1());\n        }",
     "frame = dshot_frame(pop_fifo1());", "frame count"),
    ("tripwire_never_trips", "tripwire", "main.c",
     "#define TRIP_COUNT 2", "#define TRIP_COUNT 17", "alarm within 10 us"),
    ("tripwire_not_latched", "tripwire", "main.c",
     "push_fifo2(history);          // tell the host CPU what was seen\n            while (1) wait_quantum();",
     "wait_quantum(); clear_gpio_pins_n(~alarm); history = 0;", "alarm stays latched"),
    ("tripwire_late_sample", "tripwire", "main.c",
     "wait_quantum(); // the echo must be back by the next quantum",
     "wait_quantum(); wait_quantum(); wait_quantum(); wait_quantum();", "alarm within 10 us"),
]


def _fail_text(r: dict) -> str:
    c = r.get("contract") or {}
    parts = [v["msg"] for v in c.get("violations", [])]
    parts += [f"{ch['check']}: {ch['detail']}" for ch in c.get("checks", []) if not ch["pass"]]
    return "\n".join(parts)


def test_known_good():
    for d in ("ws2812_ref", "dshot600", "tripwire"):
        r = verify.verify(ROOT / "drivers" / d, write_report=False)
        assert r["verdict"] == "PASS", (d, _fail_text(r))


def run_mutation(mid, drv, fname, old, new, expect) -> tuple[bool, str]:
    src = ROOT / "drivers" / drv
    dst = ROOT / "drivers" / f"_mut_{mid}"
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    try:
        f = dst / fname
        text = f.read_text()
        assert old in text, f"mutation {mid}: pattern not found in {fname}"
        f.write_text(text.replace(old, new, 1))
        r = verify.verify(dst, write_report=False)
        ft = _fail_text(r)
        return r["verdict"] == "FAIL" and expect in ft, ft.splitlines()[0] if ft else r["verdict"]
    finally:
        shutil.rmtree(dst, ignore_errors=True)


def test_mutations_caught():
    for m in MUTATIONS:
        caught, why = run_mutation(*m)
        assert caught, (m[0], why)


if __name__ == "__main__":
    test_known_good()
    print("known-good drivers: PASS")
    missed = 0
    for m in MUTATIONS:
        caught, why = run_mutation(*m)
        missed += not caught
        print(f"{'CAUGHT' if caught else 'MISSED'}  {m[0]:22s} {why}")
    sys.exit(1 if missed else 0)
