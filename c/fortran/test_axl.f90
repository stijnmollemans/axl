! Fortran binding test: hashing, the spec example message, and an encrypted
! NN session that carries a real(8) vector. Originated by Stijn Mollemans.
program test_axl
  use, intrinsic :: iso_c_binding
  use axl
  implicit none
  integer :: fails = 0
  call test_hash()
  call test_message()
  call test_session()
  if (fails == 0) then
    print '(a)', 'Fortran binding: all checks passed'
  else
    print '(a,i0,a)', 'Fortran binding: ', fails, ' checks failed'
    error stop 1
  end if

contains

  subroutine check(ok, what)
    logical, intent(in) :: ok
    character(len=*), intent(in) :: what
    if (.not. ok) then
      fails = fails + 1
      print '(2a)', 'FAIL: ', what
    end if
  end subroutine

  subroutine test_hash()
    integer(c_int8_t) :: h(32), msg(3)
    integer(c_int8_t), parameter :: want(4) = [int(z'50', c_int8_t), int(z'8c', c_int8_t), &
                                               int(z'5e', c_int8_t), int(z'8c', c_int8_t)]
    msg = [int(97, c_int8_t), int(98, c_int8_t), int(99, c_int8_t)]  ! "abc"
    call axl_blake2s(h, msg, 3_c_size_t)
    call check(all(h(1:4) == want), 'blake2s("abc")')
  end subroutine

  subroutine test_message()
    integer(c_int8_t), target :: body(8), out(64)
    character(kind=c_char, len=4), target :: tgt = 'temp'
    integer, parameter :: want(15) = [165, 0, 1, 1, 3, 2, 7, 3, 100, 116, 101, 109, 112, 5, 160]
    type(axl_writer) :: w
    integer(c_size_t) :: n
    integer(c_int) :: rc
    call axl_w_init(w, c_loc(body), 8_c_size_t)
    call axl_w_map(w, 0_c_size_t)
    rc = axl_msg_simple(AXL_OP_CALL, 7_c_int64_t, c_loc(tgt), 4_c_size_t, c_loc(body), w%len, &
                        c_loc(out), 64_c_size_t, n, AXL_NANO_MAX)
    call check(rc == AXL_OK .and. n == 15, 'encode call')
    call check(all(iand(int(out(1:15)), 255) == want), 'spec example bytes')
  end subroutine

  subroutine test_session()
    integer(c_int64_t), allocatable :: hi(:), hr(:), ti(:), tr(:), msg(:)
    integer(c_int8_t), target :: wire(1024), pt(1024), body(256)
    type(axl_writer) :: w
    type(axl_slice) :: res
    integer(c_size_t) :: n, pn
    real(c_double) :: x(3), y(8)
    integer :: k
    allocate(hi(axl_words(axl_sizeof_handshake())), hr(axl_words(axl_sizeof_handshake())))
    allocate(ti(axl_words(axl_sizeof_transport())), tr(axl_words(axl_sizeof_transport())))
    allocate(msg(axl_words(axl_sizeof_msg())))
    call check(axl_hs_init(hi, AXL_NOISE_NN, 1, c_null_ptr, c_null_ptr) == AXL_OK, 'init i')
    call check(axl_hs_init(hr, AXL_NOISE_NN, 0, c_null_ptr, c_null_ptr) == AXL_OK, 'init r')
    call check(axl_hs_write(hi, c_null_ptr, 0_c_size_t, c_loc(wire), 1024_c_size_t, n) == AXL_OK, 'hs1 write')
    call check(axl_hs_read(hr, c_loc(wire), n, c_loc(pt), 1024_c_size_t, pn) == AXL_OK, 'hs1 read')
    call check(axl_hs_write(hr, c_null_ptr, 0_c_size_t, c_loc(wire), 1024_c_size_t, n) == AXL_OK, 'hs2 write')
    call check(axl_hs_read(hi, c_loc(wire), n, c_loc(pt), 1024_c_size_t, pn) == AXL_OK, 'hs2 read')
    call check(axl_hs_split(hi, ti) == AXL_OK .and. axl_hs_split(hr, tr) == AXL_OK, 'split')

    call test_secure_patterns()

    ! responder (e.g. a simulation) reports a vector as a result
    x = [21.5_c_double, 22.25_c_double, -3.0_c_double]
    call axl_w_init(w, c_loc(body), 256_c_size_t)
    call axl_w_reals(w, x)
    call check(w%err == 0, 'writer')
    call check(axl_msg_simple(AXL_OP_RESULT, 42_c_int64_t, c_null_ptr, 0_c_size_t, c_loc(body), w%len, &
                              c_loc(pt), 1024_c_size_t, pn, AXL_NANO_MAX) == AXL_OK, 'encode result')
    call check(axl_tr_encrypt(tr, c_loc(pt), pn, c_loc(wire), 1024_c_size_t, n) == AXL_OK, 'encrypt')
    wire(5) = not(wire(5))
    call check(axl_tr_decrypt(ti, c_loc(wire), n, c_loc(pt), 1024_c_size_t, pn) /= AXL_OK, 'tamper detected')
    wire(5) = not(wire(5))
    call check(axl_tr_decrypt(ti, c_loc(wire), n, c_loc(pt), 1024_c_size_t, pn) == AXL_OK, 'decrypt')
    call check(axl_msg_decode(msg, c_loc(pt), pn, AXL_NANO_MAX) == AXL_OK, 'decode')
    call check(axl_msg_get_op(msg) == AXL_OP_RESULT .and. axl_msg_get_id(msg) == 42, 'op and id')
    call check(axl_msg_field(msg, AXL_KEY_RES, res) == AXL_OK, 'res field')
    k = axl_read_reals(res, y)
    call check(k == 3, 'three reals')
    if (k == 3) call check(all(y(1:3) == x), 'reals round trip')
  end subroutine

  ! the same handshake with a pre-shared key, and the hybrid one when it is built in
  subroutine test_secure_patterns()
    integer(c_int64_t), allocatable :: hi(:), hr(:), ti(:), tr(:)
    integer(c_int8_t), target :: wire(2048), pt(2048)
    integer(c_int8_t) :: key(32), other(32)
    integer(c_size_t) :: n, pn
    allocate(hi(axl_words(axl_sizeof_handshake())), hr(axl_words(axl_sizeof_handshake())))
    allocate(ti(axl_words(axl_sizeof_transport())), tr(axl_words(axl_sizeof_transport())))
    key = 17_c_int8_t
    other = 18_c_int8_t
    call check(axl_hs_init(hi, AXL_NOISE_NNPSK0, 1, c_null_ptr, c_null_ptr) == AXL_OK, 'psk init i')
    call check(axl_hs_init(hr, AXL_NOISE_NNPSK0, 0, c_null_ptr, c_null_ptr) == AXL_OK, 'psk init r')
    call check(axl_hs_set_psk(hi, key) == AXL_OK .and. axl_hs_set_psk(hr, key) == AXL_OK, 'set psk')
    call check(axl_hs_write(hi, c_null_ptr, 0_c_size_t, c_loc(wire), 2048_c_size_t, n) == AXL_OK, 'psk hs1 write')
    call check(axl_hs_read(hr, c_loc(wire), n, c_loc(pt), 2048_c_size_t, pn) == AXL_OK, 'psk hs1 read')
    call check(axl_hs_write(hr, c_null_ptr, 0_c_size_t, c_loc(wire), 2048_c_size_t, n) == AXL_OK, 'psk hs2 write')
    call check(axl_hs_read(hi, c_loc(wire), n, c_loc(pt), 2048_c_size_t, pn) == AXL_OK, 'psk hs2 read')
    call check(axl_hs_split(hi, ti) == AXL_OK .and. axl_hs_split(hr, tr) == AXL_OK, 'psk split')
    ! another key on one side: no channel
    call check(axl_hs_init(hi, AXL_NOISE_NNPSK0, 1, c_null_ptr, c_null_ptr) == AXL_OK, 'psk init i 2')
    call check(axl_hs_init(hr, AXL_NOISE_NNPSK0, 0, c_null_ptr, c_null_ptr) == AXL_OK, 'psk init r 2')
    call check(axl_hs_set_psk(hi, key) == AXL_OK .and. axl_hs_set_psk(hr, other) == AXL_OK, 'set other psk')
    call check(axl_hs_write(hi, c_null_ptr, 0_c_size_t, c_loc(wire), 2048_c_size_t, n) == AXL_OK, 'psk write')
    call check(axl_hs_read(hr, c_loc(wire), n, c_loc(pt), 2048_c_size_t, pn) /= AXL_OK, 'wrong psk refused')
    if (axl_hybrid_available() == 1) then
      call check(axl_hs_init(hi, AXL_NOISE_NNHFS, 1, c_null_ptr, c_null_ptr) == AXL_OK, 'hfs init i')
      call check(axl_hs_init(hr, AXL_NOISE_NNHFS, 0, c_null_ptr, c_null_ptr) == AXL_OK, 'hfs init r')
      call check(axl_hs_write(hi, c_null_ptr, 0_c_size_t, c_loc(wire), 2048_c_size_t, n) == AXL_OK, 'hfs hs1 write')
      call check(n == 1216, 'hfs first message is 32 + 1184 bytes')
      call check(axl_hs_read(hr, c_loc(wire), n, c_loc(pt), 2048_c_size_t, pn) == AXL_OK, 'hfs hs1 read')
      call check(axl_hs_write(hr, c_null_ptr, 0_c_size_t, c_loc(wire), 2048_c_size_t, n) == AXL_OK, 'hfs hs2 write')
      call check(axl_hs_read(hi, c_loc(wire), n, c_loc(pt), 2048_c_size_t, pn) == AXL_OK, 'hfs hs2 read')
      call check(axl_hs_split(hi, ti) == AXL_OK .and. axl_hs_split(hr, tr) == AXL_OK, 'hfs split')
    else
      call check(axl_hs_init(hi, AXL_NOISE_NNHFS, 1, c_null_ptr, c_null_ptr) /= AXL_OK, 'hfs not built in')
    end if
  end subroutine
end program test_axl
