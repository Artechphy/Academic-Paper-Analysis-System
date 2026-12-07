"""Validate key-frame VP8 entropy partitions for the WebP image container."""

from __future__ import annotations

from base64 import b64decode


# Fixed probability tables defined by RFC 6386 §§11.5, 13.4 and 13.5.
DEFAULT_COEFFICIENT_PROBS = b64decode(
    "gICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICA/Yj+/+TbgICAgIC9gfL/49X/24CAgGp+"
    "4/zW0f//gICAAWL4/+zi//+AgIC1he7+3er/moCAgE6GyvfGtP/bgICAAbn5//P/gICAgIC4lvf/"
    "7OCAgICAgE1u2P/s5oCAgICAAWX7//H/gICAgICqi/H87NH//4CAgCV0xPPk////gICAAcz+//X/"
    "gICAgIDPoPr/7oCAgICAgGZn5//Tq4CAgICAAZj8//D/gICAgICxh/P/6uGAgICAgFCB0//C4ICA"
    "gICAAQH/gICAgICAgID2Af+AgICAgICAgP+AgICAgICAgICAxiPt38G7oqCRmz6DLcbdrLDcnfzd"
    "AUQvktCVp92i/9+AAZXx/93g//+AgIC4jer93tz/x4CAgFFjtfKwvvnK//+AAYHo/dbF8sT//4Bj"
    "edL6ycb/yoCAgBdbo/Kqu/fS//+AAcj2/+r/gICAgIBtsvH/5/X//4CAgCyCyf3NwP//gICAAYTv"
    "+9vR/6WAgIBeiOH72r7//4CAgBZkrvW6of/HgICAAbb5/+jrgICAgIB8j/H/4+qAgICAgCNNtfvB"
    "0//NgICAAZ33/+zn//+AgIB5jev/4eP//4CAgC1jvPvD2f/ggICAAQH7/9X/gICAgIDLAfj//4CA"
    "gICAgIkBsf/g/4CAgICA/Qn4+8/Q/8CAgICvDeDzwbn5xv//gEkRq92hs+yn/+qAAV/3/dS3//+A"
    "gIDvWvT609H//4CAgJtNw/i8w///gICAARjv+9rb/82AgIDJM9v/xLqAgICAgEUuvu/J2v/kgICA"
    "Ab/7//+AgICAgIDfpfn/1f+AgICAgI18+P//gICAgICAARD4//+AgICAgIC+JOb/7P+AgICAgJUB"
    "/4CAgICAgICAAeL/gICAgICAgID3wP+AgICAgICAgPCA/4CAgICAgICAAYb8//+AgICAgIDVPvr/"
    "/4CAgICAgDdd/4CAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAyhjV67q/"
    "3KDwr/9+Jrboqbjkrv+7gD0uituXsvCq/9iAAXDm+se/95///4CmbeT809f/roCAgCdNouistPWy"
    "//+AATTc9sbH+dz//4B8Sr/zt8H63f//gBhHgtuaqvO2//+AAbbh+dvw/+CAgICVluL82M3/q4CA"
    "gBxsqvK3wv7f//+AAVHm/MzL/8CAgIB7ZtH3vMT/6YCAgBRfmfOkrf/LgICAAd74/9jVgICAgICo"
    "r/b8683//4CAgC901//T1P//gICAAXns/dTW//+AgICNVNX8ycr/24CAgCpQoPCiuf/NgICAAQH/"
    "gICAgICAgID0Af+AgICAgICAgO4B/4CAgICAgICA"
)
INTRA4_PROBS = b64decode(
    "53gwWXNxeJhwmLNAfqp2LkZfr0WPUFVSSJtnODoKq9q9EQ2YchoRoyzDFQqteRhQwxo+LEBVkEcK"
    "JqvVkCIaqi43E4igIc5HPxQIcnLQDAniUSgLYLZUHRAkhrdZiWJlaqWUSLtkgp1vIEtQQmanY0o+"
    "KOqAKTUJsvGNGghrSisakkmmMRedQSZpoDM0H3OAaE8MG9n/VxEHV0RHLHIzD7oXLykObra3FRHC"
    "Qi0ZZsW9FxIWWFiTliouLcTNK2G3dVUmI7M9JzXIVxoVK+irOCIzaHJmHV1NJxxVqzqlWmJAIhZ0"
    "zhciK6ZJazYgGjMBUSsfRBlqFkCrJOFyIhMVZoS8EEx8PhJOX1U5MjAzwWUjn9dvWS5vPJQfrNvk"
    "FRJvcHFNVbP/JnhyKCoBxPXRChltWCsdjKbVJSuaPT8em0MtRAHRZFAIK5oBMxpHjk5OEP+AIsWr"
    "KSgFZtO3BAHdMzIRqNHAFxlSih8kqxumJizlQ1c6qVJzGjuzPztatDumXUmaKCgVdI/RIievLw8Q"
    "tyLfMS23LhEhtwZiDyC3OS4WGIABNhElQSBJcxyAF4DNKAMJczPAEgbfVyUJcztNQBUvaDcs2gk2"
    "NYLiQFpGzSgpFxo5NjlwuAUpJqbVHiIahZh0CiCGJxM13RpyIEn/HwlB6gIPAXZJSyAMM8D/oCsz"
    "WB8jQ2ZVN7pVOBUXbzvNLSXANyZGfElmASJifWIqWGhVda9SX1Q1WYBkcWUtS097LzOAUasBOREF"
    "R2Y5NSkxJiENeTlJGgFVKQpDik1uWi9ycxUCCmb/phcGZR0QClWAZcQaORIKZmbVIhQrdRQPJKOA"
    "RAEaZj1HJSI1H/PARTxHJkl3HN4lRC2AIgEvC/WrPhETRpJVNz5GJSslmmSjVaABPwlciBxAIMlV"
    "Sw8JCUD/uHcQVgYcBUD/GfgBOAgRhIn/N3SAOg8UUoc5GnkopDIfiZqFGSPaM2csg4N7HwaeVihA"
    "h5TgLbeAFhoRg/CaDgHRLRAVW0DeBwHFOBUnmzyKF2bVUwwNNsD/RC8cVRpVVYCAIJKrEgsHP5Cr"
    "BAT2IxsKkq6rDBqAvlAjY7RQfjYtVX4vV7AzKRQgZUuAi3aSdIBVOCkPsOxVJQk+Rx4Rd3b/ERKK"
    "ZSY8ijdGKxqOkiQTHqv/YRsUii09PtsBUbxAICkUdZeOFBWjcBMMPcOAMAQY"
)
COEFFICIENT_UPDATE_PROBS = b64decode(
    "////////////////////////////////////////////sPb////////////f8fz///////////n9"
    "/f////////////T8///////////q/v7///////////3///////////////b+///////////v/f7/"
    "//////////7//v////////////j+///////////7//7///////////////////////////3+////"
    "///////7/v7///////////7//v////////////79//7////////6//7//v////////7/////////"
    "////////////////////////////////////////////////2f/////////////h/PH9///+////"
    "/+r68fr9//3+//////7////////////f/v7//////////+79/v7///////////j+///////////5"
    "/v////////////////////////////3////////////3/v////////////////////////////3+"
    "///////////8//////////////////////////////7+///////////9////////////////////"
    "//////////79///////////6//////////////7/////////////////////////////////////"
    "////////////////////uvv6///////////q+/T+//////////v78/3+//7///////3+////////"
    "///s/f7///////////v9/f7+//////////7+///////////+/v7/////////////////////////"
    "//7////////////+/v////////////7////////////////////////////+////////////////"
    "////////////////////////////////////////////////////////////////////////////"
    "////////////////////////////////////////////////////////////////////+P//////"
    "///////6/vz+//////////j++f3///////////39///////////2/f3///////////z++/7+////"
    "//////78///////////4/v3///////////3//v7///////////v+///////////1+/7/////////"
    "//39/v////////////v9///////////8/f7////////////+//////////////z////////////5"
    "//7//////////////v/////////////9///////////6////////////////////////////////"
    "///////////+////////////////////////////"
)


INTRA4_TREE = (0, 1, -1, 2, -2, 3, 4, 6, -3, 5, -4, -5, -6, 7, -7, 8, -8, -9)
COEFFICIENT_BANDS = (0, 1, 2, 3, 6, 4, 5, 6, 6, 6, 6, 6, 6, 6, 6, 7)
CATEGORY_BITS = (
    (159,), (165, 145), (173, 148, 140), (176, 155, 140, 135),
    (180, 157, 141, 134, 130), (254, 254, 243, 230, 196, 177, 153, 140, 133, 130, 129),
)


class BoolDecoder:
    """VP8 range decoder with an explicit bit boundary for each partition."""

    def __init__(self, data: memoryview):
        self.data = data
        self.position = 0
        self.value = 0
        self.interval = 255
        self.pending = 8

    def bit(self, probability: int = 128) -> int:
        # Defer refilling until the next decision, so a final symbol does
        # not require lookahead from the following partition.
        if self.pending:
            end = self.position + self.pending
            if end > len(self.data) * 8:
                raise ValueError("premature end of VP8 entropy partition")
            byte, offset = divmod(self.position, 8)
            available = 8 - offset
            value = self.data[byte]
            if self.pending > available:
                value = (value << 8) | self.data[byte + 1]
                available += 8
            self.value |= (value >> (available - self.pending)) & ((1 << self.pending) - 1)
            self.position = end
        if self.value >= self.interval:
            raise ValueError("invalid VP8 range decoder value")
        split = 1 + (((self.interval - 1) * probability) >> 8)
        decision = int(self.value >= split)
        if decision:
            self.value -= split
            self.interval -= split
        else:
            self.interval = split
        self.pending = 8 - self.interval.bit_length()
        self.interval <<= self.pending
        self.value <<= self.pending
        return decision

    def literal(self, width: int) -> int:
        value = 0
        for _ in range(width):
            value = (value << 1) | self.bit()
        return value

    def optional_signed(self, width: int) -> None:
        if self.bit():
            self.literal(width + 1)


def read_frame_header(modes: BoolDecoder) -> tuple[tuple[int, ...], int, bytearray, int | None]:
    # RFC 6386 §9, key frames only.
    if modes.bit():
        raise ValueError("reserved VP8 color space")
    modes.bit()  # clamping
    segments = ()
    if modes.bit():
        update_map = modes.bit()
        if modes.bit():
            modes.bit()  # absolute or delta segment adjustments
            for width in (7, 6):
                for _ in range(4):
                    modes.optional_signed(width)
        if update_map:
            segments = tuple(modes.literal(8) if modes.bit() else 255 for _ in range(3))

    modes.literal(10)  # filter type, level and sharpness
    if modes.bit() and modes.bit():
        for _ in range(8):
            modes.optional_signed(6)
    partitions = 1 << modes.literal(2)
    modes.literal(7)  # base quantizer
    for _ in range(5):
        modes.optional_signed(4)
    modes.bit()  # refresh entropy probabilities

    coefficients = bytearray(DEFAULT_COEFFICIENT_PROBS)
    for index, probability in enumerate(COEFFICIENT_UPDATE_PROBS):
        if modes.bit(probability):
            coefficients[index] = modes.literal(8)
    skip = modes.literal(8) if modes.bit() else None
    return segments, partitions, coefficients, skip


def coefficient_partitions(data: memoryview, count: int) -> list[BoolDecoder]:
    offset = 3 * (count - 1)
    if offset >= len(data):
        raise ValueError("missing VP8 coefficient partition size table or data")
    parts = []
    for index in range(count - 1):
        size = int.from_bytes(data[3 * index:3 * index + 3], "little")
        end = offset + size
        if end >= len(data):
            raise ValueError("VP8 coefficient partition exceeds frame")
        parts.append(BoolDecoder(data[offset:end]))
        offset = end
    parts.append(BoolDecoder(data[offset:]))
    return parts


def intra_modes(modes: BoolDecoder, top: bytearray, start: int, left: bytearray,
                segments: tuple[int, ...], skip_probability: int | None) -> tuple[bool, bool]:
    if segments:
        branch = modes.bit(segments[0])
        modes.bit(segments[1 + branch])
    skip = skip_probability is not None and bool(modes.bit(skip_probability))
    use_subblocks = not modes.bit(145)
    if use_subblocks:
        for row in range(4):
            for column in range(start, start + 4):
                probability_offset = 9 * (10 * top[column] + left[row])
                node = 0
                while True:
                    branch = modes.bit(INTRA4_PROBS[probability_offset + node])
                    child = INTRA4_TREE[2 * node + branch]
                    if child <= 0:
                        top[column] = left[row] = -child
                        break
                    node = child
    else:
        if modes.bit(156):
            mode = 1 if modes.bit(128) else 3
        else:
            mode = 2 if modes.bit(163) else 0
        top[start:start + 4] = left[:] = bytes([mode]) * 4

    # Chroma mode affects reconstruction, but not coefficient tree selection.
    if modes.bit(142) and modes.bit(114):
        modes.bit(183)
    return use_subblocks, skip


def coefficient_block(tokens: BoolDecoder, probabilities: bytearray, block_type: int,
                      context: int, first: int = 0) -> int:
    """Consume a block's token tree and return its nonzero neighbor context."""
    position = first
    while position < 16:
        offset = 33 * (8 * block_type + COEFFICIENT_BANDS[position]) + 11 * context
        if not tokens.bit(probabilities[offset]):
            return int(position != first)
        while not tokens.bit(probabilities[offset + 1]):
            position += 1
            if position == 16:
                return 1
            offset = 33 * (8 * block_type + COEFFICIENT_BANDS[position])

        if tokens.bit(probabilities[offset + 2]):
            context = 2
            if not tokens.bit(probabilities[offset + 3]):
                if tokens.bit(probabilities[offset + 4]):
                    tokens.bit(probabilities[offset + 5])
            else:
                if not tokens.bit(probabilities[offset + 6]):
                    category = tokens.bit(probabilities[offset + 7])
                else:
                    high = tokens.bit(probabilities[offset + 8])
                    category = 2 + 2 * high + tokens.bit(probabilities[offset + 9 + high])
                for probability in CATEGORY_BITS[category]:
                    tokens.bit(probability)
        else:
            context = 1
        tokens.bit()  # coefficient sign
        position += 1
    return 1


def coefficient_plane(tokens: BoolDecoder, probabilities: bytearray, kind: int, first: int,
                      top: bytearray, start: int, left: bytearray) -> None:
    for row in range(len(left)):
        for column in range(start, start + len(left)):
            context = top[column] + left[row]
            top[column] = left[row] = coefficient_block(tokens, probabilities, kind, context, first)


def check_vp8_frame(data: bytes, width: int, height: int, first_partition: int) -> None:
    """Walk every macroblock header and coefficient block in a key frame."""
    payload = memoryview(data)
    modes = BoolDecoder(payload[10:10 + first_partition])
    segments, count, probabilities, skip_probability = read_frame_header(modes)
    partitions = coefficient_partitions(payload[10 + first_partition:], count)
    columns, rows = (width + 15) // 16, (height + 15) // 16
    top_modes = bytearray(4 * columns)
    top_y2 = bytearray(columns)
    top_y, top_u, top_v = bytearray(4 * columns), bytearray(2 * columns), bytearray(2 * columns)
    for row in range(rows):
        tokens = partitions[row % count]
        left_modes = bytearray(4)
        left_y2 = 0
        left_y, left_u, left_v = bytearray(4), bytearray(2), bytearray(2)
        for column in range(columns):
            y, uv = 4 * column, 2 * column
            subblocks, skip = intra_modes(modes, top_modes, y, left_modes, segments, skip_probability)
            if skip:
                top_y[y:y + 4] = left_y[:] = bytes(4)
                top_u[uv:uv + 2] = left_u[:] = bytes(2)
                top_v[uv:uv + 2] = left_v[:] = bytes(2)
                if not subblocks:
                    top_y2[column] = left_y2 = 0
                continue
            if not subblocks:
                context = top_y2[column] + left_y2
                top_y2[column] = left_y2 = coefficient_block(tokens, probabilities, 1, context)
            coefficient_plane(tokens, probabilities, 3 if subblocks else 0, int(not subblocks),
                              top_y, y, left_y)
            coefficient_plane(tokens, probabilities, 2, 0, top_u, uv, left_u)
            coefficient_plane(tokens, probabilities, 2, 0, top_v, uv, left_v)
