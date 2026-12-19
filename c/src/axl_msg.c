/* AXL message codec (binary form). Accepts exactly what the Python reference
 * (python/axl/message.py: from_binary) accepts. Originated by Stijn Mollemans.
 * Apache-2.0. */
#include "axl_internal.h"
#include <string.h>

void axl_msg_init(axl_msg *m, int op, uint64_t id)
{
    memset(m, 0, sizeof *m);
    m->op = (uint8_t)op;
    m->id = id;
}

void axl_msg_to(axl_msg *m, const char *target)
{
    m->to_is_index = 0;
    m->to_text.p = (const uint8_t *)target;
    m->to_text.n = strlen(target);
    m->fields |= AXL_F_TO;
}

/* Is the item a value that becomes a JSON string in text form? (text, bytes, time) */
static int stringish(axl_slice raw)
{
    axl_item it;
    if (axl_item_of(raw, &it)) return 0;
    return it.type == AXL_T_TEXT || it.type == AXL_T_BYTES || (it.type == AXL_T_TAG && it.u == 1);
}

/* Is the item a value that becomes a JSON object in text form? (map, untrusted text) */
static int objectish(axl_slice raw)
{
    axl_item it;
    if (axl_item_of(raw, &it)) return 0;
    return it.type == AXL_T_MAP || (it.type == AXL_T_TAG && it.u == AXL_UNTRUSTED_TAG);
}

static int is_type(axl_slice raw, axl_type t)
{
    axl_item it;
    return axl_item_of(raw, &it) == AXL_OK && it.type == t;
}

static int check_err(axl_slice err)
{
    axl_slice code, msg;
    if (!is_type(err, AXL_T_MAP)) return AXL_E_MSG;
    if (axl_map_get(err, "code", &code) || !stringish(code)) return AXL_E_MSG;
    if (axl_map_get(err, "msg", &msg) || !(stringish(msg) || objectish(msg))) return AXL_E_MSG;
    return AXL_OK;
}

static int check_cap(axl_slice cap)
{
    axl_reader r;
    axl_item it, key, arr;
    axl_slice v;
    axl_r_init(&r, cap.p, cap.n);
    if (axl_r_next(&r, &it) || it.type != AXL_T_MAP || it.u != 1) return AXL_E_MSG;
    if (axl_r_next(&r, &key) || key.type != AXL_T_TEXT) return AXL_E_MSG;
    if (key.len == 1 && key.s[0] == 'h') {
        if (axl_r_skip(&r, &v) || !stringish(v)) return AXL_E_MSG;
        return AXL_OK;
    }
    if (key.len != 5 || memcmp(key.s, "chain", 5) != 0) return AXL_E_MSG;
    if (axl_r_next(&r, &arr) || arr.type != AXL_T_ARRAY || arr.u == 0) return AXL_E_MSG;
    for (uint64_t k = 0; k < arr.u; k++)
        if (axl_r_skip(&r, &v) || !stringish(v)) return AXL_E_MSG;
    return AXL_OK;
}

int axl_msg_decode(axl_msg *m, const uint8_t *buf, size_t n, size_t limit)
{
    axl_reader r;
    axl_item top;
    int rc, have_v = 0, have_op = 0, have_id = 0;
    if (!m || (!buf && n)) return AXL_E_ARG;
    if (n > limit) return AXL_E_LIMIT;
    if ((rc = axl_cbor_check(buf, n, AXL_CBOR_GENERIC))) return rc;
    memset(m, 0, sizeof *m);
    axl_r_init(&r, buf, n);
    if ((rc = axl_r_next(&r, &top))) return rc;
    if (top.type != AXL_T_MAP) return AXL_E_MSG;
    for (uint64_t e = 0; e < top.u; e++) {
        axl_item k, v;
        axl_slice raw;
        if ((rc = axl_r_next(&r, &k))) return rc;
        if (k.type == AXL_T_BYTES || k.type == AXL_T_TEXT || k.type == AXL_T_NEGINT) return AXL_E_MSG;
        if ((rc = axl_r_skip(&r, &raw))) return rc;
        if (k.u >= 24) continue;     /* optional future field: ignored */
        if (k.u > 9) return AXL_E_MSG; /* unknown core key */
        if ((rc = axl_item_of(raw, &v))) return rc;
        switch (k.u) {
        case 0:
            if (v.type != AXL_T_UINT || v.u != AXL_PROTOCOL_VERSION) return AXL_E_MSG;
            have_v = 1;
            continue;
        case 1:
            if (v.type != AXL_T_UINT || v.u > 9) return AXL_E_MSG;
            m->op = (uint8_t)v.u;
            have_op = 1;
            continue;
        case 2:
            if (v.type != AXL_T_UINT) return AXL_E_MSG;
            m->id = v.u;
            have_id = 1;
            continue;
        case 3:
            m->fields |= AXL_F_TO;
            m->to_raw = raw;
            if (v.type == AXL_T_UINT) { m->to_is_index = 1; m->to_index = v.u; continue; }
            if (v.type == AXL_T_NEGINT) return AXL_E_MSG;
            if ((rc = axl_cbor_check_depth(raw.p, raw.n, AXL_CBOR_VALUE, 1))) return rc;
            if (!stringish(raw)) return AXL_E_MSG;
            if (v.type == AXL_T_TEXT) { m->to_text.p = v.s; m->to_text.n = v.len; }
            continue;
        default:
            break;
        }
        if ((rc = axl_cbor_check_depth(raw.p, raw.n, AXL_CBOR_VALUE, 1))) return rc;
        switch (k.u) {
        case 4: if (check_cap(raw)) return AXL_E_MSG; m->cap = raw; m->fields |= AXL_F_CAP; break;
        case 5: if (!objectish(raw)) return AXL_E_MSG; m->args = raw; m->fields |= AXL_F_ARGS; break;
        case 6: m->res = raw; m->fields |= AXL_F_RES; break;
        case 7: if (check_err(raw)) return AXL_E_MSG; m->err = raw; m->fields |= AXL_F_ERR; break;
        case 8: if (!objectish(raw)) return AXL_E_MSG; m->meta = raw; m->fields |= AXL_F_META; break;
        case 9: if (!objectish(raw)) return AXL_E_MSG; m->ext = raw; m->fields |= AXL_F_EXT; break;
        }
    }
    if (!have_v || !have_op || !have_id) return AXL_E_MSG;
    switch (m->op) {
    case AXL_OP_CALL: case AXL_OP_SUB: case AXL_OP_DESCRIBE:
        if (!(m->fields & AXL_F_TO)) return AXL_E_MSG;
        break;
    case AXL_OP_RESULT: case AXL_OP_EVENT:
        if (!(m->fields & AXL_F_RES)) return AXL_E_MSG;
        break;
    case AXL_OP_ERROR:
        if (!(m->fields & AXL_F_ERR)) return AXL_E_MSG;
        break;
    case AXL_OP_DELEGATE:
        if (!(m->fields & AXL_F_CAP)) return AXL_E_MSG;
        break;
    default:
        break;
    }
    return AXL_OK;
}

int axl_msg_encode(const axl_msg *m, uint8_t *out, size_t cap, size_t *out_len, size_t limit)
{
    axl_writer w;
    axl_msg check;
    size_t count = 3;
    const axl_slice *opt[6];
    int rc;
    if (!m || !out || !out_len || m->op > 9) return AXL_E_ARG;
    opt[0] = &m->cap; opt[1] = &m->args; opt[2] = &m->res;
    opt[3] = &m->err; opt[4] = &m->meta; opt[5] = &m->ext;
    for (int f = 3; f <= 9; f++) if (m->fields & (1u << f)) count++;
    axl_w_init(&w, out, cap);
    axl_w_map(&w, count);
    axl_w_uint(&w, 0); axl_w_uint(&w, AXL_PROTOCOL_VERSION);
    axl_w_uint(&w, 1); axl_w_uint(&w, m->op);
    axl_w_uint(&w, 2); axl_w_uint(&w, m->id);
    if (m->fields & AXL_F_TO) {
        axl_w_uint(&w, 3);
        if (m->to_is_index) axl_w_uint(&w, m->to_index);
        else if (!m->to_text.p && m->to_raw.n) axl_w_raw(&w, m->to_raw.p, m->to_raw.n); /* decoded bytes/time target (audit C4) */
        else axl_w_text(&w, (const char *)m->to_text.p, m->to_text.n);
    }
    for (int f = 4; f <= 9; f++) {
        if (!(m->fields & (1u << f))) continue;
        axl_w_uint(&w, (uint64_t)f);
        axl_w_raw(&w, opt[f - 4]->p, opt[f - 4]->n);
    }
    if (w.err) return w.err;
    if (w.len > limit) return AXL_E_LIMIT;
    /* certainty: everything we send must pass our own (and the reference) decoder */
    if ((rc = axl_msg_decode(&check, out, w.len, limit))) return rc;
    *out_len = w.len;
    return AXL_OK;
}

int axl_msg_get_op(const axl_msg *m) { return m ? m->op : -1; }
uint64_t axl_msg_get_id(const axl_msg *m) { return m ? m->id : 0; }

int axl_msg_field(const axl_msg *m, int key, axl_slice *out)
{
    const axl_slice *f[7];
    if (!m || !out || key < 3 || key > 9) return AXL_E_ARG;
    if (!(m->fields & (1u << key))) return AXL_E_MSG;
    f[0] = &m->to_raw; f[1] = &m->cap; f[2] = &m->args; f[3] = &m->res;
    f[4] = &m->err; f[5] = &m->meta; f[6] = &m->ext;
    *out = *f[key - 3];
    return AXL_OK;
}

int axl_msg_simple(int op, uint64_t id, const char *target, size_t target_len,
                   const uint8_t *body, size_t body_len,
                   uint8_t *out, size_t cap, size_t *out_len, size_t limit)
{
    axl_msg m;
    axl_slice b;
    if (op < 0 || op > 9 || (!body && body_len)) return AXL_E_ARG;
    axl_msg_init(&m, op, id);
    if (target) {
        m.to_text.p = (const uint8_t *)target;
        m.to_text.n = target_len;
        m.fields |= AXL_F_TO;
    }
    b.p = body;
    b.n = body_len;
    if (body_len) {
        switch (op) {
        case AXL_OP_RESULT: case AXL_OP_EVENT: m.res = b; m.fields |= AXL_F_RES; break;
        case AXL_OP_ERROR: m.err = b; m.fields |= AXL_F_ERR; break;
        default: m.args = b; m.fields |= AXL_F_ARGS; break;
        }
    }
    return axl_msg_encode(&m, out, cap, out_len, limit);
}
