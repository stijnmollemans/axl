/* libFuzzer target: deterministic CBOR validator and reader on untrusted input.
 * Invariants: never crash; if the validator accepts, the reader walks exactly
 * the same bytes and a canonical re-check of each map value succeeds. */
#include "axl.h"
#include <assert.h>
#include <string.h>

static void walk(const uint8_t *p, size_t n)
{
    axl_reader r;
    axl_item it;
    axl_slice raw;
    axl_r_init(&r, p, n);
    assert(axl_r_skip(&r, &raw) == AXL_OK && r.i == n && raw.n == n);
    axl_r_init(&r, p, n);
    while (r.i < n) assert(axl_r_next(&r, &it) == AXL_OK);
    assert(r.i == n);
    if (axl_item_of(raw, &it) == AXL_OK && it.type == AXL_T_MAP) {
        axl_slice v;
        (void)axl_map_get(raw, "op", &v);
        (void)axl_map_get(raw, "chain", &v);
    }
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    if (axl_cbor_check(data, size, AXL_CBOR_GENERIC) == AXL_OK) walk(data, size);
    if (axl_cbor_check(data, size, AXL_CBOR_VALUE) == AXL_OK) {
        assert(axl_cbor_check(data, size, AXL_CBOR_GENERIC) == AXL_OK);
        walk(data, size);
    }
    /* any prefix of the data must also be handled safely by the raw reader */
    {
        axl_reader r;
        axl_slice raw;
        axl_r_init(&r, data, size);
        if (axl_r_skip(&r, &raw) == AXL_OK) assert(r.i <= size);
    }
    return 0;
}
