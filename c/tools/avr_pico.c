/* The Pico profile on an 8-bit chip: does it fit, how long does it take, and are the packets
 * the same as the Python reference makes them?
 *
 * Builds the example device (examples/pico_freezer.c) twice and runs it in the simulator simavr:
 *
 *     make avr-pico           (needs gcc-avr, avr-libc and simavr)
 *
 * 1. With -DAVR_PICO_FIRMWARE, for an ATmega328P (the chip of an Arduino Uno: 32 kB of program
 *    memory, 2 kB of RAM, 16 MHz): the firmware as it would be flashed, with packets over the
 *    serial port and the boot counter in EEPROM. Its size is the number in docs/pico.md.
 * 2. Without it, for an ATmega1284P (the same 8-bit core with more memory, because the test
 *    packets do not fit in 2 kB of RAM next to the device): the device gets the opening packet
 *    and the requests that python/volmandaat/pico.py made (tests/vectors.h, PICO_FREEZER) and must
 *    answer each with exactly the bytes the Python model of the device answers. Time is read
 *    from Timer1 (4 microseconds per tick at 16 MHz), the stack by painting the free memory and
 *    looking how far the paint was scraped off.
 * Originated by Stijn Mollemans. Apache-2.0. */
#include <avr/io.h>
#include <avr/interrupt.h>
#include <avr/eeprom.h>
#include <avr/sleep.h>
#include <string.h>

#define PICO_FREEZER_FIRMWARE
#include "../examples/pico_freezer.c"

static freezer dev;
static uint8_t in[AXL_PICO_MAX + AXL_PICO_OVERHEAD], out[AXL_PICO_MAX + AXL_PICO_OVERHEAD];

#ifdef AVR_PICO_FIRMWARE
/* ---- the firmware as it would be flashed ----------------------------------------------- */

/* EEPROM: key label at 0, key at 8, the boot counter twice from 40 (each copy with its
 * complement), so that a power cut during the write leaves one good copy. The counter lives
 * next to the key on purpose: what erases one erases the other. */
#define EE_KID ((void *)0)
#define EE_KEY ((void *)8)
#define EE_BOOT 40

static int next_boot(uint32_t *boot)
{
    uint32_t c[2][2], last = 0, check[2];
    uint8_t good[2], use;
    eeprom_read_block(c, (void *)EE_BOOT, sizeof c);
    good[0] = c[0][0] == ~c[0][1];
    good[1] = c[1][0] == ~c[1][1];
    if (!good[0] && !good[1]) return -1;             /* never paired, or both copies lost: pair again */
    if (good[0]) last = c[0][0];
    if (good[1] && c[1][0] >= last) last = c[1][0];
    if (last == 0xFFFFFFFFul) return -1;             /* used up: pair again */
    use = (uint8_t)((good[0] && c[0][0] == last) ? 1 : 0); /* overwrite the copy that is not the newest */
    c[use][0] = last + 1;
    c[use][1] = ~(last + 1);
    eeprom_update_block(c[use], (void *)(EE_BOOT + 8 * use), 8);
    eeprom_read_block(check, (void *)(EE_BOOT + 8 * use), 8);
    if (check[0] != last + 1 || check[1] != ~(last + 1)) return -1;
    *boot = last + 1;
    return 0;
}

static uint8_t rx(void) { while (!(UCSR0A & (1 << RXC0))) {} return UDR0; }
static void tx(uint8_t b) { while (!(UCSR0A & (1 << UDRE0))) {} UDR0 = b; }

int main(void)
{
    uint8_t kid[AXL_PICO_KID], key[AXL_PICO_KEY];
    uint32_t boot;
    size_t n, i;
    UBRR0 = 103; /* 9600 baud at 16 MHz */
    UCSR0B = (1 << RXEN0) | (1 << TXEN0);
    eeprom_read_block(kid, EE_KID, sizeof kid);
    eeprom_read_block(key, EE_KEY, sizeof key);
    if (next_boot(&boot) || freezer_start(&dev, kid, key, boot)) for (;;) sleep_cpu(); /* not paired */
    axl_wipe(key, sizeof key);
    for (;;) {
        /* one length byte, then the packet (a real line also wants a checksum and a timeout) */
        n = rx();
        if (n > sizeof in) continue;
        for (i = 0; i < n; i++) in[i] = rx();
        freezer_handle(&dev, in, n, out, sizeof out, &n);
        if (!n) continue;
        tx((uint8_t)n);
        for (i = 0; i < n; i++) tx(out[i]);
    }
}

#else
/* ---- the same device, measured against the Python reference ----------------------------- */
#include <stdio.h>
#include <avr/pgmspace.h>
#include "../tests/vectors.h"

static volatile uint32_t overflows;
ISR(TIMER1_OVF_vect) { overflows++; }

static uint32_t ticks(void)
{
    uint32_t o;
    uint16_t t;
    cli();
    o = overflows;
    t = TCNT1;
    if ((TIFR1 & 1) && t < 32768) o++; /* an overflow that has not been counted yet */
    sei();
    return (o << 16) | t;
}

static int put(char c, FILE *f)
{
    (void)f;
    while (!(UCSR0A & (1 << UDRE0))) {}
    UDR0 = (uint8_t)c;
    return 0;
}
static FILE uart = FDEV_SETUP_STREAM(put, NULL, _FDEV_SETUP_WRITE);

extern uint8_t __heap_start;
static void paint(void)
{
    uint8_t *p = &__heap_start, *top = (uint8_t *)SP - 32;
    while (p < top) *p++ = 0xA5;
}
static unsigned stack_used(void)
{
    uint8_t *p = &__heap_start;
    while (p < (uint8_t *)RAMEND && *p == 0xA5) p++;
    return (unsigned)((uint8_t *)RAMEND - p);
}

static uint8_t same = 1;
static unsigned deepest;

static void step(const char *name, axl_slice give, axl_slice want)
{
    uint32_t t0;
    size_t n;
    unsigned s;
    uint8_t ok;
    memcpy(in, give.p, give.n);
    paint();
    t0 = ticks();
    freezer_handle(&dev, in, give.n, out, sizeof out, &n);
    t0 = ticks() - t0;
    s = stack_used();
    if (s > deepest) deepest = s;
    ok = n == want.n && memcmp(out, want.p, n) == 0;
    if (!ok) same = 0;
    printf_P(PSTR("%-34s %3u in %3u out %4lu ms  stack %4u B  %s\n"), name, (unsigned)give.n, (unsigned)n,
             (unsigned long)((t0 + 125) / 250), s, ok ? "same" : "DIFFERENT");
}

int main(void)
{
    static const char *const NAMES[] = {
        "read the temperature", "set the alarm to -15.0", "set the alarm to -10.0 (refused)",
        "set the alarm to a word (refused)", "something it does not have", "set the alarm to -30.0",
        "read, with an argument it ignores", "set the alarm to -15.5 (a float)"};
    uint8_t i;
    UCSR0B = 1 << TXEN0;
    stdout = &uart;
    TCCR1B = 3; /* clock / 64 */
    TIMSK1 = 1;
    sei();
    freezer_start(&dev, PICO_FREEZER.kid.p, PICO_FREEZER.key.p, PICO_FREEZER.boot);
    step("open a session", PICO_FREEZER.open, PICO_FREEZER.accept);
    for (i = 0; i < sizeof PICO_FREEZER.step / sizeof PICO_FREEZER.step[0]; i++) {
#ifdef AXL_NO_FLOAT
        if (i == 7) { /* built without floating point: a message with a float gets no answer */
            axl_slice none = {0, 0};
            step(NAMES[i], PICO_FREEZER.step[i].in, none);
            continue;
        }
#endif
        step(NAMES[i], PICO_FREEZER.step[i].in, PICO_FREEZER.step[i].out);
    }
    step("a recorded request, played again", PICO_FREEZER.step[1].in, (axl_slice){0, 0});
    printf_P(PSTR("alarm limit now %d (tenths of a degree)\n"), dev.alarm_c);
    printf_P(PSTR("deepest stack: %u B\n"), deepest);
    printf_P(PSTR("every answer the same as the Python reference: %s\n"),
             same && dev.alarm_c == -300 ? "yes" : "NO");
    cli();
    sleep_cpu(); /* sleeping with interrupts off ends the simulation */
    return 0;
}
#endif
