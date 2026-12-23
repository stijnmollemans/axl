/* Session helpers: channel-bound hello (anti man-in-the-middle), early-data
 * policy and stream framing. Mirrors python/volmandaat/session.py.
 * Originated by Stijn Mollemans. Apache-2.0. */
#include "axl_internal.h"
#include <string.h>

static const char HELLO_LABEL[] = "AXL/1 hello";

/* "AXL/1 hello" || role || handshake hash || static key (or 32 zero bytes) */
static size_t hello_data(uint8_t out[11 + 1 + 32 + 32], uint8_t role, const uint8_t hh[32], const uint8_t *st)
{
    memcpy(out, HELLO_LABEL, 11); /* NOLINT(bugprone-not-null-terminated-result): binary label */
    out[11] = role;
    memcpy(out + 12, hh, 32);
    if (st) memcpy(out + 44, st, 32);
    else memset(out + 44, 0, 32);
    return 76;
}

int axl_hello_build(const axl_transport *t, const uint8_t ed_sk[64], axl_slice meta,
                    uint8_t *out, size_t cap, size_t *out_len, size_t limit)
{
    uint8_t data[76], sig[64], ext[3 + 2 + 32 + 4 + 2 + 64 + 8];
    axl_writer w;
    axl_msg m;
    if (!t || !ed_sk) return AXL_E_ARG;
    if (!t->send.has_k) return AXL_E_STATE; /* only on a channel from a finished handshake (R-C1) */
    hello_data(data, t->initiator ? 'I' : 'R', t->hh, t->has_ls ? t->ls : 0);
    axl_ed25519_sign(sig, ed_sk, data, sizeof data);
    axl_w_init(&w, ext, sizeof ext);
    axl_w_map(&w, 2);
    axl_w_str(&w, "key"); axl_w_bytes(&w, ed_sk + 32, 32); /* Monocypher sk = seed || public */
    axl_w_str(&w, "sig"); axl_w_bytes(&w, sig, 64);
    if (w.err) return w.err;
    axl_msg_init(&m, AXL_OP_HELLO, 0);
    m.ext.p = ext; m.ext.n = w.len;
    m.fields |= AXL_F_EXT;
    if (meta.n) { m.meta = meta; m.fields |= AXL_F_META; }
    return axl_msg_encode(&m, out, cap, out_len, limit);
}

int axl_hello_verify(const axl_transport *t, const axl_msg *m, const uint8_t own_pk[32], uint8_t peer_pk[32])
{
    axl_slice ks, ss;
    axl_item k, s;
    uint8_t data[76];
    if (!t || !m) return AXL_E_ARG;
    if (!t->send.has_k && !t->recv.has_k) return AXL_E_STATE; /* (R-C1) */
    if (m->op != AXL_OP_HELLO || !(m->fields & AXL_F_EXT)) return AXL_E_HELLO;
    if (axl_map_get(m->ext, "key", &ks) || axl_map_get(m->ext, "sig", &ss)) return AXL_E_HELLO;
    if (axl_item_of(ks, &k) || axl_item_of(ss, &s)) return AXL_E_HELLO;
    if (k.type != AXL_T_BYTES || s.type != AXL_T_BYTES || k.len != 32 || s.len != 64) return AXL_E_HELLO;
    if (own_pk && axl_ct_equal(k.s, own_pk, 32)) return AXL_E_HELLO; /* reflection */
    hello_data(data, t->initiator ? 'R' : 'I', t->hh, t->has_rs ? t->rs : 0);
    if (axl_ed25519_verify(s.s, k.s, data, sizeof data)) return AXL_E_HELLO;
    if (peer_pk) memcpy(peer_pk, k.s, 32);
    return AXL_OK;
}

int axl_seq_accept(uint64_t *next, const axl_msg *m)
{
    axl_slice raw;
    axl_item it;
    if (!next || !m) return AXL_E_ARG;
    if (!(m->fields & AXL_F_META) || axl_map_get(m->meta, "seq", &raw) || axl_item_of(raw, &it) ||
        it.type != AXL_T_UINT || it.u == UINT64_MAX)
        return AXL_E_MSG;
    if (it.u < *next) return AXL_E_REPLAY;
    *next = it.u + 1;
    return AXL_OK;
}

int axl_accept_early(axl_msg *m, const uint8_t *payload, size_t n, size_t limit)
{
    int rc;
    if (!m) return AXL_E_ARG;
    if (n == 0) { memset(m, 0, sizeof *m); m->op = 0xFF; return AXL_OK; } /* no early data */
    if ((rc = axl_msg_decode(m, payload, n, limit))) return rc;
    if (m->op != AXL_OP_HELLO && m->op != AXL_OP_DISCOVER) return AXL_E_EARLY;
    return AXL_OK;
}

int axl_frame(const uint8_t *data, size_t n, uint8_t *out, size_t cap, size_t *out_len)
{
    if ((!data && n) || !out || !out_len) return AXL_E_ARG;
    if (n > 0xFFFF) return AXL_E_LIMIT;
    if (cap < 2 || cap - 2 < n) return AXL_E_SPACE;
    if (n) memmove(out + 2, data, n);
    out[0] = (uint8_t)(n >> 8);
    out[1] = (uint8_t)n;
    *out_len = n + 2;
    return AXL_OK;
}

int axl_unframe(const uint8_t *buf, size_t n, axl_slice *msg, size_t *consumed)
{
    size_t len;
    if ((!buf && n) || !msg || !consumed) return AXL_E_ARG;
    if (n < 2) return AXL_E_SPACE;
    len = (size_t)buf[0] << 8 | buf[1];
    if (n - 2 < len) return AXL_E_SPACE;
    msg->p = buf + 2;
    msg->n = len;
    *consumed = len + 2;
    return AXL_OK;
}
