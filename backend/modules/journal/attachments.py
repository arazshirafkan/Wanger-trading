"""Chart images only, verified by content rather than by name or declared type."""

from __future__ import annotations

import hashlib
import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.errors import LimitError, ValidationError
from backend.core.storage import storage
from backend.modules.entitlements.service import plan_of
from backend.modules.journal.images import BadImage, strip
from backend.modules.journal.models import Attachment, Trade


def add(db: Session, trade: Trade, filename: str, data: bytes) -> Attachment:
    limit = get_settings().max_upload_bytes
    if not data or len(data) > limit:
        raise ValidationError("file_size", "the file is empty or too large", field="file", max_bytes=limit)
    try:
        data, kind = strip(data)
    except BadImage as exc:
        raise ValidationError(
            "file_type", "only PNG, JPEG and WebP images are accepted", field="file"
        ) from exc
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
