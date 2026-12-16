#include "bio.h"

/* BIO tripwire.
 * Challenge period = 6 quanta (426 ns). Each quantum does one small step so the
 * work always fits inside one 71 ns quantum:
 *   Q0: drive challenge bit (plus latched alarm level)
 *   Q1: sample sense pin (echo of Q0 drive should be visible within 1 quantum)
 *   Q2: update 16-challenge mismatch history
 *   Q3: latch alarm when >= 2 mismatches in last 16, push history once
 *   Q4: advance xorshift PRNG
 *   Q5: prepare next drive word
 */

int main(void) {
    uint32_t dpin = pop_fifo1();
    uint32_t spin = pop_fifo1();
    uint32_t apin = pop_fifo1();
    uint32_t seed = pop_fifo1();

    uint32_t dmask = 1u << (dpin & 31u);
    uint32_t smask = 1u << (spin & 31u);
    uint32_t amask = 1u << (apin & 31u);

    uint32_t rng = seed | 1u;   /* xorshift must not be zero */
    uint32_t hist = 0;          /* bit 0 = newest mismatch, bit 15 = 16th newest */
    uint32_t cnt = 0;           /* mismatches in hist bits 0..15 */
    uint32_t latched = 0;
    uint32_t b = 0;             /* bit currently driven */
    uint32_t bn = 0;            /* next challenge bit */
    uint32_t m = 0;             /* mismatch flag for this challenge */
    uint32_t wv = 0;            /* pin word to write at Q0 */

    set_gpio_mask(dmask | amask);
    set_output_pins(dmask | amask);
    set_input_pins(smask);
    write_gpio_pins(0);

    for (;;) {
        /* Q0: drive */
        wait_quantum();
        write_gpio_pins(wv);

        /* Q1: sample sense, compare with the bit driven at Q0 */
        wait_quantum();
        {
            uint32_t s = (read_gpio_pins() & smask) ? 1u : 0u;
            m = s ^ b;
        }

        /* Q2: history update */
        wait_quantum();
        {
            uint32_t out = (hist >> 15) & 1u;
            hist = (hist << 1) | m;
            cnt = cnt + m - out;
        }

        /* Q3: latch alarm and report history once */
        wait_quantum();
        if (cnt >= 2u && latched == 0u) {
            latched = 1u;
            push_fifo2(hist & 0xFFFFu);
        }

        /* Q4: next random bit */
        wait_quantum();
        rng ^= rng << 13;
        rng ^= rng >> 17;
        rng ^= rng << 5;
        bn = rng & 1u;

        /* Q5: prepare next drive word */
        wait_quantum();
        b = bn;
        wv = (dmask & (0u - b)) | (amask & (0u - latched));
    }
    return 0;
}
