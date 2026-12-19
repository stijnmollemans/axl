/* What AXL's cryptography costs on an 8-bit chip: time and stack of each primitive.
 *
 * Runs on an ATmega1284P (16 MHz, 128 kB flash, 16 kB RAM) under the simulator simavr:
 *
 *     make avr-measure        (needs gcc-avr, avr-libc and simavr)
 *
 * It measures the two libraries the C core relies on (Monocypher and the BLAKE2s reference
 * code), not the AXL core itself: with the avr-gcc 7.3 that Linux distributions ship, double
 * is 4 bytes and src/axl_cbor.c refuses to build (it needs IEEE 754 binary64; avr-gcc 10 and
 * later have -mdouble=64). The outcome is in docs/old-devices.md: an 8-bit chip can do the
 * arithmetic, but a session takes most of a minute to set up, so such devices get an adapter.
 *
 * Time is read from Timer1 (4 microseconds per tick at 16 MHz), the stack by painting the
 * free memory and looking how far the paint was scraped off.
 * Originated by Stijn Mollemans. Apache-2.0. */
#include <avr/io.h>
#include <avr/interrupt.h>
#include <avr/sleep.h>
#include <stdio.h>
#include <string.h>
#include "monocypher.h"
#include "monocypher-ed25519.h"
#include "axl.h"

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

static uint8_t sk[64], pk[32], seed[32], sig[64], a[32], b[32], pa[32], pb[32], s1[32], s2[32];
static uint8_t msg[64], mac[16], digest[32], nonce[24];

#define MEASURE(name, code) do { \
        uint32_t t0; \
        paint(); \
        t0 = ticks(); \
        code; \
        t0 = ticks() - t0; \
        printf("%-28s %6lu ms   stack %4u B\n", name, (unsigned long)(t0 / 250), stack_used()); \
    } while (0)

int main(void)
{
    int good, forged;
    UCSR0B = 1 << TXEN0;
    stdout = &uart;
    TCCR1B = 3; /* clock / 64 */
    TIMSK1 = 1;
    sei();
    memset(seed, 7, sizeof seed);
    memset(a, 1, sizeof a);
    memset(b, 2, sizeof b);
    memset(msg, 3, sizeof msg);

    MEASURE("X25519 public key", crypto_x25519_public_key(pa, a));
    crypto_x25519_public_key(pb, b);
    MEASURE("X25519 shared secret", crypto_x25519(s1, a, pb));
    crypto_x25519(s2, b, pa);
    MEASURE("Ed25519 key pair", crypto_ed25519_key_pair(sk, pk, seed));
    MEASURE("Ed25519 sign", crypto_ed25519_sign(sig, sk, msg, sizeof msg));
    MEASURE("Ed25519 verify", good = crypto_ed25519_check(sig, pk, msg, sizeof msg));
    sig[3] ^= 1;
    forged = crypto_ed25519_check(sig, pk, msg, sizeof msg);
    MEASURE("ChaCha20-Poly1305, 64 B", crypto_aead_lock(msg, mac, s1, nonce, NULL, 0, msg, sizeof msg));
    MEASURE("BLAKE2s, 64 B", axl_blake2s(digest, msg, sizeof msg));

    /* the answers must be right too, or the times mean nothing */
    printf("both sides agree on the secret: %s\n", memcmp(s1, s2, 32) == 0 ? "yes" : "NO");
    printf("signature accepted, forgery refused: %s\n", good == 0 && forged != 0 ? "yes" : "NO");
    cli();
    sleep_cpu(); /* sleeping with interrupts off ends the simulation */
    return 0;
}
