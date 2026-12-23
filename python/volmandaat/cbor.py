"""Minimal deterministic CBOR (RFC 8949 section 4.2.1) encoder/decoder.

Only what Volmandaat needs: unsigned/negative ints, byte and text strings, arrays,
maps, tags, false/true/null and floats. No indefinite lengths. Map keys are
sorted by their encoded bytes. Floats use the shortest form that keeps the
value exactly. The decoder rejects non-canonical input so that every message
has exactly one byte representation (needed for signatures).
"""
import math
import struct

__all__ = ["Tag", "encode", "decode", "CBORError"]


class CBORError(ValueError):
    pass


class Tag:
    __slots__ = ("tag", "value")

    def __init__(self, tag, value):
        self.tag = tag
        self.value = value

    def __eq__(self, other):
        return isinstance(other, Tag) and (self.tag, self.value) == (other.tag, other.value)

    def __repr__(self):
        return f"Tag({self.tag}, {self.value!r})"


def _head(major, n):
    if n < 24:
        return bytes([major << 5 | n])
    if n < 0x100:
        return bytes([major << 5 | 24, n])
    if n < 0x10000:
        return bytes([major << 5 | 25]) + n.to_bytes(2, "big")
    if n < 0x100000000:
        return bytes([major << 5 | 26]) + n.to_bytes(4, "big")
    if n < 0x10000000000000000:
        return bytes([major << 5 | 27]) + n.to_bytes(8, "big")
    raise CBORError("integer too large")


def _float(x):
    if math.isnan(x):
        return b"\xf9\x7e\x00"
    for fmt, prefix in (("e", b"\xf9"), ("f", b"\xfa")):
        try:
            packed = struct.pack(">" + fmt, x)
        except OverflowError:
            continue
        if struct.unpack(">" + fmt, packed)[0] == x:
            return prefix + packed
    return b"\xfb" + struct.pack(">d", x)


def encode(obj):
    if obj is False:
        return b"\xf4"
    if obj is True:
        return b"\xf5"
    if obj is None:
        return b"\xf6"
    if isinstance(obj, int):
        return _head(0, obj) if obj >= 0 else _head(1, -1 - obj)
    if isinstance(obj, float):
        return _float(obj)
    if isinstance(obj, (bytes, bytearray)):
        return _head(2, len(obj)) + bytes(obj)
    if isinstance(obj, str):
        b = obj.encode("utf-8")
        return _head(3, len(b)) + b
    if isinstance(obj, (list, tuple)):
        return _head(4, len(obj)) + b"".join(encode(v) for v in obj)
    if isinstance(obj, dict):
        for k in obj:
            if isinstance(k, (bool, float)) or not isinstance(k, (int, str, bytes)):
                raise CBORError("map keys must be int, text or bytes")
        items = sorted((encode(k), encode(v)) for k, v in obj.items())
        for a, b in zip(items, items[1:]):
            if a[0] == b[0]:
                raise CBORError("duplicate map key")
        return _head(5, len(items)) + b"".join(k + v for k, v in items)
    if isinstance(obj, Tag):
        return _head(6, obj.tag) + encode(obj.value)
    raise CBORError(f"cannot encode {type(obj).__name__}")


class _Reader:
    def __init__(self, data, max_depth):
        self.d = memoryview(data)
        self.i = 0
        self.max_depth = max_depth

    def take(self, n):
        if self.i + n > len(self.d):
            raise CBORError("truncated")
        out = self.d[self.i:self.i + n]
        self.i += n
        return bytes(out)

    def arg(self, info):
        if info < 24:
            return info
        if info > 27:
            raise CBORError("indefinite length or reserved value not allowed")
        size = 1 << (info - 24)
        n = int.from_bytes(self.take(size), "big")
        if n < (24 if size == 1 else 1 << (4 * size)):
            raise CBORError("non-shortest integer encoding")
        return n

    def item(self, depth=0):
        if depth > self.max_depth:
            raise CBORError("nesting too deep")
        ib = self.take(1)[0]
        major, info = ib >> 5, ib & 31
        if major == 7:
            return self.simple(info)
        n = self.arg(info)
        if major == 0:
            return n
        if major == 1:
            return -1 - n
        if major == 2:
            return self.take(n)
        if major == 3:
            try:
                return self.take(n).decode("utf-8")
            except UnicodeDecodeError as e:
                raise CBORError("invalid UTF-8") from e
        if major == 4:
            return [self.item(depth + 1) for _ in range(n)]
        if major == 5:
            out, last = {}, None
            for _ in range(n):
                start = self.i
                k = self.item(depth + 1)
                kb = bytes(self.d[start:self.i])
                if last is not None and kb <= last:
                    raise CBORError("map keys not in canonical order or duplicated")
                last = kb
                if isinstance(k, (bool, float, list, dict, Tag)) or k is None:
                    raise CBORError("map keys must be int, text or bytes")
                out[k] = self.item(depth + 1)
            return out
        if major == 6:
            return Tag(n, self.item(depth + 1))
        raise CBORError("bad major type")

    def simple(self, info):
        if info == 20:
            return False
        if info == 21:
            return True
        if info == 22:
            return None
        if info in (25, 26, 27):
            fmt = {25: ">e", 26: ">f", 27: ">d"}[info]
            raw = self.take({25: 2, 26: 4, 27: 8}[info])
            val = struct.unpack(fmt, raw)[0]
            if _float(val) != bytes([0xe0 | info]) + raw:
                raise CBORError("non-shortest float encoding")
            return val
        raise CBORError("unsupported simple value")


def decode(data, max_depth=16):
    r = _Reader(data, max_depth)
    obj = r.item()
    if r.i != len(r.d):
        raise CBORError("trailing bytes")
    return obj
