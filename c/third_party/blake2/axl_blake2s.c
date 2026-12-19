/* Build wrapper: the BLAKE2 reference code expects <stdint.h> to be included
 * by its host (as pyblake2 and the upstream test harness do). The vendored
 * files stay byte-for-byte unchanged. */
#include <stdint.h>
#if defined(_MSC_VER) && !defined(__cplusplus) && !defined(BLAKE2_LOCAL_INLINE)
#  define BLAKE2_LOCAL_INLINE(type) static __inline type
#endif
#include "blake2s-ref.c"
