"""A QR code (ISO/IEC 18004) for a short text, such as the address that links a telephone (phone.py).

    rows = matrix("https://example.org/")       # [[True, False, ...], ...], dark squares are True

Bytes only, error correction level M, versions 1 to 10: at most 213 bytes. Leave a white edge of
four squares around it. Standard library only. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""

# version: (error correction bytes of one block, [(blocks, data bytes of each)], centres of the alignment marks)
_VERSIONS = {
    1: (10, [(1, 16)], []), 2: (16, [(1, 28)], [6, 18]), 3: (26, [(1, 44)], [6, 22]), 4: (18, [(2, 32)], [6, 26]),
    5: (24, [(2, 43)], [6, 30]), 6: (16, [(4, 27)], [6, 34]), 7: (18, [(4, 31)], [6, 22, 38]),
    8: (22, [(2, 38), (2, 39)], [6, 24, 42]), 9: (22, [(3, 36), (2, 37)], [6, 26, 46]), 10: (26, [(4, 43), (1, 44)], [6, 28, 50])}
_MASKS = (lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0, lambda r, c: (r + c) % 3 == 0,
          lambda r, c: (r // 2 + c // 3) % 2 == 0, lambda r, c: r * c % 2 + r * c % 3 == 0,
          lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0, lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0)

_EXP, _LOG = [1] * 512, [0] * 256
for _i in range(1, 512):
    _EXP[_i] = _EXP[_i - 1] << 1 ^ (0x11D if _EXP[_i - 1] & 0x80 else 0)
for _i in range(255):
    _LOG[_EXP[_i]] = _i


def _correction(data, count):
    """The Reed-Solomon bytes of one block."""
    gen = [1]
    for i in range(count):
        gen = [a ^ (_EXP[_LOG[b] + i] if b else 0) for a, b in zip(gen + [0], [0] + gen)]
    rest = list(data) + [0] * count
    for i in range(len(data)):
        lead = rest[i]
        if lead:
            for j, g in enumerate(gen):
                rest[i + j] ^= _EXP[_LOG[lead] + _LOG[g]] if g else 0
    return rest[len(data):]


def _codewords(data, version):
    count, groups, _ = _VERSIONS[version]
    room = sum(n * size for n, size in groups)
    bits = "0100" + format(len(data), "08b" if version < 10 else "016b") + "".join(format(b, "08b") for b in data)
    bits += "0" * min(4, 8 * room - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += [(0xEC, 0x11)[i % 2] for i in range(room - len(words))]
    blocks, at = [], 0
    for n, size in groups:
        for _ in range(n):
            blocks.append(words[at:at + size])
            at += size
    checks = [_correction(b, count) for b in blocks]
    return [b[i] for i in range(max(map(len, blocks))) for b in blocks if i < len(b)] + [c[i] for i in range(count) for c in checks]


def _bch(value, poly, shift):
    rest = value << shift
    while rest.bit_length() >= poly.bit_length():
        rest ^= poly << rest.bit_length() - poly.bit_length()
    return value << shift | rest


def _frame(version):
    """The fixed marks, as {(row, column): dark}; the places of the format and the version are taken too."""
    size, at = 17 + 4 * version, {}
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= top + r < size and 0 <= left + c < size:
                    ring = max(abs(r - 3), abs(c - 3))
                    at[top + r, left + c] = ring not in (2, 4)
    centres = _VERSIONS[version][2]
    for r in centres:
        for c in centres:
            if (r, c) not in at:        # not under a corner mark
                at.update({(r + y, c + x): max(abs(y), abs(x)) != 1 for y in range(-2, 3) for x in range(-2, 3)})
    for i in range(8, size - 8):
        at[6, i] = at[i, 6] = i % 2 == 0
    for i in range(9):
        at.setdefault((8, i), False)
        at.setdefault((i, 8), False)
    for i in range(8):
        at[8, size - 1 - i] = at[size - 1 - i, 8] = False
    at[size - 8, 8] = True
    if version >= 7:
        word = _bch(version, 0x1F25, 12)
        for i in range(18):
            at[i // 3, size - 11 + i % 3] = at[size - 11 + i % 3, i // 3] = bool(word >> i & 1)
    return size, at


def _format(rows, mask):
    """Level M is 00, so the five bits are the mask alone."""
    size, word = len(rows), _bch(mask, 0x537, 10) ^ 0x5412
    for i in range(15):
        dark = bool(word >> i & 1)
        rows[(i if i < 6 else i + 1) if i < 8 else size - 15 + i][8] = dark
        rows[8][size - 1 - i if i < 8 else (7 if i == 8 else 14 - i)] = dark


def _penalty(rows):
    size, total = len(rows), 0
    for lines in (rows, list(zip(*rows))):
        for line in lines:
            text = "".join("1" if d else "0" for d in line)
            run = 1
            for a, b in zip(text, text[1:] + " "):
                if a == b:
                    run += 1
                    continue
                total += run - 2 if run >= 5 else 0
                run = 1
            for i in range(size - 10):
                total += 40 if text[i:i + 11] in ("10111010000", "00001011101") else 0
    total += 3 * sum(rows[r][c] == rows[r][c + 1] == rows[r + 1][c] == rows[r + 1][c + 1]
                     for r in range(size - 1) for c in range(size - 1))
    dark = 100 * sum(map(sum, rows)) / size ** 2
    return total + 10 * int(abs(dark - 50) / 5)


def matrix(text):
    """The squares of the smallest QR code that holds this text, row by row."""
    data = text.encode("utf-8")
    for version, (_, groups, _) in _VERSIONS.items():
        if 4 + (8 if version < 10 else 16) + 8 * len(data) <= 8 * sum(n * size for n, size in groups):
            break
    else:
        raise ValueError("this text is too long for a QR code")
    size, fixed = _frame(version)
    bits = [bool(w >> i & 1) for w in _codewords(data, version) for i in range(7, -1, -1)]
    places, up, col = [], True, size - 1
    while col > 0:
        col -= col == 6         # the column with the clock marks holds no data
        for r in range(size - 1, -1, -1) if up else range(size):
            places += [(r, c) for c in (col, col - 1) if (r, c) not in fixed]
        up, col = not up, col - 2
    bits += [False] * (len(places) - len(bits))
    best = None
    for mask, flips in enumerate(_MASKS):
        rows = [[fixed.get((r, c), False) for c in range(size)] for r in range(size)]
        for (r, c), bit in zip(places, bits):
            rows[r][c] = bit != flips(r, c)
        _format(rows, mask)
        score = _penalty(rows)
        if best is None or score < best[0]:
            best = score, rows
    return best[1]
