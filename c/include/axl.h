/*
 * AXL — Agent eXchange Language — portable C99 core (Nano profile and up).
 * Originated by Stijn Mollemans. Licensed Apache-2.0 (see LICENSE and NOTICE).
 *
 * Design rules:
 *   - C99, no malloc, no global mutable state (except the optional RNG hook).
 *   - All buffers are supplied by the caller. Every function returns AXL_OK (0)
 *     or a negative axl_status code.
 *   - Byte-compatible with the Python reference implementation in python/axl.
 *   - Cryptography comes from Monocypher 4 (X25519, Ed25519, ChaCha20-Poly1305)
 *     and the BLAKE2 reference code (BLAKE2s). Nothing is hand-written here.
 *   - Build with AXL_HYBRID (library and application alike) to add the hybrid
 *     handshakes: X25519 + ML-KEM-768 from the vendored mlkem-native. Leave it
 *     out for the Nano profile; a pre-shared key (the psk patterns) is always there.
 */
#ifndef AXL_H
#define AXL_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32) && defined(AXL_BUILD_SHARED)
#  define AXL_API __declspec(dllexport)
#elif defined(_WIN32) && defined(AXL_USE_SHARED)
#  define AXL_API __declspec(dllimport)
#else
#  define AXL_API
#endif

#define AXL_LIB_VERSION "0.2.0"
#define AXL_PROTOCOL_VERSION 1

/* ---- limits --------------------------------------------------------------- */

#define AXL_MAX_PLAINTEXT 65519u  /* 65535 - 16-byte tag */
#define AXL_MAX_NOISE_MSG 65535u
#define AXL_NANO_MAX 512u         /* Nano profile message limit (provisional) */
#define AXL_MAX_DEPTH 16          /* CBOR nesting limit, same as the reference */
#define AXL_MAX_CHAIN 8           /* capability chain length */
#ifndef AXL_REPLAY_WINDOW
#  define AXL_REPLAY_WINDOW 2048  /* datagram replay window in counters (spec: >= 2048) */
#endif
#if (AXL_REPLAY_WINDOW % 8) != 0 || AXL_REPLAY_WINDOW < 64
#  error "AXL_REPLAY_WINDOW must be a multiple of 8 and at least 64"
#endif

typedef enum {
    AXL_OK = 0,
    AXL_E_ARG = -1,      /* bad argument */
    AXL_E_SPACE = -2,    /* output buffer too small */
    AXL_E_CBOR = -3,     /* malformed or non-canonical CBOR */
    AXL_E_MSG = -4,      /* valid CBOR but not a valid AXL message */
    AXL_E_LIMIT = -5,    /* exceeds profile or Noise size limit */
    AXL_E_NOISE = -6,    /* handshake state or format error */
    AXL_E_DECRYPT = -7,  /* authentication failed */
    AXL_E_REPLAY = -8,   /* replayed or too old datagram */
    AXL_E_STATE = -9,    /* wrong call order (not our turn, failed earlier ...) */
    AXL_E_TOKEN = -10,   /* capability token invalid or not sufficient */
    AXL_E_HELLO = -11,   /* hello identity proof invalid */
    AXL_E_EARLY = -12,   /* message not allowed as replayable early data */
    AXL_E_RNG = -13,     /* no random source available */
    AXL_E_KEY = -14,     /* invalid public key (low-order point, or a bad ML-KEM key), or no pre-shared key for this peer */
    AXL_E_UNSUPPORTED = -15, /* not in this build (a hybrid pattern without AXL_HYBRID) */
    AXL_E_BUILD = -16    /* the application and the library were built with different AXL_HYBRID settings */
} axl_status;

AXL_API const char *axl_strerror(int status);

typedef struct {
    const uint8_t *p;
    size_t n;
} axl_slice;

/* ---- random source ---------------------------------------------------------
 * Needed only to create ephemeral keys (handshakes). On Linux, BSD, macOS and
 * Windows a default source is built in. On microcontrollers register the
 * hardware RNG once at start-up. The callback returns 0 on success.          */
typedef int (*axl_random_fn)(void *ctx, uint8_t *out, size_t n);
AXL_API void axl_set_random(axl_random_fn fn, void *ctx);
AXL_API int axl_random(uint8_t *out, size_t n);

/* ---- primitives (thin wrappers, exposed for bindings and tests) ----------- */
AXL_API void axl_blake2s(uint8_t out[32], const uint8_t *in, size_t n);
AXL_API void axl_x25519_public(uint8_t pub[32], const uint8_t priv[32]);
/* Ed25519: seed (32 bytes) -> secret key (64 bytes, seed||public) and public key */
AXL_API void axl_ed25519_keypair(uint8_t sk[64], uint8_t pk[32], const uint8_t seed[32]);
AXL_API void axl_ed25519_sign(uint8_t sig[64], const uint8_t sk[64], const uint8_t *msg, size_t n);
AXL_API int axl_ed25519_verify(const uint8_t sig[64], const uint8_t pk[32], const uint8_t *msg, size_t n);
/* Constant-time comparison: 1 if equal, 0 if not. Uses assembly where available. */
AXL_API int axl_ct_equal(const uint8_t *a, const uint8_t *b, size_t n);
AXL_API void axl_wipe(void *p, size_t n);
/* Name of the hot-path implementation compiled in: "c", "x86_64", "aarch64", ... */
AXL_API const char *axl_asm_backend(void);

/* ---- deterministic CBOR (RFC 8949 section 4.2) ---------------------------- */

typedef struct {
    uint8_t *buf;
    size_t cap;
    size_t len;
    int err; /* sticky: first error, then all writes are ignored */
} axl_writer;

AXL_API void axl_w_init(axl_writer *w, uint8_t *buf, size_t cap);
AXL_API void axl_w_uint(axl_writer *w, uint64_t v);
AXL_API void axl_w_int(axl_writer *w, int64_t v);
AXL_API void axl_w_bytes(axl_writer *w, const uint8_t *p, size_t n);
AXL_API void axl_w_text(axl_writer *w, const char *s, size_t n);
AXL_API void axl_w_str(axl_writer *w, const char *zstring);
AXL_API void axl_w_array(axl_writer *w, size_t count);
/* Map header. Entries MUST follow sorted by encoded key bytes; see axl_w_map_sorted. */
AXL_API void axl_w_map(axl_writer *w, size_t count);
AXL_API void axl_w_tag(axl_writer *w, uint64_t tag);
AXL_API void axl_w_bool(axl_writer *w, int v);
AXL_API void axl_w_null(axl_writer *w);
AXL_API void axl_w_float(axl_writer *w, double v); /* shortest exact form */
AXL_API void axl_w_raw(axl_writer *w, const uint8_t *p, size_t n);
/* Write a map from `count` key/value item pairs in any order (`pairs` holds
 * them back to back); sorts them canonically and rejects duplicates.
 * At most AXL_MAX_SORT pairs. */
#ifndef AXL_MAX_SORT
#  define AXL_MAX_SORT 32 /* stack use: 4 pointers per pair (1 kB on 64-bit, 512 B on 32-bit);
                             tokens need 11; lower it to 16 on tiny MCUs */
#endif
AXL_API void axl_w_map_sorted(axl_writer *w, const uint8_t *pairs, size_t len, size_t count);

/* Validation modes */
#define AXL_CBOR_GENERIC 0 /* rules of the reference decoder */
#define AXL_CBOR_VALUE 1   /* + AXL value rules: text map keys, finite floats,
                              only tag 1 (time) and the untrusted-text tag */
#define AXL_UNTRUSTED_TAG 41800u /* provisional */
#define AXL_MAX_TIME 253402300799ull

/* Check that buf holds exactly one canonical CBOR item. */
AXL_API int axl_cbor_check(const uint8_t *buf, size_t n, int mode);

typedef enum {
    AXL_T_UINT, AXL_T_NEGINT, AXL_T_BYTES, AXL_T_TEXT, AXL_T_ARRAY, AXL_T_MAP,
    AXL_T_TAG, AXL_T_FALSE, AXL_T_TRUE, AXL_T_NULL, AXL_T_FLOAT
} axl_type;

/* One item read from already validated CBOR. For bytes/text, s/len point at the
 * content; for arrays/maps, u is the count; for tags, u is the tag number and the
 * tagged item follows; for NEGINT, the value is -1 - u. raw spans the whole item
 * (including nested content). */
typedef struct {
    axl_type type;
    uint64_t u;
    double f;
    const uint8_t *s;
    size_t len;
    axl_slice raw;
} axl_item;

typedef struct {
    const uint8_t *p;
    size_t n, i;
} axl_reader;

AXL_API void axl_r_init(axl_reader *r, const uint8_t *p, size_t n);
/* Read the next item; containers are entered (next call reads their first child). */
AXL_API int axl_r_next(axl_reader *r, axl_item *it);
/* Skip the next complete item; optionally return its raw span. */
AXL_API int axl_r_skip(axl_reader *r, axl_slice *raw);
/* Look up a text key in a validated map item; out = raw value item. */
AXL_API int axl_map_get(axl_slice map, const char *key, axl_slice *out);
/* Decode a single validated item */
AXL_API int axl_item_of(axl_slice raw, axl_item *it);

/* ---- messages ------------------------------------------------------------- */

typedef enum {
    AXL_OP_HELLO = 0, AXL_OP_DISCOVER, AXL_OP_DESCRIBE, AXL_OP_CALL, AXL_OP_RESULT,
    AXL_OP_ERROR, AXL_OP_SUB, AXL_OP_EVENT, AXL_OP_CANCEL, AXL_OP_DELEGATE
} axl_op;

AXL_API const char *axl_op_name(int op);

enum {
    AXL_F_TO = 1u << 3, AXL_F_CAP = 1u << 4, AXL_F_ARGS = 1u << 5, AXL_F_RES = 1u << 6,
    AXL_F_ERR = 1u << 7, AXL_F_META = 1u << 8, AXL_F_EXT = 1u << 9
};

/* Decoded or to-be-encoded message. Optional fields are raw canonical CBOR items
 * (build them with axl_writer). `to` is either text (to_text) or a dictionary
 * index (to_is_index). */
typedef struct {
    uint8_t op;
    uint64_t id;
    uint32_t fields;      /* AXL_F_* bits of the optional fields present */
    int to_is_index;
    uint64_t to_index;
    axl_slice to_text;    /* text content (decode: also set for other string-like forms) */
    axl_slice to_raw;     /* raw item of `to` (decode only) */
    axl_slice cap, args, res, err, meta, ext;
} axl_msg;

AXL_API void axl_msg_init(axl_msg *m, int op, uint64_t id);
AXL_API void axl_msg_to(axl_msg *m, const char *target);
/* Encode to binary form. limit = profile limit (AXL_NANO_MAX or AXL_MAX_PLAINTEXT). */
AXL_API int axl_msg_encode(const axl_msg *m, uint8_t *out, size_t cap, size_t *out_len, size_t limit);
/* Decode and fully validate. Slices in m point into buf. */
AXL_API int axl_msg_decode(axl_msg *m, const uint8_t *buf, size_t n, size_t limit);

/* Accessors for bindings that cannot read C structs directly (Fortran, ctypes). */
AXL_API int axl_msg_get_op(const axl_msg *m);
AXL_API uint64_t axl_msg_get_id(const axl_msg *m);
/* Raw item of field `key` (3 = to ... 9 = ext); AXL_E_MSG if absent. */
AXL_API int axl_msg_field(const axl_msg *m, int key, axl_slice *out);
/* One-call encoder for the most common message: call/result/event/error with an
 * optional target and one raw CBOR body (args for call, res for result/event,
 * err for error). Pass target = NULL for none. */
AXL_API int axl_msg_simple(int op, uint64_t id, const char *target, size_t target_len,
                           const uint8_t *body, size_t body_len,
                           uint8_t *out, size_t cap, size_t *out_len, size_t limit);

/* ---- Noise (25519_ChaChaPoly_BLAKE2s, prologue "AXL/1") --------------------
 * Three families, chosen by the user and never negotiated (SPEC 5.5):
 *   classic            N K NN KK IK XX
 *   classic + shared   Npsk0 Kpsk0 NNpsk0 KKpsk0 IKpsk2 XXpsk3: a 32-byte pre-shared key is mixed
 *     key              in (axl_hs_set_psk). Same message sizes, except that a payload in a first
 *                      message without a key now carries a tag (+16 bytes). What follows the key in
 *                      the handshake, and everything after the handshake, stays secret from a
 *                      quantum computer as long as that key stays secret. The key covers a
 *                      handshake payload only from the point where it is mixed in: every message
 *                      for the psk0 patterns, from the second message for IKpsk2, and no handshake
 *                      payload for XXpsk3 and NNpsk2 (a payload before that point is readable by
 *                      anyone, or protected by X25519 only). Put nothing confidential there.
 *   hybrid             NNhfs KKhfs IKhfs XXhfs: X25519 + ML-KEM-768 (suite
 *                      25519+MLKEM768_ChaChaPoly_BLAKE2s). Needs AXL_HYBRID; the first message
 *                      grows by 1184 or 1200 bytes and the second by 1104. ML-KEM protects from
 *                      the second message on. STACK: a hybrid handshake needs up to 17.2 kB of
 *                      stack (Cortex-M4, GCC -Os; 20.9 kB with a compiler that does not know
 *                      GCC's conserve-stack) next to 2.9 kB of state: reserve 24 kB. Classic,
 *                      psk and reopening need 2 kB.
 *   reopening          NNpsk2: two small messages (64 and 48 bytes) keyed by the ticket both ends
 *                      kept from an earlier channel in any mode (axl_hs_ticket). No ML-KEM, no
 *                      signatures: the cheap way back to a peer that is already known.
 *
 * AXL_HYBRID changes the size of axl_handshake. Compile the application with the same setting as
 * the library (make: HYBRID=1 is the default and adds -DAXL_HYBRID; CMake passes it on). A
 * mismatch is refused by axl_hs_init with AXL_E_BUILD before anything is written.
 * To give up a handshake that will not be finished, wipe it: axl_wipe(&hs, sizeof hs).         */

typedef enum {
    AXL_NOISE_N = 0, AXL_NOISE_K, AXL_NOISE_NN, AXL_NOISE_KK, AXL_NOISE_IK, AXL_NOISE_XX,
    AXL_NOISE_NPSK0 = 6, AXL_NOISE_KPSK0, AXL_NOISE_NNPSK0, AXL_NOISE_KKPSK0, AXL_NOISE_IKPSK2,
    AXL_NOISE_XXPSK3,
    AXL_NOISE_NNHFS = 12, AXL_NOISE_KKHFS, AXL_NOISE_IKHFS, AXL_NOISE_XXHFS,
    AXL_NOISE_NNPSK2 = 16
} axl_pattern;
#define AXL_PATTERN_COUNT 17
#define AXL_PSK_LEN 32u
#define AXL_TICKET_ID_LEN 16u
#define AXL_MLKEM_PUB 1184u   /* ML-KEM-768 public key (FIPS 203) */
#define AXL_MLKEM_PRIV 2400u  /* ML-KEM-768 private key */
#define AXL_MLKEM_CT 1088u    /* ML-KEM-768 ciphertext */
/* Room for the largest handshake message with an empty payload (its tag included): classic and
 * psk 96 bytes, hybrid 1296 (first message of IKhfs). Add the length of the payload. */
#define AXL_HS_MSG_MAX_CLASSIC 96u
#define AXL_HS_MSG_MAX_HYBRID (AXL_HS_MSG_MAX_CLASSIC + AXL_MLKEM_PUB + 16u)
/* 1 if the hybrid patterns are in this build (AXL_HYBRID), else 0. */
AXL_API int axl_hybrid_available(void);

typedef struct {
    uint8_t priv[32];
    uint8_t pub[32];
} axl_keypair;

AXL_API int axl_keypair_generate(axl_keypair *kp);
AXL_API void axl_keypair_from_private(axl_keypair *kp, const uint8_t priv[32]);

typedef struct {
    uint8_t k[32];
    uint64_t n;
    uint8_t has_k;
} axl_cipher;

typedef struct {
    axl_cipher send, recv;
    uint8_t hh[32];          /* handshake hash (channel binding) */
    uint8_t rs[32], ls[32];  /* remote / local Noise static keys */
    uint8_t has_rs, has_ls;
    uint8_t initiator, one_way;
    uint8_t dgram;           /* set once switched to datagram mode */
    uint8_t unconfirmed;     /* reopened channel, responder: nothing is sent until the peer's first
                                message has shown that it holds the ticket key */
} axl_transport;

/* Chooses the pre-shared key for a peer (axl_hs_set_psk_fn). */
typedef int (*axl_psk_fn)(void *ctx, const uint8_t *rs, uint8_t psk[AXL_PSK_LEN]);

typedef struct {
    uint8_t ck[32], h[32];
    axl_cipher cs;
    axl_keypair s, e;
    uint8_t rs[32], re[32];
    uint8_t has_s, has_e, has_rs, has_re;
    uint8_t pattern, initiator, step, failed, done;
    uint8_t fixed_e;         /* test vectors only */
    axl_keypair fixed;
    uint8_t has_psk;         /* 1: key set, 2: mixed in (and wiped) */
    uint8_t psk[32];         /* pre-shared key (psk patterns) until it is mixed in */
    axl_psk_fn psk_fn;       /* chooses the key per peer (axl_hs_set_psk_fn) */
    void *psk_ctx;
#ifdef AXL_HYBRID
    uint8_t has_kem;         /* 1: our ML-KEM private key is in kem.sk; 2: the peer's public key is in kem.re1 */
    uint8_t fixed_kem;       /* test vectors only */
    uint8_t kem_coins[96];   /* test vectors only: key seed (64) and encapsulation randomness (32) */
    union {
        uint8_t sk[AXL_MLKEM_PRIV];   /* initiator: our one-time ML-KEM private key */
        uint8_t re1[AXL_MLKEM_PUB];   /* responder: the initiator's one-time ML-KEM public key */
    } kem;
#endif
} axl_handshake;

/* s: our static key or NULL; rs: remote static public key or NULL.
 * If rs is given for a pattern in which the peer also sends its static key
 * (XX, or IK as responder), it is a pin: the handshake fails with AXL_E_KEY
 * unless the peer presents exactly that key. */
AXL_API int (axl_hs_init)(axl_handshake *hs, int pattern, int initiator,
                          const axl_keypair *s, const uint8_t *rs);
/* The same, with the caller's sizeof(axl_handshake): AXL_E_BUILD, and nothing written, if the
 * library was built with another AXL_HYBRID setting. C callers get this check through the macro
 * below; bindings that take the size from axl_sizeof_handshake() call axl_hs_init itself. */
AXL_API int axl_hs_init_sized(axl_handshake *hs, size_t size, int pattern, int initiator,
                              const axl_keypair *s, const uint8_t *rs);
#define axl_hs_init(hs, pattern, initiator, s, rs) \
    axl_hs_init_sized((hs), sizeof(axl_handshake), (pattern), (initiator), (s), (rs))
/* Set the 32-byte pre-shared key of a psk pattern. Call it after axl_hs_init and before the
 * message that mixes the key in: at the start for Npsk0, Kpsk0, NNpsk0 and KKpsk0. Other patterns
 * refuse it, and so does a handshake that has already mixed its key in (AXL_E_STATE). */
AXL_API int axl_hs_set_psk(axl_handshake *hs, const uint8_t psk[AXL_PSK_LEN]);
/* One key per peer: instead of a key, give a function that is asked for it at the moment the
 * handshake needs it. rs is the peer's static key (NULL if the pattern sends none); fill psk and
 * return 0, or return non-zero if this peer has no key (the handshake then fails with AXL_E_KEY).
 * This is how an IKpsk2 or XXpsk3 responder chooses the key once it knows who is calling. */
AXL_API int axl_hs_set_psk_fn(axl_handshake *hs, axl_psk_fn fn, void *ctx);
/* The peer's static key, once the handshake has it; AXL_E_STATE before that. */
AXL_API int axl_hs_remote_static(const axl_handshake *hs, uint8_t rs[32]);
/* Ticket to reopen this channel later (SPEC 5.8). Call it when the handshake is done and before
 * axl_hs_split; both ends get the same 16-byte id and 32-byte key.
 *  - Keep a ticket only once the peer's hello has been verified on the new channel (the identity
 *    is proven after the split); wipe it if that fails. Keep it with what the channel proved.
 *  - Only the initiator of the original channel reopens it, and only its responder answers: a
 *    device that would do both with one ticket could be made to talk to itself.
 *  - To reopen: pattern AXL_NOISE_NNPSK2. The initiator sends the id as the payload of the first
 *    message (readable by anyone: it is a name, not a secret) and sets the key with
 *    axl_hs_set_psk; the responder looks the id up and sets the key before it writes.
 *  - The responder's transport sends nothing until one message from the initiator has been
 *    decrypted (AXL_E_STATE before that): that message proves the initiator holds the key. Use
 *    up the old ticket and keep the next one only then.
 *  - A ticket is a secret, is used once, and the reopened channel gives the next one. Give it an
 *    end date (the reference uses 12 hours after the full handshake).
 * Not for the one-message patterns (AXL_E_STATE). */
AXL_API int axl_hs_ticket(const axl_handshake *hs, uint8_t id[AXL_TICKET_ID_LEN], uint8_t key[AXL_PSK_LEN]);
/* Test vectors only: use a fixed ephemeral key. Build firmware with
 * -DAXL_NO_TEST_HOOKS to leave these functions out. */
#ifndef AXL_NO_TEST_HOOKS
AXL_API void axl_hs_fixed_ephemeral(axl_handshake *hs, const axl_keypair *e);
/* Test vectors only (hybrid): fixed ML-KEM key seed (64 bytes) and encapsulation randomness (32).
 * AXL_E_UNSUPPORTED without AXL_HYBRID. */
AXL_API int axl_hs_fixed_kem(axl_handshake *hs, const uint8_t seed[64], const uint8_t m[32]);
#endif
AXL_API int axl_hs_write(axl_handshake *hs, const uint8_t *payload, size_t plen,
                         uint8_t *out, size_t cap, size_t *out_len);
AXL_API int axl_hs_read(axl_handshake *hs, const uint8_t *msg, size_t n,
                        uint8_t *payload, size_t cap, size_t *plen);
AXL_API int axl_hs_done(const axl_handshake *hs);
AXL_API int axl_hs_my_turn(const axl_handshake *hs);
/* After completion: move keys into a transport and wipe the handshake. */
AXL_API int axl_hs_split(axl_handshake *hs, axl_transport *t);

/* Stream mode (TCP, WebSocket, stdio, serial): implicit nonces, ciphertext = plaintext + 16. */
AXL_API int axl_tr_encrypt(axl_transport *t, const uint8_t *pt, size_t n,
                           uint8_t *out, size_t cap, size_t *out_len);
AXL_API int axl_tr_decrypt(axl_transport *t, const uint8_t *ct, size_t n,
                           uint8_t *out, size_t cap, size_t *out_len);

/* Datagram mode (UDP, LoRa, sound): packet = 8-byte BE counter || ciphertext. */
typedef struct {
    axl_transport *t;
    uint64_t send_n;
    uint64_t max;
    uint8_t has_max;
    uint8_t bits[AXL_REPLAY_WINDOW / 8];
} axl_datagram;

/* Switches the transport to datagram mode for good (refused if stream mode was used,
 * because both modes share the keys). */
AXL_API int axl_dg_init(axl_datagram *d, axl_transport *t);
AXL_API int axl_dg_encrypt(axl_datagram *d, const uint8_t *pt, size_t n,
                           uint8_t *out, size_t cap, size_t *out_len);
AXL_API int axl_dg_decrypt(axl_datagram *d, const uint8_t *pkt, size_t n,
                           uint8_t *out, size_t cap, size_t *out_len);

/* ---- capability tokens (verification only) -------------------------------- */

/* Verify chain[0..n) (root first) for `op` on `target` with arguments `args`
 * (raw CBOR map item, or empty slice; anything else that is not a canonical AXL
 * value is refused). verifier: our own Ed25519 key or NULL.
 * On success *leaf (optional) is set to the leaf token. */
AXL_API int axl_token_verify(const axl_slice *chain, size_t n,
                             const uint8_t root[32], const uint8_t holder[32],
                             int op, const char *target, size_t target_len,
                             axl_slice args, int64_t now, const uint8_t *verifier,
                             axl_slice *leaf);
/* Issue (sign) a token, byte-identical to python/axl/token.py issue().
 * ops_mask: bit (1 << op) per allowed verb. nbf: pass AXL_NO_NBF for none.
 * rsc, nonce12, parent: NULL for none. lim: raw CBOR map {"name": [lo, hi]} or empty. */
#define AXL_NO_NBF INT64_MIN
AXL_API int axl_token_issue(const uint8_t issuer_sk[64], const uint8_t aud[32],
                            const char *to, uint32_t ops_mask, int64_t exp, int64_t nbf,
                            const uint8_t *rsc, const uint8_t *nonce12, axl_slice lim,
                            const axl_slice *parent, uint8_t *out, size_t cap, size_t *out_len);
/* Extract the token chain from a message's cap field ({"chain": [bytes...]}). */
AXL_API int axl_cap_chain(axl_slice cap, axl_slice *chain, size_t max, size_t *n);
AXL_API void axl_token_hash(uint8_t out[32], axl_slice token);

/* ---- session helpers ------------------------------------------------------ */

/* Build hello: {"v":1,"op":"hello","id":0,"ext":{"key":pk,"sig":sig}} (+ meta raw item if given). */
AXL_API int axl_hello_build(const axl_transport *t, const uint8_t ed_sk[64],
                            axl_slice meta, uint8_t *out, size_t cap, size_t *out_len, size_t limit);
/* Verify a decoded hello against this channel. own_pk: our Ed25519 key (reflection check). */
AXL_API int axl_hello_verify(const axl_transport *t, const axl_msg *m,
                             const uint8_t own_pk[32], uint8_t peer_pk[32]);
/* One-way patterns (N, K) and early data can be replayed by anyone who recorded
 * them. The sender puts a counter in meta.seq; the receiver keeps `next` (start
 * at 0, store it in flash if reports must survive a reboot) and accepts a
 * message only if its meta.seq >= *next. Returns AXL_E_REPLAY otherwise, and
 * AXL_E_MSG if the message has no unsigned meta.seq. */
AXL_API int axl_seq_accept(uint64_t *next, const axl_msg *m);
/* Decode a 0-RTT payload, refusing anything but hello and discover. */
AXL_API int axl_accept_early(axl_msg *m, const uint8_t *payload, size_t n, size_t limit);
/* 2-byte big-endian length framing for stream links */
AXL_API int axl_frame(const uint8_t *data, size_t n, uint8_t *out, size_t cap, size_t *out_len);
/* Returns AXL_OK and sets msg/consumed if a full frame is in buf, AXL_E_SPACE if incomplete. */
AXL_API int axl_unframe(const uint8_t *buf, size_t n, axl_slice *msg, size_t *consumed);

/* ---- Pico: an installed key instead of a handshake (SPEC 5.7) --------------
 * For chips that are too small for public-key arithmetic (8-bit, 2 kB of RAM). A 32-byte key
 * and its 8-byte label are installed once, over a cable, when the device is paired with its
 * gateway. Packets are sealed with XChaCha20-Poly1305 under that key. A session costs two short
 * packets and no arithmetic worth naming:
 *
 *   gateway                                   device
 *   axl_pico_open    -- open (18 bytes) -->   axl_pico_accept
 *   axl_pico_finish  <- accept (34 bytes) --
 *   axl_pico_seal    -- data packets ----->   axl_pico_unseal   (and the other way round)
 *
 * Given up against the Noise profiles: forward secrecy (a key read out of the chip opens every
 * recording of that chip), identity by signature, and capability tokens on the device (its
 * gateway checks them, as an adapter does). One key per device, never a shared one.
 *
 * THE BOOT COUNTER. `boot` must be a number this device has never used before with this key:
 * read it from EEPROM at power-up, add one, store it, read it back, and only then call
 * axl_pico_device. If a value is ever used twice, recorded commands can be replayed and the
 * encryption of the device's answers breaks. If the stored counter is lost, pair again with a
 * new key.                                                                                   */

#define AXL_PICO_VERSION 1
#define AXL_PICO_MAX 128u      /* Pico profile message limit */
#define AXL_PICO_KEY 32u
#define AXL_PICO_KID 8u        /* label of the key; not secret */
#define AXL_PICO_KNOCK 10u     /* device asks its gateway to open a session */
#define AXL_PICO_OPEN 18u
#define AXL_PICO_ACCEPT 34u
#define AXL_PICO_OVERHEAD 21u  /* data packet: type, 4-byte counter, ..., 16-byte tag */

typedef struct {
    uint8_t key[AXL_PICO_KEY];
    uint8_t kid[AXL_PICO_KID];
    uint8_t n[16];         /* live session: gateway's 8 bytes, device's 8 bytes */
    uint8_t next[16];      /* offered session, not yet proven by the other side */
    uint32_t tx, rx;       /* last counter sent, last counter accepted */
    uint32_t boot, count;  /* device: boot counter, sessions offered since this boot */
    uint8_t seen[8];       /* gateway: the highest device half accepted so far (keep it across
                              restarts: copy it out after axl_pico_finish, back in after
                              axl_pico_gateway) */
    uint8_t device, live, pending;
} axl_pico;

AXL_API int axl_pico_device(axl_pico *p, const uint8_t kid[AXL_PICO_KID],
                            const uint8_t key[AXL_PICO_KEY], uint32_t boot);
AXL_API int axl_pico_gateway(axl_pico *p, const uint8_t kid[AXL_PICO_KID],
                             const uint8_t key[AXL_PICO_KEY]);
/* Gateway: write the opening packet. nonce: 8 fresh random bytes, or NULL to take them from
 * axl_random. The session in use, if any, stays until axl_pico_finish succeeds. */
AXL_API int axl_pico_open(axl_pico *p, const uint8_t *nonce, uint8_t out[AXL_PICO_OPEN]);
/* Device: answer an opening packet. AXL_E_KEY: the packet is for another key. The session in
 * use stays until the gateway's first genuine packet of the new one arrives. open and out may
 * be the same buffer. */
AXL_API int axl_pico_accept(axl_pico *p, const uint8_t *open, size_t n, uint8_t out[AXL_PICO_ACCEPT]);
/* Gateway: check the device's answer (it proves that the device holds the key and saw this
 * opening packet). AXL_E_DECRYPT if it does not. AXL_E_REPLAY if the device's half of the
 * session is not above the last one accepted: an answer that arrived late, or a device whose
 * boot counter went back (then stop using it and pair it again). */
AXL_API int axl_pico_finish(axl_pico *p, const uint8_t *accept, size_t n);
AXL_API int axl_pico_live(const axl_pico *p);
/* Seal one message (at most AXL_PICO_MAX bytes) into a packet of n + AXL_PICO_OVERHEAD bytes.
 * In place is allowed: pt == out + 5. */
AXL_API int axl_pico_seal(axl_pico *p, const uint8_t *pt, size_t n,
                          uint8_t *out, size_t cap, size_t *out_len);
/* Open a packet. Counters only go up, there is no reordering window: a packet is accepted once
 * and never after a later one. AXL_E_REPLAY: its counter is not above the last one accepted (it
 * is then not examined further). AXL_E_DECRYPT: not genuine. Nothing is written to out unless
 * the packet is accepted. In place is allowed: out == pkt + 5. */
AXL_API int axl_pico_unseal(axl_pico *p, const uint8_t *pkt, size_t n,
                            uint8_t *out, size_t cap, size_t *out_len);
/* Device: a 10-byte request to its gateway to open a session (not secret, proves nothing). */
AXL_API int axl_pico_knock(const axl_pico *p, uint8_t out[AXL_PICO_KNOCK]);
/* Gateway: AXL_OK if pkt is a knock for this key. */
AXL_API int axl_pico_is_knock(const axl_pico *p, const uint8_t *pkt, size_t n);
AXL_API size_t axl_sizeof_pico(void);

/* sizes, for bindings that allocate opaque storage (Fortran, Python ctypes) */
AXL_API size_t axl_sizeof_handshake(void);
AXL_API size_t axl_sizeof_transport(void);
AXL_API size_t axl_sizeof_datagram(void);
AXL_API size_t axl_sizeof_msg(void);

#ifdef __cplusplus
}
#endif
#endif /* AXL_H */
