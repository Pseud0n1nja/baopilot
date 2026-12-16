# BaoPilot

**AI agents write Baochip BIO drivers. The chip's own open RTL checks every pulse.**

BaoPilot is an MCP server and command-line tool for the [Baochip-1x](https://baochip.com) (Dabao board).
A coding agent such as Claude Code writes a program for the chip's BIO I/O cores. BaoPilot compiles it,
runs it on the unmodified BIO RTL, measures every pin edge, and compares the result with a written
timing contract. A failure tells the agent exactly what to fix:

```
frame 0 bit 24: high time 200.1 ns is outside both bit0 (250-550 ns) and bit1 (650-950 ns)
```

No board is needed. Everything here was **tested in the BIO simulator only**, not on a physical Dabao.

Built for the Dabao Open Hardware Hackathon, December 2026.

## Why this chip

Firmware simulators for closed chips run your code on someone's *model* of the part. If the model and
the AI share a wrong assumption, the test passes and the hardware fails. Baochip publishes the RTL the
chip was designed from, so BaoPilot tests against the design itself, and the agent can search that RTL
(`rtl_search`) when the documentation does not answer a question.

## Quick start

Needs Python 3.10+, git, a C++ compiler and Verilator 5 (`brew install verilator lz4`, or your Linux
package manager / the `verilator/verilator` container).

```bash
git clone https://github.com/Pseud0n1nja/baopilot && cd baopilot
make setup     # Python deps, pinned bio-sim checkout, Verilator build of the BIO RTL
make demo      # verify every driver, then prove the checker catches injected bugs
```

Use it from Claude Code: open this folder (the included `.mcp.json` registers the server) and ask, for
example, *"Use baopilot to write and verify a WS2812 driver on GPIO 7."* Other MCP clients can run
`.venv/bin/python -m baopilot mcp` from this folder.

## How it works

```
 spec ──► agent writes main.c + testbench + contract.yaml
              │
              ▼
   build: zig cc ► Baochip's clang2rustasm.py (errata check, .bin, Xous Rust macro)
              ▼
   simulate: bio-sim, Verilator on the unmodified BIO RTL ► every pin edge, by cycle
              ▼
   check: pulse widths, decoded payload, CRC, latency ► PASS, or the exact bit and ns
              │
              └──► back to the agent
```

| MCP tool | Purpose |
|---|---|
| `bio_guide`, `contract_schema`, `bio_header` | How BIO works, where timing goes wrong, exact APIs |
| `rtl_search` | Search the BIO RTL |
| `list_drivers`, `read_driver`, `write_driver`, `write_case` | Manage drivers and test scenarios |
| `build_driver`, `simulate_driver`, `verify_driver` | Build, run on the RTL, check the contract |

## Drivers

| Driver | What it is | Result on the RTL |
|---|---|---|
| [`tripwire`](drivers/tripwire) | Tamper loop. Sends pseudo-random bits down a wire and checks each echo within 71 ns. | Intact wire: no alarm in 300 µs. Cut or short: alarm in 381 cycles (0.54 µs). Reroute: 531 cycles (0.76 µs). |
| [`dshot600`](drivers/dshot600) | Drone motor-controller protocol, with the CRC computed on the BIO core | 158/158 bits in spec, CRC correct |
| [`ws2812_ref`](drivers/ws2812_ref) | Baochip's own WS2812 example, unchanged, used to validate the checker | 691/691 high pulses in spec |

Compiled binaries and Xous `bio_code!` macros for the two new drivers are in [`dist/`](dist).

Tripwire needs a wire that reacts to the program, so BaoPilot adds a closed-loop wire model on top of
bio-sim's lock-step mode. The wire can be cut, shorted or rerouted at a chosen cycle.

### Something the checker found

With output snapping off, Baochip's WS2812 example produces a 200 ns first pulse on each LED after the
first, below the datasheet's 250 ns minimum, because loop overhead eats into the pulse. Turning on
`snap_outputs` fixes it. The stock bio-sim config for that example does not enable it. This is easy to
miss by reading the code, and it is now in the guide the agent reads.

## Does the checker catch real bugs?

`make test` injects 8 bugs into working drivers and requires each to be reported for the right reason:
missing output snapping (two drivers), wrong CRC, a short pulse, a blocking FIFO read, an alarm that
never trips, an alarm that does not latch, and an echo sampled too late. All 8 are caught.

## Eval: AI-written drivers

Six driver tasks, two Claude models, December 16, 2026. Each agent wrote all six programs before any
was scored, then could use the RTL report to fix failures, up to four attempts per task.

| Model | Reference material | First attempt | With RTL feedback |
|---|---|---|---|
| Claude Sonnet 5.5 | BaoPilot guide + `bio.h` | 6/6 | 6/6 |
| Claude Sonnet 5.5 | `bio.h` only | 5/6 | 6/6 |
| Claude Haiku 5.5 | BaoPilot guide + `bio.h` | 4/6 | 6/6 |
| Claude Haiku 5.5 | `bio.h` only | 3/6 | 6/6 |
| **Total** | | **18/24** | **24/24** |

What went wrong in the six failures, all of which compiled:

- **Pulses too short** (3): work between the timer tick and the pin write ate into the pulse. Sonnet's
  DShot1200 sent 265 ns where the limit is 285 ns.
- **Perfect timing, wrong data** (2): Haiku polled the wrong FIFO event, so it only ever sent throttle 0.
- **Missed attack** (1): Haiku's tamper loop caught a cut and a short but not a reroute. That took all four attempts.

Read this as a demonstration, not a benchmark. There is one run per row, the agents fixed code against the
same tests that scored them, and the `bio.h`-only rows were added after the first Sonnet run scored 6/6.
While Haiku's first attempts were being scored, a git operation of ours interrupted the harness; its three
remaining first-attempt files, unchanged, were scored right after. Every program and report is in
[`evals/results`](evals/results), and [`evals/attempt.py`](evals/attempt.py) reruns the eval with any agent.

## Limits

- Simulator only. RTL simulation covers logic and cycle timing, not analog effects, pad delays or noise.
- It covers the BIO block, not the main CPU, Xous or the crypto engine.
- A contract is only as good as the spec behind it. A pass means "meets this contract".
- The contract format handles pulse-width protocols and timing assertions. Manchester, I2C and other
  multi-wire protocols are not supported yet.
- Tripwire's wire is an ideal digital delay, accurate to 4 cycles. It will not notice a reroute that adds
  less delay than the echo window leaves. Its LFSR is predictable to someone who records enough bits, so a
  product should use TRNG or cipher output. Erasing keys on alarm is left to the host.

## Next

Run the drivers on a physical Dabao and compare captured edges with the RTL's. Add multi-wire
protocols. Extend the same loop to the full chip with Baochip's `vex-sim`.

## Prior art and credits

- [bio-sim](https://github.com/baochip/bio-sim) by Baochip does the RTL simulation. BaoPilot builds on it
  and fetches it at a pinned revision. `drivers/ws2812_ref/main.c` is copied from it (Apache-2.0).
- [bio-mirror](https://github.com/x0rc1ph3r/bio-mirror) checks BIO timing for regressions, without an AI loop.
- [Wokwi](https://docs.wokwi.com/wokwi-ci/mcp-support), [Chiprun](https://github.com/GetMystAdmin/chiprun)
  and others give agents simulators for closed chips over MCP. BaoPilot's difference is the real RTL.

AI use: Claude Code wrote the code, tests and documentation under human direction. Claude models are
also the subjects of the eval.

License: [Apache-2.0](LICENSE).
