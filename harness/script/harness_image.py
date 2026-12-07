"""Structural validation for acceptance images without platform image codecs."""

from __future__ import annotations

import shutil
import struct
import subprocess
import zlib
from array import array
from typing import Iterator

from harness_vp8 import check_vp8_frame


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_DEPTHS = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8}, 4: {8, 16}, 6: {8, 16}}
PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
         (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def png_passes(width: int, height: int, bits: int, interlace: int) -> Iterator[tuple[int, int]]:
    for x, y, dx, dy in ADAM7 if interlace else ((0, 0, 1, 1),):
        columns = (width - x + dx - 1) // dx
        rows = (height - y + dy - 1) // dy
        if columns > 0 and rows > 0:
            yield 1 + (columns * bits + 7) // 8, rows


def png_pixels_complete(parts: list[memoryview], passes: list[tuple[int, int]]) -> bool:
    # Bound the temporary output buffer even for highly compressed images.
    decoder = zlib.decompressobj()
    expected = sum(stride * rows for stride, rows in passes)
    row_sizes = (stride for stride, rows in passes for _ in range(rows))
    next_filter = 0
    actual = 0
    for part in parts:
        if not part:
            continue
        if decoder.eof:
            return False
        pending = part
        while pending:
            decoded = decoder.decompress(pending, min(65536, expected - actual + 1))
            end = actual + len(decoded)
            if end > expected or decoder.unused_data:
                return False
            while next_filter < end:
                if decoded[next_filter - actual] > 4:
                    return False
                next_filter += next(row_sizes)
            actual = end
            pending = decoder.unconsumed_tail
    return decoder.eof and actual == expected


def valid_png(data: bytes) -> bool:
    if not data.startswith(PNG_SIGNATURE):
        return False
    pixels = []
    offset = len(PNG_SIGNATURE)
    chunks = memoryview(data)
    image_data_ended = False
    passes = []
    palette = False
    color = depth = 0
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        start = offset + 8
        end = start + length
        if length > 0x7fffffff or end + 4 > len(data):
            return False
        crc = struct.unpack_from(">I", data, end)[0]
        if zlib.crc32(chunks[offset + 4:end]) != crc:
            return False
        if offset == len(PNG_SIGNATURE):
            if kind != b"IHDR" or length != 13:
                return False
            width, height, depth, color, compression, filtering, interlace = struct.unpack_from(">IIBBBBB", data, start)
            if (not 0 < width <= 0x7fffffff or not 0 < height <= 0x7fffffff
                    or depth not in PNG_DEPTHS.get(color, ()) or compression or filtering or interlace not in (0, 1)):
                return False
            passes = list(png_passes(width, height, depth * PNG_CHANNELS[color], interlace))
        elif kind == b"IHDR":
            return False
        elif kind == b"PLTE":
            maximum = (1 << depth) if color == 3 else 256
            if palette or pixels or color in (0, 4) or not 0 < length <= 3 * maximum or length % 3:
                return False
            palette = True
        elif kind == b"IDAT":
            if image_data_ended or (color == 3 and not palette):
                return False
            pixels.append(chunks[start:end])
        elif kind == b"IEND":
            return length == 0 and end + 4 == len(data) and png_pixels_complete(pixels, passes)
        elif pixels:
            image_data_ended = True
        offset = end + 4
    return False


def riff_chunks(data: bytes, start: int, limit: int) -> Iterator[tuple[bytes, bytes]]:
    while start < limit:
        if start + 8 > limit:
            raise ValueError("truncated RIFF chunk header")
        kind, size = struct.unpack_from("<4sI", data, start)
        begin = start + 8
        end = begin + size
        padded = end + (size & 1)
        if padded > limit or (padded != end and data[end] != 0):
            raise ValueError("invalid RIFF chunk length or padding")
        yield kind, data[begin:end]
        start = padded


VP8L_CODE_LENGTH_ORDER = (17, 18, 0, 1, 2, 3, 4, 5, 16, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15)
# Packed neighborhood distances: high nibble is y, low nibble is 8 - x.
VP8L_NEARBY = bytes.fromhex(
    "1807171928062729161a262a38053739151b363a252b48044749141c353b464a"
    "242c58454b343c035759131d565a232d444c555b333d68026769121e666a222e"
    "545c434d656b323e78017779535d111f646c424e767a212f757b313f636d525e"
    "00747c414f1020626e30737d515f40727e616f50717f6070"
)


class BitReaderEOF(ValueError):
    pass


class BitReader:
    def __init__(self, data: bytes):
        self.data = data
        self.position = 0

    def read(self, count: int) -> int:
        end = self.position + count
        if end > 8 * len(self.data):
            raise BitReaderEOF("truncated lossless WebP bitstream")
        start, shift = divmod(self.position, 8)
        value = int.from_bytes(self.data[start:(end + 7) // 8], "little")
        self.position = end
        return (value >> shift) & ((1 << count) - 1)


class PrefixCode:
    def __init__(self, lengths: list[int]):
        ordered = sorted((length, symbol) for symbol, length in enumerate(lengths) if length)
        if not ordered:
            raise ValueError("empty VP8L prefix tree")
        self.single = ordered[0][1] if len(ordered) == 1 else None
        self.entries: dict[int, int] = {}
        self.depth = ordered[-1][0]
        if self.single is not None:
            return
        if sum(1 << (self.depth - length) for length, _ in ordered) != (1 << self.depth):
            raise ValueError("incomplete or oversubscribed VP8L prefix tree")
        code = 0
        previous = 0
        for length, symbol in ordered:
            code <<= length - previous
            self.entries[(1 << length) | code] = symbol
            previous = length
            code += 1

    def read(self, bits: BitReader) -> int:
        if self.single is not None:
            return self.single
        code = 1
        for _ in range(self.depth):
            code = (code << 1) | bits.read(1)
            symbol = self.entries.get(code)
            if symbol is not None:
                return symbol
        raise ValueError("invalid VP8L prefix code")


def vp8l_prefix(bits: BitReader, alphabet: int) -> PrefixCode:
    lengths = [0] * alphabet
    if bits.read(1):
        count = 1 + bits.read(1)
        symbols = [bits.read(8 if bits.read(1) else 1)]
        if count == 2:
            symbols.append(bits.read(8))
        for symbol in symbols:
            if symbol >= alphabet:
                raise ValueError("VP8L symbol exceeds alphabet")
            lengths[symbol] = 1
    else:
        code_lengths = [0] * 19
        for symbol in VP8L_CODE_LENGTH_ORDER[:4 + bits.read(4)]:
            code_lengths[symbol] = bits.read(3)
        prefix = PrefixCode(code_lengths)
        limit = 2 + bits.read(2 + 2 * bits.read(3)) if bits.read(1) else alphabet
        if limit > alphabet:
            raise ValueError("VP8L code length limit exceeds alphabet")
        index = 0
        previous = 8
        for _ in range(limit):
            if index == alphabet:
                break
            symbol = prefix.read(bits)
            if symbol < 16:
                value, repeat = symbol, 1
                if value:
                    previous = value
            else:
                extra, base = ((2, 3), (3, 3), (7, 11))[symbol - 16]
                value = previous if symbol == 16 else 0
                repeat = base + bits.read(extra)
            if index + repeat > alphabet:
                raise ValueError("VP8L code lengths overrun alphabet")
            lengths[index:index + repeat] = [value] * repeat
            index += repeat
    return PrefixCode(lengths)


def vp8l_copy_value(bits: BitReader, symbol: int) -> int:
    if symbol < 4:
        return symbol + 1
    extra = (symbol - 2) // 2
    return ((2 + (symbol & 1)) << extra) + bits.read(extra) + 1


def vp8l_subsample(size: int, shift: int) -> int:
    return (size + (1 << shift) - 1) >> shift


def vp8l_pixels(bits: BitReader, width: int, height: int, *, main: bool = False,
                keep_pixels: bool = False) -> array:
    """Read all image symbols. Only the meta-code image needs retained output."""
    has_cache = bits.read(1)
    cache_bits = bits.read(4) if has_cache else 0
    if has_cache and not 1 <= cache_bits <= 11:
        raise ValueError("invalid VP8L color cache size")
    cache = [0] * ((1 << cache_bits) if cache_bits else 0)

    meta = None
    used_groups = {0}
    if main and bits.read(1):
        shift = 2 + bits.read(3)
        meta_width = vp8l_subsample(width, shift)
        meta = vp8l_pixels(bits, meta_width, vp8l_subsample(height, shift), keep_pixels=True)
        used_groups = {(pixel >> 8) & 0xffff for pixel in meta}
    alphabets = (280 + len(cache), 256, 256, 256, 40)
    groups = {}
    for index in range(max(used_groups) + 1):
        group = tuple(vp8l_prefix(bits, size) for size in alphabets)
        if index in used_groups:
            groups[index] = group

    total = width * height
    # A color-cache update may need the copied pixel values. Cap history at
    # the maximum linear backward distance when the output itself is unused.
    capacity = total if keep_pixels else min(total, 1 << 20) if cache_bits else 0
    pixels = array("I")
    position = 0
    while position < total:
        group_id = 0
        if meta is not None:
            y, x = divmod(position, width)
            group_id = (meta[(y >> shift) * meta_width + (x >> shift)] >> 8) & 0xffff
        green, red, blue, alpha, distance = groups[group_id]
        symbol = green.read(bits)
        back = 0
        count = 1
        if symbol < 256:
            pixel = (red.read(bits) << 16) | (symbol << 8) | blue.read(bits) | (alpha.read(bits) << 24)
        elif symbol < 280:
            count = vp8l_copy_value(bits, symbol - 256)
            plane = vp8l_copy_value(bits, distance.read(bits))
            if plane <= len(VP8L_NEARBY):
                packed = VP8L_NEARBY[plane - 1]
                back = max(1, (packed >> 4) * width + 8 - (packed & 15))
            else:
                back = plane - len(VP8L_NEARBY)
            if back > position or position + count > total:
                raise ValueError("invalid VP8L backward reference")
        else:
            pixel = cache[symbol - 280]
        if capacity:
            for index in range(position, position + count):
                value = pixels[(index - back) % capacity] if back else pixel
                if index < capacity:
                    pixels.append(value)
                else:
                    pixels[index % capacity] = value
                if cache_bits:
                    slot = ((value * 0x1e35a7bd) & 0xffffffff) >> (32 - cache_bits)
                    cache[slot] = value
        position += count
    return pixels


def check_vp8l_stream(payload: bytes, width: int, height: int) -> None:
    bits = BitReader(payload)
    seen = set()
    while bits.read(1):
        transform = bits.read(2)
        if transform in seen:
            raise ValueError("duplicate VP8L transform")
        seen.add(transform)
        if transform in (0, 1):
            shift = 2 + bits.read(3)
            vp8l_pixels(bits, vp8l_subsample(width, shift), vp8l_subsample(height, shift))
        elif transform == 3:
            colors = 1 + bits.read(8)
            vp8l_pixels(bits, colors, 1)
            shift = 3 if colors <= 2 else 2 if colors <= 4 else 1 if colors <= 16 else 0
            width = vp8l_subsample(width, shift)
    vp8l_pixels(bits, width, height, main=True)


def webp_frame_size(kind: bytes, payload: bytes) -> tuple[int, int] | None:
    if kind == b"VP8 " and len(payload) > 10 and payload[3:6] == b"\x9d\x01\x2a":
        tag = int.from_bytes(payload[:3], "little")
        width, height = struct.unpack_from("<HH", payload, 6)
        width, height = width & 0x3fff, height & 0x3fff
        first_part_size = tag >> 5
        version = (tag >> 1) & 7
        if width and height and not (tag & 1) and version <= 3 and 2 <= first_part_size < len(payload) - 10:
            check_vp8_frame(payload, width, height, first_part_size)
            return width, height
    if kind == b"VP8L" and len(payload) > 5 and payload[0] == 0x2f:
        bits = int.from_bytes(payload[1:5], "little")
        if bits >> 29 == 0:
            width, height = (bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1
            check_vp8l_stream(payload[5:], width, height)
            return width, height
    return None


def webp_size24(payload: bytes) -> tuple[int, int]:
    return 1 + int.from_bytes(payload[:3], "little"), 1 + int.from_bytes(payload[3:6], "little")


def native_webp_ok(executable: str, data: bytes) -> bool:
    try:
        result = subprocess.run([executable, "-quiet", "-ppm", "-o", "-", "--", "-"], input=data,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def webp_still_frame(chunks: bytes, width: int, height: int, has_alpha: bool) -> bytes:
    # dwebp handles still images. Give it each animation frame in its own container.
    if has_alpha:
        dimensions = (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
        chunks = struct.pack("<4sI", b"VP8X", 10) + b"\x10\0\0\0" + dimensions + chunks
    return struct.pack("<4sI4s", b"RIFF", 4 + len(chunks), b"WEBP") + chunks


def valid_webp(data: bytes) -> bool:
    if (len(data) < 20 or data[:4] != b"RIFF" or data[8:12] != b"WEBP"
            or struct.unpack_from("<I", data, 4)[0] != len(data) - 8):
        return False
    canvas = None
    animated = False
    animation_header = False
    frames = 0
    native = shutil.which("dwebp")
    for index, (kind, payload) in enumerate(riff_chunks(data, 12, len(data))):
        if kind == b"VP8X":
            if index != 0 or len(payload) != 10 or payload[0] & 0xc1 or any(payload[1:4]):
                return False
            canvas = webp_size24(payload[4:10])
            if canvas[0] * canvas[1] > 0xffffffff:
                return False
            animated = bool(payload[0] & 2)
        elif kind == b"ANIM":
            if not animated or animation_header or len(payload) != 6:
                return False
            animation_header = True
        elif kind == b"ANMF":
            if not animation_header or len(payload) < 24 or payload[15] & 0xfc:
                return False
            width, height = webp_size24(payload[6:12])
            x = 2 * int.from_bytes(payload[:3], "little")
            y = 2 * int.from_bytes(payload[3:6], "little")
            chunks = list(riff_chunks(payload, 16, len(payload)))
            sizes = [webp_frame_size(tag, body) for tag, body in chunks if tag in (b"VP8 ", b"VP8L")]
            if sizes != [(width, height)] or x + width > canvas[0] or y + height > canvas[1]:
                return False
            if native:
                frame = webp_still_frame(payload[16:], width, height, any(tag == b"ALPH" for tag, _ in chunks))
                if not native_webp_ok(native, frame):
                    return False
            frames += 1
        elif kind in (b"VP8 ", b"VP8L"):
            size = webp_frame_size(kind, payload)
            if not size or animated or frames or (canvas is not None and canvas != size):
                return False
            frames += 1
    return frames > 0 and (not native or animated or native_webp_ok(native, data))


def jpeg_scan_end(data: bytes, offset: int) -> int | None:
    """Find the next segment after entropy bytes, skipping stuffing and restarts."""
    has_data = False
    while offset < len(data):
        marker = data.find(b"\xff", offset)
        if marker < 0:
            return None
        has_data |= marker > offset
        offset = marker + 1
        while offset < len(data) and data[offset] == 0xff:
            offset += 1
        if offset == len(data):
            return None
        code = data[offset]
        if code == 0:
            if offset != marker + 1:
                return None
            has_data = True
        elif not 0xd0 <= code <= 0xd7:
            return marker if has_data else None
        offset += 1
    return None


def jpeg_table_ids(payload: bytes, huffman: bool) -> set:
    if not payload:
        raise ValueError("empty JPEG table segment")
    ids = set()
    offset = 0
    while offset < len(payload):
        selector = payload[offset]
        kind, number = selector >> 4, selector & 15
        if kind > 1 or number > 3:
            raise ValueError("invalid JPEG table selector")
        offset += 1
        if huffman:
            counts = payload[offset:offset + 16]
            symbols = sum(counts)
            if len(counts) != 16 or not 0 < symbols <= 256 or sum(
                count << (15 - index) for index, count in enumerate(counts)
            ) >= 65536:
                raise ValueError("invalid JPEG Huffman code lengths")
            offset += 16 + symbols
            ids.add((kind, number))
        else:
            offset += 64 * (1 + kind)
            ids.add(number)
        if offset > len(payload):
            raise ValueError("truncated JPEG table")
    return ids


def jpeg_scan_components(payload: bytes, frame: int, components: dict[int, int],
                         quantization: set[int], huffman: set[tuple[int, int]]) -> set[int]:
    if not components or not payload or not payload[0] or len(payload) != 4 + 2 * payload[0]:
        raise ValueError("invalid JPEG scan header")
    first, last, approx = payload[-3:]
    if frame == 0xc2 and (first > last or last > 63 or (first == 0 and last)
                         or (first != 0 and payload[0] != 1)):
        raise ValueError("invalid progressive JPEG spectral selection")
    # Successive-approximation DC refinement emits one raw bit per block.
    needs_dc = frame != 0xc2 or (first == 0 and approx >> 4 == 0)
    needs_ac = frame in (0xc0, 0xc1) or (frame == 0xc2 and last > 0)
    found = set()
    for channel, tables in zip(payload[1:-3:2], payload[2:-3:2]):
        dc, ac = tables >> 4, tables & 15
        if (channel not in components or channel in found or dc > 3 or ac > 3
                or (frame != 0xc3 and components[channel] not in quantization)
                or (needs_dc and (0, dc) not in huffman) or (needs_ac and (1, ac) not in huffman)):
            raise ValueError("JPEG scan references an undefined component or table")
        found.add(channel)
    return found


def valid_jpeg(data: bytes) -> bool:
    if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        return False
    offset = 2
    frame = None
    frame_components = {}
    quantization = set()
    huffman = set()
    scanned = set()
    while offset < len(data):
        if data[offset] != 0xff:
            return False
        while offset < len(data) and data[offset] == 0xff:
            offset += 1
        if offset == len(data):
            return False
        code = data[offset]
        offset += 1
        if code == 0xd9:
            return bool(scanned) and scanned == frame_components.keys() and offset == len(data)
        if code == 1:  # TEM is a standalone marker.
            continue
        if code < 0xc0 or 0xd0 <= code <= 0xd8 or offset + 2 > len(data):
            return False
        length = struct.unpack_from(">H", data, offset)[0]
        end = offset + length
        if length < 2 or end > len(data):
            return False
        payload = data[offset + 2:end]
        offset = end
        if 0xc0 <= code <= 0xc3:
            if frame_components or len(payload) < 9:
                return False
            precision, height, width, components = struct.unpack_from(">BHHB", payload)
            if (not 0 < precision <= 16 or not width or not height or not components
                    or len(payload) != 6 + 3 * components):
                return False
            frame = code
            frame_components = dict(zip(payload[6::3], payload[8::3]))
            if len(frame_components) != components or any(table > 3 for table in frame_components.values()):
                return False
        elif code == 0xdb:
            quantization.update(jpeg_table_ids(payload, huffman=False))
        elif code == 0xc4:
            huffman.update(jpeg_table_ids(payload, huffman=True))
        elif code == 0xda:
            scanned.update(jpeg_scan_components(payload, frame, frame_components, quantization, huffman))
            next_marker = jpeg_scan_end(data, offset)
            if next_marker is None:
                return False
            offset = next_marker
    return False


def valid_image(extension: str, data: bytes) -> bool:
    validator = {".png": valid_png, ".jpg": valid_jpeg, ".jpeg": valid_jpeg, ".webp": valid_webp}.get(extension)
    try:
        return validator(data) if validator else False
    except (ValueError, struct.error, zlib.error):
        return False
