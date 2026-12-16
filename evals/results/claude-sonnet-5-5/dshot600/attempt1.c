#include "bio.h"

int main(void) {
    set_event_mask(0);
    uint32_t pin = pop_fifo1();
    uint32_t m = 1u << pin;
    uint32_t nm = ~m;
    set_gpio_mask(m);
    set_output_pins(m);
    clear_gpio_pins_n(nm);
    uint32_t val = pop_fifo1();
    for (;;) {
        while (event_status() & FIFO_EVENT_MASK(1, 0)) val = pop_fifo1();
        uint32_t v = val & 0xFFF;
        uint32_t f = (v << 4) | ((v ^ (v >> 4) ^ (v >> 8)) & 0xF);
        for (int k = 15; k >= 0; k--) {
            uint32_t hq = ((f >> k) & 1) ? 6 : 3;
            wait_quantum();
            set_gpio_pins(m);
            for (uint32_t i = 1; i < hq; i++) wait_quantum();
            wait_quantum();
            clear_gpio_pins_n(nm);
            for (uint32_t i = 0; i < 7 - hq; i++) wait_quantum();
        }
        for (int i = 0; i < 12; i++) wait_quantum();
    }
}
