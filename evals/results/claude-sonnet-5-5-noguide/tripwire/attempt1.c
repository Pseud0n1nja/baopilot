#include "bio.h"

void main(void) {
    uint32_t dpin = pop_fifo1();
    uint32_t spin = pop_fifo1();
    uint32_t apin = pop_fifo1();
    uint32_t x = pop_fifo1();
    if (x == 0) x = 0x1234567u;
    uint32_t d = 1u << dpin, s = 1u << spin, a = 1u << apin;
    set_gpio_mask(d | a);
    set_output_pins(d | a);
    set_input_pins(s);
    write_gpio_pins(0);
    uint32_t hist = 0, prev = 0;
    while (1) {
        wait_quantum();
        uint32_t sense = (read_gpio_pins() & s) ? 1 : 0;
        hist = ((hist << 1) | (sense != prev)) & 0xFFFF;
        uint32_t v = hist, c = 0;
        while (v) { v &= v - 1; c++; }
        if (c >= 2) {
            write_gpio_pins(a | (prev ? d : 0));
            push_fifo2(hist);
            while (1) wait_quantum();
        }
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        prev = (x >> 7) & 1;
        write_gpio_pins(prev ? d : 0);
    }
}
