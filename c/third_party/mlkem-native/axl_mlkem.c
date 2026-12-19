/* ML-KEM-768 (FIPS 203) for the hybrid handshakes of AXL: one translation unit that builds the
 * vendored mlkem-native (portable C backend) and exposes three functions to the AXL core.
 * Compiled only with AXL_HYBRID. Nothing of the algorithm is written here. */
#ifdef AXL_HYBRID
/* GCC would merge the frames of decryption and re-encryption into one and so add their stack
 * use; kept apart, decapsulation needs about 3.7 kB less stack (measured on Cortex-M4:
 * bench/stack.c). The generated code is otherwise the same. */
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize("conserve-stack")
#endif
#define MLK_CONFIG_FILE "axl_mlkem_config.h"
#include "mlkem_native.c"
#include "mlkem_native.h"
#include "axl_internal.h"

#if AXL_MLKEM_PUB != MLKEM768_PUBLICKEYBYTES || AXL_MLKEM_PRIV != MLKEM768_SECRETKEYBYTES || \
    AXL_MLKEM_CT != MLKEM768_CIPHERTEXTBYTES
#error "ML-KEM-768 sizes in axl_internal.h do not match mlkem-native"
#endif

int axl_mlkem_keypair(uint8_t pk[AXL_MLKEM_PUB], uint8_t sk[AXL_MLKEM_PRIV], const uint8_t seed[64])
{
    return axl_mlk_keypair_derand(pk, sk, seed) ? AXL_E_NOISE : AXL_OK;
}

int axl_mlkem_check_pk(const uint8_t pk[AXL_MLKEM_PUB])
{
    return axl_mlk_check_pk(pk) ? AXL_E_KEY : AXL_OK;
}

/* Checks the public key first (FIPS 203 section 7.2: modulus check). */
int axl_mlkem_encaps(uint8_t ct[AXL_MLKEM_CT], uint8_t ss[32], const uint8_t pk[AXL_MLKEM_PUB],
                     const uint8_t m[32])
{
    return axl_mlk_enc_derand(ct, ss, pk, m) ? AXL_E_KEY : AXL_OK;
}

int axl_mlkem_decaps(uint8_t ss[32], const uint8_t ct[AXL_MLKEM_CT], const uint8_t sk[AXL_MLKEM_PRIV])
{
    return axl_mlk_dec(ss, ct, sk) ? AXL_E_NOISE : AXL_OK;
}
#else
typedef int axl_mlkem_not_built; /* ISO C forbids an empty translation unit */
#endif
