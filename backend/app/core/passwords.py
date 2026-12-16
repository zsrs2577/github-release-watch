"""管理员密码哈希（Argon2id）与随机密码生成。"""

from __future__ import annotations

import secrets
import string

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()

# 去掉易混淆字符（0/O、1/l/I）
_PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash or not isinstance(password, str):
        return False
    try:
        return bool(_hasher.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError, ValueError, TypeError):
        return False


def is_argon2_hash(value: str | None) -> bool:
    return bool(value) and isinstance(value, str) and value.startswith("$argon2")


def generate_password(length: int = 24) -> str:
    """生成 24 位随机管理员密码。"""

    return "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(length))
