#include "bio.h"

/* DShot600, output snapping on, quantum = 208.3 ns (8 quanta per bit).
 * 1 = 6 quanta high + 2 low (1.25 us high), 0 = 3 quanta high + 5 low (625 ns high). */

#define QPB 8            /* quanta per bit */
#define GAP_QUANTA 12    /* 2.5 us idle-low between frames */

static inline uint32_t dshot_crc(uint32_t value) {
    return (value ^ (value >> 4) ^ (value >> 8)) & 0xFu;
}

int main(void) {
    uint32_t pin = pop_fifo1();
    uint32_t pmask = 1u << (pin & 31u);
    uint32_t value = 0;
    uint32_t have_val = FIFO_EVENT_MASK(1, 1);

    set_event_mask(0);
    set_gpio_mask(pmask);
    set_output_pins(pmask);
    write_gpio_pins(0);

    for (;;) {
        /* drain any newly queued values, keep the latest (never block) */
        while (event_status() & have_val) {
            value = pop_fifo1() & 0xFFFu;
        }

        uint32_t frame = ((value << 4) | dshot_crc(value)) & 0xFFFFu;
        uint32_t sr = frame << 16;   /* MSB goes to bit 31 */

        for (uint32_t i = 0; i < 16; i++) {
            uint32_t pat = (sr & 0x80000000u) ? 0xFCu : 0xE0u;
            sr <<= 1;
            for (uint32_t q = 0; q < QPB; q++) {
                wait_quantum();
                write_gpio_pins(pmask & (0u - ((pat >> 7) & 1u)));
                pat <<= 1;
            }
        }

        for (uint32_t g = 0; g < GAP_QUANTA; g++) {
            wait_quantum();
            write_gpio_pins(0);
        }
    }
    return 0;
}
