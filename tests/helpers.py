"""Request bodies shared by the API tests."""

from __future__ import annotations

import base64
import struct
import zlib


def decision(instrument_id: str, **kw) -> dict:
    return {
        "instrument_id": instrument_id, "direction": "long", "timeframe": "4h", "entry_price": "50000", "stop_loss": "49000",
        "take_profits": ["53000"], "quantity": "0.05", "thesis": "Trend continuation after a consolidation",
        "entry_rationale": "Break of the range high", "invalidation": "Close below the range low", "holding_hours": "48",
        "evidence": ["4h structure"], **kw,
    }  # fmt: skip


def rules_strategy(name: str = "SMA cross") -> dict:
    def sma(p):
        return {"kind": "indicator", "name": "sma", "period": p}

    return {
        "name": name,
        "version": {
            "kind": "rules",
            "definition": {
                "entry_long": {"conditions": [{"left": sma("$fast"), "op": ">", "right": sma("$slow")}]},
                "exit_long": {"conditions": [{"left": sma("$fast"), "op": "<", "right": sma("$slow")}]},
            },
            "parameters": [
                {"name": "fast", "default": 5, "min": 3, "max": 12, "step": 1},
                {"name": "slow", "default": 20, "min": 15, "max": 40, "step": 5},
            ],
        },
    }


def trade(instrument_id: str, **kw) -> dict:
    return {
        "instrument_id": instrument_id, "direction": "long", "quantity": "2", "entry_price": "100", "exit_price": "110",
        "stop_loss": "95", "fees": "1", "opened_at": "2026-03-02T10:00:00Z", "closed_at": "2026-03-03T10:00:00Z", **kw,
    }  # fmt: skip


def png(*extra: tuple[bytes, bytes]) -> bytes:
    """An 8 x 8 grey picture, with extra chunks if wanted."""
    chunks = [(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 0, 0, 0, 0)), *extra]
    chunks += [(b"IDAT", zlib.compress(b"\0" + b"\x80" * 8 + (b"\0" + b"\x80" * 8) * 7)), (b"IEND", b"")]
    packed = (struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d)) for k, d in chunks)
    return b"\x89PNG\r\n\x1a\n" + b"".join(packed)


PNG = png()
# Real 4 x 2 pictures made with an imaging library: camera "SecretCamera", a GPS entry and orientation 6.
JPEG_WITH_EXIF = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/4QBaRXhpZgAATU0AKgAAAAgAAwEPAAIAAAANAAAAMgESAAMAAAABAAYAAIglAAQAAAAB"
    "AAAAQAAAAABTZWNyZXRDYW1lcmEAAAABAAEAAgAAAAJOAAAAAAAAAP/bAEMAUDc8RjwyUEZBRlpVUF94yIJ4bm549a+5kcj/"
    "///////////////////////////////////////////////////bAEMBVVpaeGl464KC6///////////////////////////"
    "///////////////////////////////////////////////AABEIAAIABAMBIgACEQEDEQH/xAAfAAABBQEBAQEBAQAAAAAA"
    "AAAAAQIDBAUGBwgJCgv/xAC1EAACAQMDAgQDBQUEBAAAAX0BAgMABBEFEiExQQYTUWEHInEUMoGRoQgjQrHBFVLR8CQzYnKC"
    "CQoWFxgZGiUmJygpKjQ1Njc4OTpDREVGR0hJSlNUVVZXWFlaY2RlZmdoaWpzdHV2d3h5eoOEhYaHiImKkpOUlZaXmJmaoqOk"
    "paanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4eLj5OXm5+jp6vHy8/T19vf4+fr/xAAfAQADAQEBAQEBAQEBAAAA"
    "AAAAAQIDBAUGBwgJCgv/xAC1EQACAQIEBAMEBwUEBAABAncAAQIDEQQFITEGEkFRB2FxEyIygQgUQpGhscEJIzNS8BVictEK"
    "FiQ04SXxFxgZGiYnKCkqNTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqCg4SFhoeIiYqSk5SVlpeYmZqi"
    "o6Slpqeoqaqys7S1tre4ubrCw8TFxsfIycrS09TV1tfY2dri4+Tl5ufo6ery8/T19vf4+fr/2gAMAwEAAhEDEQA/AIqKKKzO"
    "w//Z"
)
WEBP_WITH_EXIF = base64.b64decode(
    "UklGRqAAAABXRUJQVlA4WAoAAAAIAAAAAwAAAQAAVlA4ICgAAACQAQCdASoEAAIAB0CWJaACdLoAA5gA/uUK+Cepco/+N48C"
    "vJdjoAAARVhJRlIAAABNTQAqAAAACAADAQ8AAgAAAA0AAAAyARIAAwAAAAEABgAAiCUABAAAAAEAAABAAAAAAFNlY3JldENh"
    "bWVyYQAAAAEAAQACAAAAAk4AAAAAAAAA"
)
