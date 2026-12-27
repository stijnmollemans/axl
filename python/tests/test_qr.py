"""The QR code (qr.py). The squares were compared with those of the package qrcode 8, and read back by a decoder (zxing-cpp)
for 72 lengths, on 2026-12-27; what is fixed here is the result of that day."""
import hashlib

import pytest

from volmandaat.qr import matrix


def squares(text):
    return "\n".join("".join("1" if d else "0" for d in row) for row in matrix(text))


@pytest.mark.parametrize("length, size", [(1, 21), (14, 21), (15, 25), (106, 41), (107, 45), (122, 45), (134, 49), (213, 57)])
def test_the_smallest_version_that_fits(length, size):
    rows = matrix("a" * length)
    assert len(rows) == size and all(len(r) == size for r in rows)


def test_too_long_is_refused():
    with pytest.raises(ValueError):
        matrix("a" * 214)


def test_the_squares_are_those_of_another_program():
    text = ("https://example.org/#nl." + "Ab3_-" * 50)
    assert {n: hashlib.sha256(squares(text[:n]).encode()).hexdigest()[:16] for n in GOLD} == GOLD


GOLD = {5: "3ed3dfe24378585c", 60: "856473d800b307e8", 100: "1e1b176a700f5800", 134: "e18b6b993de42ac3", 200: "db6dd3fc184f25a1"}
