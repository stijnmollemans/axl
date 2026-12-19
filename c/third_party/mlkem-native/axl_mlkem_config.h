/* Build configuration of mlkem-native for AXL: ML-KEM-768 only, portable C, no assembly files,
 * no random source of its own (AXL passes the random bytes in), no heap.
 * See mlkem_native.h and the upstream mlkem_native_config.h for what each option means. */
#ifndef AXL_MLKEM_CONFIG_H
#define AXL_MLKEM_CONFIG_H

#define MLK_CONFIG_PARAMETER_SET 768
#define MLK_CONFIG_NAMESPACE_PREFIX axl_mlk
#define MLK_CONFIG_NO_RANDOMIZED_API          /* only keypair_derand / enc_derand / dec */
#define MLK_CONFIG_SERIAL_FIPS202_ONLY        /* one Keccak state at a time: less stack on chips */
#define MLK_CONFIG_INTERNAL_API_QUALIFIER static
#define MLK_CONFIG_EXTERNAL_API_QUALIFIER static

/* Wipe with the same routine as the rest of AXL (Monocypher's crypto_wipe), so no inline assembly
 * or operating-system call is needed on any target. */
#define MLK_CONFIG_CUSTOM_ZEROIZE
#if !defined(__ASSEMBLER__)
#include <stddef.h>
#include "axl.h"
#include "src/sys.h"
static MLK_INLINE void mlk_zeroize(void *ptr, size_t len) { axl_wipe(ptr, len); }
#endif

#endif
