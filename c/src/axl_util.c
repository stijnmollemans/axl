/* Small helpers: errors, names, sizes, and the dispatch to optional assembly
 * hot paths. Originated by Stijn Mollemans. Apache-2.0. */
#include "axl_internal.h"

const char *axl_strerror(int s)
{
    switch (s) {
    case AXL_OK: return "ok";
    case AXL_E_ARG: return "bad argument";
    case AXL_E_SPACE: return "buffer too small";
    case AXL_E_CBOR: return "malformed or non-canonical CBOR";
    case AXL_E_MSG: return "invalid AXL message";
    case AXL_E_LIMIT: return "size limit exceeded";
    case AXL_E_NOISE: return "handshake error";
    case AXL_E_DECRYPT: return "authentication failed";
    case AXL_E_REPLAY: return "replayed or too old datagram";
    case AXL_E_STATE: return "wrong call order";
    case AXL_E_TOKEN: return "capability token rejected";
    case AXL_E_HELLO: return "hello identity proof rejected";
    case AXL_E_EARLY: return "not allowed as early data";
    case AXL_E_RNG: return "no random source";
    case AXL_E_KEY: return "invalid public key, or no pre-shared key for this peer";
    case AXL_E_UNSUPPORTED: return "not in this build";
    case AXL_E_BUILD: return "application and library built with different settings";
    case AXL_E_REVOKED: return "this right, or one it was delegated from, was withdrawn";
    case AXL_E_BUDGET: return "the call does not fit the budget of this right";
    case AXL_E_APPROVAL: return "the call needs a signed approval";
    case AXL_E_FULL: return "no room left on the device; nothing was changed";
    default: return "unknown error";
    }
}

static const char *const OPS[] = {
    "hello", "discover", "describe", "call", "result",
    "error", "sub", "event", "cancel", "delegate"
};

const char *axl_op_name(int op) { return (op >= 0 && op < 10) ? OPS[op] : 0; }

size_t axl_sizeof_handshake(void) { return sizeof(axl_handshake); }
size_t axl_sizeof_transport(void) { return sizeof(axl_transport); }
size_t axl_sizeof_datagram(void) { return sizeof(axl_datagram); }
size_t axl_sizeof_msg(void) { return sizeof(axl_msg); }

/* ---- portable C versions of the hot paths ------------------------------- */

int axl_ct_equal_c(const uint8_t *a, const uint8_t *b, size_t n)
{
    volatile uint8_t d = 0;
    for (size_t i = 0; i < n; i++) d |= (uint8_t)(a[i] ^ b[i]);
    return (int)((1u & ((uint32_t)(d - 1) >> 8)));
}

size_t axl_ascii_prefix_c(const uint8_t *s, size_t n)
{
    size_t i = 0;
    while (i < n && s[i] < 0x80) i++;
    return i;
}

/* ---- dispatch ------------------------------------------------------------- */

#if defined(AXL_ASM)
/* implemented in asm/<arch>/axl_hot.S */
int axl_ct_equal_asm(const uint8_t *a, const uint8_t *b, size_t n);
size_t axl_ascii_prefix_asm(const uint8_t *s, size_t n);
#  define CT_EQ axl_ct_equal_asm
#  define ASCII_PREFIX axl_ascii_prefix_asm
#  ifndef AXL_ASM_NAME
#    define AXL_ASM_NAME "asm"
#  endif
const char *axl_asm_backend(void) { return AXL_ASM_NAME; }
#else
#  define CT_EQ axl_ct_equal_c
#  define ASCII_PREFIX axl_ascii_prefix_c
const char *axl_asm_backend(void) { return "c"; }
#endif

int axl_ct_equal(const uint8_t *a, const uint8_t *b, size_t n) { return CT_EQ(a, b, n); }

int axl_utf8_valid(const uint8_t *s, size_t n)
{
    if (n == 0) return 1; /* also avoids NULL + 0 (undefined behaviour), audit C5 */
    size_t k = ASCII_PREFIX(s, n); /* fast skip over plain ASCII, the common case */
    return axl_utf8_valid_c(s + k, n - k);
}

/* Do [a, a+an) and [b, b+bn) share a byte? Compared as integers, so a huge
 * length cannot wrap a pointer (audit round 2, R-C3). */
int axl_i_overlaps(const uint8_t *a, size_t an, const uint8_t *b, size_t bn)
{
    uintptr_t x = (uintptr_t)a, y = (uintptr_t)b;
    if (!a || !b || !an || !bn) return 0;
    if (x <= y) return y - x < an;
    return x - y < bn;
}
