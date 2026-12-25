"""Chart images only, verified by content rather than by name or declared type."""

from __future__ import annotations

import hashlib
import io
import re
import uuid
import warnings

from PIL import Image, ImageOps
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.errors import LimitError, ValidationError
from backend.core.storage import storage
from backend.modules.entitlements.service import plan_of
from backend.modules.journal.models import Attachment, Trade

FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
MAX_PIXELS = 40_000_000


def clean(data: bytes) -> tuple[bytes, str] | None:
    """Decode and re-encode, so only pixels survive: no location, camera data, comments or appended payload.

    SVG is deliberately unsupported: it can carry scripts. Returns None for anything that is not a real image.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            image = Image.open(io.BytesIO(data), formats=list(FORMATS))
            kind = image.format or ""
            if image.width * image.height > MAX_PIXELS:
                return None
            pixels = ImageOps.exif_transpose(image)  # keep the orientation that the metadata described
            pixels = pixels.convert("RGB" if kind == "JPEG" else "RGBA")
            pixels.info.clear()
            out = io.BytesIO()
            pixels.save(
                out,
                kind,
                **({"lossless": True} if kind == "WEBP" else {} if kind == "PNG" else {"quality": 92}),
            )
    except (OSError, ValueError, SyntaxError, Warning, Image.DecompressionBombError):
        return None
    return out.getvalue(), FORMATS[kind]


def add(db: Session, trade: Trade, filename: str, data: bytes) -> Attachment:
    limit = get_settings().max_upload_bytes
    if not data or len(data) > limit:
        raise ValidationError("file_size", "the file is empty or too large", field="file", max_bytes=limit)
    cleaned = clean(data)
    if cleaned is None:
        raise ValidationError("file_type", "only PNG, JPEG and WebP images are accepted", field="file")
    data, kind = cleaned
    plan, limits = plan_of(db, trade.user_id)
    used = (
        db.scalar(
            select(func.coalesce(func.sum(Attachment.size), 0)).where(Attachment.user_id == trade.user_id)
        )
        or 0
    )
    quota = limits["attachments_mb"]
    if quota is not None and used + len(data) > quota * 1_000_000:
        raise LimitError(
            "plan_limit", "attachment storage is full", limit_key="attachments_mb", limit=quota, plan=plan
        )
    name = (
        re.sub(r"[^\w.\- ]", "_", filename.replace("\\", "/").rsplit("/", 1)[-1]).strip(". ")[:200] or "image"
    )
    row = Attachment(
        user_id=trade.user_id, trade_id=trade.id, filename=name, content_type=kind, size=len(data),
        sha256=hashlib.sha256(data).hexdigest(), storage_key=f"{trade.user_id}/{uuid.uuid4().hex}",
    )  # fmt: skip
    storage().put(row.storage_key, data)
    db.add(row)
    db.flush()
    return row
