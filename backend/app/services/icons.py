"""仓库项目图标：官网 favicon 抓取、图片链接下载、标准图标转换与图标库检索。"""

from __future__ import annotations

import base64
import binascii
import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from io import BytesIO
from typing import Any
from urllib.parse import quote, urlencode, urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup
from lxml import etree
from PIL import Image, UnidentifiedImageError

from ..core.errors import validation_error
from .github import USER_AGENT, build_http_client, resolve_proxy

ICON_SIZE = 128
MAX_ICON_OUTPUT_BYTES = 512 * 1024
MAX_ICON_SOURCE_BYTES = 4 * 1024 * 1024
MAX_WEBSITE_HTML_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 4
_SVG_MIME = "image/svg+xml"
_RASTER_MIMES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/x-icon",
    "image/vnd.microsoft.icon",
}
_ICON_DATA_URL_RE = re.compile(
    r"^data:(image/(?:png|jpeg|webp|gif|x-icon|vnd\.microsoft\.icon|svg\+xml));base64,(.+)$",
    flags=re.S,
)
_ICON_LIBRARY_PART_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


@dataclass
class ResolvedIcon:
    data: bytes
    mime: str
    width: int
    height: int
    source_type: str
    source_url: str

    def data_url(self) -> str:
        encoded = base64.b64encode(self.data).decode("ascii")
        return f"data:{self.mime};base64,{encoded}"


@dataclass
class _Fetched:
    content: bytes
    content_type: str
    final_url: str
    encoding: str | None


def normalize_http_url(raw: str | None, *, field: str = "地址") -> str:
    """规范化 http(s) URL；缺少协议时默认补 https://。"""

    value = (raw or "").strip()
    if not value:
        raise validation_error(f"{field}不能为空")
    if any(ch.isspace() or ord(ch) < 32 for ch in value):
        raise validation_error(f"{field}格式不正确")
    if value.startswith("//"):
        value = "https:" + value
    if "://" not in value:
        value = "https://" + value
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise validation_error(f"{field}格式不正确") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise validation_error(f"{field}仅支持 http:// 或 https:// 链接")
    if parts.username is not None or parts.password is not None:
        raise validation_error(f"{field}不能包含账号信息")
    host = parts.hostname.lower()
    if ":" in host:
        netloc = f"[{host}]"
    else:
        netloc = host
    if port is not None and not (
        (parts.scheme == "http" and port == 80) or (parts.scheme == "https" and port == 443)
    ):
        netloc = f"{netloc}:{port}"
    path = parts.path or "/"
    return urlunsplit((parts.scheme, netloc, path, parts.query, ""))


def _is_public_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return address.is_global


def _assert_public_target(url: str, runtime: Any) -> None:
    if getattr(runtime.config, "icon_transport", None) is not None:
        return
    host = urlsplit(url).hostname
    if not host:
        raise validation_error("目标地址无效")
    lowered = host.rstrip(".").lower()
    if lowered in {"localhost", "localhost.localdomain"} or lowered.endswith(
        (".local", ".localhost", ".internal", ".home.arpa")
    ):
        raise validation_error("仅支持访问公网地址，不能抓取本机或内网地址")
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        raise validation_error("无法解析目标域名") from None
    if not infos:
        raise validation_error("无法解析目标域名")
    for info in infos:
        address = info[4][0]
        if not _is_public_ip(address):
            raise validation_error("仅支持访问公网地址，不能抓取内网或本机地址")


def _build_icon_client(
    runtime: Any,
    *,
    proxy: str | None,
) -> httpx.Client:
    transport = getattr(runtime.config, "icon_transport", None)
    if transport is not None:
        return httpx.Client(
            timeout=httpx.Timeout(15.0),
            follow_redirects=False,
            headers={"User-Agent": USER_AGENT},
            transport=transport,
        )
    return build_http_client(runtime, proxy=proxy, timeout=15.0)


def _download_with_client(
    client: httpx.Client,
    runtime: Any,
    url: str,
    *,
    max_bytes: int,
    accept: str,
) -> _Fetched:
    current = normalize_http_url(url)
    for _ in range(MAX_REDIRECTS + 1):
        _assert_public_target(current, runtime)
        with client.stream("GET", current, headers={"Accept": accept}) as response:
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("location")
                if not location:
                    raise validation_error("目标地址重定向缺少 Location")
                current = normalize_http_url(urljoin(current, location))
                continue
            if response.status_code != 200:
                raise validation_error(f"下载失败（HTTP {response.status_code}）")
            length_header = response.headers.get("content-length")
            if length_header:
                try:
                    if int(length_header) > max_bytes:
                        raise validation_error("文件过大，无法导入")
                except ValueError:
                    pass
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise validation_error("文件过大，无法导入")
                chunks.append(chunk)
            return _Fetched(
                content=b"".join(chunks),
                content_type=response.headers.get("content-type", ""),
                final_url=current,
                encoding=response.encoding,
            )
    raise validation_error("目标地址重定向次数过多")


def _download(
    runtime: Any,
    values: dict[str, Any],
    url: str,
    *,
    max_bytes: int,
    accept: str = "*/*",
) -> _Fetched:
    transport = getattr(runtime.config, "icon_transport", None)
    configured_proxy = resolve_proxy(values)
    candidates: list[str | None]
    if transport is not None:
        candidates = [None]
    elif configured_proxy:
        # 部分站点走配置的 GitHub 代理会失败，自动回退直连再试一次。
        candidates = [configured_proxy, None]
    else:
        candidates = [None]
    last_timeout = False
    last_error: Exception | None = None
    for proxy in candidates:
        client = _build_icon_client(runtime, proxy=proxy)
        try:
            return _download_with_client(
                client,
                runtime,
                url,
                max_bytes=max_bytes,
                accept=accept,
            )
        except httpx.TimeoutException as exc:
            last_timeout = True
            last_error = exc
        except httpx.HTTPError as exc:
            last_timeout = False
            last_error = exc
        finally:
            client.close()
    assert last_error is not None
    if last_timeout:
        raise validation_error("请求超时，请检查目标地址或网络/代理设置") from None
    raise validation_error("无法下载目标内容，请检查链接或网络/代理设置") from None


def _looks_like_svg(data: bytes) -> bool:
    head = data[:2048].lstrip().lower()
    return head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head)


def _local_name(node: Any) -> str:
    tag = node.tag
    if not isinstance(tag, str):
        return ""
    try:
        return etree.QName(tag).localname.lower()
    except ValueError:
        return tag.lower()


_SVG_ALLOWED_TAGS = {
    "svg",
    "g",
    "path",
    "circle",
    "rect",
    "ellipse",
    "line",
    "polyline",
    "polygon",
    "defs",
    "clippath",
    "lineargradient",
    "radialgradient",
    "stop",
    "use",
    "title",
    "desc",
    "symbol",
    "mask",
}

_SVG_STYLE_PROPS = {
    "fill",
    "fill-opacity",
    "fill-rule",
    "stroke",
    "stroke-opacity",
    "stroke-width",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-miterlimit",
    "stroke-dasharray",
    "stroke-dashoffset",
    "opacity",
    "color",
    "stop-color",
    "stop-opacity",
    "clip-rule",
    "color-interpolation",
    "color-interpolation-filters",
    "display",
    "visibility",
    "vector-effect",
    "paint-order",
    "font-family",
    "font-size",
    "font-weight",
    "text-anchor",
    "dominant-baseline",
}
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_CSS_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_CSS_SELECTOR_RE = re.compile(r"([A-Za-z][\w-]*)?((?:\.[A-Za-z_][\w-]*)+)?")


def _safe_style_value(value: str) -> str | None:
    text = value.strip()
    if not text or len(text) > 200:
        return None
    text = re.sub(r"\s*!important\s*$", "", text, flags=re.I).strip()
    lowered = text.lower()
    if any(token in lowered for token in ("javascript:", "expression(", "@import", "behavior:", "-moz-binding")):
        return None
    if "url(" in lowered and not re.search(r"url\(\s*#", lowered):
        return None
    if any(ch in text for ch in ("\\", "<", ">")):
        return None
    return text


def _parse_style_declarations(text: str) -> dict[str, str]:
    declarations: dict[str, str] = {}
    for part in text.split(";"):
        if ":" not in part:
            continue
        prop, value = part.split(":", 1)
        prop = prop.strip().lower()
        if prop not in _SVG_STYLE_PROPS:
            continue
        safe = _safe_style_value(value)
        if safe is not None:
            declarations[prop] = safe
    return declarations


def _parse_simple_selector(selector: str) -> tuple[str, str, set[str]] | None:
    selector = selector.strip()
    if not selector:
        return None
    if selector.startswith("#"):
        ident = selector[1:]
        if re.fullmatch(r"[A-Za-z_][\w-]*", ident):
            return ("id", ident, set())
        return None
    match = _CSS_SELECTOR_RE.fullmatch(selector)
    if not match:
        return None
    tag = (match.group(1) or "").lower()
    classes = {item for item in (match.group(2) or "").split(".") if item}
    if not tag and not classes:
        return None
    return ("tag", tag, classes)


def _parse_style_rules(css: str) -> list[tuple[tuple[str, str, set[str]], dict[str, str]]]:
    rules: list[tuple[tuple[str, str, set[str]], dict[str, str]]] = []
    cleaned = _CSS_COMMENT_RE.sub("", css)
    for match in _CSS_RULE_RE.finditer(cleaned):
        declarations = _parse_style_declarations(match.group(2))
        if not declarations:
            continue
        for selector in match.group(1).split(","):
            parsed = _parse_simple_selector(selector)
            if parsed is not None:
                rules.append((parsed, declarations))
    return rules


def _selector_matches(selector: tuple[str, str, set[str]], node: Any) -> bool:
    kind, value, classes = selector
    if kind == "id":
        return node.get("id") == value
    if value and _local_name(node) != value:
        return False
    if classes:
        node_classes = set((node.get("class") or "").split())
        if not classes.issubset(node_classes):
            return False
    return True


def _apply_svg_styles(root: Any) -> None:
    """把安全的 <style> 类规则与内联 style 转成呈现属性，避免清洗后丢失颜色。"""

    rules: list[tuple[tuple[str, str, set[str]], dict[str, str]]] = []
    for node in root.iter():
        if _local_name(node) == "style":
            rules.extend(_parse_style_rules("".join(node.itertext())))
    for node in root.iter():
        if _local_name(node) == "style":
            continue
        for selector, declarations in rules:
            if _selector_matches(selector, node):
                for prop, value in declarations.items():
                    node.set(prop, value)
        inline = node.get("style")
        if inline:
            for prop, value in _parse_style_declarations(inline).items():
                node.set(prop, value)


def _sanitize_attr(name: str, value: str) -> bool:
    local = name.split("}", 1)[-1].lower()
    if local.startswith("on"):
        return False
    if local in {"style", "class", "src", "data", "action", "formaction"}:
        return False
    if local == "href":
        return value.strip().startswith("#")
    if local in {"xlink:href"}:
        return value.strip().startswith("#")
    lowered = value.strip().lower()
    if "javascript:" in lowered:
        return False
    if "url(" in lowered and "url(#" not in lowered:
        return False
    return True


def sanitize_svg(data: bytes) -> bytes:
    if len(data) > MAX_ICON_OUTPUT_BYTES:
        raise validation_error("SVG 图标过大，不能超过 512 KB")
    if b"<!doctype" in data[:4096].lower() or b"<!entity" in data.lower():
        raise validation_error("SVG 图标不支持 DTD 或实体声明")
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        recover=False,
        huge_tree=False,
        remove_comments=True,
    )
    try:
        root = etree.fromstring(data, parser=parser)
    except (etree.XMLSyntaxError, ValueError):
        raise validation_error("SVG 图标解析失败") from None
    if _local_name(root) != "svg":
        raise validation_error("不是有效的 SVG 图标")
    _apply_svg_styles(root)
    for node in list(root.iter()):
        if node is root:
            continue
        parent = node.getparent()
        if parent is None:
            continue
        if _local_name(node) not in _SVG_ALLOWED_TAGS:
            parent.remove(node)
            continue
        for attr_name in list(node.attrib):
            if not _sanitize_attr(attr_name, node.attrib[attr_name]):
                del node.attrib[attr_name]
    for attr_name in list(root.attrib):
        if not _sanitize_attr(attr_name, root.attrib[attr_name]):
            del root.attrib[attr_name]
    cleaned = etree.tostring(root, encoding="utf-8", xml_declaration=False)
    if len(cleaned) > MAX_ICON_OUTPUT_BYTES:
        raise validation_error("SVG 图标过大，不能超过 512 KB")
    return cleaned


def normalize_raster(data: bytes) -> bytes:
    try:
        with Image.open(BytesIO(data)) as image:
            image.seek(0)
            if getattr(image, "format", "") == "ICO" and hasattr(image, "ico"):
                try:
                    sizes = list(image.ico.sizes())
                    if sizes:
                        image.size = max(sizes)
                except (AttributeError, OSError, ValueError):
                    pass
            rgba = image.convert("RGBA")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise validation_error("仅支持 PNG / JPEG / WebP / GIF / ICO / SVG 图片") from None
    if rgba.width <= 0 or rgba.height <= 0:
        raise validation_error("图片尺寸无效")
    scale = min(ICON_SIZE / rgba.width, ICON_SIZE / rgba.height)
    new_size = (
        max(1, round(rgba.width * scale)),
        max(1, round(rgba.height * scale)),
    )
    fitted = rgba.resize(new_size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (ICON_SIZE, ICON_SIZE), (0, 0, 0, 0))
    canvas.alpha_composite(
        fitted,
        ((ICON_SIZE - fitted.width) // 2, (ICON_SIZE - fitted.height) // 2),
    )
    output = BytesIO()
    canvas.save(output, format="PNG", optimize=True)
    normalized = output.getvalue()
    if len(normalized) > MAX_ICON_OUTPUT_BYTES:
        raise validation_error("图标文件过大，不能超过 512 KB")
    return normalized


def normalize_icon(data: bytes, *, hint_mime: str | None = None) -> tuple[bytes, str]:
    """将图片转换为标准图标：栅格图统一为 128×128 PNG，SVG 清洗后保留。"""

    if not data:
        raise validation_error("图标内容为空")
    if _looks_like_svg(data) or (hint_mime or "").lower().startswith("image/svg+xml"):
        return sanitize_svg(data), _SVG_MIME
    normalized = normalize_raster(data)
    return normalized, "image/png"


def normalize_uploaded_data_url(data_url: str | None) -> tuple[bytes, str] | None:
    if data_url is None:
        return None
    text = data_url.strip()
    match = _ICON_DATA_URL_RE.match(text)
    if match is None:
        raise validation_error("项目图标仅支持 PNG/JPEG/WebP/GIF/ICO/SVG 的 base64 图片")
    hint_mime = match.group(1).lower()
    try:
        data = base64.b64decode(re.sub(r"\s+", "", match.group(2)), validate=True)
    except (binascii.Error, ValueError):
        raise validation_error("项目图标 base64 解码失败") from None
    if len(data) > MAX_ICON_OUTPUT_BYTES:
        raise validation_error("项目图标大小不能超过 512 KB")
    return normalize_icon(data, hint_mime=hint_mime)


def _html_icon_candidates(html: str, page_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    ranked: list[tuple[int, int, int, str]] = []
    for index, link in enumerate(soup.find_all("link")):
        href = link.get("href")
        if not href or not isinstance(href, str):
            continue
        rel_attr = link.get("rel") or []
        if isinstance(rel_attr, str):
            rels = rel_attr.lower().split()
        else:
            rels = [str(item).lower() for item in rel_attr]
        rel = " ".join(rels)
        if "apple-touch-icon" in rel:
            priority = 4
        elif "mask-icon" in rel:
            priority = 1
        elif "icon" in rel:
            priority = 3
        else:
            continue
        size_score = 0
        sizes = link.get("sizes")
        if isinstance(sizes, str):
            for match in re.finditer(r"(\d+)x(\d+)", sizes.lower()):
                size_score = max(size_score, int(match.group(1)), int(match.group(2)))
        candidate = urljoin(page_url, href.strip())
        if not candidate.lower().startswith(("http://", "https://")):
            continue
        ranked.append((priority, size_score, -index, candidate))
    ranked.sort(reverse=True)
    candidates: list[str] = []
    for _, _, _, candidate in ranked:
        if candidate not in candidates:
            candidates.append(candidate)
    parts = urlsplit(page_url)
    origin = urlunsplit((parts.scheme, parts.netloc, "/", "", ""))
    for fallback in ("favicon.ico", "apple-touch-icon.png"):
        candidate = urljoin(origin, fallback)
        if candidate not in candidates:
            candidates.append(candidate)
    return candidates


def resolve_icon_source(
    runtime: Any,
    values: dict[str, Any],
    *,
    method: str,
    raw_url: str,
) -> ResolvedIcon:
    """按官网/图片链接/图标库方式解析图标，返回已下载并标准化的图标。"""

    if method == "website":
        website_url = normalize_http_url(raw_url, field="官网地址")
        page = _download(
            runtime,
            values,
            website_url,
            max_bytes=MAX_WEBSITE_HTML_BYTES,
            accept="text/html,application/xhtml+xml",
        )
        encoded = page.content
        if not encoded:
            raise validation_error("官网页面内容为空")
        encoding = page.encoding or "utf-8"
        try:
            html = encoded.decode(encoding, errors="replace")
        except LookupError:
            html = encoded.decode("utf-8", errors="replace")
        candidates = _html_icon_candidates(html, page.final_url)
        last_error: Exception | None = None
        for candidate in candidates[:8]:
            try:
                fetched = _download(
                    runtime,
                    values,
                    candidate,
                    max_bytes=MAX_ICON_SOURCE_BYTES,
                    accept="image/*",
                )
                data, mime = normalize_icon(fetched.content, hint_mime=fetched.content_type)
                return ResolvedIcon(
                    data=data,
                    mime=mime,
                    width=ICON_SIZE,
                    height=ICON_SIZE,
                    source_type="website",
                    source_url=website_url,
                )
            except Exception as exc:  # noqa: BLE001 - 逐个候选尝试，最后统一报错
                last_error = exc
        if last_error is not None:
            raise validation_error(
                "未能从该官网自动捕获图标，请尝试改用图片链接、本地上传或图标库"
            ) from None
        raise validation_error("未能从该官网自动捕获图标")
    icon_url = normalize_http_url(raw_url, field="图标地址")
    if method == "library":
        allowed_host = urlsplit(runtime.config.iconify_api_base).hostname
        if urlsplit(icon_url).hostname != allowed_host:
            raise validation_error("图标库地址无效，请重新搜索并选择图标")
    fetched = _download(
        runtime,
        values,
        icon_url,
        max_bytes=MAX_ICON_SOURCE_BYTES,
        accept="image/*",
    )
    data, mime = normalize_icon(fetched.content, hint_mime=fetched.content_type)
    return ResolvedIcon(
        data=data,
        mime=mime,
        width=ICON_SIZE,
        height=ICON_SIZE,
        source_type="library" if method == "library" else "url",
        source_url=icon_url,
    )


def search_library(
    runtime: Any,
    values: dict[str, Any],
    *,
    query: str,
    limit: int = 24,
) -> dict[str, Any]:
    keyword = query.strip()
    if not keyword:
        raise validation_error("请输入图标搜索关键词")
    if len(keyword) > 80:
        raise validation_error("搜索关键词不能超过 80 个字符")
    base = runtime.config.iconify_api_base.rstrip("/")
    qs = urlencode({"query": keyword, "limit": limit})
    fetched = _download(
        runtime,
        values,
        f"{base}/search?{qs}",
        max_bytes=512 * 1024,
        accept="application/json",
    )
    try:
        payload = json.loads(fetched.content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise validation_error("图标库返回了无法解析的数据") from None
    icons = payload.get("icons") if isinstance(payload, dict) else None
    items: list[dict[str, Any]] = []
    raw_icons = icons if isinstance(icons, list) else []
    for raw in raw_icons:
        if not isinstance(raw, str) or ":" not in raw:
            continue
        prefix, name = raw.split(":", 1)
        if not _ICON_LIBRARY_PART_RE.match(prefix) or not _ICON_LIBRARY_PART_RE.match(name):
            continue
        icon_url = f"{base}/{prefix}/{name}.svg?height={ICON_SIZE}"
        preview_url = (
            f"/api/icons/library-preview?prefix={quote(prefix)}&name={quote(name)}"
        )
        items.append(
            {
                "id": raw,
                "prefix": prefix,
                "name": name,
                "preview_url": preview_url,
                "source_url": icon_url,
            }
        )
        if len(items) >= limit:
            break
    return {"items": items, "total": len(items)}


def fetch_library_preview(
    runtime: Any,
    values: dict[str, Any],
    *,
    prefix: str,
    name: str,
) -> tuple[bytes, str]:
    if not _ICON_LIBRARY_PART_RE.match(prefix) or not _ICON_LIBRARY_PART_RE.match(name):
        raise validation_error("图标库图标标识无效")
    base = runtime.config.iconify_api_base.rstrip("/")
    fetched = _download(
        runtime,
        values,
        f"{base}/{prefix}/{name}.svg?height={ICON_SIZE}",
        max_bytes=MAX_ICON_OUTPUT_BYTES,
        accept="image/svg+xml,image/*",
    )
    return normalize_icon(fetched.content, hint_mime=fetched.content_type)
