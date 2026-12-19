/* libFuzzer target: the Pico profile (SPEC 5.7) on attacker-chosen bytes.
 * Modes (first byte): bytes as an opening packet and as a data packet for a device; bytes as
 * the answer to an opening packet for a gateway; bytes as a data packet in a live session, for
 * both sides; and bytes as a message that the gateway seals, so that the example device's
 * handling of what a key holder may send is reached too. Whatever the device answers must be a
 * genuine packet that holds a valid AXL message. */
#include <stdlib.h>
#define PICO_FREEZER_FIRMWARE
#include "../examples/pico_freezer.c"

static const uint8_t KID[8] = {1, 2, 3, 4, 5, 6, 7, 8};

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    static uint8_t in[512], out[AXL_PICO_MAX + AXL_PICO_OVERHEAD], text[512];
    uint8_t key[32], gn[8], o[AXL_PICO_OPEN];
    freezer f;
    axl_pico g;
    axl_msg m;
    size_t n, tn;
    int mode;
    if (size < 1 || size > sizeof in) return 0;
    mode = data[0] % 4;
    data++; size--;
    memset(key, 0x11, sizeof key);
    memset(gn, 0x22, sizeof gn);
    if (freezer_start(&f, KID, key, 3) || axl_pico_gateway(&g, KID, key)) abort();
    if (mode == 0) {
        memcpy(in, data, size);
        freezer_handle(&f, in, size, out, sizeof out, &n);
        memcpy(in, data, size);
        freezer_handle(&f, in, size, out, sizeof out, &n);
        return 0;
    }
    if (axl_pico_open(&g, gn, o)) abort();
    if (mode == 1) {
        (void)axl_pico_finish(&g, data, size);
        (void)axl_pico_unseal(&g, data, size, text, sizeof text, &tn);
        return 0;
    }
    memcpy(in, o, sizeof o);
    freezer_handle(&f, in, sizeof o, out, sizeof out, &n);
    if (n != AXL_PICO_ACCEPT || axl_pico_finish(&g, out, n)) abort();
    if (mode == 2) {
        (void)axl_pico_unseal(&g, data, size, text, sizeof text, &tn);
        memcpy(in, data, size);
        freezer_handle(&f, in, size, out, sizeof out, &n); /* a recorded genuine packet is answered once */
        memcpy(in, data, size);
        freezer_handle(&f, in, size, out, sizeof out, &n);
        if (n && !(size == AXL_PICO_OPEN && data[0] == 0x50)) abort(); /* and never a second time
                                                   (an opening packet gets a new offer every time) */
        return 0;
    }
    if (size > AXL_PICO_MAX) return 0;
    if (axl_pico_seal(&g, data, size, in, sizeof in, &n)) abort();
    freezer_handle(&f, in, n, out, sizeof out, &n);
    if (n && (axl_pico_unseal(&g, out, n, text, sizeof text, &tn) || axl_msg_decode(&m, text, tn, AXL_PICO_MAX)))
        abort();
    return 0;
}
