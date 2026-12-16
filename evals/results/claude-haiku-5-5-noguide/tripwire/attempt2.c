#include "bio.h"

// Tamper loop. One challenge per quantum (71 ns, 50 cycles).
// Each quantum: sample the sense pin (echo of the bit driven one quantum ago),
// compare with that bit, shift the mismatch history, drive a new
// pseudo-random bit, and latch the alarm when a mismatch falls within
// 16 challenges of an earlier one (2 mismatches in the last 16).
// The body is kept short so that it fits inside one quantum.

void main(void) {
    uint32_t drive_pin = pop_fifo1();
    uint32_t sense_pin = pop_fifo1();
    uint32_t alarm_pin = pop_fifo1();
    uint32_t seed = pop_fifo1();

    uint32_t d = 1u << drive_pin;
    uint32_t s = 1u << sense_pin;
    uint32_t a = 1u << alarm_pin;

    set_gpio_mask(d | s | a);
    set_output_pins(d | a);
    set_input_pins(s);
    clear_gpio_pins_n(~(d | a));

    uint32_t x = seed ? seed : 0x9E3779B9u;
    uint32_t prev = 0;   // bit driven in the previous quantum
    uint32_t hist = 0;   // mismatch history, newest in bit 0
    uint32_t alarmed = 0;

    // align to a quantum boundary before the first challenge
    wait_quantum();

    for (;;) {
        // sample first: the echo of the bit driven one quantum ago has arrived
        uint32_t sample = (read_gpio_pins() & s) ? 1u : 0u;

        // xorshift32 for the next challenge bit
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        uint32_t bit = x & 1;
        if (bit) {
            set_gpio_pins(d);
        } else {
            clear_gpio_pins_n(~d);
        }

        uint32_t mis = sample ^ prev;
        // a mismatch with another one among the previous 15 challenges
        uint32_t trip = mis & (hist != 0) & !alarmed;
        hist = ((hist << 1) | mis) & 0xFFFF;
        prev = bit;

        if (trip) {
            set_gpio_pins(a);      // raised and never cleared
            push_fifo2(hist);      // report mismatch history once
            alarmed = 1;
        }

        wait_quantum();
    }
}
