"""AES-GCM 密钥库：主密钥来自 ``APP_MASTER_KEY`` 或 ``<data>/master.key``（0600）。"""

from __future__ import annotations

import base64
import binascii
import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class CryptoError(Exception):
    """主密钥/密文处理错误。"""


def write_private_file(path: Path, content: str) -> None:
    """以 0600 权限原子写入文件。"""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:  # pragma: no cover
            pass
    try:
        os.chmod(path, 0o600)
    except OSError:  # pragma: no cover
        pass


def read_secret_file(path: Path) -> str | None:
    try:
        content = Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return content or None


def decode_master_key(raw: str) -> bytes:
    text = (raw or "").strip()
    if not text:
        raise CryptoError("主密钥为空")
    padded = text + "=" * (-len(text) % 4)
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            key = decoder(padded)
        except (binascii.Error, ValueError):
            continue
        if len(key) == 32:
            return key
    raise CryptoError("APP_MASTER_KEY 必须是 base64 编码的 32 字节随机数")


class CryptoBox:
    """基于主密钥的 AES-256-GCM 加解密。"""

    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise CryptoError("主密钥长度必须为 32 字节")
        self._key = key
        self._aes = AESGCM(key)

    @property
    def master_key(self) -> bytes:
        return self._key

    def encrypt(self, plaintext: str, aad: str = "") -> tuple[str, str]:
        """返回 ``(ciphertext_b64, nonce_b64)``。"""

        nonce = os.urandom(12)
        ciphertext = self._aes.encrypt(nonce, plaintext.encode("utf-8"), aad.encode("utf-8") or None)
        return base64.b64encode(ciphertext).decode("ascii"), base64.b64encode(nonce).decode("ascii")

    def decrypt(self, ciphertext: str, nonce: str, aad: str = "") -> str:
        try:
            ct = base64.b64decode(ciphertext.encode("ascii"))
            iv = base64.b64decode(nonce.encode("ascii"))
            plain = self._aes.decrypt(iv, ct, aad.encode("utf-8") or None)
        except (InvalidTag, binascii.Error, ValueError) as exc:
            raise CryptoError("密文解密失败（主密钥可能已变更）") from exc
        try:
            return plain.decode("utf-8")
        except UnicodeDecodeError as exc:  # pragma: no cover
            raise CryptoError("密文内容无效") from exc


def load_crypto(data_dir: Path, env_master_key: str | None = None) -> CryptoBox:
    """加载主密钥；环境变量优先，否则读取/生成 ``<data>/master.key``。"""

    if env_master_key and env_master_key.strip():
        return CryptoBox(decode_master_key(env_master_key))
    data_dir = Path(data_dir)
    key_path = data_dir / "master.key"
    if key_path.is_file():
        existing = read_secret_file(key_path)
        if not existing:
            raise CryptoError("master.key 文件为空或不可读")
        return CryptoBox(decode_master_key(existing))
    data_dir.mkdir(parents=True, exist_ok=True)
    key = os.urandom(32)
    write_private_file(key_path, base64.b64encode(key).decode("ascii") + "\n")
    return CryptoBox(key)
