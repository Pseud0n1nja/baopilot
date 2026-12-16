# BIO Tripwire: tamper loop

Send pseudo-random bits down a wire from a drive pin and check that each echo
reaches the sense pin within one 71 ns quantum. Raise and latch an alarm pin, and
push the mismatch history to FIFO 2, after 2 mismatches in the last 16 challenges.

Host words on FIFO 1: drive pin, sense pin, alarm pin, 32-bit seed (from the TRNG).

| Case | Required behaviour |
|---|---|
| intact | no alarm for 300 us |
| cut, short, reroute | no alarm before the fault, alarm within 10 us, stays latched |

Limits: the wire is an ideal digital model with a delay, not an analog one. The
echo window is about 71 ns, so a reroute that adds less delay than the remaining
margin is not detected. An LFSR is predictable to someone who records enough bits;
a production version should use TRNG or cipher output. Erasing keys on alarm is
host-side work and is not implemented here.
