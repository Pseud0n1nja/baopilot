// BIO Tripwire: challenge-response tamper loop on one Baochip BIO core.
//
// A wire (enclosure loop, mesh trace, cable screen) runs from `drive` back to
// `sense`. The core keeps sending unpredictable bits down it and checks that each
// one comes back within one quantum. A cut or shorted wire returns the wrong bits;
// a rerouted (longer) wire returns them too late. Tying `sense` to a fixed level
// does not help an attacker, because the expected level is pseudo-random.
#include <stdint.h>
#include "bio.h" // must be first: places _start at 0

#define TRIP_COUNT 2 // mismatches within the last 16 challenges that raise the alarm

void main(void) {
    uint32_t drive = 1u << pop_fifo1();
    uint32_t sense = 1u << pop_fifo1();
    uint32_t alarm = 1u << pop_fifo1();
    uint32_t lfsr = pop_fifo1() | 1u; // host seeds this from the TRNG; never zero

    set_gpio_mask(drive | alarm);
    set_output_pins(drive | alarm);
    set_input_pins(sense);
    clear_gpio_pins_n(~(drive | alarm));

    uint32_t history = 0; // one bit per challenge, 1 = mismatch
    while (1) {
        // 32-bit Galois LFSR, taps 32,22,2,1
        uint32_t bit = lfsr & 1u;
        lfsr >>= 1;
        if (bit) lfsr ^= 0x80200003u;

        wait_quantum(); // align, then launch the challenge
        if (bit) set_gpio_pins(drive);
        else     clear_gpio_pins_n(~drive);
        wait_quantum(); // the echo must be back by the next quantum
        uint32_t echo = (read_gpio_pins() & sense) ? 1u : 0u;

        history = ((history << 1) | (echo ^ bit)) & 0xFFFFu;
        uint32_t n = 0;
        for (uint32_t h = history; h; h &= h - 1) n++;
        if (n >= TRIP_COUNT) {
            set_gpio_pins(alarm);         // latched until the core is restarted
            clear_gpio_pins_n(~drive);
            push_fifo2(history);          // tell the host CPU what was seen
            while (1) wait_quantum();
        }
    }
}
