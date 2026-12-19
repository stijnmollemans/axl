/* libFuzzer target: capability token chain verification. The input is split
 * into up to 8 tokens (2-byte length prefixes) followed by an args item. */
#include "axl.h"
#include <string.h>

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    axl_slice chain[AXL_MAX_CHAIN], args = {0, 0}, leaf;
    size_t n = 0, i = 0;
    uint8_t root[32], holder[32];
    if (size < 65) return 0;
    memcpy(root, data, 32); memcpy(holder, data + 32, 32);
    int op = data[64] % 10;
    i = 65;
    while (n < AXL_MAX_CHAIN && size - i >= 2) {
        size_t len = (size_t)data[i] << 8 | data[i + 1];
        i += 2;
        if (len > size - i) break;
        chain[n].p = data + i; chain[n].n = len; n++;
        i += len;
    }
    if (i < size) { args.p = data + i; args.n = size - i; }
    if (args.n && axl_cbor_check(args.p, args.n, AXL_CBOR_VALUE) != AXL_OK) args.n = 0;
    (void)axl_token_verify(chain, n, root, holder, op, "lamp.set", 8, args, 1700000000, root, &leaf);
    return 0;
}
