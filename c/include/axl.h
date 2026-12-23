/*
 * AXL — Agent eXchange Language — portable C99 core (Nano profile and up).
 * Originated by Stijn Mollemans. Licensed Apache-2.0 (see LICENSE and NOTICE).
 *
 * Design rules:
 *   - C99, no malloc, no global mutable state (except the optional RNG hook).
 *   - All buffers are supplied by the caller. Every function returns AXL_OK (0)
 *     or a negative axl_status code.
 *   - Byte-compatible with the Python reference implementation in python/volmandaat.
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

#define AXL_LIB_VERSION "1.0.0"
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
    AXL_E_BUILD = -16,   /* the application and the library were built with different settings (AXL_HYBRID,
                            AXL_GUARD_CHAIN, AXL_GUARD_SUMS) */
    AXL_E_REVOKED = -17, /* the right, or one it was delegated from, was withdrawn (error code "revoked") */
    AXL_E_BUDGET = -18,  /* the call does not fit the budget of the right ("over_budget") */
    AXL_E_APPROVAL = -19,/* the call needs a signed approval that was not sent ("approval_required") */
    AXL_E_FULL = -20     /* no room left in a table of the device; nothing was changed ("unavailable") */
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
/* Encode to binary form. limit = profile limit (AXL_NANO_MAX or AXL_MAX_PLAINTEXT). What m points at
 * may not lie in out: a message that is passed on, or an answer that repeats part of the request,
 * needs a second buffer (AXL_E_ARG). */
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

/* ---- capability tokens ------------------------------------------------------ */

/* Verify chain[0..n) (root first) for `op` on `target` with arguments `args`
 * (raw CBOR map item, or empty slice; anything else that is not a canonical AXL
 * value is refused). verifier: our own Ed25519 key or NULL.
 * target may not be NULL (AXL_E_ARG): a message whose `to` is a number (to_is_index) has no text, so
 * look the name up in the agreed dictionary first; pass "" for a verb without a target.
 * On success *leaf (optional) is set to the leaf token. */
AXL_API int axl_token_verify(const axl_slice *chain, size_t n,
                             const uint8_t root[32], const uint8_t holder[32],
                             int op, const char *target, size_t target_len,
                             axl_slice args, int64_t now, const uint8_t *verifier,
                             axl_slice *leaf);
/* Issue (sign) a token, byte-identical to python/volmandaat/token.py issue().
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

/* ---- certainty around one action (SPEC 5.9 to 5.12) -------------------------
 *
 * Four things a signed right with limits does not give by itself:
 *   a budget      (token field bud): at most so many calls, or so much, in total or per period
 *   an approval   (token field apr): a second person signs one exact call (four eyes), or several do
 *   a withdrawal  : a signed record stops a right and everything delegated from it
 *   a receipt     : the device signs what it ran, for whom, with what result, and when
 *
 * axl_token_verify refuses a right that carries a budget or an approval rule, because it does
 * not enforce them. A device that wants these rights, or a list of withdrawn rights, calls
 * axl_guard_check in place of axl_token_verify, for EVERY message that carries a capability.
 *
 * The device keeps three small tables. The application owns their memory (no malloc) and their
 * storage: a table is plain data, so the rows can be written to flash and read back as they are.
 * Every function that changes a table sets its `dirty` flag. The rule for the application:
 *
 *     write a dirty table to storage BEFORE you start the tool or send the answer, then clear
 *     the flag. If the write fails, do not start the tool, and answer "unavailable".
 *
 * What is in memory is then never behind what was acted on. A count or a used approval that
 * was not saved stays in memory until the next restart, which is the safe side. Only these
 * functions change a row, and only when they set the flag: a check that is refused and a dry
 * run change nothing at all.
 *
 * Storage is the application's to protect. Write a table so that a power cut leaves the old or
 * the new one, never half of each, and keep axl_table_digest with it: an empty or half-written
 * table that is read back as "no rows" would set every count to zero and forget every
 * withdrawal. If a table cannot be read back, the device must not serve these rights.
 *
 * The clock. Every row is kept until the right it belongs to has ended, and `now` decides when
 * that is. Give these functions a clock that does not go backward: keep the highest time you
 * have seen with the tables, and when the clock is behind it (an empty battery, a reset), use
 * the stored time or refuse until the time is known again. A clock that runs AHEAD for a moment:
 * a row is not wiped when its time has passed, it only stops taking room, and its place is given
 * away last, to a row that needs one. If that happens and the clock is then set right, no call is
 * run on what was lost: a count or a used approval finds no room to start again (AXL_E_FULL), and
 * the list of withdrawals answers AXL_E_FULL for every right that is not on it, until the lost row's
 * time has passed. The list knows this in memory only (`given`), not after a restart, so do not take
 * a time from the network that jumps further than you can check. A budget per period that was used
 * while the clock ran ahead goes on in that later period: until that date the right has the budget
 * of one period and no more.
 *
 * Room. Every token may have a number of rows beneath it (its share); when that is used up, a
 * new withdrawal beneath it withdraws that token itself in their place (axl_revoke_result:
 * did_collapse), and a new budget beneath it is refused (AXL_E_FULL). A quarter of the list of
 * withdrawals is kept for the owner. In a small table this comes soon: with 8 rows and the
 * default shares the fourth withdrawal beneath one right withdraws that right, and two holders
 * can use all the room that is not the owner's. Size the table for the withdrawals you expect
 * between the start and the end of the rights you issue, issue rights that end soon, or pass
 * your own shares. Tell the sender when did_collapse is set: more was withdrawn than was asked.
 *
 * What a chip does differently from the Python reference, on purpose:
 *   - A chain may hold at most AXL_GUARD_CHAIN tokens (the reference: 8). Every row stores the
 *     hashes of the tokens above it, and that is what the limit keeps small.
 *   - Budgets count whole numbers only (cents, millilitres), as SPEC 5.9 advises for devices
 *     without exact decimals. A call whose counted argument is not a whole number below 2^53 is
 *     refused with AXL_E_BUDGET. Whenever the chip accepts, it counts what the reference counts.
 *   - A budget may add up at most AXL_GUARD_SUMS arguments (the reference: 8). A right that
 *     asks for more is refused: the device never honours a right whose terms it cannot enforce.
 * A right that carries a budget or an approval rule covers calls (and discover and describe),
 * no other verb: a subscription cannot be counted or approved, so it is refused (SPEC 5.9).
 * These functions are not reentrant: one call at a time per table. */

#ifndef AXL_GUARD_CHAIN
#  define AXL_GUARD_CHAIN 4  /* longest chain a guarded device accepts: 1 to AXL_MAX_CHAIN */
#endif
#ifndef AXL_GUARD_SUMS
#  define AXL_GUARD_SUMS 4   /* arguments one budget can add up: 1 to 8 */
#endif
#define AXL_RECORD_MAX 512u          /* bytes of an approval, a receipt or a withdrawal */
#define AXL_APPROVALS_MAX 8u         /* approvals in one message (ext.apr) */
#define AXL_APPROVAL_MAX_LIFE 86400  /* seconds an approval may still have to run when it is used */

#define AXL_ROW_USED 1u   /* the row holds something */
#define AXL_ROW_OWNER 2u  /* a withdrawal signed by the owner: counts against no token */

/* One row of a table: something the device remembers until `exp`. path holds the hashes of the
 * tokens above (root first), so the room beneath every token can be bounded (SPEC 5.11, Room). */
typedef struct {
    uint8_t key[32];                    /* token hash, or the hash of a used approval */
    uint8_t path[AXL_GUARD_CHAIN][32];
    int64_t exp;
    uint8_t depth;                      /* entries of path in use */
    uint8_t flags;                      /* AXL_ROW_USED, AXL_ROW_OWNER; 0 = free */
} axl_row;

typedef struct {
    axl_row row;
    uint64_t n;                         /* calls counted */
    uint64_t sum[AXL_GUARD_SUMS];       /* in the order of the names in the token's bud.sum */
    int64_t start;                      /* bud.per: first second of the period these counts are for */
} axl_budget_row;

#define AXL_TABLE_REVOKED 1   /* rows: axl_row */
#define AXL_TABLE_BUDGETS 2   /* rows: axl_budget_row */
#define AXL_TABLE_APPROVALS 3 /* rows: axl_row */

typedef struct {
    void *rows;          /* the application's array of axl_row or axl_budget_row */
    size_t size;         /* rows in that array */
    size_t stride;       /* bytes per row */
    size_t reserve;      /* size / 4: rows kept free for the owner's own */
    uint16_t share[4];   /* rows beneath one token, by its depth: owner-issued, delegated, ... */
    int kind;
    int dirty;           /* set by every change; the application clears it after saving */
    int64_t given;       /* the latest end of a row whose place was given away (see "The clock") */
} axl_table;

/* Attach `size` rows (1 to 65535) to a table. load = 0: start empty. load = 1: `rows` holds what
 * was saved earlier; what cannot be a row is refused with AXL_E_ARG (the storage is damaged).
 * That check sees a broken row, not a missing one: compare axl_table_digest for that. After any
 * error the table is unusable, and every function that is given it answers AXL_E_ARG.
 * shares: rows that may exist beneath one token, for a token issued by the owner, one delegated
 * from it, one below that, and any deeper one; NULL picks the reference's 256, 64, 16, 4, scaled
 * down for a small table. Returns AXL_E_BUILD if application and library disagree on
 * AXL_GUARD_CHAIN or AXL_GUARD_SUMS. Use the macro. */
AXL_API int axl_table_init_sized(axl_table *t, int kind, void *rows, size_t size, const uint16_t *shares,
                                 int load, size_t row_bytes, size_t guard_chain);
#define axl_table_init(t, kind, rows, size, shares, load) \
    axl_table_init_sized((t), (kind), (rows), (size), (shares), (load), \
                         (kind) == AXL_TABLE_BUDGETS ? sizeof(axl_budget_row) : sizeof(axl_row), AXL_GUARD_CHAIN)
/* Rows that take room at time `now`: those whose time has not passed. */
AXL_API size_t axl_table_count(const axl_table *t, int64_t now);
/* 32 bytes (BLAKE2s) over the rows as they are and the build parameters. Store them with the
 * rows; after reading the rows back, attach them (load = 1) and compare. A difference means a
 * write that was cut off, a worn cell, or rows from firmware built with other parameters. It
 * is a check on accidents, not a protection against someone who can write the storage. Rows of
 * budgets stored by 0.8 do not fit any more: copy each field into the new axl_budget_row and leave
 * `start` 0. The rows of the other two tables are the same as then. */
AXL_API int axl_table_digest(const axl_table *t, uint8_t out[32]);

typedef struct {
    axl_table *revoked;    /* withdrawn rights, or NULL: this device keeps no such list */
    axl_table *budgets;    /* or NULL: a right with a budget is refused */
    axl_table *approvals;  /* or NULL: a right with an approval rule is refused */
    const uint8_t *root;   /* the owner's Ed25519 key */
    const uint8_t *device; /* this device's Ed25519 key (what rsc in a token or approval names) */
} axl_guard;

#define AXL_APR_KEYS 4u /* who may sign for one approval rule: the approver and up to 3 deputies */

typedef struct {
    const uint8_t *key[AXL_APR_KEYS]; /* 32 bytes each; they lie in the chain */
    size_t keys;                      /* how many people may sign */
    size_t need;                      /* how many of them must, each with their own key */
} axl_signers;

typedef struct {
    uint8_t act[32];       /* the hash that names this exact call (set when an approval rule applies) */
    uint8_t token[32];     /* AXL_E_REVOKED: the hash of the withdrawn token */
    size_t approvers;      /* AXL_E_APPROVAL: rules still waiting; AXL_OK: approvals used */
    uint8_t approver[AXL_APPROVALS_MAX][32]; /* the first person to ask for each rule, or who signed */
    axl_signers wanted[AXL_GUARD_CHAIN]; /* AXL_E_APPROVAL: per waiting rule everyone who has not signed
                            * yet, and how many of them still must */
    int64_t again;         /* AXL_E_BUDGET: when the next period of the budget starts, or 0 if this call
                            * will never fit this right (the answer carries it as meta.again) */
} axl_guard_report;

#define AXL_GUARD_DRY 0 /* check everything, change nothing (meta.dry) */
#define AXL_GUARD_RUN 1 /* count the call and use up the approvals: the tool is about to start */

/* Check a capability chain for one message, with everything SPEC 5.9 to 5.11 asks:
 *  1. the chain itself, as axl_token_verify does (AXL_E_TOKEN);
 *  2. no token in it was withdrawn (AXL_E_REVOKED; only a peer whose chain is otherwise in order
 *     learns this. AXL_E_FULL if the list lost a withdrawal, see "The clock");
 *  3. a right with a budget or an approval rule is refused (AXL_E_TOKEN) for a verb other than
 *     call, discover and describe, and for every verb if the table it needs is NULL;
 *  and for op == AXL_OP_CALL:
 *  4. the budget of every token in the chain (AXL_E_BUDGET; AXL_E_FULL if there is no room to
 *     count another one, or if a stored count cannot be right);
 *  5. the approval rule of every token: `ext` is the message's ext field (or empty), whose
 *     "apr" list holds the approvals sent along. AXL_E_MSG if that list is malformed,
 *     AXL_E_APPROVAL if one is missing: rep->act and rep->approver say what to ask for, which the
 *     answer carries as meta.apr = [{"k": key, "act": hash}], with "or": [keys] for the rest of
 *     rep->wanted[i].key and "n": rep->wanted[i].need if that is more than 1.
 * With AXL_GUARD_RUN the call is counted and the approvals are used up, all or nothing, and only
 * when the answer is AXL_OK. Call it once per run: not for an answer repeated for meta.idem.
 * rep may be NULL; target may not, as in axl_token_verify. */
AXL_API int axl_guard_check(const axl_guard *g, const axl_slice *chain, size_t n, const uint8_t holder[32],
                            int op, const char *target, size_t target_len, axl_slice args, axl_slice ext,
                            int64_t now, int mode, axl_guard_report *rep);

/* What is used of the budget of the token with this hash (of a budget per period: in the period it
 * was used last): AXL_OK, or AXL_E_ARG if nothing was counted yet. sums (optional) gets AXL_GUARD_SUMS values. */
AXL_API int axl_budget_used(const axl_table *t, const uint8_t token_hash[32], uint64_t *calls, uint64_t *sums);

/* Issue a token with a budget and/or an approval rule, byte-identical to python/volmandaat/token.py.
 * bud: raw CBOR map {"n": calls, "sum": {"name": max}, "per": seconds or "month"}; apr: raw CBOR map
 * {"k": key, "or": [keys], "n": signatures, "free": {"name": [lo, hi]}}; either may be empty. Otherwise as axl_token_issue. */
AXL_API int axl_token_issue_terms(const uint8_t issuer_sk[64], const uint8_t aud[32],
                                  const char *to, uint32_t ops_mask, int64_t exp, int64_t nbf,
                                  const uint8_t *rsc, const uint8_t *nonce12, axl_slice lim,
                                  axl_slice bud, axl_slice apr, const axl_slice *parent,
                                  uint8_t *out, size_t cap, size_t *out_len);

/* The 32-byte name of one exact call: BLAKE2s over {"to": tool, "args": arguments} in
 * deterministic CBOR. args: the raw args item of the message, or empty for none. */
AXL_API int axl_act_hash(uint8_t out[32], const char *to, size_t to_len, axl_slice args);

/* Sign an approval of one exact call (the approver's side). aud: the agent that will make the
 * call; rsc: the device; exp: keep it short (minutes). nonce12: 12 random bytes, or NULL to take
 * them from axl_random. The approver's software MUST build `to` and `args` from what it showed
 * the person, never from a hash someone else supplied. */
AXL_API int axl_approval_make(const uint8_t approver_sk[64], const char *to, size_t to_len, axl_slice args,
                              const uint8_t aud[32], const uint8_t rsc[32], int64_t exp,
                              const uint8_t *nonce12, uint8_t *out, size_t cap, size_t *out_len);

/* ---- withdrawing a right (SPEC 5.11) ---- */

typedef struct {
    uint8_t revoked[32];   /* the token the record withdraws */
    uint8_t by[32];        /* who signed it */
    uint8_t collapsed[32]; /* if did_collapse: the token that was withdrawn in place of the records beneath it */
    int stored;            /* 0: nothing needed storing (ended, for another device, covered already) */
    int did_collapse;
} axl_revoke_result;

/* Sign a withdrawal of `token`. It cannot be taken back. */
AXL_API int axl_revoke_make(const uint8_t signer_sk[64], axl_slice token, uint8_t *out, size_t cap, size_t *out_len);
/* Take the arguments of a call to "axl.revoke" apart: {"rec": record, "chain": [tokens]}.
 * AXL_E_MSG if they are anything else. */
AXL_API int axl_revoke_args(axl_slice args, axl_slice *record, axl_slice *chain, size_t max, size_t *n);
/* Take in a withdrawal. The record must be signed by an issuer in the chain (the root included)
 * or by the holder of the withdrawn token, and the chain must run from `root` down to that
 * token (AXL_E_TOKEN otherwise: nobody can withdraw a stranger's right). No capability is
 * needed to deliver one. device: this device's key, or NULL. owner: `root` is the device's
 * owner (and not the root of a side door), so its records use the reserved room. dry: check and
 * report, store nothing. AXL_E_FULL: the list has no room, and the right is NOT withdrawn. */
AXL_API int axl_revoke_add(axl_table *t, axl_slice record, const axl_slice *chain, size_t n,
                           const uint8_t root[32], const uint8_t *device, int owner, int64_t now, int dry,
                           axl_revoke_result *out);
/* AXL_E_REVOKED (and the token's hash, if `token` is given) if a token of the chain is on the list.
 * AXL_E_TOKEN for a chain of more than AXL_GUARD_CHAIN tokens: this device can neither store nor
 * find a withdrawal that deep, so it must not accept such a chain from axl_token_verify either.
 * AXL_E_FULL if a withdrawal was lost because the clock went back (see "The clock").
 * axl_guard_check does all of this; use this function only to look at the list. */
AXL_API int axl_revoke_hit(axl_table *t, const axl_slice *chain, size_t n, int64_t now, uint8_t *token);

/* ---- receipts (SPEC 5.12) ---- */

typedef struct {
    const uint8_t *by, *caller, *act, *res; /* 32 bytes each, inside the receipt */
    const uint8_t *log;                     /* 32 bytes, or NULL */
    uint64_t t;                             /* time of signing */
} axl_receipt;

/* Sign a receipt: this device ran the call `to`(`args`) for `caller` at time t with result `res`
 * (the raw res item of the answer). log32: hash of an entry of the device's log, or NULL.
 * nonce12 as in axl_approval_make. One run, one receipt: keep it with the answer stored for
 * meta.idem, so a retry brings the same bytes. */
AXL_API int axl_receipt_make(const uint8_t device_sk[64], const uint8_t caller[32], const char *to, size_t to_len,
                             axl_slice args, axl_slice res, int64_t t, const uint8_t *nonce12,
                             const uint8_t *log32, uint8_t *out, size_t cap, size_t *out_len);
/* Check a receipt with nothing but the device's public key, and, where given, against the call
 * (to non-NULL: `to` and `args` together), the whole result (res non-empty) and the caller
 * (non-NULL). AXL_E_TOKEN if it does not hold; AXL_E_ARG for arguments without `to` and for a result
 * that points somewhere and has no bytes. out (optional) points into `receipt`. */
AXL_API int axl_receipt_verify(axl_slice receipt, const uint8_t device[32], const char *to, size_t to_len,
                               axl_slice args, axl_slice res, const uint8_t *caller, axl_receipt *out);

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
AXL_API size_t axl_sizeof_row(void);
AXL_API size_t axl_sizeof_budget_row(void);
AXL_API size_t axl_sizeof_table(void);

#ifdef __cplusplus
}
#endif
#endif /* AXL_H */
