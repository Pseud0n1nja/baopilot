#include "bio.h"

#define AVAIL1() (event_status() & FIFO_EVENT_MASK(1, 0))

static inline void waitn(int n) { while (n-- > 0) wait_quantum(); }

void main(void) {
    uint32_t pin = pop_fifo1();
    uint32_t m = 1u << pin;
    set_gpio_mask(m);
    set_output_pins(m);
    write_gpio_pins(0);
    uint32_t word = 0;
    int have = 0;
    while (1) {
        if (!have) {
            while (!AVAIL1()) wait_quantum();
            word = pop_fifo1();
            wait_quantum();
        }
        for (int i = 24 - 1; i >= 0; i--) {
            int hi = ((word >> i) & 1) ? 5 : 2;
            write_gpio_pins(m);
            waitn(hi);
            write_gpio_pins(0);
            waitn(8 - hi - 1);
            if (i == 0) {
                if (AVAIL1()) { word = pop_fifo1(); have = 1; }
                else have = 0;
            }
            wait_quantum();
        }
    }
}
