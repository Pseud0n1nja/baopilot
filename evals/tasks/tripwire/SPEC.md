# BIO Tripwire: tamper loop

Send pseudo-random bits down a wire from a drive pin and check that each echo
reaches the sense pin within one 71 ns quantum. Raise and latch an alarm pin, and
push the mismatch history to FIFO 2, after 2 mismatches in the last 16 challenges.

Host words on FIFO 1: drive pin, sense pin, alarm pin, 32-bit seed (from the TRNG).

| Case | Required behaviour |
|---|---|
| intact | no alarm for 300 us |
| cut, short, reroute | no alarm before the fault, alarm within 10 us, stays latched |

fclk 700 MHz, quantum 14 MHz (50 cycles, 71 ns), no output snapping. The wire delays the echo
by about 10 cycles when intact and 120 cycles when rerouted. A cut reads 0, a short reads 1.
At least 50 drive-pin edges are required in the first 100 us. Sensing and driving are on one core.
