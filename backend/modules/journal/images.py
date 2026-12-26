"""Removes everything but the picture from PNG, JPEG and WebP files, without decoding the pixels.

Only the parts needed to draw the image are copied, so location, camera data, comments, previews and anything
appended to the file are gone. A file whose structure is not exactly right is refused. Formats that can carry
scripts, such as SVG, are not supported.
"""

from __future__ import annotations

import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"sBIT", b"bKGD", b"pHYs"}
WEBP_KEEP = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF"}
WEBP_METADATA_FLAGS = 0x20 | 0x08 | 0x04  # colour profile, EXIF, XMP


class BadImage(ValueError):
    pass


def _need(condition: object, what: str) -> None:
    if not condition:
        raise BadImage(what)


def strip(data: bytes) -> tuple[bytes, str]:
    """Return the cleaned file and its media type, or raise ``BadImage``."""
    try:
        if data.startswith(PNG_SIGNATURE):
            return _png(data), "image/png"
        if data.startswith(b"\xff\xd8\xff"):
            return _jpeg(data), "image/jpeg"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return _webp(data), "image/webp"
    except (IndexError, struct.error) as exc:
        raise BadImage("truncated") from exc
    raise BadImage("unknown format")


def _png(data: bytes) -> bytes:
    out, at, kinds = [PNG_SIGNATURE], 8, []
    while True:
        length, kind = struct.unpack_from(">I4s", data, at)
        end = at + 12 + length
        _need(end <= len(data), "truncated chunk")
        (crc,) = struct.unpack_from(">I", data, end - 4)
        _need(zlib.crc32(data[at + 4 : end - 4]) == crc, "checksum")
        if kind in PNG_KEEP:
            out.append(data[at:end])
            kinds.append(kind)
        else:
            _need(kind[0] & 0x20, "unknown critical chunk")  # a lower-case first letter means optional
        at = end
        if kind == b"IEND":
            break
    _need(kinds[0] == b"IHDR" and kinds.count(b"IHDR") == 1 and b"IDAT" in kinds, "structure")
    return b"".join(out)


def _orientation(exif: bytes) -> int:
    """The one harmless EXIF value worth keeping: without it, phone photos would lie on their side."""
    if not exif.startswith(b"Exif\0\0"):
        return 1
    tiff = exif[6:]
    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    if order is None:
        return 1
    try:
        (start,) = struct.unpack_from(f"{order}I", tiff, 4)
        (count,) = struct.unpack_from(f"{order}H", tiff, start)
        for i in range(min(count, 100)):
            tag, kind, n, value = struct.unpack_from(f"{order}HHIH", tiff, start + 2 + 12 * i)
            if (tag, kind, n) == (0x0112, 3, 1):
                return int(value) if 1 <= value <= 8 else 1
    except struct.error:
        return 1
    return 1


def _exif_with(orientation: int) -> bytes:
    body = b"Exif\0\0" + struct.pack(">2sHIHHHIHHI", b"MM", 42, 8, 1, 0x0112, 3, 1, orientation, 0, 0)
    return b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body


def _jpeg(data: bytes) -> bytes:
    out, at, orientation, frames, scans = [], 2, 1, 0, 0
    while True:
        _need(data[at] == 0xFF, "marker expected")
        while data[at + 1] == 0xFF:  # optional padding
            at += 1
        marker = data[at + 1]
        if marker == 0xD9:  # end of image; whatever follows is dropped
            break
        _need(0xC0 <= marker <= 0xFE and not 0xD0 <= marker <= 0xD8, "unexpected marker")
        (length,) = struct.unpack_from(">H", data, at + 2)
        end = at + 2 + length
        _need(length >= 2 and end <= len(data), "truncated segment")
        body = data[at + 4 : end]
        if marker == 0xE1 and orientation == 1:
            orientation = _orientation(body)
        # APP14 "Adobe" says how the colours are stored; all other application data and comments go.
        if marker == 0xEE and body.startswith(b"Adobe"):
            out.append(b"\xff\xee\x00\x0e" + body[:12])
            _need(len(body) >= 12, "Adobe segment")
        elif not (0xE0 <= marker <= 0xEF or marker == 0xFE):
            out.append(b"\xff" + data[at + 1 : end])
        frames += marker in {0xC0, 0xC1, 0xC2}
        at = end
        if marker == 0xDA:  # compressed data runs to the next marker that is neither stuffing nor a restart
            scans += 1
            start = at
            while True:
                at = data.find(b"\xff", at)
                _need(0 <= at < len(data) - 1, "no end of image")
                if data[at + 1] == 0 or 0xD0 <= data[at + 1] <= 0xD7:
                    at += 2
                elif data[at + 1] == 0xFF:
                    at += 1
                else:
                    break
            out.append(data[start:at])
    _need(frames == 1 and scans, "structure")
    head = [b"\xff\xd8"] + ([_exif_with(orientation)] if orientation != 1 else [])
    return b"".join([*head, *out, b"\xff\xd9"])


def _webp(data: bytes) -> bytes:
    (size,) = struct.unpack_from("<I", data, 4)
    _need(8 + size <= len(data), "truncated")
    out, at, end, picture = [b"WEBP"], 12, 8 + size, False
    while at < end:
        kind, length = struct.unpack_from("<4sI", data, at)
        body = data[at + 8 : at + 8 + length]
        _need(len(body) == length and at + 8 + length <= end, "truncated chunk")
        if kind in WEBP_KEEP:
            if kind == b"VP8X":
                _need(length == 10, "VP8X")
                body = bytes([body[0] & ~WEBP_METADATA_FLAGS]) + body[1:]
            picture = picture or kind in {b"VP8 ", b"VP8L", b"ANMF"}
            out.append(struct.pack("<4sI", kind, length) + body + b"\0" * (length % 2))
        at += 8 + length + length % 2
    _need(picture, "no picture")
    content = b"".join(out)
    return b"RIFF" + struct.pack("<I", len(content)) + content
