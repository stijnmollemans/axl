/* Deterministic CBOR (RFC 8949 section 4.2.1): writer, validator, reader.
 * Mirrors python/volmandaat/cbor.py exactly: shortest integers and floats, sorted map
 * keys, no indefinite lengths, strict UTF-8, nesting depth <= 16.
 * Originated by Stijn Mollemans. Apache-2.0. */
#include "axl_internal.h"
#include <string.h>

/* ---- float helpers (no libm) ---------------------------------------------- */

/* AXL_NO_FLOAT (Pico profile, 8-bit chips): no floating-point code at all. A message that
 * holds a float is refused with AXL_E_UNSUPPORTED and axl_w_float fails the same way; such a
 * device counts in whole numbers (tenths of a degree, millimetres). */
#ifndef AXL_NO_FLOAT

/* The float code copies 8 bytes to and from a double: refuse to build where
 * double is not IEEE 754 binary64 (e.g. avr-gcc's default 4-byte double), R-C9. */
typedef char axl_double_must_be_8_bytes[sizeof(double) == 8 ? 1 : -1];

static uint64_t dbits(double x) { uint64_t b; memcpy(&b, &x, 8); return b; }
static double bitsd(uint64_t b) { double x; memcpy(&x, &b, 8); return x; }

/* shortest exact encoding of x into out (3, 5 or 9 bytes); returns length */
static size_t float_encode(double x, uint8_t out[9])
{
    uint64_t b = dbits(x);
    uint64_t sign = b >> 63, mant = b & 0xFFFFFFFFFFFFFull;
    int bexp = (int)((b >> 52) & 0x7FF);
    int e = bexp - 1023;
    uint64_t full = mant | (1ull << 52);
    uint32_t h = 0xFFFFFFFFu, f = 0xFFFFFFFFu;

    if (bexp == 0x7FF) {
        h = mant ? 0x7E00u : (uint32_t)(sign << 15 | 0x7C00u); /* NaN is always 7e00 */
    } else if (bexp == 0) {
        if (mant == 0) h = (uint32_t)(sign << 15);
    } else if (e >= -14 && e <= 15) {
        if ((mant & ((1ull << 42) - 1)) == 0)
            h = (uint32_t)(sign << 15 | (uint64_t)(e + 15) << 10 | mant >> 42);
    } else if (e >= -24 && e < -14) {
        int sh = 28 - e;
        if ((full & ((1ull << sh) - 1)) == 0) h = (uint32_t)(sign << 15 | full >> sh);
    }
    if (h != 0xFFFFFFFFu) {
        out[0] = 0xF9; out[1] = (uint8_t)(h >> 8); out[2] = (uint8_t)h;
        return 3;
    }
    if (bexp != 0 && bexp != 0x7FF) {
        if (e >= -126 && e <= 127) {
            if ((mant & ((1ull << 29) - 1)) == 0)
                f = (uint32_t)(sign << 31 | (uint64_t)(e + 127) << 23 | mant >> 29);
        } else if (e >= -149 && e < -126) {
            int sh = -97 - e;
            if ((full & ((1ull << sh) - 1)) == 0) f = (uint32_t)(sign << 31 | full >> sh);
        }
    }
    if (f != 0xFFFFFFFFu) {
        out[0] = 0xFA;
        out[1] = (uint8_t)(f >> 24); out[2] = (uint8_t)(f >> 16);
        out[3] = (uint8_t)(f >> 8); out[4] = (uint8_t)f;
        return 5;
    }
    out[0] = 0xFB;
    for (int i = 0; i < 8; i++) out[1 + i] = (uint8_t)(b >> (56 - 8 * i));
    return 9;
}

static double half_to_double(uint32_t h)
{
    uint64_t sign = (uint64_t)(h >> 15) << 63;
    int e = (int)((h >> 10) & 0x1F);
    uint64_t m = h & 0x3FF;
    if (e == 0x1F) return bitsd(sign | 0x7FF0000000000000ull | m << 42);
    if (e == 0) {
        if (m == 0) return bitsd(sign);
        e = -14;
        while (!(m & 0x400)) { m <<= 1; e--; }
        m &= 0x3FF;
        return bitsd(sign | (uint64_t)(e + 1023) << 52 | m << 42);
    }
    return bitsd(sign | (uint64_t)(e - 15 + 1023) << 52 | m << 42);
}

static double float_to_double(uint32_t fb)
{
    uint64_t sign = (uint64_t)(fb >> 31) << 63;
    int e = (int)((fb >> 23) & 0xFF);
    uint64_t m = fb & 0x7FFFFF;
    if (e == 0xFF) return bitsd(sign | 0x7FF0000000000000ull | m << 29);
    if (e == 0) {
        if (m == 0) return bitsd(sign);
        e = -126;
        while (!(m & 0x800000)) { m <<= 1; e--; }
        m &= 0x7FFFFF;
        return bitsd(sign | (uint64_t)(e + 1023) << 52 | m << 29);
    }
    return bitsd(sign | (uint64_t)(e - 127 + 1023) << 52 | m << 29);
}

int axl_is_finite(double x) { return ((dbits(x) >> 52) & 0x7FF) != 0x7FF; }

#endif /* AXL_NO_FLOAT */

/* ---- writer ----------------------------------------------------------------- */

void axl_w_init(axl_writer *w, uint8_t *buf, size_t cap)
{
    w->buf = buf; w->cap = cap; w->len = 0; w->err = AXL_OK;
}

void axl_w_raw(axl_writer *w, const uint8_t *p, size_t n)
{
    if (w->err) return;
    if (n > w->cap - w->len) { w->err = AXL_E_SPACE; return; }
    if (n) memmove(w->buf + w->len, p, n);
    w->len += n;
}

static void w_head(axl_writer *w, int major, uint64_t v)
{
    uint8_t h[9];
    size_t n;
    uint8_t mt = (uint8_t)(major << 5);
    if (v < 24) { h[0] = (uint8_t)(mt | v); n = 1; }
    else if (v <= 0xFF) { h[0] = mt | 24; h[1] = (uint8_t)v; n = 2; }
    else if (v <= 0xFFFF) { h[0] = mt | 25; h[1] = (uint8_t)(v >> 8); h[2] = (uint8_t)v; n = 3; }
    else if (v <= 0xFFFFFFFFull) {
        h[0] = mt | 26;
        for (int i = 0; i < 4; i++) h[1 + i] = (uint8_t)(v >> (24 - 8 * i));
        n = 5;
    } else {
        h[0] = mt | 27;
        for (int i = 0; i < 8; i++) h[1 + i] = (uint8_t)(v >> (56 - 8 * i));
        n = 9;
    }
    axl_w_raw(w, h, n);
}

void axl_w_uint(axl_writer *w, uint64_t v) { w_head(w, 0, v); }
void axl_w_int(axl_writer *w, int64_t v)
{
    if (v >= 0) w_head(w, 0, (uint64_t)v);
    else w_head(w, 1, (uint64_t)(-(v + 1)));
}
void axl_w_bytes(axl_writer *w, const uint8_t *p, size_t n) { w_head(w, 2, n); axl_w_raw(w, p, n); }
void axl_w_text(axl_writer *w, const char *s, size_t n)
{
    if (!w->err && axl_utf8_valid((const uint8_t *)s, n) != 1) { w->err = AXL_E_ARG; return; }
    w_head(w, 3, n);
    axl_w_raw(w, (const uint8_t *)s, n);
}
void axl_w_str(axl_writer *w, const char *z) { axl_w_text(w, z, strlen(z)); }
void axl_w_array(axl_writer *w, size_t count) { w_head(w, 4, count); }
void axl_w_map(axl_writer *w, size_t count) { w_head(w, 5, count); }
void axl_w_tag(axl_writer *w, uint64_t tag) { w_head(w, 6, tag); }
void axl_w_bool(axl_writer *w, int v) { uint8_t b = v ? 0xF5 : 0xF4; axl_w_raw(w, &b, 1); }
void axl_w_null(axl_writer *w) { uint8_t b = 0xF6; axl_w_raw(w, &b, 1); }
void axl_w_float(axl_writer *w, double v)
{
#ifdef AXL_NO_FLOAT
    (void)v;
    if (!w->err) w->err = AXL_E_UNSUPPORTED;
#else
    uint8_t b[9];
    axl_w_raw(w, b, float_encode(v, b));
#endif
}

static int bytes_cmp(const uint8_t *a, size_t an, const uint8_t *b, size_t bn)
{
    size_t m = an < bn ? an : bn;
    int c = m ? memcmp(a, b, m) : 0;
    if (c) return c;
    return an < bn ? -1 : (an > bn ? 1 : 0);
}

void axl_w_map_sorted(axl_writer *w, const uint8_t *pairs, size_t len, size_t count)
{
    axl_slice k[AXL_MAX_SORT], v[AXL_MAX_SORT];
    axl_reader r;
    if (w->err) return;
    if (count > AXL_MAX_SORT) { w->err = AXL_E_LIMIT; return; }
    if (!pairs) { /* empty map from a NULL pointer is fine; anything else is an error (R-C10) */
        if (len || count) w->err = AXL_E_ARG;
        else axl_w_map(w, 0);
        return;
    }
    axl_r_init(&r, pairs, len);
    for (size_t i = 0; i < count; i++) {
        if (axl_r_skip(&r, &k[i]) || axl_r_skip(&r, &v[i])) { w->err = AXL_E_CBOR; return; }
    }
    if (r.i != len) { w->err = AXL_E_CBOR; return; }
    for (size_t i = 1; i < count; i++) { /* insertion sort, small n */
        axl_slice kk = k[i], vv = v[i];
        size_t j = i;
        while (j > 0 && bytes_cmp(k[j - 1].p, k[j - 1].n, kk.p, kk.n) > 0) {
            k[j] = k[j - 1]; v[j] = v[j - 1]; j--;
        }
        k[j] = kk; v[j] = vv;
    }
    for (size_t i = 1; i < count; i++)
        if (bytes_cmp(k[i - 1].p, k[i - 1].n, k[i].p, k[i].n) == 0) { w->err = AXL_E_ARG; return; }
    /* pairs may alias the output buffer region only if it lies before w->len; refuse overlap */
    if (len && w->cap && (uintptr_t)pairs < (uintptr_t)w->buf + w->cap && (uintptr_t)w->buf < (uintptr_t)pairs + len) {
        w->err = AXL_E_ARG;
        return;
    }
    axl_w_map(w, count);
    for (size_t i = 0; i < count; i++) { axl_w_raw(w, k[i].p, k[i].n); axl_w_raw(w, v[i].p, v[i].n); }
}

/* ---- head parsing (bounds-checked, works on untrusted input) --------------- */

typedef struct {
    int major, info;
    uint64_t arg;
    size_t start;
} head_t;

/* Reads an item head. For major 7 with info 25..27 the float bytes are
 * consumed too and arg holds the raw bits. Enforces shortest integer forms. */
static int read_head(const uint8_t *p, size_t n, size_t *i, head_t *h)
{
    if (*i >= n) return AXL_E_CBOR;
    h->start = *i;
    uint8_t ib = p[(*i)++];
    h->major = ib >> 5;
    h->info = ib & 31;
    h->arg = 0;
    if (h->info < 24) { h->arg = (uint64_t)h->info; return AXL_OK; }
    if (h->info > 27) return AXL_E_CBOR; /* indefinite or reserved */
    size_t size = (size_t)1 << (h->info - 24);
    if (n - *i < size) return AXL_E_CBOR;
    uint64_t v = 0;
    for (size_t k = 0; k < size; k++) v = v << 8 | p[*i + k];
    *i += size;
    h->arg = v;
    if (h->major == 7) {
        if (h->info == 24) return AXL_E_CBOR; /* simple values >= 32 unsupported */
        return AXL_OK;
    }
    uint64_t min = size == 1 ? 24 : (1ull << (4 * size));
    if (v < min) return AXL_E_CBOR;
    return AXL_OK;
}

/* ---- UTF-8 (strict, like Python's decoder) -------------------------------- */

int axl_utf8_valid_c(const uint8_t *s, size_t n)
{
    size_t i = 0;
    while (i < n) {
        uint8_t c = s[i];
        if (c < 0x80) { i++; continue; }
        size_t len;
        uint32_t cp;
        if (c >= 0xC2 && c <= 0xDF) { len = 2; cp = c & 0x1F; }
        else if (c >= 0xE0 && c <= 0xEF) { len = 3; cp = c & 0x0F; }
        else if (c >= 0xF0 && c <= 0xF4) { len = 4; cp = c & 0x07; }
        else return 0;
        if (n - i < len) return 0;
        for (size_t k = 1; k < len; k++) {
            if ((s[i + k] & 0xC0) != 0x80) return 0;
            cp = cp << 6 | (s[i + k] & 0x3F);
        }
        if ((len == 3 && cp < 0x800) || (len == 4 && (cp < 0x10000 || cp > 0x10FFFF))) return 0;
        if (cp >= 0xD800 && cp <= 0xDFFF) return 0;
        i += len;
    }
    return 1;
}

/* ---- validator ---------------------------------------------------------------- */

static int check_item(const uint8_t *p, size_t n, size_t *i, int depth, int mode)
{
    head_t h;
    int rc;
    if (depth > AXL_MAX_DEPTH) return AXL_E_CBOR;
    if ((rc = read_head(p, n, i, &h))) return rc;
    switch (h.major) {
    case 0: case 1:
        return AXL_OK;
    case 2: case 3:
        if (h.arg > n - *i) return AXL_E_CBOR;
        if (h.major == 3 && axl_utf8_valid(p + *i, (size_t)h.arg) != 1) return AXL_E_CBOR;
        *i += (size_t)h.arg;
        return AXL_OK;
    case 4:
        if (h.arg > n - *i) return AXL_E_CBOR;
        for (uint64_t k = 0; k < h.arg; k++)
            if ((rc = check_item(p, n, i, depth + 1, mode))) return rc;
        return AXL_OK;
    case 5: {
        if (h.arg > (n - *i) / 2) return AXL_E_CBOR;
        const uint8_t *last = NULL;
        size_t last_n = 0;
        for (uint64_t k = 0; k < h.arg; k++) {
            size_t ks = *i;
            if (ks >= n) return AXL_E_CBOR;
            int kmaj = p[ks] >> 5;
            if ((rc = check_item(p, n, i, depth + 1, mode))) return rc;
            if (last && bytes_cmp(p + ks, *i - ks, last, last_n) <= 0) return AXL_E_CBOR;
            last = p + ks;
            last_n = *i - ks;
            if (mode == AXL_CBOR_VALUE) {
                if (kmaj != 3) return AXL_E_MSG;
            } else if (kmaj > 3) {
                return AXL_E_CBOR; /* keys: int, bytes or text only */
            }
            if ((rc = check_item(p, n, i, depth + 1, mode))) return rc;
        }
        return AXL_OK;
    }
    case 6: {
        if (mode == AXL_CBOR_VALUE) {
            head_t c;
            size_t j = *i;
            if (h.arg == 1) {
                if ((rc = read_head(p, n, &j, &c))) return rc;
                if (c.major != 0 || c.arg > AXL_MAX_TIME) return AXL_E_MSG;
            } else if (h.arg == AXL_UNTRUSTED_TAG) {
                if (j >= n || (p[j] >> 5) != 3) return AXL_E_MSG;
            } else {
                return AXL_E_MSG;
            }
        }
        return check_item(p, n, i, depth + 1, mode);
    }
    default: /* 7 */
        switch (h.info) {
        case 20: case 21: case 22:
            return AXL_OK;
        case 25: case 26: case 27: {
#ifdef AXL_NO_FLOAT
            return AXL_E_UNSUPPORTED;
#else
            double v = h.info == 25 ? half_to_double((uint32_t)h.arg)
                     : h.info == 26 ? float_to_double((uint32_t)h.arg)
                                    : bitsd(h.arg);
            uint8_t enc[9];
            size_t en = float_encode(v, enc);
            if (en != *i - h.start || memcmp(enc, p + h.start, en) != 0) return AXL_E_CBOR;
            if (mode == AXL_CBOR_VALUE && !axl_is_finite(v)) return AXL_E_MSG;
            return AXL_OK;
#endif
        }
        default:
            return AXL_E_CBOR;
        }
    }
}

int axl_cbor_check_depth(const uint8_t *buf, size_t n, int mode, int depth)
{
    size_t i = 0;
    int rc;
    if (!buf && n) return AXL_E_ARG;
    if ((rc = check_item(buf, n, &i, depth, mode))) return rc;
    return i == n ? AXL_OK : AXL_E_CBOR;
}

int axl_cbor_check(const uint8_t *buf, size_t n, int mode)
{
    return axl_cbor_check_depth(buf, n, mode, 0);
}

/* ---- reader ---------------------------------------------------------------------- */

void axl_r_init(axl_reader *r, const uint8_t *p, size_t n) { r->p = p; r->n = n; r->i = 0; }

int axl_r_skip(axl_reader *r, axl_slice *raw)
{
    size_t start = r->i;
    uint64_t pending = 1;
    while (pending) {
        head_t h;
        int rc = read_head(r->p, r->n, &r->i, &h);
        if (rc) return rc;
        pending--;
        switch (h.major) {
        case 2: case 3:
            if (h.arg > r->n - r->i) return AXL_E_CBOR;
            r->i += (size_t)h.arg;
            break;
        case 4:
            if (h.arg > r->n - r->i) return AXL_E_CBOR;
            pending += h.arg;
            break;
        case 5:
            if (h.arg > (r->n - r->i) / 2) return AXL_E_CBOR;
            pending += 2 * h.arg;
            break;
        case 6:
            pending += 1;
            break;
        default:
            break;
        }
        if (pending > r->n - r->i) return AXL_E_CBOR;
    }
    if (raw) { raw->p = r->p + start; raw->n = r->i - start; }
    return AXL_OK;
}

int axl_r_next(axl_reader *r, axl_item *it)
{
    head_t h;
    size_t start = r->i;
    int rc;
    axl_reader probe = *r;
    if ((rc = axl_r_skip(&probe, &it->raw))) return rc;
    if ((rc = read_head(r->p, r->n, &r->i, &h))) return rc;
    (void)start;
    it->u = h.arg;
    it->s = NULL;
    it->len = 0;
    it->f = 0;
    switch (h.major) {
    case 0: it->type = AXL_T_UINT; break;
    case 1: it->type = AXL_T_NEGINT; break;
    case 2: case 3:
        it->type = h.major == 2 ? AXL_T_BYTES : AXL_T_TEXT;
        it->s = r->p + r->i;
        it->len = (size_t)h.arg;
        r->i += (size_t)h.arg;
        break;
    case 4: it->type = AXL_T_ARRAY; break;
    case 5: it->type = AXL_T_MAP; break;
    case 6: it->type = AXL_T_TAG; break;
    default:
        switch (h.info) {
        case 20: it->type = AXL_T_FALSE; break;
        case 21: it->type = AXL_T_TRUE; break;
        case 22: it->type = AXL_T_NULL; break;
#ifdef AXL_NO_FLOAT
        case 25: case 26: case 27: return AXL_E_UNSUPPORTED;
#else
        case 25: it->type = AXL_T_FLOAT; it->f = half_to_double((uint32_t)h.arg); break;
        case 26: it->type = AXL_T_FLOAT; it->f = float_to_double((uint32_t)h.arg); break;
        case 27: it->type = AXL_T_FLOAT; it->f = bitsd(h.arg); break;
#endif
        default: return AXL_E_CBOR;
        }
    }
    return AXL_OK;
}

int axl_item_of(axl_slice raw, axl_item *it)
{
    axl_reader r;
    axl_r_init(&r, raw.p, raw.n);
    return axl_r_next(&r, it);
}

int axl_map_get(axl_slice map, const char *key, axl_slice *out)
{
    axl_reader r;
    axl_item it;
    size_t kl = strlen(key);
    int rc;
    axl_r_init(&r, map.p, map.n);
    if ((rc = axl_r_next(&r, &it))) return rc;
    if (it.type != AXL_T_MAP) return AXL_E_MSG;
    for (uint64_t k = 0; k < it.u; k++) {
        axl_item ki;
        axl_slice v;
        if ((rc = axl_r_next(&r, &ki))) return rc;
        if (ki.type != AXL_T_TEXT) { /* containers as keys are invalid anyway */
            if (ki.type == AXL_T_TAG || ki.type == AXL_T_ARRAY || ki.type == AXL_T_MAP) return AXL_E_CBOR;
        }
        if ((rc = axl_r_skip(&r, &v))) return rc;
        if (ki.type == AXL_T_TEXT && ki.len == kl && memcmp(ki.s, key, kl) == 0) {
            *out = v;
            return AXL_OK;
        }
    }
    return AXL_E_MSG; /* not found */
}
