"""加密密钥库（secrets 表）访问。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from ..core.crypto import CryptoError
from ..core.logging import get_logger, register_secret
from ..core.timeutil import utcnow
from ..db.models import Secret

logger = get_logger("secrets")


def set_secret(
    db: Session,
    runtime: Any,
    name: str,
    value: str,
    meta: dict[str, Any] | None = None,
) -> Secret:
    """加密写入/更新密钥；不返回明文。"""

    ciphertext, nonce = runtime.crypto.encrypt(value, aad=name)
    now = utcnow()
    row = db.get(Secret, name)
    if row is None:
        row = Secret(
            name=name,
            ciphertext=ciphertext,
            nonce=nonce,
            meta_json=json.dumps(meta, ensure_ascii=False) if meta is not None else None,
            updated_at=now,
            last_used_at=None,
        )
        db.add(row)
    else:
        row.ciphertext = ciphertext
        row.nonce = nonce
        if meta is not None:
            row.meta_json = json.dumps(meta, ensure_ascii=False)
        row.updated_at = now
    register_secret(value)
    return row


def set_secret_meta(db: Session, name: str, meta: dict[str, Any]) -> None:
    row = db.get(Secret, name)
    if row is not None:
        row.meta_json = json.dumps(meta, ensure_ascii=False)


def get_secret_row(db: Session, name: str) -> Secret | None:
    return db.get(Secret, name)


def has_secret(db: Session, name: str) -> bool:
    row = db.get(Secret, name)
    return row is not None and bool(row.ciphertext) and bool(row.nonce)


def get_secret_meta(db: Session, name: str) -> dict[str, Any]:
    row = db.get(Secret, name)
    if row is None or not row.meta_json:
        return {}
    try:
        data = json.loads(row.meta_json)
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def get_secret_value(
    db: Session,
    runtime: Any,
    name: str,
    *,
    touch: bool = False,
) -> str | None:
    """解密读取密钥值；解密失败记录日志并返回 None（不泄漏密文）。"""

    row = db.get(Secret, name)
    if row is None or not row.ciphertext or not row.nonce:
        return None
    try:
        value = runtime.crypto.decrypt(row.ciphertext, row.nonce, aad=name)
    except CryptoError:
        logger.error("密钥 %s 解密失败（主密钥可能已变更）", name)
        return None
    register_secret(value)
    if touch:
        row.last_used_at = utcnow()
    return value


def delete_secret(db: Session, name: str) -> bool:
    row = db.get(Secret, name)
    if row is None:
        return False
    db.delete(row)
    return True
