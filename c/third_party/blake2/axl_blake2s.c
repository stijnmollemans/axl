/* Build wrapper: the BLAKE2 reference code expects <stdint.h> to be included
 * by its host (as pyblake2 and the upstream test harness do). The vendored
 * files stay byte-for-byte unchanged. */
#include <stdint.h>
#include "blake2s-ref.c"
