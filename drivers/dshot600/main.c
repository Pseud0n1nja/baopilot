// DShot600 transmitter for one Baochip BIO core.
// Quantum = 1/8 bit (208.3 ns). '1' = 6 quanta high + 2 low, '0' = 3 high + 5 low.
#include <stdint.h>
#include "bio.h" // must be first: places _start at 0

static inline __attribute__((always_inline)) uint32_t dshot_frame(uint32_t value) {
    value &= 0xFFF;
    uint32_t crc = (value ^ (value >> 4) ^ (value >> 8)) & 0xF;
    return (value << 4) | crc;
}

void main(void) {
    set_event_mask(0);                           // poll events without blocking
    const uint32_t have_data = FIFO_EVENT_MASK(1, 0);

    uint32_t pin = pop_fifo1();                  // blocks once, at start
    uint32_t mask = 1u << pin;
    uint32_t antimask = ~mask;
    set_gpio_mask(mask);
    set_output_pins(mask);
    clear_gpio_pins_n(antimask);

    uint32_t frame = dshot_frame(0);             // throttle 0 until the host speaks
    wait_quantum();

    while (1) {
        // latest value wins; never block between frames
        while (event_status() & have_data) {
            frame = dshot_frame(pop_fifo1());
        }
        uint32_t f = frame;
        for (uint32_t bit = 0; bit < 16; bit++) {
            set_gpio_pins(mask);
            if (f & 0x8000) {
                wait_quantum(); wait_quantum(); wait_quantum();
                wait_quantum(); wait_quantum(); wait_quantum();
                clear_gpio_pins_n(antimask);
                wait_quantum(); wait_quantum();
            } else {
                wait_quantum(); wait_quantum(); wait_quantum();
                clear_gpio_pins_n(antimask);
                wait_quantum(); wait_quantum(); wait_quantum();
                wait_quantum(); wait_quantum();
            }
            f <<= 1;
        }
        // inter-frame gap: 12 quanta = 2.5 us of idle low
        for (uint32_t i = 0; i < 12; i++) {
            wait_quantum();
        }
    }
}
