"""日志初始化与脱敏过滤。"""

from __future__ import annotations

import logging
import re
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_LOGGER_NAME = "grw"

_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+")
_GH_TOKEN_RE = re.compile(r"gh[pousr]_[A-Za-z0-9]{8,}")
_SK_TOKEN_RE = re.compile(r"sk-[A-Za-z0-9_\-]{8,}")
_URL_CRED_RE = re.compile(r"(?i)(https?://)([^/\s:@]+):([^/\s@]+)@")
_FORM_TOKEN_RE = re.compile(
    r"(?i)(access_token|refresh_token|client_secret|api_key|totp|password)=([^&\s]+)"
)


class RedactionFilter(logging.Filter):
    """把已登记的密钥值及常见凭据形态替换为 ``[REDACTED]``。"""

    def __init__(self) -> None:
        super().__init__()
        self._secrets: set[str] = set()
        self._lock = threading.Lock()

    def register(self, value: str | None) -> None:
        if not value:
            return
        text = str(value)
        if len(text) < 4:
            return
        with self._lock:
            if len(self._secrets) > 512:
                self._secrets.clear()
            self._secrets.add(text)

    def redact(self, text: str) -> str:
        if not text:
            return text
        out = str(text)
        with self._lock:
            secrets = sorted(self._secrets, key=len, reverse=True)
        for secret in secrets:
            if secret in out:
                out = out.replace(secret, "[REDACTED]")
        out = _URL_CRED_RE.sub(r"\1[REDACTED]@", out)
        out = _BEARER_RE.sub(r"\1[REDACTED]", out)
        out = _GH_TOKEN_RE.sub("[REDACTED]", out)
        out = _SK_TOKEN_RE.sub("[REDACTED]", out)
        out = _FORM_TOKEN_RE.sub(r"\1=[REDACTED]", out)
        return out

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = self.redact(record.getMessage())
            record.args = ()
        except Exception:  # pragma: no cover - 日志过滤器不得影响业务
            pass
        return True


REDACTOR = RedactionFilter()

_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def register_secret(value: str | None) -> None:
    """登记敏感值，后续日志输出中会被替换。"""

    REDACTOR.register(value)


def get_logger(name: str | None = None) -> logging.Logger:
    if not name:
        return logging.getLogger(APP_LOGGER_NAME)
    if name == APP_LOGGER_NAME or name.startswith(APP_LOGGER_NAME + "."):
        return logging.getLogger(name)
    return logging.getLogger(f"{APP_LOGGER_NAME}.{name}")


def _level(value: str) -> int:
    return getattr(logging, str(value or "INFO").upper(), logging.INFO)


def setup_logging(level: str = "INFO", log_dir: Path | None = None) -> logging.Logger:
    """配置应用日志：标准输出 + 可选轮转文件（``<data>/logs/app.log``）。"""

    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(_level(level))
    logger.propagate = False
    formatter = logging.Formatter(_FORMAT)

    has_stream = False
    for handler in list(logger.handlers):
        handler.setLevel(_level(level))
        if REDACTOR not in handler.filters:
            handler.addFilter(REDACTOR)
        if handler.__class__ is logging.StreamHandler:
            has_stream = True
    if not has_stream:
        stream = logging.StreamHandler()
        stream.setLevel(_level(level))
        stream.setFormatter(formatter)
        stream.addFilter(REDACTOR)
        logger.addHandler(stream)

    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            target = (log_dir / "app.log").resolve()
            exists = any(
                isinstance(handler, RotatingFileHandler)
                and Path(getattr(handler, "baseFilename", "")).resolve() == target
                for handler in logger.handlers
            )
            if not exists:
                file_handler = RotatingFileHandler(
                    target, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
                )
                file_handler.setLevel(_level(level))
                file_handler.setFormatter(formatter)
                file_handler.addFilter(REDACTOR)
                logger.addHandler(file_handler)
        except OSError:  # pragma: no cover - 只读环境下降级为仅标准输出
            pass
    return logger


def detach_log_dir(log_dir: Path | None) -> None:
    """关闭并移除指向某数据目录的日志文件 handler。"""

    if log_dir is None:
        return
    logger = logging.getLogger(APP_LOGGER_NAME)
    try:
        target = (log_dir / "app.log").resolve()
    except OSError:  # pragma: no cover
        return
    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            try:
                same = Path(handler.baseFilename).resolve() == target
            except OSError:  # pragma: no cover
                same = False
            if same:
                logger.removeHandler(handler)
                try:
                    handler.close()
                except Exception:  # pragma: no cover
                    pass
