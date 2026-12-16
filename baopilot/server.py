"""BaoPilot MCP server: lets an AI coding agent write Baochip BIO programs and
verify them, cycle-exact, against the chip's real (open) RTL.

Run:  python -m baopilot mcp          (stdio transport)
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from . import build as _build
from . import contract as _contract
from . import paths
from . import sim as _sim
from . import verify as _verify

DRIVERS = paths.REPO_ROOT / "drivers"
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")

GUIDE = """\
# Writing BIO programs for the Baochip-1x (read before writing code)

BIO = 4 PicoRV32 cores (RV32E + zmmul + C, no divide) at up to 700 MHz, each with
4096 bytes of private code RAM. Registers x16..x31 are NOT general purpose: they
are mapped to hardware (the compiler is told to reserve them):

  x16..x19  FIFO 0..3 head/tail (8 deep). Reading an empty FIFO or writing a
            full one STALLS the core.          C: pop_fifoN() / push_fifoN(v)
  x20       write: halt until the next clock-divider "quantum" pulse
                                               C: wait_quantum()
  x21       GPIO pins read / write            C: read_gpio_pins() / write_gpio_pins(v)
  x22       set pins (1 = set)                C: set_gpio_pins(mask)
  x23       clear pins (0 = clear!)           C: clear_gpio_pins_n(~mask)
  x24 / x25 make pins outputs / inputs        C: set_output_pins(m) / set_input_pins(m)
  x26       GPIO mask for the writes above    C: set_gpio_mask(m)
  x27..x30  event mask / set / clear / wait   C: set_event_mask, event_status, ...
  x31       core id [31:30] + cycle counter   C: core_id(), aclk_counter()

Always `#include "bio.h"` first (it places _start at address 0).

Timing model (this is where generated code usually goes wrong):
* Instructions take ~3 fclk cycles each (no pipeline). Do NOT count instructions
  for timing; use wait_quantum(). The host sets the quantum with the testbench
  `clock` command (e.g. fclk 350 MHz, freq_hz 6666667 -> ~150 ns quantum).
* Pin changes happen when the instruction executes, NOT on the quantum edge,
  unless output snapping is enabled. Variable work before a set/clear (loading
  the next byte, loop overhead) then shortens or stretches pulses. Fix: enable
  `{ "cmd": "io_config", "snap_outputs": <core> }` in the testbench (and on
  hardware), or make every path do identical work before the edge.
* Unused FIFO reads block forever; poll with event_status() and FIFO_EVENT_MASK
  (set_event_mask(0) first) if the loop must keep running.

Workflow with this server:
  1. bio_guide (this), bio_header("bio.h") for exact APIs, rtl_search to settle
     questions from the RTL itself.
  2. write_driver(name, main_c, testbench_jsonc, contract_yaml)
  3. verify_driver(name)  -> build + simulate on the real RTL + check contract
  4. Read violations (they name the bit, cycle, measured ns and allowed range),
     fix, repeat until verdict PASS.
  Use list_drivers / read_driver("ws2812_ref") for a known-good example.

Testbench = bio-sim JSONC config (commands: poke, clock, fifo_write, monitor,
io_config, inject, start, run ...). Monitor every output pin the contract checks.
BaoPilot adds a top-level "wire" key: {from, to, delay_cycles, cycles, fault?} loops an
output pin back to an input through a wire that can be cut, shorted or rerouted. For
several scenarios use testbench.<case>.jsonc + contract.<case>.yaml (write_case;
see read_driver("tripwire")).
Contract = YAML; see read_driver("ws2812_ref") and contract_schema.
"""

CONTRACT_SCHEMA = """\
protocol: <name>
signal: gpio_out            # monitored signal
pin: <gpio number>
encoding:                   # optional: pulse-width-coded serial data
  kind: pulse_width
  bit0_high_ns: [min, max]
  bit1_high_ns: [min, max]
  bit0_low_ns: [min, max]   # optional
  bit1_low_ns: [min, max]   # optional
  bit_period_ns: [min, max] # optional
  low_severity: error|warn
  frame_gap_ns: <idle low that separates frames>
frames:
  bits_per_word: 24
  expect_words: ["0x..", ...]   # what the testbench asked the driver to send
  match: last|first|all|any     # which frame must carry it (default last)
  min_frames: 1
  validator: dshot              # optional protocol-specific checks
assertions:                 # optional behavioural checks over cycle windows
  - {kind: level_during, pin: N, value: 0|1, from_cycle: A, to_cycle: B, name: ...}
  - {kind: edge_within, pin: N, to: 0|1, after_cycle: A, within_cycles: W, name: ...}
  - {kind: activity, pin: N, min_edges: K, from_cycle: A, to_cycle: B, name: ...}
"""

mcp = MCPServer(
    name="baopilot",
    instructions=(
        "Tools to write Baochip-1x BIO coprocessor programs and verify them cycle-exact "
        "against the chip's open RTL (bio-sim/Verilator). Call bio_guide first."
    ),
)


def _driver_dir(name: str) -> Path:
    if not NAME_RE.match(name):
        raise ValueError("driver name must be lowercase letters, digits, underscores (2-41 chars)")
    return DRIVERS / name


@mcp.tool()
def bio_guide() -> str:
    """How BIO cores work and how to write, test and verify BIO code with these tools. Read first."""
    return GUIDE


@mcp.tool()
def contract_schema() -> str:
    """YAML schema for timing contracts checked by verify_driver."""
    return CONTRACT_SCHEMA


@mcp.tool()
def bio_header(name: str = "bio.h") -> str:
    """Read a C header from bio-sim's sw/include (bio.h, ws2812.h, fp_q16.h, ...)."""
    inc = paths.biosim_dir() / "sw" / "include"
    p = (inc / name).resolve()
    if p.parent != inc.resolve() or not p.exists():
        return "available: " + ", ".join(sorted(x.name for x in inc.iterdir()))
    return p.read_text()


@mcp.tool()
def rtl_search(pattern: str, max_hits: int = 40) -> str:
    """Grep the unmodified BIO RTL (SystemVerilog) to settle questions the docs don't answer.
    `pattern` is an extended regex, e.g. 'snap' or 'quantum'."""
    rtl = paths.biosim_dir() / "rtl"
    p = subprocess.run(["grep", "-rnE", "--include=*.sv", "--include=*.v", "-e", pattern, str(rtl)],
                       capture_output=True, text=True)
    lines = [ln.replace(str(rtl) + "/", "rtl/") for ln in p.stdout.splitlines()]
    out = lines[:max_hits]
    if len(lines) > max_hits:
        out.append(f"... {len(lines) - max_hits} more hits")
    return "\n".join(out) or "no hits"


@mcp.tool()
def list_drivers() -> list[dict]:
    """Drivers in this workspace, with their last verification verdict if any."""
    out = []
    for d in sorted(DRIVERS.iterdir()):
        if d.is_dir():
            rep = paths.build_root() / d.name / "report.json"
            verdict = json.loads(rep.read_text()).get("verdict") if rep.exists() else None
            out.append({"name": d.name, "files": sorted(x.name for x in d.iterdir()), "last_verdict": verdict})
    return out


@mcp.tool()
def read_driver(name: str) -> dict:
    """Read a driver's SPEC.md, main.c, testbenches and contracts."""
    d = _driver_dir(name)
    if not d.is_dir():
        return {"error": f"no driver {name!r}; see list_drivers"}
    return {f.name: f.read_text() for f in sorted(d.iterdir()) if f.suffix in (".md", ".c", ".jsonc", ".yaml")}


@mcp.tool()
def write_driver(name: str, main_c: str = "", testbench_jsonc: str = "", contract_yaml: str = "",
                 spec_md: str = "") -> str:
    """Create or update a driver. Empty arguments leave that file unchanged."""
    d = _driver_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    written = []
    for fname, body in (("main.c", main_c), ("testbench.jsonc", testbench_jsonc),
                        ("contract.yaml", contract_yaml), ("SPEC.md", spec_md)):
        if body:
            (d / fname).write_text(body)
            written.append(fname)
    if contract_yaml:
        try:
            _contract.load(d / "contract.yaml")
        except Exception as e:  # noqa: BLE001
            return f"wrote {written}, but contract.yaml does not parse: {e}"
    return f"wrote {written} in drivers/{name}"


@mcp.tool()
def write_case(name: str, case: str, testbench_jsonc: str, contract_yaml: str) -> str:
    """Add a named scenario (testbench.<case>.jsonc + contract.<case>.yaml) to a driver."""
    if not NAME_RE.match(case):
        raise ValueError("case name must be lowercase letters, digits, underscores")
    d = _driver_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"testbench.{case}.jsonc").write_text(testbench_jsonc)
    (d / f"contract.{case}.yaml").write_text(contract_yaml)
    return f"wrote case {case!r} in drivers/{name}"


@mcp.tool()
def build_driver(name: str) -> dict:
    """Compile drivers/<name>/main.c for a BIO core: .bin, Xous Rust macro, errata check, size."""
    return _build.build(_driver_dir(name)).summary()


@mcp.tool()
def simulate_driver(name: str, case: str = "", max_events: int = 60) -> dict:
    """Build and run the driver's testbench on the BIO RTL; return raw pin events (no contract check)."""
    d = _driver_dir(name)
    if case and not NAME_RE.match(case):
        raise ValueError("bad case name")
    b = _build.build(d)
    if not b.ok:
        return {"stage_failed": "build", "build": b.summary()}
    s = _sim.run(_sim.load_config(d / (f"testbench.{case}.jsonc" if case else "testbench.jsonc")), b.bin_path, name)
    return s.summary(max_events=max_events)


@mcp.tool()
def verify_driver(name: str) -> dict:
    """Build, simulate on the real BIO RTL, and check contract.yaml. Returns verdict PASS/FAIL with
    each violation (bit, cycle, measured ns, allowed range) and a markdown report path."""
    r = _verify.verify(_driver_dir(name))
    r.get("sim", {}).pop("first_events", None)
    return r


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
