"""A small QR code: one size (29 squares, version 3, level L), up to 53 letters. Enough for the address of a phone page."""


def _tables():
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i], log[x] = x, i
        x = x << 1 ^ (0x11D if x & 128 else 0)
    exp[255:510] = exp[:255]
    return exp, log


def _correct(data, n):
    """Reed-Solomon: the n extra bytes that let a camera miss some of the picture."""
    exp, log = _tables()
    gen = [1]
    for i in range(n):
        gen = [a ^ b for a, b in zip(gen + [0], [0] + [exp[log[g] + i] for g in gen])]
    rest = list(data) + [0] * n
    for i in range(len(data)):
        if rest[i]:
            for j in range(1, n + 1):
                if gen[j]:
                    rest[i + j] ^= exp[log[gen[j]] + log[rest[i]]]
    return rest[-n:]


def squares(text):
    """29 rows of 29 true or false."""
    raw, n = text.encode("ascii"), 29
    if len(raw) > 53:
        raise ValueError("Too long for this code.")
    bits = "0100" + f"{len(raw):08b}" + "".join(f"{b:08b}" for b in raw) + "0000"
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(236, 17)[i % 2] for i in range(55 - len(data))]
    stream = "".join(f"{b:08b}" for b in data + _correct(data, 15)) + "0" * 7
    m = [[None] * n for _ in range(n)]
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):  # the three corners
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= r0 + r < n and 0 <= c0 + c < n:
                    far = max(abs(r - 3), abs(c - 3))
                    m[r0 + r][c0 + c] = far in (0, 1, 3)
    for r in range(20, 25):  # the small one
        for c in range(20, 25):
            m[r][c] = max(abs(r - 22), abs(c - 22)) != 1
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = i % 2 == 0
    # level L with mask 0, and its own check bits
    form = 0b01000 << 10
    for i in range(14, 9, -1):
        if form >> i & 1:
            form ^= 0b10100110111 << i - 10
    form = (0b01000 << 10 | form) ^ 0b101010000010010
    for i in range(15):
        bit = bool(form >> i & 1)
        r = i if i < 6 else i + 1 if i < 8 else n - 15 + i
        c = n - 1 - i if i < 8 else 7 if i == 8 else 14 - i
        m[r][8] = m[8][c] = bit
    m[n - 8][8] = True
    i, up = 0, True
    for right in (28, 26, 24, 22, 20, 18, 16, 14, 12, 10, 8, 5, 3, 1):
        for r in (range(n - 1, -1, -1) if up else range(n)):
            for c in (right, right - 1):
                if m[r][c] is None:
                    m[r][c] = (stream[i] == "1") != ((r + c) % 2 == 0)
                    i += 1
        up = not up
    return m


def path(text):
    """The dark squares as one SVG path, on a 29 by 29 picture."""
    out = []
    for y, row in enumerate(squares(text)):
        x = 0
        while x < 29:
            start = x
            while x < 29 and row[x]:
                x += 1
            if x > start:
                out.append(f"M{start} {y}h{x - start}v1H{start}z")
            x += 1
    return "".join(out)
