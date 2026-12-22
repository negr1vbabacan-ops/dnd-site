"""Tarayıcıya giden durağan dosyalar: sürümlü adres, sıkıştırma ve WebP karşılığı.

* ``versioned`` sayfadaki ve stildeki ``/room.js``, ``/art/x.jpg``, ``/fonts/y.woff2`` adreslerine
  içeriğin özetini ekler (``?v=…``). İçerik değişince adres de değişir; bu yüzden tarayıcı sürümlü
  dosyayı bir daha hiç sormaz ama güncellemeden sonra eski dosyayla da kalmaz.
* Görselin yanında aynı adlı ``.webp`` varsa ve tarayıcı destekliyorsa o gider; yoksa ``.jpg`` gider.
  WebP dosyalarını ``tools/build_art_webp.py`` üretir.
"""

import gzip
import re
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
IMMUTABLE = "public, max-age=31536000, immutable"
#: ``/art/x.jpg?w=640``: kartlar ve küçük resimler için dar kopya.
CARD_WIDTH = 640
ASSET = re.compile(
    r"(?P<path>/(?:room[\w-]*\.(?:css|js)|art/[\w-]+\.jpg|fonts/[\w-]+\.woff2))(?P<width>\?w=640)?(?=[\"')])"
)


def _stamp(path: Path) -> tuple[int, int]:
    info = path.stat()
    return info.st_mtime_ns, info.st_size


def _file(url_path: str) -> Path:
    return ROOT / url_path.lstrip("/")


@lru_cache(maxsize=256)
def _digest(path: Path, _stamp_value) -> str:
    return sha256(path.read_bytes()).hexdigest()[:12]


def _art_files(path: Path) -> list[Path]:
    webp = path.with_suffix(".webp")
    return [path, webp, webp.with_stem(f"{path.stem}-{CARD_WIDTH}")]


def version(path: Path) -> str:
    """Dosyanın içerik özeti; stil için içindeki sürümlü adresler, resim için WebP kopyaları da sayılır."""
    if path.suffix == ".css":
        return sha256(text_bytes(path)).hexdigest()[:12]
    parts = _art_files(path) if path.suffix == ".jpg" else [path]
    digests = "".join(_digest(part, _stamp(part)) for part in parts if part.is_file())
    return digests if len(digests) == 12 else sha256(digests.encode()).hexdigest()[:12]


def versioned(text: str) -> str:
    def replace(match):
        path = _file(match["path"])
        if not path.is_file():
            return match[0]
        width = match["width"] or ""
        return f"{match['path']}{width}{'&' if width else '?'}v={version(path)}"

    return ASSET.sub(replace, text)


def text_bytes(path: Path) -> bytes:
    content = path.read_bytes()
    return versioned(content.decode("utf-8")).encode("utf-8") if path.suffix == ".css" else content


@lru_cache(maxsize=64)
def _packed(content: bytes) -> bytes:
    return gzip.compress(content, 9, mtime=0)


def _cache_control(request: Request, path: Path, fallback: str) -> str:
    # Yalnız bugünkü içeriğin adresi kalıcıdır; eski adres sorulursa yanıt saklanmaz.
    asked = request.query_params.get("v")
    if asked is None:
        return fallback
    return IMMUTABLE if asked == version(path) else "no-store"


def text_response(request: Request, path: Path, media_type: str) -> Response:
    content = text_bytes(path)
    headers = {"Cache-Control": _cache_control(request, path, "no-store"), "Vary": "Accept-Encoding"}
    if "gzip" in request.headers.get("accept-encoding", ""):
        content = _packed(content)
        headers["Content-Encoding"] = "gzip"
    return Response(content, media_type=media_type, headers=headers)


def art_response(request: Request, path: Path) -> FileResponse:
    headers = {"Cache-Control": _cache_control(request, path, "public, max-age=3600"), "Vary": "Accept"}
    if "image/webp" in request.headers.get("accept", ""):
        _, full, card = _art_files(path)
        wanted = [card, full] if request.query_params.get("w") == str(CARD_WIDTH) else [full]
        for webp in wanted:
            if webp.is_file():
                return FileResponse(webp, media_type="image/webp", headers=headers)
    return FileResponse(path, media_type="image/jpeg", headers=headers)


def font_response(request: Request, path: Path) -> FileResponse:
    headers = {"Cache-Control": _cache_control(request, path, "public, max-age=604800")}
    return FileResponse(path, media_type="font/woff2", headers=headers)


class SitePages(StaticFiles):
    """/dunya: starlette yol çıkışını (../) reddeder; sayfalar oyunla aynı sürümlü görselleri kullanır."""

    def file_response(self, full_path, stat_result, scope, status_code=200):
        path = Path(full_path)
        if path.suffix != ".html":
            return super().file_response(full_path, stat_result, scope, status_code)
        page = versioned(path.read_text(encoding="utf-8"))
        return Response(page, status_code, media_type="text/html", headers={"Cache-Control": "no-cache"})


class TextGZip(GZipMiddleware):
    """Sayfa, wiki ve JSON yanıtlarını sıkıştırır; zaten sıkışık olan resim, yazı tipi ve sese dokunmaz."""

    SKIP = (".jpg", ".png", ".webp", ".woff2", ".wav", ".gz")

    def __init__(self, app):
        super().__init__(app, minimum_size=1024, compresslevel=5)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].endswith(self.SKIP):
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)
