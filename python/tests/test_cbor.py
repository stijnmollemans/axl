import math
import pytest
from volmandaat.cbor import encode, decode, Tag, CBORError

# RFC 8949 Appendix A vectors (subset)
VECTORS = [
    (0, "00"), (23, "17"), (24, "1818"), (100, "1864"), (1000, "1903e8"),
    (-1, "20"), (-1000, "3903e7"), (1.5, "f93e00"), (100000.0, "fa47c35000"),
    (1.1, "fb3ff199999999999a"), (False, "f4"), (True, "f5"), (None, "f6"),
    (b"", "40"), ("", "60"), ("IETF", "6449455446"), ([1, [2, 3]], "8201820203"),
    ({1: 2, 3: 4}, "a201020304"), ({"a": 1, "b": [2, 3]}, "a26161016162820203"),
    (Tag(1, 1363896240), "c11a514b67b0"),
]


@pytest.mark.parametrize("value,hexs", VECTORS)
def test_rfc_vectors(value, hexs):
    assert encode(value).hex() == hexs
    assert decode(bytes.fromhex(hexs)) == value


def test_map_keys_sorted_bytewise():
    assert encode({"b": 1, 10: 2, "a": 3}).hex() == "a30a0261610361620" + "1"


def test_rejects_non_canonical():
    for bad in ["1817", "a2030401 02".replace(" ", ""), "5f40ff", "f93c00f9", "fa3fc00000", "00 00".replace(" ", "")]:
        with pytest.raises(CBORError):
            decode(bytes.fromhex(bad))


def test_nan():
    assert math.isnan(decode(encode(float("nan"))))


def test_depth_limit():
    deep = bytes.fromhex("81" * 40 + "00")
    with pytest.raises(CBORError):
        decode(deep)
