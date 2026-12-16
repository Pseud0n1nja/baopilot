#include "bio.h"

// SK6812 RGBW at quantum 6.67 MHz (150 ns). Every bit is 8 quanta (1.2 us).
// 0: high 2 quanta (300 ns), low 6 quanta (900 ns).
// 1: high 4 quanta (600 ns), low 4 quanta (600 ns).

static inline __attribute__((always_inline)) void wq(uint32_t n) {
    while (n--) {
        wait_quantum();
    }
}

void main(void) {
    uint32_t pin = pop_fifo1();
    uint32_t bit = 1u << pin;

    set_gpio_mask(bit);
    set_output_pins(bit);
    clear_gpio_pins_n(~bit);

    uint32_t w = pop_fifo1();

    // align to a quantum boundary before the first edge
    wait_quantum();

    for (;;) {
        for (int i = 31; i >= 0; i--) {
            uint32_t one = (w >> i) & 1;
            set_gpio_pins(bit);
            if (one) {
                wq(4);
                clear_gpio_pins_n(~bit);
                wq(3);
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
