#include "bio.h"

// Tamper loop. One challenge per quantum (71 ns, 50 cycles).
// Each quantum: sample the sense pin (echo of the bit driven one quantum ago),
// compare with that bit, shift the mismatch history, drive a new
// pseudo-random bit (xorshift32), and latch the alarm when a mismatch falls
// within 16 challenges of an earlier one (2 mismatches in the last 16).
// The per-quantum body is written in assembly so it fits inside one quantum
// (50 cycles); compiled C at -O0 is too slow for a 1-quantum challenge period.

void main(void) {
    uint32_t drive_pin = pop_fifo1();
    uint32_t sense_pin = pop_fifo1();
    uint32_t alarm_pin = pop_fifo1();
    uint32_t seed = pop_fifo1();

    uint32_t d = 1u << drive_pin;
    uint32_t s = 1u << sense_pin;
    uint32_t a = 1u << alarm_pin;

    set_gpio_mask(d | s | a);
    set_output_pins(d | a);
    set_input_pins(s);
    clear_gpio_pins_n(~(d | a));

    uint32_t x = seed ? seed : 0x9E3779B9u;
    uint32_t prev = 0;     // bit driven in the previous quantum
    uint32_t hist = 0;     // mismatch history (16 bits), newest in bit 0
    uint32_t alarmed = 0;
    uint32_t dn = ~d;

    // align to a quantum boundary before the first challenge
    wait_quantum();

    __asm__ volatile (
        "1:\n"
        "mv t0, x21\n"              // read pin levels
        "and t0, t0, %[s]\n"        // isolate sense pin
        "snez t0, t0\n"             // t0 = sample (0/1)
        "slli t1, %[x], 13\n"       // xorshift32 step
        "xor %[x], %[x], t1\n"
        "srli t1, %[x], 17\n"
        "xor %[x], %[x], t1\n"
        "slli t1, %[x], 5\n"
        "xor %[x], %[x], t1\n"
        "andi t1, %[x], 1\n"        // t1 = challenge bit
        "beqz t1, 2f\n"
        "mv x22, %[d]\n"            // drive high
        "j 3f\n"
        "2:\n"
        "mv x23, %[dn]\n"           // drive low
        "3:\n"
        "xor t0, t0, %[prev]\n"     // t0 = mismatch (sample vs previous bit)
        "mv %[prev], t1\n"          // prev = bit just driven
        "li t2, 0\n"                // t2 = trip flag
        "beqz t0, 4f\n"
        "slli t1, %[hist], 17\n"    // low 15 bits of history
        "srli t1, t1, 17\n"
        "beqz t1, 4f\n"             // no mismatch among previous 15
        "bnez %[alm], 4f\n"         // already alarmed
        "li t2, 1\n"
        "li %[alm], 1\n"
        "mv x22, %[a]\n"            // raise alarm, never cleared
        "4:\n"
        "slli %[hist], %[hist], 1\n"
        "or %[hist], %[hist], t0\n"
        "slli t1, %[hist], 16\n"    // keep 16 bits of history
        "srli %[hist], t1, 16\n"
        "beqz t2, 5f\n"
        "mv x18, %[hist]\n"         // report history once, at trip
        "5:\n"
        "mv x20, zero\n"            // wait one quantum
        "j 1b\n"
        : [x] "+r" (x), [prev] "+r" (prev), [hist] "+r" (hist), [alm] "+r" (alarmed)
        : [d] "r" (d), [dn] "r" (dn), [s] "r" (s), [a] "r" (a)
        : "t0", "t1", "t2", "memory"
    );

    for (;;) {
    }
}
