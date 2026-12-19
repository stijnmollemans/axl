/* libFuzzer target: Noise handshake reader and stream/datagram decryption on
 * attacker-chosen bytes, for every pattern and role that reads first, and for the
 * third message of the patterns that have one (after an honest first and second). */
#include "axl.h"
#include <string.h>

static int fixed_rng(void *ctx, uint8_t *out, size_t n) { (void)ctx; memset(out, 0x42, n); return 0; }

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    static uint8_t buf[AXL_MAX_NOISE_MSG + 64];
    axl_keypair s, peer;
    uint8_t sk[32];
    axl_handshake hs;
    size_t outn;
    if (size < 2) return 0;
    axl_set_random(fixed_rng, 0);
    memset(sk, 7, 32); axl_keypair_from_private(&s, sk);
    memset(sk, 9, 32); axl_keypair_from_private(&peer, sk);
    int pattern = data[0] % AXL_PATTERN_COUNT; /* classic, pre-shared key and hybrid patterns */
    int mode = (data[0] / AXL_PATTERN_COUNT) % 4;
    data++; size--;
    if (mode == 0) {
        /* responder reading message 1, then answering it (hybrid: encapsulates to the sender's key) */
        if (axl_hs_init(&hs, pattern, 0, &s, peer.pub) != AXL_OK) return 0;
        (void)axl_hs_set_psk(&hs, sk);
        if (axl_hs_read(&hs, data, size, buf, sizeof buf, &outn) == AXL_OK && !axl_hs_done(&hs))
            (void)axl_hs_write(&hs, 0, 0, buf, sizeof buf, &outn);
        (void)axl_hs_read(&hs, data, size, buf, sizeof buf, &outn); /* never two reads in a row */
    } else if (mode == 1) {
        /* initiator reading message 2 after writing message 1 */
        if (axl_hs_init(&hs, pattern, 1, &s, peer.pub) != AXL_OK) return 0;
        (void)axl_hs_set_psk(&hs, sk);
        if (axl_hs_write(&hs, 0, 0, buf, sizeof buf, &outn) != AXL_OK) return 0;
        if (!axl_hs_done(&hs)) (void)axl_hs_read(&hs, data, size, buf, sizeof buf, &outn);
    } else if (mode == 3) {
        /* responder reading message 3: an honest initiator (key 9) sends message 1 and reads our
         * message 2, then the input is read as its message 3 (audit on compaction, T-C12) */
        static uint8_t m[AXL_MAX_NOISE_MSG + 64];
        axl_handshake peer_hs;
        axl_transport t;
        uint8_t id[AXL_TICKET_ID_LEN], key[AXL_PSK_LEN];
        size_t n;
        if (axl_hs_init(&hs, pattern, 0, &s, peer.pub) != AXL_OK) return 0;
        if (axl_hs_init(&peer_hs, pattern, 1, &peer, s.pub) != AXL_OK) return 0;
        (void)axl_hs_set_psk(&hs, sk); (void)axl_hs_set_psk(&peer_hs, sk);
        if (axl_hs_write(&peer_hs, 0, 0, m, sizeof m, &n) != AXL_OK) return 0;
        if (axl_hs_read(&hs, m, n, buf, sizeof buf, &outn) != AXL_OK) return 0;
        if (!axl_hs_done(&hs)) {
            if (axl_hs_write(&hs, 0, 0, m, sizeof m, &n) != AXL_OK) return 0;
            if (axl_hs_read(&peer_hs, m, n, buf, sizeof buf, &outn) != AXL_OK) return 0;
        }
        if (axl_hs_read(&hs, data, size, buf, sizeof buf, &outn) == AXL_OK && axl_hs_done(&hs)) {
            (void)axl_hs_ticket(&hs, id, key);
            (void)axl_hs_split(&hs, &t);
        }
    } else {
        axl_transport t;
        axl_datagram d;
        memset(&t, 0, sizeof t);
        memset(t.recv.k, 1, 32); t.recv.has_k = 1;
        memset(t.send.k, 2, 32); t.send.has_k = 1;
        if (data[0] & 1) {
            (void)axl_tr_decrypt(&t, data, size, buf, sizeof buf, &outn);
        } else if (axl_dg_init(&d, &t) == AXL_OK) {
            /* feed several packets: lengths from the input */
            size_t i = 0;
            while (size - i >= 2) {
                size_t len = (size_t)data[i] << 8 | data[i + 1];
                i += 2;
                if (len > size - i) len = size - i;
                (void)axl_dg_decrypt(&d, data + i, len, buf, sizeof buf, &outn);
                i += len;
            }
        }
    }
    return 0;
}
