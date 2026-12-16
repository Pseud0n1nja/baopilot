# DShot600 transmitter (drone ESC throttle protocol)

Drive one GPIO with continuous DShot600 frames for a brushless motor ESC.

* Bit rate 600 kbit/s: every bit is 1.667 us.
* A `1` is high for 75 % of the bit (1.25 us) then low; a `0` is high for
  37.5 % (0.625 us) then low.
* Frame = 16 bits, MSB first: 11-bit throttle, 1 telemetry-request bit, 4-bit CRC
  where `value = throttle << 1 | telemetry` and
  `crc = (value ^ (value >> 4) ^ (value >> 8)) & 0xF`.
* Frames repeat continuously with an idle-low gap of at least 2 us between them
  (ESCs disarm if frames stop).

Host interface (FIFO 1):
1. first word: GPIO number to drive
2. then any number of 12-bit `value` words (throttle << 1 | telemetry). The
   driver computes the CRC. It keeps re-sending the latest value until a new one
   arrives; it must never block waiting for the FIFO between frames.

Testbench: fclk 700 MHz (Dabao default), quantum 4.8 MHz (= 8 quanta per bit,
208.3 ns), output snapping on. Host sends pin 3, then throttle 1046 (value 2092),
so steady-state frames must be 0x82C6.
