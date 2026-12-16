#include "bio.h"

// DShot1200 at quantum 9.6 MHz (104 ns): 8 quanta per bit (833 ns).
// 1: high 6 quanta (625 ns), low 2 quanta.
// 0: high 3 quanta (312 ns), low 5 quanta.
#define BIT_Q 8
#define HI_ONE 6
#define HI_ZERO 3
#define GAP_Q 24 // 2.5 us idle between frames (>= 2 us)

static inline __attribute__((always_inline)) void wq(uint32_t n) {
    while (n--) {
        wait_quantum();
    }
}

static inline __attribute__((always_inline)) uint32_t make_frame(uint32_t value) {
    uint32_t crc = (value ^ (value >> 4) ^ (value >> 8)) & 0xF;
    return ((value & 0xFFF) << 4) | crc;
}

static inline __attribute__((always_inline)) uint32_t hi_of(uint32_t frame, uint32_t i) {
    return ((frame >> i) & 1) ? HI_ONE : HI_ZERO;
}

void main(void) {
    uint32_t pin = pop_fifo1();
    uint32_t bit = 1u << pin;

    clear_gpio_pins_n(~bit);
    set_gpio_mask(bit);
    set_output_pins(bit);

    uint32_t value = 0;
    uint32_t frame = make_frame(value);

    // align to a quantum boundary before the first edge
    wait_quantum();

    // high time of the bit about to be sent; decided before the previous
    // low segment ends so the rising edge follows a wait with no extra work
    uint32_t hi = hi_of(frame, 15);

    for (;;) {
        for (int i = 15; i >= 0; i--) {
            set_gpio_pins(bit);
            wq(hi);
            clear_gpio_pins_n(~bit);
            uint32_t lo = BIT_Q - hi;
            hi = (i > 0) ? hi_of(frame, i - 1) : HI_ZERO;
            wq(lo);
        }

        // idle gap: FIFO check and frame update happen here
        wq(GAP_Q - 1);
        if (event_status() & FIFO_EVENT_MASK(1, 0)) {
            value = pop_fifo1() & 0xFFF;
            frame = make_frame(value);
        }
        hi = hi_of(frame, 15);
        wait_quantum();
    }
}
