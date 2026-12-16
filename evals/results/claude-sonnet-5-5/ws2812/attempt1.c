#include "bio.h"

int main(void) {
    uint32_t pin = pop_fifo1();
    uint32_t m = 1u << pin;
    uint32_t nm = ~m;
    set_gpio_mask(m);
    set_output_pins(m);
    clear_gpio_pins_n(nm);
    for (;;) {
        uint32_t w = pop_fifo1();
        for (int k = 24 - 1; k >= 0; k--) {
            uint32_t hq = ((w >> k) & 1) ? 5 : 2;
            wait_quantum();
            set_gpio_pins(m);
            for (uint32_t i = 1; i < hq; i++) wait_quantum();
            wait_quantum();
            clear_gpio_pins_n(nm);
            for (uint32_t i = 0; i < 7 - hq; i++) wait_quantum();
        }
    }
}
