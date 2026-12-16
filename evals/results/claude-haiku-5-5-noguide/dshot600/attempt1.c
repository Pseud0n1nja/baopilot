#include "bio.h"

// DShot600 at quantum 4.8 MHz (208.3 ns): 8 quanta per bit (1.667 us).
// 1: high 6 quanta (1.25 us), low 2 quanta.
// 0: high 3 quanta (625 ns), low 5 quanta.
#define BIT_Q 8
#define HI_ONE 6
#define HI_ZERO 3
#define GAP_Q 12 // 2.5 us idle between frames (>= 2 us)

static inline __attribute__((always_inline)) void wq(uint32_t n) {
    while (n--) {
        wait_quantum();
    }
}

static inline __attribute__((always_inline)) uint32_t make_frame(uint32_t value) {
    uint32_t crc = (value ^ (value >> 4) ^ (value >> 8)) & 0xF;
    return ((value & 0xFFF) << 4) | crc;
}

void main(void) {
    uint32_t pin = pop_fifo1();
    uint32_t bit = 1u << pin;

    set_gpio_mask(bit);
    set_output_pins(bit);
    clear_gpio_pins_n(~bit);

    uint32_t value = 0;
    uint32_t frame = make_frame(value);

    // align to a quantum boundary before the first edge
    wait_quantum();

    for (;;) {
        for (int i = 15; i >= 0; i--) {
            if ((frame >> i) & 1) {
                set_gpio_pins(bit);
                wq(HI_ONE);
                clear_gpio_pins_n(~bit);
                wq(BIT_Q - HI_ONE);
            } else {
                set_gpio_pins(bit);
                wq(HI_ZERO);
                clear_gpio_pins_n(~bit);
                wq(BIT_Q - HI_ZERO);
            }
        }

        // idle gap: do the FIFO check and frame update here, not on the edge path
        wq(GAP_Q - 1);
        if (event_status() & FIFO_EVENT_MASK(1, 0)) {
            value = pop_fifo1() & 0xFFF;
            frame = make_frame(value);
        }
        wait_quantum();
    }
}
