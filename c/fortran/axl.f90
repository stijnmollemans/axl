! AXL — Agent eXchange Language — Fortran 2008 binding (ISO_C_BINDING).
! Originated by Stijn Mollemans. Apache-2.0.
!
! Thin, allocation-free interfaces to the C core (include/axl.h). Opaque C
! state (handshake, transport, datagram, message) lives in integer(c_int64_t)
! arrays so it is always 8-byte aligned; size them with axl_words(axl_sizeof_*()).
module axl
  use, intrinsic :: iso_c_binding
  implicit none

  integer(c_int), parameter :: AXL_OK = 0
  integer(c_size_t), parameter :: AXL_NANO_MAX = 512_c_size_t
  integer(c_size_t), parameter :: AXL_MAX_PLAINTEXT = 65519_c_size_t

  ! Noise patterns
  integer(c_int), parameter :: AXL_NOISE_N = 0, AXL_NOISE_K = 1, AXL_NOISE_NN = 2, &
                               AXL_NOISE_KK = 3, AXL_NOISE_IK = 4, AXL_NOISE_XX = 5
  ! the same with a 32-byte pre-shared key (axl_hs_set_psk)
  integer(c_int), parameter :: AXL_NOISE_NPSK0 = 6, AXL_NOISE_KPSK0 = 7, AXL_NOISE_NNPSK0 = 8, &
                               AXL_NOISE_KKPSK0 = 9, AXL_NOISE_IKPSK2 = 10, AXL_NOISE_XXPSK3 = 11
  ! hybrid, X25519 + ML-KEM-768 (library built with AXL_HYBRID; see axl_hybrid_available)
  integer(c_int), parameter :: AXL_NOISE_NNHFS = 12, AXL_NOISE_KKHFS = 13, AXL_NOISE_IKHFS = 14, &
                               AXL_NOISE_XXHFS = 15
  ! reopening a channel with the ticket of an earlier one (axl_hs_ticket, then axl_hs_set_psk)
  integer(c_int), parameter :: AXL_NOISE_NNPSK2 = 16
  ! verbs
  integer(c_int), parameter :: AXL_OP_HELLO = 0, AXL_OP_DISCOVER = 1, AXL_OP_DESCRIBE = 2, &
                               AXL_OP_CALL = 3, AXL_OP_RESULT = 4, AXL_OP_ERROR = 5, &
                               AXL_OP_SUB = 6, AXL_OP_EVENT = 7, AXL_OP_CANCEL = 8, AXL_OP_DELEGATE = 9
  ! message fields for axl_msg_field
  integer(c_int), parameter :: AXL_KEY_TO = 3, AXL_KEY_CAP = 4, AXL_KEY_ARGS = 5, AXL_KEY_RES = 6, &
                               AXL_KEY_ERR = 7, AXL_KEY_META = 8, AXL_KEY_EXT = 9
  ! item types returned by axl_r_next / axl_item_of
  integer(c_int), parameter :: AXL_T_UINT = 0, AXL_T_NEGINT = 1, AXL_T_BYTES = 2, AXL_T_TEXT = 3, &
                               AXL_T_ARRAY = 4, AXL_T_MAP = 5, AXL_T_TAG = 6, AXL_T_FALSE = 7, &
                               AXL_T_TRUE = 8, AXL_T_NULL = 9, AXL_T_FLOAT = 10

  type, bind(c) :: axl_slice
    type(c_ptr) :: p = c_null_ptr
    integer(c_size_t) :: n = 0
  end type

  type, bind(c) :: axl_writer
    type(c_ptr) :: buf
    integer(c_size_t) :: cap, len
    integer(c_int) :: err
  end type

  type, bind(c) :: axl_reader
    type(c_ptr) :: p
    integer(c_size_t) :: n, i
  end type

  type, bind(c) :: axl_item
    integer(c_int) :: type
    integer(c_int64_t) :: u        ! uint64 in C: reinterpret for values >= 2**63
    real(c_double) :: f
    type(c_ptr) :: s
    integer(c_size_t) :: len
    type(axl_slice) :: raw
  end type

  type, bind(c) :: axl_keypair
    integer(c_int8_t) :: priv(32), pub(32)
  end type

  interface
    function axl_sizeof_handshake() bind(c) result(n)
      import :: c_size_t
      integer(c_size_t) :: n
    end function
    function axl_sizeof_transport() bind(c) result(n)
      import :: c_size_t
      integer(c_size_t) :: n
    end function
    function axl_sizeof_datagram() bind(c) result(n)
      import :: c_size_t
      integer(c_size_t) :: n
    end function
    function axl_sizeof_msg() bind(c) result(n)
      import :: c_size_t
      integer(c_size_t) :: n
    end function

    subroutine axl_blake2s(out, in, n) bind(c)
      import :: c_int8_t, c_size_t
      integer(c_int8_t), intent(out) :: out(32)
      integer(c_int8_t), intent(in) :: in(*)
      integer(c_size_t), value :: n
    end subroutine

    function axl_keypair_generate(kp) bind(c) result(rc)
      import :: axl_keypair, c_int
      type(axl_keypair), intent(out) :: kp
      integer(c_int) :: rc
    end function

    subroutine axl_ed25519_keypair(sk, pk, seed) bind(c)
      import :: c_int8_t
      integer(c_int8_t), intent(out) :: sk(64), pk(32)
      integer(c_int8_t), intent(in) :: seed(32)
    end subroutine

    ! CBOR writer
    subroutine axl_w_init(w, buf, cap) bind(c)
      import :: axl_writer, c_ptr, c_size_t
      type(axl_writer), intent(out) :: w
      type(c_ptr), value :: buf
      integer(c_size_t), value :: cap
    end subroutine
    subroutine axl_w_uint(w, v) bind(c)
      import :: axl_writer, c_int64_t
      type(axl_writer), intent(inout) :: w
      integer(c_int64_t), value :: v
    end subroutine
    subroutine axl_w_int(w, v) bind(c)
      import :: axl_writer, c_int64_t
      type(axl_writer), intent(inout) :: w
      integer(c_int64_t), value :: v
    end subroutine
    subroutine axl_w_float(w, v) bind(c)
      import :: axl_writer, c_double
      type(axl_writer), intent(inout) :: w
      real(c_double), value :: v
    end subroutine
    subroutine axl_w_text(w, s, n) bind(c)
      import :: axl_writer, c_char, c_size_t
      type(axl_writer), intent(inout) :: w
      character(kind=c_char), intent(in) :: s(*)
      integer(c_size_t), value :: n
    end subroutine
    subroutine axl_w_array(w, n) bind(c)
      import :: axl_writer, c_size_t
      type(axl_writer), intent(inout) :: w
      integer(c_size_t), value :: n
    end subroutine
    subroutine axl_w_map(w, n) bind(c)
      import :: axl_writer, c_size_t
      type(axl_writer), intent(inout) :: w
      integer(c_size_t), value :: n
    end subroutine
    subroutine axl_w_bool(w, v) bind(c)
      import :: axl_writer, c_int
      type(axl_writer), intent(inout) :: w
      integer(c_int), value :: v
    end subroutine

    ! CBOR reader (on validated data, e.g. a field of a decoded message)
    subroutine axl_r_init(r, p, n) bind(c)
      import :: axl_reader, c_ptr, c_size_t
      type(axl_reader), intent(out) :: r
      type(c_ptr), value :: p
      integer(c_size_t), value :: n
    end subroutine
    function axl_r_next(r, it) bind(c) result(rc)
      import :: axl_reader, axl_item, c_int
      type(axl_reader), intent(inout) :: r
      type(axl_item), intent(out) :: it
      integer(c_int) :: rc
    end function

    ! messages
    function axl_msg_simple(op, id, target, tlen, body, blen, out, cap, out_len, limit) bind(c) result(rc)
      import :: c_int, c_int64_t, c_size_t, c_ptr
      integer(c_int), value :: op
      integer(c_int64_t), value :: id
      type(c_ptr), value :: target   ! c_loc(text) or c_null_ptr
      integer(c_size_t), value :: tlen, blen, cap, limit
      type(c_ptr), value :: body, out
      integer(c_size_t), intent(out) :: out_len
      integer(c_int) :: rc
    end function
    function axl_msg_decode(m, buf, n, limit) bind(c) result(rc)
      import :: c_int, c_int64_t, c_ptr, c_size_t
      integer(c_int64_t), intent(out) :: m(*)
      type(c_ptr), value :: buf
      integer(c_size_t), value :: n, limit
      integer(c_int) :: rc
    end function
    function axl_msg_get_op(m) bind(c) result(op)
      import :: c_int, c_int64_t
      integer(c_int64_t), intent(in) :: m(*)
      integer(c_int) :: op
    end function
    function axl_msg_get_id(m) bind(c) result(id)
      import :: c_int64_t
      integer(c_int64_t), intent(in) :: m(*)
      integer(c_int64_t) :: id
    end function
    function axl_msg_field(m, key, out) bind(c) result(rc)
      import :: c_int, c_int64_t, axl_slice
      integer(c_int64_t), intent(in) :: m(*)
      integer(c_int), value :: key
      type(axl_slice), intent(out) :: out
      integer(c_int) :: rc
    end function

    ! Noise
    function axl_hs_init(hs, pattern, initiator, s, rs) bind(c) result(rc)
      import :: c_int, c_int64_t, c_ptr
      integer(c_int64_t), intent(out) :: hs(*)
      integer(c_int), value :: pattern, initiator
      type(c_ptr), value :: s, rs      ! c_loc(keypair) / c_loc(pub) or c_null_ptr
      integer(c_int) :: rc
    end function
    ! 32-byte pre-shared key of a psk pattern (after axl_hs_init)
    function axl_hs_set_psk(hs, psk) bind(c) result(rc)
      import :: c_int, c_int64_t, c_int8_t
      integer(c_int64_t), intent(inout) :: hs(*)
      integer(c_int8_t), intent(in) :: psk(32)
      integer(c_int) :: rc
    end function
    ! 1 if the hybrid patterns (X25519 + ML-KEM-768) are in this build
    function axl_hybrid_available() bind(c) result(yes)
      import :: c_int
      integer(c_int) :: yes
    end function
    function axl_hs_write(hs, payload, plen, out, cap, out_len) bind(c) result(rc)
      import :: c_int, c_int64_t, c_ptr, c_size_t
      integer(c_int64_t), intent(inout) :: hs(*)
      type(c_ptr), value :: payload, out
      integer(c_size_t), value :: plen, cap
      integer(c_size_t), intent(out) :: out_len
      integer(c_int) :: rc
    end function
    function axl_hs_read(hs, msg, n, payload, cap, plen) bind(c) result(rc)
      import :: c_int, c_int64_t, c_ptr, c_size_t
      integer(c_int64_t), intent(inout) :: hs(*)
      type(c_ptr), value :: msg, payload
      integer(c_size_t), value :: n, cap
      integer(c_size_t), intent(out) :: plen
      integer(c_int) :: rc
    end function
    function axl_hs_split(hs, t) bind(c) result(rc)
      import :: c_int, c_int64_t
      integer(c_int64_t), intent(inout) :: hs(*), t(*)
      integer(c_int) :: rc
    end function
    function axl_tr_encrypt(t, pt, n, out, cap, out_len) bind(c) result(rc)
      import :: c_int, c_int64_t, c_ptr, c_size_t
      integer(c_int64_t), intent(inout) :: t(*)
      type(c_ptr), value :: pt, out
      integer(c_size_t), value :: n, cap
      integer(c_size_t), intent(out) :: out_len
      integer(c_int) :: rc
    end function
    function axl_tr_decrypt(t, ct, n, out, cap, out_len) bind(c) result(rc)
      import :: c_int, c_int64_t, c_ptr, c_size_t
      integer(c_int64_t), intent(inout) :: t(*)
      type(c_ptr), value :: ct, out
      integer(c_size_t), value :: n, cap
      integer(c_size_t), intent(out) :: out_len
      integer(c_int) :: rc
    end function
  end interface

contains

  ! number of 8-byte words needed for an opaque C object of n bytes
  pure integer function axl_words(n)
    integer(c_size_t), intent(in) :: n
    axl_words = int((n + 7_c_size_t) / 8_c_size_t)
  end function

  ! write a Fortran string as CBOR text
  subroutine axl_w_str(w, s)
    type(axl_writer), intent(inout) :: w
    character(len=*), intent(in) :: s
    call axl_w_text(w, s, int(len(s), c_size_t))
  end subroutine

  ! write a real(8) vector as a CBOR array of floats (shortest exact form)
  subroutine axl_w_reals(w, x)
    type(axl_writer), intent(inout) :: w
    real(c_double), intent(in) :: x(:)
    integer :: i
    call axl_w_array(w, int(size(x), c_size_t))
    do i = 1, size(x)
      call axl_w_float(w, x(i))
    end do
  end subroutine

  ! read a CBOR array of numbers (raw item) into a real(8) vector; returns count or -1
  integer function axl_read_reals(raw, x) result(n)
    type(axl_slice), intent(in) :: raw
    real(c_double), intent(out) :: x(:)
    type(axl_reader) :: r
    type(axl_item) :: it
    integer :: i
    n = -1
    call axl_r_init(r, raw%p, raw%n)
    if (axl_r_next(r, it) /= AXL_OK) return
    if (it%type /= AXL_T_ARRAY .or. it%u > size(x)) return
    do i = 1, int(it%u)
      if (axl_r_next(r, it) /= AXL_OK) return
      select case (it%type)
      case (AXL_T_FLOAT)
        x(i) = it%f
      case (AXL_T_UINT)
        if (it%u < 0) return  ! value >= 2**63 does not fit Fortran's signed integer (audit R-C12)
        x(i) = real(it%u, c_double)
      case (AXL_T_NEGINT)
        if (it%u < 0) return
        x(i) = -1.0_c_double - real(it%u, c_double)
      case default
        return
      end select
    end do
    n = int(i - 1)
  end function
end module axl
