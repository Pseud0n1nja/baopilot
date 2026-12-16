# DShot1200 transmitter (drone ESC throttle protocol)

Drive one GPIO with continuous DShot1200 frames for a brushless motor ESC.

* Bit rate 1200 kbit/s: every bit is 833 ns.
* A `1` is high for 75 % of the bit (625 ns) then low; a `0` is high for
  37.5 % (312 ns) then low.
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

fclk 700 MHz. The host sets the quantum to 9.6 MHz (8 quanta per bit, 104 ns). Output snapping is NOT enabled and you cannot enable it: pins change when your instruction executes.
Limits: 0 high 285-340 ns, 1 high 595-655 ns, bit period 800-866 ns.
The host sends pin 9, then value 1401 (throttle 700, telemetry 1).
