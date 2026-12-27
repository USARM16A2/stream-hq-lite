"""A QR code for the phone link. Always size 5, low error correction: one block, up to 106 bytes."""

SIZE, DATA, CHECK = 37, 108, 26


def _tables():
    exp, log, value = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i], log[value] = value, i
        value = value << 1 ^ (0x11D if value & 0x80 else 0)
    exp[255:510] = exp[:255]
    return exp, log


EXP, LOG = _tables()


def _check(data):
    poly = [1]
    for i in range(CHECK):
        poly = [(poly[j] if j < len(poly) else 0) ^ (EXP[LOG[poly[j - 1]] + i] if j and poly[j - 1] else 0) for j in range(len(poly) + 1)]
    rest = list(data) + [0] * CHECK
    for i in range(len(data)):
        lead = rest[i]
        if lead:
            for j, factor in enumerate(poly):
                rest[i + j] ^= EXP[LOG[factor] + LOG[lead]]
    return rest[-CHECK:]


MASKS = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3,
         lambda r, c: (r // 2 + c // 3) % 2, lambda r, c: r * c % 2 + r * c % 3,
         lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)


def _penalty(grid):
    score = 0
    for lines in (grid, list(zip(*grid))):
        for line in lines:
            text = "".join(map(str, line))
            for run in text.replace("01", "0 1").replace("10", "1 0").split():
                score += len(run) - 2 if len(run) >= 5 else 0
            score += 40 * sum(text[i:i + 11] in ("10111010000", "00001011101") for i in range(SIZE - 10))
    score += 3 * sum(grid[r][c] == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1] for r in range(SIZE - 1) for c in range(SIZE - 1))
    return score + 10 * (abs(sum(map(sum, grid)) * 20 - SIZE * SIZE * 10) // (SIZE * SIZE))


def rows(text):
    """The code as 37 strings of 0 and 1, without the white border."""
    raw = text.encode()
    if len(raw) > 106:
        raise ValueError("Too long for the code")
    bits = "0100" + f"{len(raw):08b}" + "".join(f"{b:08b}" for b in raw) + "0000"
    bits = bits[:DATA * 8]
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(DATA - len(data))]
    stream = "".join(f"{b:08b}" for b in data + _check(data)) + "0" * 7
    fixed = {}
    for top, left in ((0, 0), (0, SIZE - 7), (SIZE - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= top + r < SIZE and 0 <= left + c < SIZE:
                    fixed[top + r, left + c] = int(0 <= r <= 6 and 0 <= c <= 6 and max(abs(r - 3), abs(c - 3)) != 2)
    for i in range(8, SIZE - 8):
        fixed[6, i] = fixed[i, 6] = 1 - i % 2
    for r in range(-2, 3):
        for c in range(-2, 3):
            fixed[30 + r, 30 + c] = int(max(abs(r), abs(c)) != 1)
    fixed[SIZE - 8, 8] = 1
    best = None
    for number, mask in enumerate(MASKS):
        form = 0b01000 | number
        rest = form << 10
        for i in range(4, -1, -1):
            if rest >> (i + 10) & 1:
                rest ^= 0x537 << i
        form = (form << 10 | rest) ^ 0x5412
        cells = dict(fixed)
        for i in range(15):
            bit = form >> i & 1
            cells[(i if i < 6 else i + 1, 8) if i < 8 else (SIZE - 15 + i, 8)] = bit
            cells[(8, SIZE - 1 - i) if i < 8 else (8, 7 if i == 8 else 14 - i)] = bit
        at, up, col = 0, True, SIZE - 1
        while col > 0:
            col -= col == 6
            for r in range(SIZE - 1, -1, -1) if up else range(SIZE):
                for c in (col, col - 1):
                    if (r, c) not in cells:
                        cells[r, c] = int(stream[at]) ^ (mask(r, c) == 0)
                        at += 1
            up, col = not up, col - 2
        grid = [[cells[r, c] for c in range(SIZE)] for r in range(SIZE)]
        score = _penalty(grid)
        if best is None or score < best[0]:
            best = score, grid
    return ["".join(map(str, row)) for row in best[1]]
