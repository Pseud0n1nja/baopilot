#include "bio.h"

/* WS2812, no output snapping, quantum = 150 ns (8 quanta per bit, 1200 ns period).
 * 0 = 2 quanta high (300 ns) + 6 low (900 ns)
 * 1 = 5 quanta high (750 ns) + 3 low (450 ns)
 * Every quantum edge is taken with the pin write as the first instruction after
 * wait_quantum(), so pulse widths are exact multiples of the quantum. */

int main(void) {
    uint32_t pin = pop_fifo1();
    uint32_t pmask = 1u << (pin & 31u);

    set_gpio_mask(pmask);
    set_output_pins(pmask);
    write_gpio_pins(0);

    for (;;) {
        uint32_t w = pop_fifo1();   /* blocks only when idle */
        for (uint32_t i = 0; i < 24; i++) {
            uint32_t pat = (w & 0x800000u) ? 0xF8u : 0xC0u;
            w <<= 1;
            for (uint32_t q = 0; q < 8; q++) {
                wait_quantum();
                write_gpio_pins(pmask & (0u - ((pat >> 7) & 1u)));
                pat <<= 1;
            }
        }
    }
    return 0;
}
