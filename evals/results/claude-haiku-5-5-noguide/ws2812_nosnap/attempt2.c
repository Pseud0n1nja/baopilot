#include "bio.h"

// WS2812 at quantum 6.67 MHz (150 ns). Every bit is 8 quanta (1.2 us).
// 0: high 2 quanta (300 ns), low 6 quanta (900 ns).
// 1: high 5 quanta (750 ns), low 3 quanta (450 ns).
// No output snapping: edges land on the instruction that changes the pin,
// which is just after each quantum boundary.

static inline __attribute__((always_inline)) void wq(uint32_t n) {
    while (n--) {
        wait_quantum();
    }
}

void main(void) {
    uint32_t pin = pop_fifo1();
    uint32_t bit = 1u << pin;

    clear_gpio_pins_n(~bit);
    set_gpio_mask(bit);
    set_output_pins(bit);

    uint32_t w = pop_fifo1();

    // align to a quantum boundary before the first edge, and give the
    // output stage a full quantum to settle low
    wait_quantum();
    wait_quantum();

    for (;;) {
        for (int i = 23; i >= 0; i--) {
            uint32_t one = (w >> i) & 1;
            set_gpio_pins(bit);
            if (one) {
                wq(5);
                clear_gpio_pins_n(~bit);
                wq(2);
            } else {
                wq(2);
                clear_gpio_pins_n(~bit);
                wq(5);
            }
            // last bit of a word: fetch the next word during its low time
            // (no stall when already queued), then finish the final quantum
            if (i == 0) {
                w = pop_fifo1();
            }
            wait_quantum();
        }
    }
}
