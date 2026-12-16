#include "bio.h"

#define AVAIL1() (event_status() & FIFO_EVENT_MASK(1, 0))

static inline void waitn(int n) { while (n-- > 0) wait_quantum(); }

void main(void) {
    uint32_t pin = pop_fifo1();
    uint32_t m = 1u << pin;
    set_gpio_mask(m);
    set_output_pins(m);
    write_gpio_pins(0);
    uint32_t value = pop_fifo1() & 0xFFF;
    while (1) {
        if (AVAIL1()) value = pop_fifo1() & 0xFFF;
        uint32_t crc = (value ^ (value >> 4) ^ (value >> 8)) & 0xF;
        uint32_t frame = (value << 4) | crc;
        for (int i = 15; i >= 0; i--) {
            int hi = ((frame >> i) & 1) ? 6 : 3;
            wait_quantum();
            write_gpio_pins(m);
            waitn(hi);
            write_gpio_pins(0);
            waitn(7 - hi);
        }
        waitn(21);
    }
}
