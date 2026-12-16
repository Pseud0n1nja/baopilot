#include "bio.h"

// Tamper loop. One challenge per quantum (71 ns, 50 cycles).
// Each quantum: sample the sense pin (echo of the bit driven one quantum ago),
// compare with that bit, update a 16-entry mismatch history, drive a new
// pseudo-random bit, and latch the alarm after 2 mismatches in 16.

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
    uint32_t prev = 0;     // bit driven in the previous quantum
    uint32_t hist = 0;     // mismatch history, newest in bit 0
    uint32_t count = 0;    // number of mismatches in hist
    uint32_t alarmed = 0;

    // align to a quantum boundary before the first challenge
    wait_quantum();

    for (;;) {
        // sample first: the echo of the bit driven one quantum ago has arrived
        uint32_t sample = (read_gpio_pins() >> sense_pin) & 1;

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

        // check and update history (constant time to fit inside one quantum)
        uint32_t mis = sample ^ prev;
        uint32_t old = (hist >> 15) & 1;
        hist = ((hist << 1) | mis) & 0xFFFF;
        count = count + mis - old;
        prev = bit;

        if (!alarmed && count >= 2) {
            set_gpio_pins(a);      // raised and never cleared
            push_fifo2(hist);      // report mismatch history once
            alarmed = 1;
        }

        wait_quantum();
    }
}
