"""TOTP 密钥文件管理（Base32，0600）。"""

from __future__ import annotations

from pathlib import Path

import pyotp

from .crypto import read_secret_file, write_private_file

TOTP_STEP_SECONDS = 30
TOTP_DIGITS = 6


def generate_totp_secret() -> str:
    return pyotp.random_base32(length=32)


def read_totp_secret(path: Path) -> str | None:
    secret = read_secret_file(path)
    if not secret:
        return None
    return secret.replace(" ", "").strip()


def ensure_totp_secret(path: Path) -> tuple[str, bool]:
    """返回 ``(secret, created)``；不存在时生成并写 0600 文件。"""

    existing = read_totp_secret(path)
    if existing:
        return existing, False
    secret = generate_totp_secret()
    write_private_file(Path(path), secret + "\n")
    return secret, True


def reset_totp_secret(path: Path) -> str:
    secret = generate_totp_secret()
    write_private_file(Path(path), secret + "\n")
    return secret
