#include "bio.h"

int main(void) {
    uint32_t d = pop_fifo1();
    uint32_t s = pop_fifo1();
    uint32_t a = pop_fifo1();
    uint32_t x = pop_fifo1();
    if (x == 0) x = 0xDEADBEEFu;
    uint32_t dm = 1u << d;
    uint32_t am = 1u << a;
    set_gpio_mask(0xFFFFFFFFu);
    set_output_pins(dm | am);
    set_input_pins(1u << s);
    clear_gpio_pins_n(~(dm | am));
    uint32_t hist = 0;
    uint32_t latched = 0;
    uint32_t b = 0;
    for (;;) {
        uint32_t setm = b ? dm : 0;
        uint32_t clrn = b ? 0xFFFFFFFFu : ~dm;
        wait_quantum();
        set_gpio_pins(setm);
        clear_gpio_pins_n(clrn);
        wait_quantum();
        uint32_t r = read_gpio_pins();
        uint32_t got = (r >> s) & 1;
        uint32_t mis = got ^ b;
        hist = ((hist << 1) | mis) & 0xFFFF;
        if (!latched && (hist & (hist - 1))) {
            latched = 1;
            set_gpio_pins(am);
            push_fifo2(hist);
        }
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        b = (x >> 3) & 1;
    }
}
