/* libFuzzer target: message decoder, early-data policy, hello verification,
 * capability chain extraction and token verification on untrusted bytes.
 * Invariant: a message we decode re-encodes to something we decode again. */
#include "axl.h"
#include <assert.h>
#include <string.h>

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    axl_msg m, m2;
    static uint8_t out[AXL_MAX_PLAINTEXT + 64];
    size_t outn;
    uint8_t zero[32] = {0}, peer[32];
    axl_transport t;

    if (axl_msg_decode(&m, data, size, AXL_MAX_PLAINTEXT) == AXL_OK) {
        /* re-encode: drops ignored future fields, must stay decodable */
        if (axl_msg_encode(&m, out, sizeof out, &outn, AXL_MAX_PLAINTEXT) == AXL_OK)
            {
            assert(axl_msg_decode(&m2, out, outn, AXL_MAX_PLAINTEXT) == AXL_OK && m2.op == m.op && m2.id == m.id);
            assert(m2.fields == m.fields);
            assert(m2.to_raw.n == m.to_raw.n && (!m.to_raw.n || memcmp(m2.to_raw.p, m.to_raw.p, m.to_raw.n) == 0));
        }
        memset(&t, 0, sizeof t);
        t.has_rs = 1;
        t.send.has_k = t.recv.has_k = 1; /* as after a handshake; a zeroed transport is refused */
        (void)axl_hello_verify(&t, &m, zero, peer);
        if (m.fields & AXL_F_CAP) {
            axl_slice chain[AXL_MAX_CHAIN], leaf;
            size_t n;
            if (axl_cap_chain(m.cap, chain, AXL_MAX_CHAIN, &n) == AXL_OK)
                (void)axl_token_verify(chain, n, zero, zero, m.op, "a.b", 3, m.args, 0, zero, &leaf);
        }
    }
    (void)axl_accept_early(&m, data, size, AXL_NANO_MAX);
    {
        axl_slice s;
        size_t used;
        if (axl_unframe(data, size, &s, &used) == AXL_OK) assert(used <= size && s.p + s.n <= data + size);
    }
    return 0;
}
