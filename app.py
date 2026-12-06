import html
import sys
import seeda_features as sf
import seeda_ui
import seeda_v5
import hashlib
import hmac
import ipaddress
import logging
import secrets
import socket
from html.parser import HTMLParser
import json
import os
import re
import struct
import smtplib
import threading
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import time
import uuid
import zlib
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlparse, urlsplit, urlunsplit

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

try:
    from PIL import Image, ImageOps, ImageDraw, ImageFont
except Exception:
    Image = None
    ImageOps = None
    ImageDraw = None
    ImageFont = None

# Optional decoders for iPhone HEIC/HEIF and modern AVIF uploads.
# When installed, Pillow normalizes these formats to browser-safe WebP below.
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pillow_heif = None
try:
    import pillow_avif  # noqa: F401 - importing registers the AVIF opener
except Exception:
    pillow_avif = None

try:
    from image_service import compress_image as _service_compress_image
except Exception:
    _service_compress_image = None

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
import requests
import urllib3
import uvicorn

from google_auth import get_current_user, get_db, is_pg, setup_google_auth

BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
MICROLESS_IMAGES_DIR = STATIC_DIR / "images" / "microless"
MICROLESS_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
USED_UPLOADS_DIR = STATIC_DIR / "uploads" / "used"
USED_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
# Admin preview watermark. Keep this attribute on the app module because
# the marketplace admin renderer reads it through SF.A.
USED_WATERMARK_URL = "/static/seeda-logo.webp"
SEEDA_LOGO_CANDIDATES = (
    BASE_DIR / "logo.png",
    BASE_DIR / "logo.webp",
    STATIC_DIR / "seeda-logo.webp",
)

def _seeda_logo_path():
    for candidate in SEEDA_LOGO_CANDIDATES:
        try:
            if candidate.is_file():
                return candidate
        except Exception:
            pass
    return None

AIVI_IMAGE_PATH = STATIC_DIR / "aivi_bh.png"
SOKO_IMAGE_PATH = STATIC_DIR / "soko_bh.png"
TALABAT_MART_IMAGE_PATH = STATIC_DIR / "talabat_mart_bh.png"
FLORMAR_IMAGE_PATH = STATIC_DIR / "flormar_bh.png"
NINJA_IMAGE_PATH = STATIC_DIR / "ninja_bh.png"
ASQ_IMAGE_PATH = STATIC_DIR / "asq_bh.png"
ALMAJED_IMAGE_PATH = STATIC_DIR / "almajed4oud_bh.png"
BBW_IMAGE_PATH = STATIC_DIR / "bbw_bh.png"
MINISO_IMAGE_PATH = STATIC_DIR / "miniso_bh.png"

AFFILIATE_PARAM = "utm_source"
AFFILIATE_CODE = ""
TELEGRAM_CHANNEL_URL = "https://t.me/+FN5Lg1E3z0MyYWY0"

BAHRAIN_AREAS = [
    "المنامة",
    "المحرق",
    "الرفاع",
    "مدينة حمد",
    "مدينة عيسى",
    "السيف",
    "الجفير",
    "العدلية",
    "سترة",
    "البديع",
    "سار",
    "الجنبية",
    "توبلي",
    "سند",
    "جدحفص",
    "الحد",
    "قلالي",
    "عراد",
    "البسيتين",
    "أم الحصم",
    "الزلاق",
    "عوالي",
    "درة البحرين",
    "ديار المحرق",
    "أمواج",
    "مناطق أخرى في البحرين",
]

USED_CATEGORIES = [
    "موبايلات وتابلت",
    "لابتوبات وكمبيوتر",
    "ألعاب وبلايستيشن",
    "ساعات ذكية وإكسسوارات",
    "أجهزة منزلية وكهربائية",
    "كاميرات وتصوير",
    "صوتيات وسماعات",
    "إكسسوارات سيارات",
    "أثاث وديكور",
    "رياضة وهوايات",
    "أخرى",
]

USED_CONDITIONS = {
    "like_new": "كسر زيرو / شبه جديد",
    "excellent": "نظيف جداً (ممتاز)",
    "good": "مستعمل — بحالة جيدة",
    "fair": "مقبول / يحتاج صيانة بسيطة",
}

ALLOWED_PROXY_HOSTS = {
    "cdn.microless.com",
    "bahrain.microless.com",
    "www.bahrain.microless.com",
    "bahrain.alershadonline.com",
    "www.bahrain.alershadonline.com",
    "bh.alnasser.net",
    "www.bh.alnasser.net",
    "randbfashion.com",
    "www.randbfashion.com",
    "cdn.shopify.com",
    "albayanperfumes.com",
    "www.albayanperfumes.com",
    "advancedpcbahrain.com",
    "www.advancedpcbahrain.com",
    "gcc.luluhypermarket.com",
    "www.gcc.luluhypermarket.com",
    "bf1af2.akinoncloudcdn.com",
    "ramezshopping.com",
    "www.ramezshopping.com",
    "hypermax.com.bh",
    "www.hypermax.com.bh",
    "cdn.mafrservices.com",
    "mafrservices.com",
    "cdnprod.mafretailproxy.com",
    "mafretailproxy.com",
    "deliveryxadok.s3.us-east-2.amazonaws.com",
    "s3.us-east-2.amazonaws.com",
    "ansargallery.bh",
    "www.ansargallery.bh",
    "media.ansargallery.bh",
    "baraka-sports.com",
    "www.baraka-sports.com",
    "namshi.com",
    "www.namshi.com",
    "nooncdn.com",
    "aivi.com",
    "www.aivi.com",
    "ar-bh.aivi.com",
    "en-bh.aivi.com",
    "sokostore.com",
    "www.sokostore.com",
    "talabat.com",
    "www.talabat.com",
    "talabat.dhmedia.io",
    "flormarbh.com",
    "www.flormarbh.com",
    "ananinja.com",
    "www.ananinja.com",
    "img.ananinja.com",
    "abdulsamadalqurashi.com",
    "www.abdulsamadalqurashi.com",
    "bh.abdulsamadalqurashi.com",
    "bh.almajed4oud.com",
    "almajed4oud.com",
    "www.almajed4oud.com",
    "cdn.salla.sa",
    "media.salla.sa",
    "bathandbodyworks.com.bh",
    "www.bathandbodyworks.com.bh",
    "media.alshaya.com",
    "miniso-bh.com",
    "www.miniso-bh.com",
}

STORE_META = {
    "noon_bh": {"label": "نون البحرين", "badge": "noon", "decimals": 2, "logo": "/static/noon_bh.png", "accent": "#FACC15", "text_dark": True},
    "namshi_bh": {"label": "نمشي البحرين", "badge": "Namshi", "decimals": 2, "logo": "/static/namshi_bh.png", "accent": "#111827", "text_dark": False},
    "extra_bh": {"label": "إكسترا البحرين", "badge": "eXtra", "decimals": 3, "logo": "/static/extra_bh.png", "accent": "#1D4ED8", "text_dark": False},
    "microless_bh": {"label": "ميكروليس البحرين", "badge": "Microless", "decimals": 3, "logo": "/static/microless_bh.png", "accent": "#EA580C", "text_dark": False},
    "alershad_bh": {"label": "الإرشاد البحرين", "badge": "AlErshad", "decimals": 3, "logo": "/static/alershad_bh.png", "accent": "#92400E", "text_dark": False},
    "alnasser_bh": {"label": "النصر البحرين", "badge": "AlNasser", "decimals": 3, "logo": "/static/alnasser_bh.png", "accent": "#B91C1C", "text_dark": False},
    "randb_bh": {"label": "آر أند بي البحرين", "badge": "R&B", "decimals": 3, "logo": "/static/randb_bh.png", "accent": "#111827", "text_dark": False},
    "max_bh": {"label": "ماكس البحرين", "badge": "MAX", "decimals": 3, "logo": "/static/max_bh.png", "accent": "#DC2626", "text_dark": False},
    "splash_bh": {"label": "سبلاش البحرين", "badge": "Splash", "decimals": 3, "logo": "/static/splash_bh.png", "accent": "#E11D48", "text_dark": False},
    "ramez_bh": {"label": "رامز البحرين", "badge": "Ramez", "decimals": 3, "logo": "/static/ramez_bh.png", "accent": "#B91C1C", "text_dark": False},
    "hypermax_bh": {"label": "هايبرماكس البحرين", "badge": "HyperMax", "decimals": 3, "logo": "/static/hypermax_bh.png", "accent": "#DC2626", "text_dark": False},
    "zain_bh": {"label": "زين البحرين", "badge": "zain", "decimals": 3, "logo": "/static/zain_bh.png", "accent": "#7E22CE", "text_dark": False},
    "stc_bh": {"label": "stc البحرين", "badge": "stc", "decimals": 3, "logo": "/static/stc_bh.png", "accent": "#4F008C", "text_dark": False},
    "batelco_bh": {"label": "باتلكو البحرين", "badge": "Batelco", "decimals": 3, "logo": "/static/batelco_bh.png", "accent": "#E11D48", "text_dark": False},
    "virgin_bh": {"label": "فيرجن ميجاستور البحرين", "badge": "Virgin", "decimals": 2, "logo": "/static/virgin_bh.png", "accent": "#B91C1C", "text_dark": False},
    "jarir_bh": {"label": "مكتبة جرير البحرين", "badge": "جرير", "decimals": 2, "logo": "/static/jarir_bh.png", "accent": "#DC2626", "text_dark": False},
    "sharafdg_bh": {"label": "شرف DG البحرين", "badge": "SDG", "decimals": 3, "logo": "/static/sharafdg_bh.png", "accent": "#D97706", "text_dark": False},
    "sharaf_bh": {"label": "شرف DG البحرين", "badge": "SDG", "decimals": 3, "logo": "/static/sharafdg_bh.png", "accent": "#D97706", "text_dark": False},
    "ourshopee_bh": {"label": "أور شوبي البحرين", "badge": "OurShopee", "decimals": 2, "logo": "/static/ourshopee_bh.png", "accent": "#6D28D9", "text_dark": False},
    "advancedpc_bh": {"label": "أدفانسد بي سي البحرين", "badge": "AdvPC", "decimals": 3, "logo": "/static/advancedpc_bh.png", "accent": "#1E40AF", "text_dark": False},
    "lulu_bh": {"label": "لولو هايبرماركت البحرين", "badge": "LuLu", "decimals": 3, "logo": "/static/lulu_bh.png", "accent": "#15803D", "text_dark": False},
    "ansar_bh": {"label": "أنصار جاليري البحرين", "badge": "Ansar", "decimals": 3, "logo": "/static/ansar_bh.png", "accent": "#DB2777", "text_dark": False},
    "baraka_bh": {"label": "البركة للرياضة البحرين", "badge": "Baraka", "decimals": 3, "logo": "/static/albaraka_bh.png", "accent": "#0F766E", "text_dark": False},
    "albayan_bh": {"label": "البيان البحرين", "badge": "AlBayan", "decimals": 3, "logo": "/static/Albayan_bh.png", "accent": "#991B1B", "text_dark": False},
    "ishop_bh": {"label": "آي شوب البحرين", "badge": "iShop", "decimals": 3, "logo": "/static/ishop_bh.png", "accent": "#0F172A", "text_dark": False},
    "aivi_bh": {"label": "أيفي البحرين", "badge": "AIVI", "decimals": 3, "logo": "/static/aivi_bh.png", "accent": "#111827", "text_dark": False},
    "soko_bh": {"label": "سوكو البحرين", "badge": "SOKO", "decimals": 3, "logo": "/static/soko_bh.png", "accent": "#2563EB", "text_dark": False},
    "talabat_mart_bh": {"label": "طلبات مارت البحرين", "badge": "Mart", "decimals": 3, "logo": "/static/talabat_mart_bh.png", "accent": "#FF5A00", "text_dark": False},
    "flormar_bh": {"label": "فلورمار البحرين", "badge": "Flormar", "decimals": 3, "logo": "/static/flormar_bh.png", "accent": "#E11D48", "text_dark": False},
    "ninja_bh": {"label": "نينجا البحرين", "badge": "Ninja", "decimals": 3, "logo": "/static/ninja_bh.png", "accent": "#7C3AED", "text_dark": False},
    "asq_bh": {"label": "عبد الصمد القرشي البحرين", "badge": "ASQ", "decimals": 3, "logo": "/static/asq_bh.png", "accent": "#78350F", "text_dark": False},
    "almajed4oud_bh": {"label": "الماجد للعود البحرين", "badge": "Almajed", "decimals": 3, "logo": "/static/almajed4oud_bh.png", "accent": "#7C2D12", "text_dark": False},
    "bbw_bh": {"label": "باث آند بودي وركس البحرين", "badge": "BBW", "decimals": 3, "logo": "/static/bbw_bh.png", "accent": "#1D4ED8", "text_dark": False},
    "miniso_bh": {"label": "مينيسو البحرين", "badge": "MINISO", "decimals": 3, "logo": "/static/miniso_bh.png", "accent": "#E11D2E", "text_dark": False},
}

_SUMMARY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_SUMMARY_CACHE_TTL = 45.0


def _invalidate_summary_cache() -> None:
    _SUMMARY_CACHE.clear()


def _create_png_bytes(width: int = 128, height: int = 128, bg_rgb: tuple[int, int, int] = (17, 24, 39), accent_rgb: tuple[int, int, int] = (255, 42, 68)) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    raw_rows = bytearray()
    cx, cy = width / 2.0, height / 2.0
    max_r = min(width, height) * 0.34
    for y in range(height):
        raw_rows.append(0)
        for x in range(width):
            dx = x - cx
            dy = y - cy
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= max_r:
                r, g, b = accent_rgb
            else:
                r, g, b = bg_rgb
            raw_rows.extend((r, g, b))

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _ensure_store_placeholder_img(path: Path, bg_rgb: tuple[int, int, int], accent_rgb: tuple[int, int, int]) -> None:
    try:
        if path.exists() and path.stat().st_size > 100:
            return
        path.write_bytes(_create_png_bytes(128, 128, bg_rgb, accent_rgb))
    except Exception:
        pass


def ensure_aivi_bh_image() -> None:
    _ensure_store_placeholder_img(AIVI_IMAGE_PATH, (17, 24, 39), (225, 29, 72))


def ensure_soko_bh_image() -> None:
    _ensure_store_placeholder_img(SOKO_IMAGE_PATH, (15, 23, 42), (56, 189, 248))


def ensure_talabat_mart_bh_image() -> None:
    _ensure_store_placeholder_img(TALABAT_MART_IMAGE_PATH, (24, 24, 27), (255, 90, 0))


def ensure_flormar_bh_image() -> None:
    _ensure_store_placeholder_img(FLORMAR_IMAGE_PATH, (31, 16, 26), (225, 29, 72))


def ensure_ninja_bh_image() -> None:
    _ensure_store_placeholder_img(NINJA_IMAGE_PATH, (18, 16, 36), (124, 58, 237))


def ensure_asq_bh_image() -> None:
    _ensure_store_placeholder_img(ASQ_IMAGE_PATH, (38, 22, 12), (217, 119, 6))


def ensure_almajed4oud_bh_image() -> None:
    _ensure_store_placeholder_img(ALMAJED_IMAGE_PATH, (42, 18, 10), (180, 83, 9))


def ensure_bbw_bh_image() -> None:
    _ensure_store_placeholder_img(BBW_IMAGE_PATH, (29, 78, 216), (255, 255, 255))


def ensure_miniso_bh_image() -> None:
    _ensure_store_placeholder_img(MINISO_IMAGE_PATH, (225, 29, 46), (255, 255, 255))


def _sql(conn: Any, query: str) -> str:
    if getattr(conn, "kind", "") == "pg" or is_pg():
        return query.replace("?", "%s")
    return query


def _row_to_dict(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    try:
        return dict(row)
    except Exception:
        return {}


# ==============================================================================
# TARGET WATCHER, TELEGRAM & EMAIL NOTIFICATION CONFIG
# ==============================================================================
MAX_TARGET_PRODUCTS_PER_USER = 10
PRICE_CHECK_INTERVAL_SECONDS = int(os.environ.get("PRICE_CHECK_INTERVAL_SECONDS", "1800"))

TARGET_BOT_TOKEN = os.environ.get("TARGET_WATCHER_BOT_TOKEN", "").strip()
TARGET_BOT_USERNAME = (os.environ.get("TARGET_WATCHER_BOT_USERNAME", "").strip().lstrip("@") or "seeda_bot_bot")
# Admin alerts only; never a fallback for customers' private alerts.
DEFAULT_TELEGRAM_CHAT_ID = os.environ.get("TARGET_WATCHER_DEFAULT_CHAT_ID", "").strip()
TG_WEBHOOK_SECRET = os.environ.get("TARGET_WATCHER_WEBHOOK_SECRET", "").strip()
TELEGRAM_LINK_SIGNING_KEY = (
    os.environ.get("TARGET_WATCHER_LINK_SIGNING_KEY", "").strip()
    or os.environ.get("SECRET_KEY", "").strip()
)
_BOT_USERNAME_CACHE: Optional[str] = TARGET_BOT_USERNAME or None
_TG_POLL_OFFSET = 0
_TG_LAST_POLL_WARNING = 0.0
_TG_LAST_POLL_OK = 0.0
_TG_CONNECTION_STATE = "waiting"
_TG_BOT_VERIFIED_AT = 0.0
_TG_POLL_LOCK = threading.Lock()
_MONITOR_LOCK = threading.Lock()


def get_telegram_bot_username() -> str:
    global _BOT_USERNAME_CACHE
    if _BOT_USERNAME_CACHE:
        return _BOT_USERNAME_CACHE
    if TARGET_BOT_TOKEN:
        try:
            resp = requests.get(f"https://api.telegram.org/bot{TARGET_BOT_TOKEN}/getMe", timeout=6)
            if resp.ok:
                _BOT_USERNAME_CACHE = str((resp.json().get("result") or {}).get("username") or "").strip().lstrip("@") or None
        except Exception:
            pass
    return _BOT_USERNAME_CACHE or ""


SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASS = os.environ.get("SMTP_PASS", "").strip()
SMTP_FROM = os.environ.get("SMTP_FROM", SMTP_USER or "noreply@seeda.bh").strip()
SMTP_USE_TLS = os.environ.get("SMTP_USE_TLS", "1").strip() not in {"0", "false", "no"}

_MONITOR_STOP_EVENT = threading.Event()
_MONITOR_THREAD: Optional[threading.Thread] = None
_TG_POLL_THREAD: Optional[threading.Thread] = None


def _detect_store_name_from_url(raw_url: str) -> str:
    host = (urlparse(raw_url).netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    host_map = {
        "noon.com": "نون",
        "extra.com": "إكسترا البحرين",
        "namshi.com": "نمشي البحرين",
        "iherb.com": "iHerb",
        "microless.com": "ميكروليس",
        "bahrain.microless.com": "ميكروليس البحرين",
        "bahrain.alershadonline.com": "الإرشاد البحرين",
        "bh.alnasser.net": "النصر البحرين",
        "randbfashion.com": "آر أند بي",
        "ramezshopping.com": "رامز",
        "hypermax.com.bh": "هايبرماكس البحرين",
        "gcc.luluhypermarket.com": "لولو هايبرماركت",
        "ansargallery.bh": "أنصار جاليري البحرين",
        "talabat.com": "طلبات",
        "jarir.com": "مكتبة جرير",
        "amazon.com": "أمازون",
        "amazon.ae": "أمازون الإمارات",
        "amazon.sa": "أمازون السعودية",
        "shein.com": "شي إن",
        "aliexpress.com": "علي إكسبريس",
    }
    if host in host_map:
        return host_map[host]
    for domain_k, label_v in host_map.items():
        if host.endswith("." + domain_k):
            return label_v
    return host or "متجر إلكتروني"


def _parse_price_number(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return round(f, 3) if 0.01 <= f <= 1_000_000 else None
    s = str(val).strip()
    arabic_map = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")
    s = s.translate(arabic_map)
    s = re.sub(r"[^\d.,]", "", s)
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        # A single/two-digit suffix is usually a decimal comma. A three-digit
        # suffix is treated as a thousands group (e.g. EGP 12,500).
        if len(parts[-1]) in (1, 2):
            s = "".join(parts[:-1]) + "." + parts[-1]
        else:
            s = "".join(parts)
    try:
        f = float(s)
        return round(f, 3) if 0.01 <= f <= 1_000_000 else None
    except Exception:
        return None


def _normalize_extracted_image_url(raw_img: Any, base_url: str) -> Optional[str]:
    if isinstance(raw_img, (list, tuple)):
        return next((u for x in raw_img if (u := _normalize_extracted_image_url(x, base_url))), None)
    if isinstance(raw_img, dict):
        return next((u for k in ("url", "contentUrl", "src", "@id", "imageUrl", "image_url", "large", "original", "full") if (u := _normalize_extracted_image_url(raw_img.get(k), base_url))), None)
    if not raw_img or not isinstance(raw_img, str) or not raw_img.strip():
        return None
    try:
        full = urljoin(base_url, html.unescape(raw_img).strip())
        p = urlparse(full)
        if p.scheme in {"http", "https"} and p.hostname and not p.username and not p.password:
            return full
    except ValueError:
        pass
    return None


def _extract_from_json_ld(html_text: str, base_url: str = "") -> tuple[Optional[str], Optional[float], Optional[str], Optional[str]]:
    products, others = [], []
    def scan_obj(obj: Any) -> None:
        if isinstance(obj, list):
            for item in obj:
                scan_obj(item)
        elif isinstance(obj, dict):
            types = obj.get("@type") or []
            if isinstance(types, str):
                types = [types]
            (products if any(str(t).lower().rsplit("/", 1)[-1] == "product" for t in types) else others).append(obj)
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    scan_obj(v)
    for m in re.finditer(r"<script\b[^>]*\btype\s*=\s*['\"]application/ld\+json['\"][^>]*>(.*?)</script>", html_text, re.S | re.I):
        try:
            try:
                parsed = json.loads(m.group(1).strip())
            except ValueError:
                parsed = json.loads(html.unescape(m.group(1)).strip())
            scan_obj(parsed)
        except (ValueError, RecursionError, TypeError):
            continue
    def fields(obj):
        name = obj.get("name")
        title = html.unescape(name.strip())[:180] if isinstance(name, str) and name.strip() else None
        image = _normalize_extracted_image_url(obj.get("image"), base_url)
        offers = obj.get("offers") or []
        if isinstance(offers, dict):
            offers = [offers]
        if not isinstance(offers, list):
            offers = []
        for off in offers:
            if isinstance(off, dict):
                price = _parse_price_number(off.get("price") or off.get("lowPrice") or off.get("highPrice"))
                if price is not None:
                    currency = str(off.get("priceCurrency") or "").strip().upper() or None
                    return title, price, currency, image
        return title, None, None, image
    candidates = [fields(x) for x in products or [o for o in others if o.get("offers")]]
    if not candidates:
        return None, None, None, None
    return next((x for x in candidates if x[1] is not None), candidates[0])



def _extract_product_fields_from_json_object(payload: Any, base_url: str = "") -> tuple[Optional[str], Optional[float], Optional[str], Optional[str]]:
    """Find the most product-like object inside a store's JSON response."""
    candidates: list[tuple[int, Optional[str], Optional[float], Optional[str], Optional[str]]] = []
    visited = 0

    title_keys = ("name", "productname", "producttitle", "displayname", "title", "label")
    image_keys = ("image", "images", "imageurl", "imageurls", "thumbnail", "mainimage", "primaryimage", "featuredimage", "picture")
    price_keys = ("saleprice", "currentprice", "sellingprice", "specialprice", "finalprice", "offerprice", "discountedprice", "price", "pricevalue", "amount", "lowprice")
    currency_keys = ("pricecurrency", "currency", "currencycode", "currency_code")
    product_id_keys = ("sku", "productid", "itemid", "catalogsku", "variantid")

    def normalized_map(node: dict[str, Any]) -> dict[str, Any]:
        return {re.sub(r"[^a-z0-9]", "", str(k).lower()): v for k, v in node.items()}

    def first_value(mapping: dict[str, Any], keys: tuple[str, ...]) -> Any:
        for key in keys:
            value = mapping.get(key)
            if value not in (None, "", [], {}):
                return value
        return None

    def as_text(value: Any) -> Optional[str]:
        if isinstance(value, str) and value.strip():
            return html.unescape(re.sub(r"\s+", " ", value)).strip()[:180]
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, dict):
            for key in ("value", "name", "label", "en", "ar"):
                if value.get(key) not in (None, ""):
                    result = as_text(value.get(key))
                    if result:
                        return result
        return None

    def get_price(value: Any) -> Optional[float]:
        if isinstance(value, dict):
            for key in ("amount", "value", "price", "current", "sale"):
                if value.get(key) not in (None, ""):
                    parsed_value = _parse_price_number(value.get(key))
                    if parsed_value is not None:
                        return parsed_value
            return None
        return _parse_price_number(value)

    def visit(node: Any, depth: int = 0) -> None:
        nonlocal visited
        if depth > 14 or visited > 12000:
            return
        if isinstance(node, list):
            for child in node[:500]:
                visit(child, depth + 1)
            return
        if not isinstance(node, dict):
            return

        visited += 1
        mapping = normalized_map(node)
        raw_title = first_value(mapping, title_keys)
        raw_image = first_value(mapping, image_keys)
        raw_price = first_value(mapping, price_keys)
        raw_currency = first_value(mapping, currency_keys)

        # Offers and pricing are commonly nested one level below the product.
        offers = first_value(mapping, ("offers", "offer", "pricing", "prices", "pricespecification"))
        offer_nodes = offers if isinstance(offers, list) else ([offers] if isinstance(offers, dict) else [])
        offer_price = None
        offer_currency = None
        for offer in offer_nodes:
            if isinstance(offer, dict):
                om = normalized_map(offer)
                offer_price = offer_price or get_price(first_value(om, price_keys))
                offer_currency = offer_currency or first_value(om, currency_keys)
        price = get_price(raw_price) or offer_price
        nested_currency = None
        if isinstance(raw_price, dict):
            nested_currency = (
                raw_price.get("currency")
                or raw_price.get("priceCurrency")
                or raw_price.get("currencyCode")
            )
        currency = as_text(raw_currency or offer_currency or nested_currency)
        if currency:
            currency = currency.upper()

        title = as_text(raw_title)
        image = _normalize_extracted_image_url(raw_image, base_url)
        node_type = as_text(mapping.get("type") or mapping.get("@type")) or ""
        has_product_id = any(mapping.get(k) not in (None, "") for k in product_id_keys)
        is_product = "product" in node_type.lower() or has_product_id
        score = (6 if is_product else 0) + (3 if title else 0) + (4 if price is not None else 0) + (3 if image else 0)
        if title or image or price is not None:
            candidates.append((score, title, price, currency, image))

        for child in list(node.values())[:500]:
            if isinstance(child, (dict, list)):
                visit(child, depth + 1)

    try:
        visit(payload)
    except (RecursionError, TypeError, ValueError):
        pass

    if not candidates:
        return None, None, None, None
    candidates.sort(key=lambda item: (item[0], bool(item[1]), bool(item[4]), item[2] is not None), reverse=True)
    _score, title, price, currency, image = candidates[0]
    return title, price, currency, image


def _extract_embedded_product_data(html_text: str, base_url: str = "") -> tuple[Optional[str], Optional[float], Optional[str], Optional[str]]:
    """Read common product JSON state blocks used by modern storefronts."""
    best: tuple[Optional[str], Optional[float], Optional[str], Optional[str]] = (None, None, None, None)
    best_score = -1
    decoder = json.JSONDecoder()

    for match in re.finditer(r"<script\b([^>]*)>(.*?)</script>", html_text or "", re.I | re.S):
        attrs = (match.group(1) or "").lower()
        raw = (match.group(2) or "").strip()
        if not raw or len(raw) > 2_500_000:
            continue
        markers = ("__next_data__", "__initial_state__", "__nuxt__", "__apollo_state__", "__product", "productname", "producttitle")
        if "application/json" not in attrs and not any(marker in attrs or marker in raw[:1200].lower() for marker in markers):
            continue

        payloads = []
        unescaped = html.unescape(raw)
        try:
            payloads.append(json.loads(unescaped))
        except Exception:
            # Also handle assignments such as window.__INITIAL_STATE__ = {...};
            for start_char in ("{", "["):
                start = unescaped.find(start_char)
                if start >= 0:
                    try:
                        payload, _end = decoder.raw_decode(unescaped[start:])
                        payloads.append(payload)
                        break
                    except Exception:
                        continue

        for payload in payloads:
            title, price, currency, image = _extract_product_fields_from_json_object(payload, base_url)
            score = (3 if title else 0) + (4 if price is not None else 0) + (3 if image else 0)
            if score > best_score:
                best = (title, price, currency, image)
                best_score = score

    return best


class _ProductMetaParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.text = {"h1": [], "title": []}
        self.images = []
        self.active = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta":
            for k in ("property", "name", "itemprop"):
                if a.get(k) and a.get("content"):
                    self.meta.setdefault(a[k].lower(), a["content"])
        elif tag != "meta" and a.get("itemprop") and (a.get("content") or a.get("href") or a.get("src")):
            for prop in str(a["itemprop"]).lower().split():
                self.meta.setdefault(prop, a.get("content") or a.get("href") or a.get("src"))
        elif tag == "link" and "image_src" in str(a.get("rel", "")).lower():
            self.meta.setdefault("image_src", a.get("href"))
        elif tag in {"img", "source"}:
            raw = (
                a.get("src") or a.get("data-src") or a.get("data-lazy-src")
                or a.get("data-original") or a.get("data-original-src")
                or a.get("data-image") or a.get("srcset") or a.get("data-srcset")
            )
            if raw:
                raw = str(raw).split(",")[0].strip().split()[0]
                self.images.append((raw, str(a.get("alt") or a.get("title") or ""), str(a.get("class") or "")))
        elif tag in self.text and not self.text[tag]:
            self.active = tag

    def handle_endtag(self, tag):
        if tag == self.active:
            self.active = None

    def handle_data(self, data):
        if self.active:
            self.text[self.active].append(data)


def _extract_meta_title_price_image(html_text: str, base_url: str = "") -> tuple[Optional[str], Optional[float], Optional[str], Optional[str]]:
    parser = _ProductMetaParser()
    try:
        parser.feed(html_text)
    except Exception:
        pass
    meta = parser.meta
    title = next(
        (
            re.sub(r"\s+", " ", str(t)).strip()[:180]
            for t in [meta.get(k) for k in ("og:title", "twitter:title", "title", "name")]
            + [" ".join(parser.text[k]) for k in ("h1", "title")]
            if t and len(str(t).strip()) >= 2
        ),
        None,
    )
    image = next(
        (
            v for k in ("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src", "image", "image_src", "thumbnail")
            if (v := _normalize_extracted_image_url(meta.get(k), base_url))
        ),
        None,
    )
    if not image:
        ranked_images = sorted(
            parser.images,
            key=lambda item: (
                30 if title and item[1] and (item[1].lower() in title.lower() or title.lower() in item[1].lower()) else 0
            ) + (20 if re.search(r"product|gallery|main|zoom", item[2], re.I) else 0)
              - (100 if re.search(r"logo|icon|banner|sprite|payment", item[1] + " " + item[2], re.I) else 0),
            reverse=True,
        )
        image = next(
            (v for raw, alt, cls in ranked_images
             if not re.search(r"logo|icon|banner|sprite|payment|placeholder", raw + " " + alt + " " + cls, re.I)
             and (re.search(r"product|gallery|main-image|zoom|pdp", cls, re.I)
                  or (title and alt and len(alt) >= 5 and (alt.lower() in title.lower() or title.lower() in alt.lower())))
             and (v := _normalize_extracted_image_url(raw, base_url))),
            None,
        )
    price = next((v for k in ("product:price:amount", "price", "twitter:data1", "price:amount") if (v := _parse_price_number(meta.get(k))) is not None), None)
    curr = str(meta.get("product:price:currency") or meta.get("pricecurrency") or meta.get("currency") or "").strip().upper() or None
    return title, price, curr, image


def _extract_dom_price_fallback(html_text: str) -> tuple[Optional[float], Optional[str]]:
    clean_html = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html_text, flags=re.DOTALL | re.IGNORECASE)
    clean_html = html.unescape(re.sub(r"<[^>]+>", " ", clean_html))
    for pattern, currency in _price_currency_patterns():
        match = re.search(pattern, clean_html, re.IGNORECASE)
        if match:
            price = _parse_price_number(match.group(1))
            if price is not None:
                return price, currency
    return None, None



def _public_product_addresses(url: str) -> list[str]:
    # Only public web endpoints; reject credentials, internal addresses and non-web ports.
    try:
        p = urlparse(url)
        if p.scheme not in {"http", "https"} or not p.hostname or p.username or p.password or p.port not in (None, 80, 443) or len(url) > 4096 or any(c in url for c in ("\r", "\n", "\\")):
            return []
        addresses = list(dict.fromkeys(a[4][0] for a in socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)))
        return addresses if addresses and all(ipaddress.ip_address(a).is_global for a in addresses) else []
    except (OSError, ValueError):
        return []


def _validate_public_product_url(url: str) -> bool:
    return bool(_public_product_addresses(url))


def _fetch_product_html(target: str, headers: dict[str, str]) -> tuple[str, str]:
    # Pin the vetted IP for each hop to prevent DNS rebinding. Keep TLS hostname verification.
    import urllib3
    for _ in range(6):
        addresses = _public_product_addresses(target)
        if not addresses:
            raise ValueError("رابط غير مسموح أو عنوان شبكة غير عام")
        p = urlparse(target)
        host = p.hostname.encode("idna").decode("ascii")
        port = p.port or (443 if p.scheme == "https" else 80)
        ip = next((a for a in addresses if ":" not in a), addresses[0])
        status, response_headers, content = None, {}, b""
        # Browser impersonation is optional; preserve the original curl_cffi support.
        # Skip it for literal IP/IPv6 hosts to avoid ambiguous CURLOPT_RESOLVE syntax.
        if ":" not in host and ":" not in ip:
            try:
                from curl_cffi import requests as c_req, CurlOpt
                with c_req.Session(trust_env=False, curl_options={CurlOpt.RESOLVE: [f"{host}:{port}:{ip}".encode()], CurlOpt.PROXY: b""}) as cs:
                    with cs.get(target, headers=headers, impersonate="chrome124", timeout=18, allow_redirects=False, stream=True) as cr:
                        status, response_headers = cr.status_code, dict(cr.headers)
                        if status == 200:
                            data = bytearray()
                            for chunk in cr.iter_content(65536):
                                data.extend(chunk)
                                if len(data) > 5_000_000:
                                    raise ValueError("حجم الصفحة أكبر من الحد المسموح")
                            content = bytes(data)
                        elif status not in (301, 302, 303, 307, 308):
                            status = None
            except ValueError:
                raise
            except Exception:
                status = None
        if status is None:
            # Direct connection to the vetted IP; original Host and SNI are preserved.
            host_header = f"[{host}]" if ":" in host else host
            if p.port and p.port != (443 if p.scheme == "https" else 80):
                host_header += f":{p.port}"
            kwargs = {"timeout": urllib3.Timeout(connect=6, read=12), "retries": False}
            pool = (urllib3.HTTPSConnectionPool(ip, port, server_hostname=host, assert_hostname=host, cert_reqs="CERT_REQUIRED", ca_certs=requests.certs.where(), **kwargs) if p.scheme == "https" else urllib3.HTTPConnectionPool(ip, port, **kwargs))
            try:
                resource = p.path or "/"
                if p.query:
                    resource += "?" + p.query
                resp = pool.urlopen("GET", resource, headers={**headers, "Host": host_header}, redirect=False, preload_content=False)
                try:
                    status, response_headers = resp.status, dict(resp.headers)
                    if status == 200:
                        data = bytearray()
                        for chunk in resp.stream(65536, decode_content=True):
                            data.extend(chunk)
                            if len(data) > 5_000_000:
                                raise ValueError("حجم الصفحة أكبر من الحد المسموح")
                        content = bytes(data)
                finally:
                    resp.close()
            finally:
                pool.close()
        hdr = {str(k).lower(): str(v) for k, v in response_headers.items()}
        if status in (301, 302, 303, 307, 308) and hdr.get("location"):
            target = urljoin(target, hdr["location"])
            continue
        if status != 200:
            raise ValueError(f"تعذر تحميل الصفحة (HTTP {status})")
        charset = re.search(r"charset=([\w-]+)", hdr.get("content-type", ""), re.I)
        try:
            return content.decode(charset.group(1) if charset else "utf-8", errors="replace"), target
        except LookupError:
            return content.decode("utf-8", errors="replace"), target
    raise ValueError("عدد كبير من التحويلات")



def _noon_market_from_url(parsed: Any) -> tuple[str, str, str, str, str, str]:
    """Return (locale_path, country_code, language, currency, slug, sku) for Noon URLs."""
    parts = [x for x in (parsed.path or "").split("/") if x]
    locale_path = parts[0].lower() if parts else "bahrain-ar"
    locale_match = re.fullmatch(r"(bahrain|uae|saudi|egypt|kuwait|oman|qatar)-(ar|en)", locale_path)
    if not locale_match:
        return "", "", "", "", "", ""

    country_name, language = locale_match.groups()
    country_map = {
        "bahrain": ("bh", "BHD"),
        "uae": ("ae", "AED"),
        "saudi": ("sa", "SAR"),
        "egypt": ("eg", "EGP"),
        "kuwait": ("kw", "KWD"),
        "oman": ("om", "OMR"),
        "qatar": ("qa", "QAR"),
    }
    country_code, currency = country_map[country_name]
    sku = ""
    slug = ""
    if len(parts) >= 4 and parts[-1].lower() == "p":
        sku = parts[-2]
        slug = parts[-3]
    if not re.fullmatch(r"[A-Za-z0-9]{8,32}", sku):
        sku = ""
    return locale_path, country_code, language, currency, slug, sku


def _extract_noon_product_fields(
    payload: Any,
    sku: str,
    offer_code: str,
    default_currency: str,
) -> Optional[dict[str, Any]]:
    """Normalize the public Noon product-detail JSON response."""
    def find_product(node: Any, depth: int = 0) -> Optional[dict[str, Any]]:
        if depth > 10:
            return None
        if isinstance(node, list):
            for child in node:
                found = find_product(child, depth + 1)
                if found:
                    return found
            return None
        if not isinstance(node, dict):
            return None

        product_keys = {
            "product_title", "image_urls", "variants", "sku",
            "product", "offers", "name", "title",
        }
        if any(k in node for k in ("product_title", "image_urls")) or (
            "variants" in node and ("sku" in node or "name" in node)
        ):
            return node

        # Prefer explicit response wrappers before recursively scanning the rest.
        for key in ("product", "data", "result", "payload"):
            if key in node:
                found = find_product(node.get(key), depth + 1)
                if found:
                    return found

        for value in node.values():
            if isinstance(value, (dict, list)):
                found = find_product(value, depth + 1)
                if found:
                    return found
        return None

    product = find_product(payload)
    if not product:
        return None

    raw_title = (
        product.get("product_title")
        or product.get("name")
        or product.get("title")
        or product.get("display_name")
    )
    title = html.unescape(str(raw_title).strip())[:180] if raw_title else ""

    raw_images = (
        product.get("image_urls")
        or product.get("images")
        or product.get("image_url")
        or product.get("image")
        or product.get("thumbnail")
    )
    image_url = _normalize_extracted_image_url(raw_images, "https://www.noon.com/") or ""

    variants = product.get("variants") or []
    if isinstance(variants, dict):
        variants = [variants]
    if not isinstance(variants, list):
        variants = []

    offers: list[dict[str, Any]] = []
    matching_offers: list[dict[str, Any]] = []
    for variant in variants:
        if not isinstance(variant, dict):
            continue
        variant_sku = str(variant.get("sku") or variant.get("catalog_sku") or "").strip()
        variant_offers = variant.get("offers") or []
        if isinstance(variant_offers, dict):
            variant_offers = [variant_offers]
        if not isinstance(variant_offers, list):
            continue
        for offer in variant_offers:
            if not isinstance(offer, dict):
                continue
            offers.append(offer)
            if offer_code and str(offer.get("offer_code") or "").strip() == offer_code:
                matching_offers.append(offer)
            elif sku and variant_sku and variant_sku.upper() == sku.upper():
                matching_offers.append(offer)

    # Some storefront responses place the Buy Box offer directly on the product.
    direct_offers = product.get("offers") or product.get("buying_options") or []
    if isinstance(direct_offers, dict):
        direct_offers = [direct_offers]
    if isinstance(direct_offers, list):
        offers.extend(x for x in direct_offers if isinstance(x, dict))

    chosen_offer = (
        next((x for x in matching_offers if x.get("is_buyable") is not False), None)
        or next((x for x in offers if x.get("is_buyable") is True), None)
        or next(iter(matching_offers), None)
        or next(iter(offers), None)
    )

    price = None
    currency = default_currency
    if chosen_offer:
        # Noon uses sale_price for the current selling price; price is the list/was price.
        price = _parse_price_number(chosen_offer.get("sale_price"))
        if price is None:
            price = _parse_price_number(chosen_offer.get("price"))
        currency = str(
            chosen_offer.get("currency")
            or chosen_offer.get("priceCurrency")
            or product.get("currency")
            or default_currency
        ).strip().upper()

    if price is None:
        price = _parse_price_number(product.get("sale_price"))
    if price is None:
        price = _parse_price_number(product.get("price"))

    if not title and not image_url and price is None:
        return None

    return {
        "product_title": title,
        "title_extracted": bool(title),
        "image_url": image_url,
        "price": price,
        "currency": currency or default_currency,
    }


def _fetch_noon_product_data(raw_url: str, parsed: Any) -> Optional[dict[str, Any]]:
    """
    Fetch Noon product details from its storefront JSON endpoint.
    Noon renders much of its product page client-side, so HTML meta tags alone
    are not a dependable source for title, image and live price.
    """
    locale_path, country_code, language, currency, slug, sku = _noon_market_from_url(parsed)
    if not sku:
        return None

    try:
        from curl_cffi import requests as c_req, CurlOpt

        # Pin the fixed Noon host to a public IP and keep one browser-like session
        # so the storefront warm-up cookies are reused by the JSON request.
        vetted_addresses = _public_product_addresses("https://www.noon.com/")
        if not vetted_addresses:
            logging.warning("Noon product lookup blocked: Noon host did not resolve to a public address")
            return None
        ip = next((address for address in vetted_addresses if ":" not in address), vetted_addresses[0])
        curl_options = {
            CurlOpt.RESOLVE: [f"www.noon.com:443:{ip}".encode()],
            CurlOpt.PROXY: b"",
        }

        with c_req.Session(trust_env=False, curl_options=curl_options) as session:
            browser_headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": f"{language}-{country_code},ar;q=0.9,en;q=0.8",
            }
            try:
                # Warm up the exact storefront page first; this seeds Noon/Akamai cookies.
                session.get(
                    raw_url,
                    headers=browser_headers,
                    impersonate="chrome124",
                    timeout=16,
                    allow_redirects=False,
                )
            except Exception as warm_exc:
                logging.info("Noon storefront warm-up did not complete: %s", type(warm_exc).__name__)

            api_headers = {
                "Accept": "application/json",
                "x-locale": f"{language}-{country_code}",
                "x-mp-country": country_code,
                "Referer": f"https://www.noon.com/{locale_path}/",
            }
            encoded_sku = quote(sku, safe="")
            encoded_slug = quote(slug, safe="-")
            api_urls = [
                f"https://www.noon.com/_vs/nc/mp-customer-catalog-api/api/v3/product/{encoded_sku}",
                f"https://www.noon.com/_vs/nc/mp-customer-catalog-api/api/v1/u/{encoded_sku}/p",
            ]
            if encoded_slug:
                api_urls.append(
                    f"https://www.noon.com/_vs/nc/mp-customer-catalog-api/api/v1/u/{encoded_slug}/{encoded_sku}/p"
                )

            offer_code = ""
            for key, value in parse_qsl(parsed.query, keep_blank_values=True):
                if key.lower() == "o":
                    offer_code = value.strip()
                    break

            for api_url in api_urls:
                try:
                    response = session.get(
                        api_url,
                        headers=api_headers,
                        impersonate="chrome124",
                        timeout=16,
                        allow_redirects=False,
                    )
                    if response.status_code != 200:
                        logging.info("Noon product endpoint returned HTTP %s", response.status_code)
                        continue
                    try:
                        payload = response.json()
                    except Exception:
                        continue
                    normalized = _extract_noon_product_fields(
                        payload,
                        sku=sku,
                        offer_code=offer_code,
                        default_currency=currency,
                    )
                    if normalized and (
                        normalized.get("product_title")
                        or normalized.get("image_url")
                        or normalized.get("price") is not None
                    ):
                        normalized["store_name"] = "نون البحرين" if country_code == "bh" else "نون"
                        normalized["source"] = "noon_catalog_api"
                        return normalized
                except Exception as api_exc:
                    logging.info("Noon product endpoint request failed: %s", type(api_exc).__name__)
                    continue
    except ImportError:
        logging.warning("curl_cffi is not installed; Noon JSON product lookup is unavailable")
    except Exception as exc:
        logging.warning("Noon product lookup failed: %s", type(exc).__name__)
    return None




def _price_currency_patterns() -> list[tuple[str, str]]:
    number = r"([0-9٠-٩]+(?:[.,٫٬][0-9٠-٩]+)*)"
    return [
        (r"(?:BHD|د\.ب|BD)\s*" + number, "BHD"),
        (number + r"\s*(?:BHD|د\.ب|BD)", "BHD"),
        (r"(?:SAR|ر\.س)\s*" + number, "SAR"),
        (number + r"\s*(?:SAR|ر\.س)", "SAR"),
        (r"(?:AED|د\.إ)\s*" + number, "AED"),
        (number + r"\s*(?:AED|د\.إ)", "AED"),
        (r"(?:KWD|د\.ك)\s*" + number, "KWD"),
        (number + r"\s*(?:KWD|د\.ك)", "KWD"),
        (r"(?:QAR|ر\.ق)\s*" + number, "QAR"),
        (number + r"\s*(?:QAR|ر\.ق)", "QAR"),
        (r"(?:OMR|ر\.ع)\s*" + number, "OMR"),
        (number + r"\s*(?:OMR|ر\.ع)", "OMR"),
        (r"(?:JOD|د\.أ)\s*" + number, "JOD"),
        (number + r"\s*(?:JOD|د\.أ)", "JOD"),
        (r"(?:EGP|ج\.م|\bLE\b)\s*" + number, "EGP"),
        (number + r"\s*(?:EGP|ج\.م|\bLE\b)", "EGP"),
        (r"(?:USD|US\$|\$)\s*" + number, "USD"),
        (number + r"\s*(?:USD|US\$|\$)", "USD"),
        (r"€\s*" + number, "EUR"),
        (number + r"\s*€", "EUR"),
        (r"(?:EUR)\s*" + number, "EUR"),
        (number + r"\s*(?:EUR)", "EUR"),
        (r"£\s*" + number, "GBP"),
        (number + r"\s*£", "GBP"),
        (r"(?:GBP)\s*" + number, "GBP"),
        (number + r"\s*(?:GBP)", "GBP"),
        (r"(?:INR|₹|Rs\.?)\s*" + number, "INR"),
        (number + r"\s*(?:INR|₹|Rs\.?)", "INR"),
        (r"(?:PKR|₨)\s*" + number, "PKR"),
        (number + r"\s*(?:PKR|₨)", "PKR"),
        (r"(?:TRY|₺)\s*" + number, "TRY"),
        (number + r"\s*(?:TRY|₺)", "TRY"),
        (r"(?:CAD)\s*" + number, "CAD"),
        (number + r"\s*(?:CAD)", "CAD"),
        (r"(?:AUD)\s*" + number, "AUD"),
        (number + r"\s*(?:AUD)", "AUD"),
    ]


def _extract_price_from_rendered_text(text_value: str) -> tuple[Optional[float], Optional[str]]:
    """Extract a currency-labelled price from visible product text."""
    text_value = html.unescape(str(text_value or "")).replace("\xa0", " ")
    for pattern, currency in _price_currency_patterns():
        match = re.search(pattern, text_value, re.IGNORECASE)
        if match:
            value = _parse_price_number(match.group(1))
            if value is not None:
                return value, currency
    return None, None


def _extra_locale_alternate_url(target: str) -> Optional[str]:
    """Return the other eXtra Bahrain locale for the same product URL."""
    try:
        parsed = urlsplit(target)
        path = parsed.path or ""
        if path.startswith("/ar-bh/"):
            path = "/en-bh/" + path[len("/ar-bh/"):]
        elif path.startswith("/en-bh/"):
            path = "/ar-bh/" + path[len("/en-bh/"):]
        else:
            return None
        return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))
    except Exception:
        return None


def _namshi_locale_alternate_url(target: str) -> Optional[str]:
    p = urlsplit(target)
    if p.path.startswith("/bahrain-ar/"):
        path = p.path.replace("/bahrain-ar/", "/bahrain-en/", 1)
    elif p.path.startswith("/bahrain-en/"):
        path = p.path.replace("/bahrain-en/", "/bahrain-ar/", 1)
    else:
        return None
    return urlunsplit((p.scheme, p.netloc, path, p.query, p.fragment))


_PLAYWRIGHT_UNAVAILABLE_UNTIL = 0.0

def _fetch_rendered_product_data(target: str, headers: dict[str, str]) -> dict[str, Any]:
    """
    Render a JavaScript storefront as a fallback.
    Every HTTP(S) browser request is checked against public DNS addresses to avoid SSRF.
    """
    global _PLAYWRIGHT_UNAVAILABLE_UNTIL
    if time.monotonic() < _PLAYWRIGHT_UNAVAILABLE_UNTIL:
        return {"render_error": "Chromium temporarily unavailable; check Render build logs"}
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        detail = f"{type(exc).__name__}: {str(exc)[:180]}"
        _PLAYWRIGHT_UNAVAILABLE_UNTIL = time.monotonic() + 300
        logging.warning("Playwright is unavailable for product rendering: %s", detail)
        return {"render_error": detail}

    browser = None
    try:
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
            )
            context = browser.new_context(
                user_agent=headers.get("User-Agent", "Mozilla/5.0"),
                locale="ar-BH",
                viewport={"width": 1440, "height": 1000},
                java_script_enabled=True,
                service_workers="block",
            )

            checked_origins: dict[tuple[str, str, int], bool] = {}
            json_responses: list[str] = []

            def guard_request(route):
                request_url = route.request.url
                try:
                    parsed_request = urlparse(request_url)
                    if parsed_request.scheme in {"data", "blob", "about"}:
                        route.continue_()
                        return
                    if parsed_request.scheme not in {"http", "https"} or not parsed_request.hostname:
                        route.abort()
                        return
                    origin_key = (
                        parsed_request.scheme,
                        parsed_request.hostname.lower(),
                        parsed_request.port or (443 if parsed_request.scheme == "https" else 80),
                    )
                    if origin_key not in checked_origins:
                        checked_origins[origin_key] = bool(_public_product_addresses(request_url))
                    if checked_origins[origin_key]:
                        route.continue_()
                    else:
                        route.abort()
                except Exception:
                    try:
                        route.abort()
                    except Exception:
                        pass

            context.route("**/*", guard_request)
            page = context.new_page()
            page.set_default_navigation_timeout(25000)
            page.set_default_timeout(10000)

            def capture_json_response(response):
                try:
                    request_type = response.request.resource_type
                    content_type = str(response.headers.get("content-type") or "").lower()
                    if request_type not in {"xhr", "fetch"} or "json" not in content_type:
                        return
                    body = response.text()
                    if body and len(body) <= 1_500_000 and len(json_responses) < 30:
                        json_responses.append(body)
                except Exception:
                    return

            page.on("response", capture_json_response)

            navigation_error = ""
            try:
                page.goto(target, wait_until="commit", timeout=25000)
            except Exception as nav_exc:
                navigation_error = f"{type(nav_exc).__name__}: {str(nav_exc)[:180]}"
                logging.warning("Rendered product navigation failed for %s: %s", urlparse(target).hostname or "", navigation_error)

            try:
                page.wait_for_load_state("domcontentloaded", timeout=12000)
            except Exception:
                pass
            try:
                page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass
            try:
                page.wait_for_function(
                    """() => {
                        const body = document.body?.innerText || '';
                        const currency = /BHD|د\\.ب|BD|SAR|ر\\.س|AED|د\\.إ|KWD|د\\.ك|QAR|ر\\.ق|OMR|ر\\.ع|EGP|ج\\.م|USD|EUR|GBP|\\$|€|£|₹|₺/i;
                        return !!document.querySelector('h1') &&
                            (currency.test(body) ||
                             !!document.querySelector('[itemprop="price"], [data-price], meta[property="product:price:amount"]'));
                    }""",
                    timeout=7000,
                )
            except Exception:
                pass
            page.wait_for_timeout(1800)

            dom_data = page.evaluate(
                """() => {
                    const visible = (el) => {
                        if (!el) return false;
                        const r = el.getBoundingClientRect();
                        const s = getComputedStyle(el);
                        return r.width > 0 && r.height > 0 &&
                            s.display !== 'none' && s.visibility !== 'hidden';
                    };
                    const meta = (selector) => {
                        const el = document.querySelector(selector);
                        return el ? (el.content || el.getAttribute('content') || '') : '';
                    };
                    const clean = (v) => String(v || '').replace(/\\s+/g, ' ').trim();
                    const currencyPattern = /BHD|د\\.ب|BD|SAR|ر\\.س|AED|د\\.إ|KWD|د\\.ك|QAR|ر\\.ق|OMR|ر\\.ع|EGP|ج\\.م|USD|EUR|GBP|\\$|€|£|₹|₺/i;
                    const h1 = document.querySelector('main h1') ||
                               document.querySelector('#storeContent h1') ||
                               document.querySelector('h1');
                    const title = clean(meta('meta[property="og:title"]') ||
                                        meta('meta[name="twitter:title"]') ||
                                        meta('meta[itemprop="name"]') ||
                                        h1?.innerText || document.title);
                    const skuMatch = location.pathname.match(/\\/p\\/([^/?#]+)/i);
                    const sku = skuMatch ? skuMatch[1] : '';

                    const productRoot = (() => {
                        let el = h1;
                        for (let i = 0; i < 5 && el; i++, el = el.parentElement) {
                            const t = el.innerText || '';
                            if (currencyPattern.test(t) && t.length < 7000) return el;
                        }
                        return document.querySelector('[itemtype*="Product"]') ||
                               document.querySelector('[data-product]') ||
                               document.querySelector('#storeContent') ||
                               document.querySelector('main') || document.body;
                    })();

                    const priceSelectors = [
                        'meta[property="product:price:amount"]',
                        'meta[itemprop="price"]',
                        '[itemprop="price"]',
                        '[data-price]',
                        '[data-testid*="price"]',
                        '[class*="current-price"]',
                        '[class*="price-current"]',
                        '[class*="product-price"]',
                        '[class*="priceValue"]',
                        '[class*="sale-price"]',
                        '[class*="price"]'
                    ];
                    let priceText = '';
                    for (const selector of priceSelectors) {
                        const nodes = Array.from(productRoot.querySelectorAll(selector));
                        for (const node of nodes) {
                            if (!visible(node) && !node.matches('meta')) continue;
                            const cls = String(node.className || '').toLowerCase();
                            if (/old|was|original|strike|saving|discount|installment/.test(cls)) continue;
                            const value = clean(node.getAttribute('content') ||
                                                node.getAttribute('data-price') ||
                                                node.innerText || node.textContent);
                            if (value && value.length < 100 &&
                                (currencyPattern.test(value) || /^\\d[\\d.,٫٬]*$/.test(value))) {
                                priceText = value;
                                break;
                            }
                        }
                        if (priceText) break;
                    }
                    if (!priceText) {
                        const body = clean(productRoot.innerText || document.body?.innerText || '');
                        const match = body.match(/(?:BHD|د\\.ب|BD|SAR|ر\\.س|AED|د\\.إ|KWD|د\\.ك|QAR|ر\\.ق|OMR|ر\\.ع|EGP|ج\\.م|USD|EUR|GBP|\\$|€|£|₹|₺)\\s*[0-9٠-٩][0-9٠-٩.,٫٬]*|[0-9٠-٩][0-9٠-٩.,٫٬]*\\s*(?:BHD|د\\.ب|BD|SAR|ر\\.س|AED|د\\.إ|KWD|د\\.ك|QAR|ر\\.ق|OMR|ر\\.ع|EGP|ج\\.م|USD|EUR|GBP|\\$|€|£|₹|₺)/i);
                        priceText = match ? match[0] : '';
                    }

                    const imageMeta = meta('meta[property="og:image:secure_url"]') ||
                                      meta('meta[property="og:image"]') ||
                                      meta('meta[name="twitter:image"]') ||
                                      meta('meta[itemprop="image"]');
                    const imgs = Array.from(document.querySelectorAll(
                        '[itemtype*="Product"] img, [data-product] img, #storeContent img, main img, [class*="product"] img, [class*="gallery"] img, img'
                    )).filter(visible).map((img) => {
                        const srcset = img.getAttribute('srcset') || img.getAttribute('data-srcset') || '';
                        const src = img.currentSrc || img.src || img.getAttribute('data-src') ||
                                    img.getAttribute('data-lazy-src') || img.getAttribute('data-original') ||
                                    img.getAttribute('data-original-src') ||
                                    (srcset ? srcset.split(',')[0].trim().split(/\\s+/)[0] : '');
                        const alt = clean(img.alt || img.title || '');
                        const cls = String(img.className || '').toLowerCase();
                        const width = img.naturalWidth || img.width || 0;
                        let score = 0;
                        if (sku && src.toLowerCase().includes(sku.toLowerCase())) score += 120;
                        if (alt && title && (title.toLowerCase().includes(alt.toLowerCase()) || alt.toLowerCase().includes(title.toLowerCase()))) score += 30;
                        if (/product|gallery|zoom|pdp|main-image/.test(cls)) score += 30;
                        if (width >= 250) score += 20;
                        if (/logo|icon|banner|sprite|placeholder|payment|store-badge/.test(src + ' ' + cls)) score -= 100;
                        if (!/^https?:|^\\//i.test(src)) score -= 20;
                        return {src, score, width};
                    }).filter(x => x.src && x.score > 0)
                      .sort((a, b) => b.score - a.score);
                    const image = imageMeta || (imgs[0] ? imgs[0].src : '');
                    const bodyText = clean(productRoot.innerText || document.body?.innerText || '');
                    const priceAndBody = priceText + ' ' + bodyText;
                    const currency = meta('meta[property="product:price:currency"]') ||
                                     meta('meta[itemprop="priceCurrency"]') ||
                                     (/BHD|د\\.ب|BD/i.test(priceAndBody) ? 'BHD' :
                                      /SAR|ر\\.س/i.test(priceAndBody) ? 'SAR' :
                                      /AED|د\\.إ/i.test(priceAndBody) ? 'AED' :
                                      /KWD|د\\.ك/i.test(priceAndBody) ? 'KWD' :
                                      /QAR|ر\\.ق/i.test(priceAndBody) ? 'QAR' :
                                      /OMR|ر\\.ع/i.test(priceAndBody) ? 'OMR' :
                                      /EGP|ج\\.م/i.test(priceAndBody) ? 'EGP' :
                                      /EUR|€/i.test(priceAndBody) ? 'EUR' :
                                      /GBP|£/i.test(priceAndBody) ? 'GBP' :
                                      /USD|\\$/i.test(priceAndBody) ? 'USD' : '');
                    return {title, image, priceText, bodyText, currency, html: document.documentElement.outerHTML};
                }"""
            )

            rendered_html = str(dom_data.get("html") or "")
            ld_title, ld_price, ld_curr, ld_image = _extract_from_json_ld(rendered_html, page.url)
            meta_title, meta_price, meta_curr, meta_image = _extract_meta_title_price_image(rendered_html, page.url)
            embedded_title, embedded_price, embedded_curr, embedded_image = _extract_embedded_product_data(rendered_html, page.url)
            dom_price, dom_curr = _extract_dom_price_fallback(rendered_html)
            text_price, text_curr = _extract_price_from_rendered_text(
                str(dom_data.get("priceText") or "") + " " + str(dom_data.get("bodyText") or "")
            )

            network_title = network_image = network_curr = None
            network_price = None
            for payload_text in json_responses:
                try:
                    payload = json.loads(payload_text)
                except Exception:
                    continue
                n_title, n_price, n_curr, n_image = _extract_product_fields_from_json_object(payload, page.url)
                if n_title and not network_title:
                    network_title = n_title
                if n_image and not network_image:
                    network_image = n_image
                if n_price is not None and network_price is None:
                    network_price = n_price
                    network_curr = n_curr

            title = (
                ld_title or embedded_title or meta_title or network_title
                or str(dom_data.get("title") or "").strip() or None
            )
            image = (
                ld_image or embedded_image or meta_image or network_image
                or _normalize_extracted_image_url(dom_data.get("image"), page.url) or ""
            )
            price = (
                ld_price if ld_price is not None else
                embedded_price if embedded_price is not None else
                meta_price if meta_price is not None else
                network_price if network_price is not None else
                text_price if text_price is not None else dom_price
            )
            currency = (
                ld_curr or embedded_curr or meta_curr or network_curr or text_curr
                or dom_curr or str(dom_data.get("currency") or "").upper() or None
            )
            return {
                "product_title": title,
                "title_extracted": bool(title),
                "image_url": image,
                "price": price,
                "currency": currency,
                "rendered": True,
                "source": "rendered_page",
                "final_url": page.url,
                "render_error": navigation_error or None,
            }
    except Exception as exc:
        detail = f"{type(exc).__name__}: {str(exc)[:220]}"
        if browser is None and ("Executable doesn't exist" in detail or "missing dependencies" in detail.lower() or "shared libraries" in detail.lower()):
            _PLAYWRIGHT_UNAVAILABLE_UNTIL = time.monotonic() + 300
        logging.warning("Rendered product fetch failed for %s: %s", urlparse(target).hostname or "", detail)
        return {"render_error": detail}
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass


def _fallback_product_title_from_url(target: str, store_name: str) -> str:
    try:
        parts = [unquote(x) for x in (urlparse(target).path or "").split("/") if x]
        while parts and (parts[-1].lower() in {"p", "dp", "product", "products", "item"}
                         or re.fullmatch(r"\d{5,}", parts[-1])
                         or (re.fullmatch(r"[A-Za-z0-9]{8,}", parts[-1]) and any(c.isdigit() for c in parts[-1]))):
            parts.pop()
        if len(parts) == 1 and re.fullmatch(r"(?:bahrain|uae|saudi)-(?:ar|en)|(?:ar|en)-bh|pr", parts[0], re.I):
            parts = []
        slug = parts[-1] if parts else ""
        slug = re.sub(r"[-_]+", " ", slug)
        slug = re.sub(r"\s+", " ", slug).strip()
        if slug and not re.fullmatch(r"\d+", slug):
            return slug[:180]
    except Exception:
        pass
    return f"منتج من {store_name or 'متجر إلكتروني'}"



def _infer_currency_from_url(target: str, host: str) -> str:
    lower_url = (target or "").lower()
    lower_host = (host or "").lower()
    path = (urlparse(target).path or "").lower()
    if lower_host.endswith(".bh") or lower_host == "bh.iherb.com" or "/ar-bh/" in path or "/en-bh/" in path or "bahrain" in lower_url:
        return "BHD"
    if ".eg" in lower_host or "/ar-eg/" in path or "egypt" in lower_url:
        return "EGP"
    if ".sa" in lower_host or "/ar-sa/" in path or "saudi" in lower_url:
        return "SAR"
    if ".ae" in lower_host or "/ar-ae/" in path or "uae" in lower_url:
        return "AED"
    if ".kw" in lower_host or "kuwait" in lower_url:
        return "KWD"
    if ".qa" in lower_host or "qatar" in lower_url:
        return "QAR"
    if ".om" in lower_host or "oman" in lower_url:
        return "OMR"
    if ".jo" in lower_host or "jordan" in lower_url:
        return "JOD"
    if lower_host.endswith(".uk") or "united-kingdom" in lower_url:
        return "GBP"
    if any(x in lower_host for x in (".de", ".fr", ".it", ".es", ".nl", ".be")):
        return "EUR"
    return "USD"


def _scrape_product_direct(raw_url: str) -> dict[str, Any]:
    target = (raw_url or "").strip()
    if target.startswith("//"):
        target = "https:" + target
    try:
        parsed = urlparse(target)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError()
    except ValueError:
        return {"ok": False, "error": "رابط غير صالح — يجب أن يبدأ بـ http:// أو https://"}

    store_name = _detect_store_name_from_url(target)
    host = (parsed.hostname or "").lower()
    is_noon = host == "noon.com" or host.endswith(".noon.com")
    is_extra = host == "extra.com" or host.endswith(".extra.com")
    if is_noon and "bahrain-" in (parsed.path or "").lower():
        store_name = "نون البحرين"
    elif is_extra and ("/ar-bh/" in (parsed.path or "").lower() or "/en-bh/" in (parsed.path or "").lower()):
        store_name = "إكسترا البحرين"

    noon_data = _fetch_noon_product_data(target, parsed) if is_noon else None
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language": "ar-BH,ar;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    html_text, final_url = "", target
    static_error = ""
    try:
        html_text, final_url = _fetch_product_html(target, headers)
    except (requests.RequestException, urllib3.exceptions.HTTPError, ValueError, OSError) as exc:
        static_error = f"{type(exc).__name__}: {str(exc)[:180]}"
        logging.warning("Static product fetch failed for %s: %s", host, static_error)

    ld_title = ld_price = ld_curr = ld_image = None
    meta_title = meta_price = meta_curr = meta_image = None
    embedded_title = embedded_price = embedded_curr = embedded_image = None
    dom_price = dom_curr = None
    if html_text:
        ld_title, ld_price, ld_curr, ld_image = _extract_from_json_ld(html_text, final_url)
        meta_title, meta_price, meta_curr, meta_image = _extract_meta_title_price_image(html_text, final_url)
        embedded_title, embedded_price, embedded_curr, embedded_image = _extract_embedded_product_data(html_text, final_url)
        dom_price, dom_curr = _extract_dom_price_fallback(html_text)

    title = (
        (noon_data or {}).get("product_title")
        or ld_title or embedded_title or meta_title
        or ""
    )
    image_url = (
        (noon_data or {}).get("image_url")
        or ld_image or embedded_image or meta_image
        or ""
    )
    price = (
        (noon_data or {}).get("price")
        if (noon_data or {}).get("price") is not None
        else ld_price if ld_price is not None
        else embedded_price if embedded_price is not None
        else meta_price if meta_price is not None
        else dom_price
    )
    currency = (
        (noon_data or {}).get("currency")
        or ld_curr or embedded_curr or meta_curr or dom_curr
        or _infer_currency_from_url(target, host)
    )
    title_extracted = bool(
        (noon_data or {}).get("title_extracted")
        or (noon_data or {}).get("product_title")
        or ld_title or embedded_title or meta_title
    )
    source = (
        (noon_data or {}).get("source")
        or ("json_ld" if ld_title or ld_price or ld_image else "")
        or ("embedded_json" if embedded_title or embedded_price is not None or embedded_image else "")
        or ("html_meta" if meta_title or meta_price is not None or meta_image else "")
    )

    needs_render = not (title_extracted and image_url and price is not None)
    render_error = ""
    if needs_render:
        rendered = _fetch_rendered_product_data(target, headers)
        if (is_extra or host == "namshi.com" or host.endswith(".namshi.com")) and not (
            rendered.get("product_title") and rendered.get("image_url") and rendered.get("price") is not None
        ):
            alternate = _extra_locale_alternate_url(target) if is_extra else _namshi_locale_alternate_url(target)
            if alternate:
                alternate_rendered = _fetch_rendered_product_data(alternate, headers)
                for key in ("product_title", "image_url", "price", "currency", "title_extracted", "final_url", "source"):
                    if not rendered.get(key) and alternate_rendered.get(key):
                        rendered[key] = alternate_rendered[key]
                if not rendered.get("render_error") and alternate_rendered.get("render_error"):
                    rendered["render_error"] = alternate_rendered["render_error"]

        title = rendered.get("product_title") or title
        image_url = rendered.get("image_url") or image_url
        if rendered.get("price") is not None:
            price = rendered["price"]
        currency = rendered.get("currency") or currency
        title_extracted = bool(rendered.get("title_extracted") or title_extracted)
        render_error = str(rendered.get("render_error") or "")
        if rendered.get("final_url"):
            final_url = str(rendered["final_url"])
        if rendered.get("source"):
            source = str(rendered["source"])

    fallback_title = _fallback_product_title_from_url(target, store_name)
    result = {
        "ok": price is not None,
        "store_name": store_name,
        "product_title": str(title or fallback_title).strip()[:180],
        "title_extracted": bool(title_extracted),
        "image_url": str(image_url or "").strip(),
        "currency": str(currency or "USD").upper(),
        "source": source or ("html_fallback" if html_text else "url_fallback"),
        "final_url": final_url,
    }
    if price is None:
        result["error"] = (
            "تم حفظ رابط المنتج، لكن السعر لم يظهر بعد. سيعيد النظام المحاولة تلقائياً."
            if title_extracted or image_url
            else "لم نتمكن من قراءة بيانات الصفحة حالياً. سيُحفظ الرابط وتستمر محاولات الفحص تلقائياً."
        )
        if render_error:
            result["render_error"] = render_error
        if static_error:
            result["static_error"] = static_error
    else:
        result["price"] = round(float(price), 3)
    return result




# Catalog fallback: products already collected by Seeda can supply an exact,
# timestamped Bahrain-market observation, never an approximate title match.
_CATALOG_FRESH_SECONDS = 7200
_TRACKING_QUERY_KEYS = {"gclid", "fbclid", "msclkid", "yclid"}


def _catalog_url_identity(raw_url: str):
    try:
        p = urlsplit(raw_url)
        if p.scheme not in {"http", "https"} or not p.hostname or p.username or p.password:
            return None
        host = p.hostname.lower().removeprefix("www.")
        if p.port not in (None, 80, 443):
            return None
        path = p.path.rstrip("/") or "/"
        query = tuple(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                             if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_QUERY_KEYS))
        parts = [x for x in path.split("/") if x]
        # Match the store's product ID across language versions, not across markets.
        if host == "extra.com" and parts and parts[0] in {"ar-bh", "en-bh"}:
            if len(parts) >= 3 and parts[-2] == "p" and re.fullmatch(r"\d{6,}", parts[-1]):
                return (host, "bh-product", parts[-1], query)
        if host == "namshi.com" and parts and parts[0] in {"bahrain-ar", "bahrain-en"}:
            ids = [x for x in parts[1:] if re.fullmatch(r"[A-Za-z0-9]{12,32}", x) and any(c.isdigit() for c in x)]
            if len(ids) == 1:
                return (host, "bh-product", ids[0].upper(), query)
        return (host, "path", path, query)
    except (ValueError, TypeError):
        return None


def _catalog_product_observation(raw_url: str, min_observed_at: float = 0) -> dict[str, Any]:
    key = _catalog_url_identity(raw_url)
    if not key:
        return {}
    host, kind, ident, _query = key
    # Only a bounded set of candidate URLs; confirm the full identity in Python.
    # Escape LIKE wildcards in user-controlled strings.
    def esc(value):
        return value.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    patterns = []
    for scheme in ("https://", "http://"):
        for prefix in ("", "www."):
            origin = esc(scheme + prefix + host)
            if kind == "bh-product":
                patterns.append(origin + "/%" + esc(ident.lower()) + "%")
            else:
                patterns.append(origin + esc(ident.lower()) + "%")
    conn = None
    try:
        conn = get_db()
        cur = conn.cursor()
        where = " OR ".join("LOWER(product_url) LIKE ? ESCAPE '!'" for _ in patterns)
        cur.execute(_sql(conn, "SELECT sku, store, name, image_url, product_url, current_price, updated_at, in_stock FROM products WHERE (" + where + ") ORDER BY updated_at DESC LIMIT 100"), patterns)
        matches = []
        for row in cur.fetchall():
            item = _row_to_dict(row)
            if _catalog_url_identity(str(item.get("product_url") or "")) != key:
                continue
            # The existing catalog is denominated in BHD; don't use other markets.
            if not str(item.get("store") or "").endswith("_bh"):
                continue
            matches.append(item)
        if not matches:
            return {}
        # Avoid selecting a different catalog variant if multiple SKUs disagree.
        if len({str(x.get("sku")) for x in matches}) > 1:
            return {}
        item = matches[0]
        stamp = float(item.get("updated_at") or 0)
        age = time.time() - stamp
        price = _parse_price_number(item.get("current_price"))
        title = str(item.get("name") or "").strip()[:180]
        raw_image = str(item.get("image_url") or "").strip()
        image = (_normalize_extracted_image_url(raw_image, str(item.get("product_url") or raw_url)) or "") if raw_image.startswith(("https://", "http://", "//")) else ""
        fresh = (0 <= age <= _CATALOG_FRESH_SECONDS and stamp >= float(min_observed_at or 0)
                 and bool(item.get("in_stock")) and price is not None and bool(title))
        result = {"product_title": title, "title_extracted": bool(title), "image_url": image,
                  "currency": "BHD", "observed_at": stamp,
                  "store_name": STORE_META.get(str(item.get("store") or ""), {}).get("label") or _detect_store_name_from_url(raw_url)}
        if fresh:
            result.update(ok=True, price=price, source="seeda_catalog")
        return result
    except Exception:
        logging.exception("Catalog fallback failed for host=%s", host)
        return {}
    finally:
        if conn is not None:
            conn.close()


def scrape_product_from_url(raw_url: str, min_observed_at: float = 0) -> dict[str, Any]:
    # Keep the existing direct extractor for all stores. A catalog reading is
    # a separate, explicitly labelled observation when direct extraction fails.
    try:
        result = _scrape_product_direct(raw_url)
    except Exception as exc:
        logging.warning("Product extraction failed: %s", type(exc).__name__)
        result = {"ok": False, "error": "تعذّر قراءة بيانات المنتج مؤقتاً."}
    if result.get("ok") and result.get("price") is not None and result.get("title_extracted") and result.get("image_url"):
        return result
    catalog = _catalog_product_observation(raw_url, min_observed_at)
    if catalog.get("ok") and not (result.get("ok") and result.get("price") is not None):
        logging.info("Using exact catalog observation for host=%s", _catalog_url_identity(raw_url)[0])
        return catalog
    # A matching old catalog row may fill missing descriptive metadata, never price.
    if catalog:
        if not result.get("title_extracted") and catalog.get("product_title"):
            result["product_title"] = catalog["product_title"]
            result["title_extracted"] = True
        if not result.get("image_url") and catalog.get("image_url"):
            result["image_url"] = catalog["image_url"]
    return result


def send_target_telegram_alert(chat_id: str, message_html: str) -> bool:
    target_chat = (chat_id or "").strip()
    if not TARGET_BOT_TOKEN or not target_chat:
        return False
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{TARGET_BOT_TOKEN}/sendMessage",
            json={
                "chat_id": target_chat,
                "text": message_html,
                "parse_mode": "HTML",
                "disable_web_page_preview": False,
            },
            timeout=10,
        )
        return bool(resp.ok)
    except Exception:
        return False


def notify_admin_new_used_listing(listing_id: int, listing_data: dict[str, Any]) -> bool:
    if not DEFAULT_TELEGRAM_CHAT_ID:
        return False
    msg_html = (
        f"🆕 <b>إعلان مستعمل جديد بانتظار المراجعة (#{listing_id})</b>\n"
        f"• <b>العنوان:</b> {html.escape(str(listing_data.get('title') or ''))}\n"
        f"• <b>السعر:</b> {html.escape(str(listing_data.get('price') or ''))} BHD\n"
        f"• <b>القسم / المنطقة:</b> {html.escape(str(listing_data.get('category') or ''))} — {html.escape(str(listing_data.get('area') or ''))}\n"
        f"• <b>البائع:</b> {html.escape(str(listing_data.get('seller_name') or 'مستخدم'))}"
    )
    return send_target_telegram_alert(DEFAULT_TELEGRAM_CHAT_ID, msg_html)


def notify_channel_approved_used_listing(listing_id: int, listing_data: dict[str, Any]) -> bool:
    if not DEFAULT_TELEGRAM_CHAT_ID:
        return False
    msg_html = (
        f"♻️ <b>إعلان مستعمل معتمد في البحرين (#{listing_id})</b>\n"
        f"• <b>المنتج:</b> {html.escape(str(listing_data.get('title') or ''))}\n"
        f"• <b>السعر:</b> {html.escape(str(listing_data.get('price') or ''))} BHD\n"
        f"• <b>المنطقة:</b> {html.escape(str(listing_data.get('area') or ''))}"
    )
    return send_target_telegram_alert(DEFAULT_TELEGRAM_CHAT_ID, msg_html)


def send_favorite_email_alert(
    to_email: str,
    subject: str,
    body_text: str,
    body_html: str,
    fallback_tg_chat_id: Optional[str] = None,
) -> bool:
    email_addr = (to_email or "").strip()
    if email_addr and "@" in email_addr and SMTP_HOST and SMTP_USER and SMTP_PASS:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = SMTP_FROM
            msg["To"] = email_addr
            msg.attach(MIMEText(body_text, "plain", "utf-8"))
            msg.attach(MIMEText(body_html, "html", "utf-8"))

            if SMTP_PORT == 465:
                with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=12) as server:
                    server.login(SMTP_USER, SMTP_PASS)
                    server.sendmail(SMTP_FROM, [email_addr], msg.as_string())
            else:
                with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=12) as server:
                    if SMTP_USE_TLS:
                        server.starttls()
                    server.login(SMTP_USER, SMTP_PASS)
                    server.sendmail(SMTP_FROM, [email_addr], msg.as_string())
            return True
        except Exception:
            pass

    if fallback_tg_chat_id:
        return send_target_telegram_alert(
            fallback_tg_chat_id,
            f"📧 <b>تنبيه المفضلة (إيميل):</b>\n{html.escape(body_text)}",
        )
    return False


def _should_notify_price_change(
    old_price: Optional[float],
    new_price: float,
    last_notified_price: Optional[float],
    notify_on: str,
) -> bool:
    if old_price is None or new_price <= 0:
        return False
    if abs(new_price - old_price) < 0.001:
        return False
    mode = (notify_on or "any_change").strip().lower()
    if mode == "drop_only":
        return new_price < old_price
    return True


def _get_linked_telegram_for_user(conn: Any, user_id: int) -> dict[str, Any]:
    cur = conn.cursor()
    cur.execute(_sql(conn, "SELECT * FROM user_telegram_links WHERE user_id = ?"), (int(user_id),))
    return _row_to_dict(cur.fetchone())


def _save_telegram_link(conn, uid, chat_id, username="", first_name=""):
    cur = conn.cursor()
    cur.execute(_sql(conn, """INSERT INTO user_telegram_links
        (user_id, telegram_chat_id, telegram_username, telegram_first_name, linked_at)
        VALUES (?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET
        telegram_chat_id=excluded.telegram_chat_id, telegram_username=excluded.telegram_username,
        telegram_first_name=excluded.telegram_first_name, linked_at=excluded.linked_at"""),
        (uid, chat_id, username, first_name, time.time()))
    cur.execute(_sql(conn, "UPDATE watched_targets SET telegram_chat_id = ? WHERE user_id = ?"), (chat_id, uid))
    cur.execute(_sql(conn, "DELETE FROM telegram_link_challenges WHERE user_id = ?"), (uid,))


def _create_telegram_link_payload(user_id: int, ttl_seconds: int = 1800) -> str:
    """Create a short-lived, signed Telegram deep-link payload without relying on a pending DB row."""
    uid = int(user_id)
    expires_at = int(time.time()) + max(300, min(int(ttl_seconds), 3600))
    nonce = secrets.token_urlsafe(6)  # 8 URL-safe characters
    signed_data = f"v1:{uid}:{expires_at}:{nonce}"
    signature = hmac.new(
        TELEGRAM_LINK_SIGNING_KEY.encode("utf-8"), signed_data.encode("utf-8"), hashlib.sha256
    ).hexdigest()[:24]
    return f"{uid}_{expires_at}_{nonce}_{signature}"


def _verify_telegram_link_payload(payload: str) -> tuple[Optional[dict[str, Any]], str]:
    match = re.fullmatch(r"(\d{1,12})_(\d{10})_([A-Za-z0-9_-]{8,12})_([a-f0-9]{24})", str(payload or ""))
    if not match or not TELEGRAM_LINK_SIGNING_KEY:
        return None, "invalid"
    uid = int(match.group(1))
    expires_at = int(match.group(2))
    nonce = match.group(3)
    supplied_signature = match.group(4)
    now = int(time.time())
    if expires_at <= now:
        return None, "expired"
    if expires_at > now + 3600:
        return None, "invalid"
    signed_data = f"v1:{uid}:{expires_at}:{nonce}"
    expected_signature = hmac.new(
        TELEGRAM_LINK_SIGNING_KEY.encode("utf-8"), signed_data.encode("utf-8"), hashlib.sha256
    ).hexdigest()[:24]
    if not hmac.compare_digest(supplied_signature, expected_signature):
        return None, "invalid"
    return {"user_id": uid, "expires_at": expires_at, "nonce": nonce}, ""


def _process_telegram_update(upd: dict[str, Any]) -> Optional[int]:
    msg = upd.get("message") or {}
    chat, sender = msg.get("chat") or {}, msg.get("from") or {}
    chat_id = str(chat.get("id") or "").strip()
    if chat.get("type") != "private" or not chat_id:
        return 0
    text = sf.telegram_message_text(msg)
    m = re.fullmatch(r"/(?:start|link)(?:@\w+)?\s+link_([A-Za-z0-9_-]{20,64})", text, re.I)
    if m:
        link_data, reason = _verify_telegram_link_payload(m.group(1))
        if not link_data:
            logging.getLogger("seeda.telegram").warning("Telegram deep-link rejected: %s", reason)
            if reason == "expired":
                reply = "انتهت مدة رابط الربط. ارجع لصفحة الاستهداف واضغط ربط تيليجرام للحصول على رابط جديد."
            else:
                reply = "رمز الربط غير صحيح. ارجع لصفحة الاستهداف واضغط ربط تيليجرام للحصول على رابط جديد."
            send_target_telegram_alert(chat_id, reply)
            return 0

        conn = get_db()
        try:
            cur = conn.cursor()
            now = time.time()
            # Used nonces are stored in the shared database, so the link remains one-time
            # even if the web process restarts or the polling thread moves between workers.
            cur.execute(_sql(conn, "DELETE FROM telegram_link_used_tokens WHERE expires_at < ?"), (now,))
            cur.execute(
                _sql(conn, """INSERT INTO telegram_link_used_tokens (nonce, user_id, used_at, expires_at)
                    VALUES (?, ?, ?, ?) ON CONFLICT(nonce) DO NOTHING"""),
                (link_data["nonce"], link_data["user_id"], now, float(link_data["expires_at"])),
            )
            if cur.rowcount != 1:
                conn.rollback()
                send_target_telegram_alert(chat_id, "تم استخدام رابط الربط من قبل. ارجع للموقع واطلب رابطاً جديداً إذا كنت تريد إعادة الربط.")
                return 0
            _save_telegram_link(
                conn,
                int(link_data["user_id"]),
                chat_id,
                str(sender.get("username") or ""),
                str(sender.get("first_name") or ""),
            )
            conn.commit()
            logging.getLogger("seeda.telegram").info(
                "Telegram account linked successfully for user_id=%s", int(link_data["user_id"])
            )
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            logging.getLogger("seeda.telegram").exception("Telegram account linking failed")
            send_target_telegram_alert(chat_id, "تعذر إكمال الربط بسبب مشكلة مؤقتة في قاعدة البيانات. سنعيد محاولة معالجة الطلب تلقائياً، ويمكنك إبقاء هذه المحادثة مفتوحة.")
            # None means a transient processing failure. The polling loop must NOT
            # advance Telegram's update offset, so Telegram can deliver this update again.
            return None
        finally:
            conn.close()
        send_target_telegram_alert(chat_id, "✅ <b>تم ربط حسابك في صيدة البحرين بنجاح!</b>\nستصلك تنبيهات الأسعار هنا مباشرة 🎯")
        return 1
    try:
        if sf.bot_command(chat_id, text):
            return 0
        if text or msg.get("caption"):
            send_target_telegram_alert(chat_id, "أرسل رابط المنتج الكامل أو /help. لإضافة رابط استخدم /add ثم الرابط.")
            return 0
    except Exception:
        logging.exception("Telegram command handling failed")
        return None
    if text.lower().startswith("/start"):
        send_target_telegram_alert(chat_id, "👋 أهلاً بك في بوت <b>صيدة البحرين</b>!\nلربط حسابك، افتح صفحة الاستهداف في الموقع واضغط زر ربط تيليجرام. إذا لم يتم الربط، انسخ أمر الربط الموجود في الموقع وأرسله هنا.")
    return 0


def sync_telegram_bot_links() -> int:
    global _TG_POLL_OFFSET, _TG_LAST_POLL_WARNING, _TG_LAST_POLL_OK, _TG_CONNECTION_STATE, _TG_BOT_VERIFIED_AT
    if os.getenv("SEEDA_TELEGRAM_POLL", "1") == "0":
        return 0
    if not TARGET_BOT_TOKEN:
        _TG_CONNECTION_STATE = "missing_token"
        return 0
    if TG_WEBHOOK_SECRET or not _TG_POLL_LOCK.acquire(blocking=False):
        return 0
    count = 0
    try:
        now = time.monotonic()
        if not _TG_BOT_VERIFIED_AT or now - _TG_BOT_VERIFIED_AT > 300:
            me = requests.get(f"https://api.telegram.org/bot{TARGET_BOT_TOKEN}/getMe", timeout=6)
            if not me.ok:
                _TG_CONNECTION_STATE = "invalid_token" if me.status_code in (401, 404) else "network_error"
                raise RuntimeError("bot identity check failed")
            actual = str((me.json().get("result") or {}).get("username") or "")
            if actual.lower() != get_telegram_bot_username().lower():
                _TG_CONNECTION_STATE = "wrong_bot"
                raise RuntimeError("bot username mismatch")
            _TG_BOT_VERIFIED_AT = now
        params = {"timeout": 1, "allowed_updates": json.dumps(["message"]), "offset": _TG_POLL_OFFSET}
        resp = requests.get(f"https://api.telegram.org/bot{TARGET_BOT_TOKEN}/getUpdates", params=params, timeout=6)
        if resp.ok:
            _TG_CONNECTION_STATE = "ok"
            _TG_LAST_POLL_OK = time.time()
            for upd in resp.json().get("result") or []:
                processed = _process_telegram_update(upd)
                if processed is None:
                    _TG_CONNECTION_STATE = "processing_error"
                    # Keep this update unacknowledged. The next poll retries it.
                    break
                count += processed
                _TG_POLL_OFFSET = max(_TG_POLL_OFFSET, int(upd.get("update_id") or 0) + 1)
        else:
            if resp.status_code == 409:
                try:
                    desc = str(resp.json().get("description") or "").lower()
                except Exception:
                    desc = ""
                _TG_CONNECTION_STATE = "webhook_conflict" if "webhook" in desc else "poll_conflict"
            elif resp.status_code in (401, 404):
                _TG_CONNECTION_STATE = "invalid_token"
                _TG_BOT_VERIFIED_AT = 0.0
            else:
                _TG_CONNECTION_STATE = "network_error"
            raise RuntimeError("poll request failed")
    except Exception as exc:
        if not isinstance(exc, RuntimeError):
            _TG_CONNECTION_STATE = "processing_error" if _TG_CONNECTION_STATE == "ok" else "network_error"
        if time.monotonic() - _TG_LAST_POLL_WARNING > 60 or not _TG_LAST_POLL_WARNING:
            _TG_LAST_POLL_WARNING = time.monotonic()
            logging.getLogger("seeda.telegram").warning("Telegram status: %s (%s)", _TG_CONNECTION_STATE, type(exc).__name__)
    finally:
        _TG_POLL_LOCK.release()
    return count


def _telegram_challenge(conn, uid, kind, token, chat_id, ttl):
    now = time.time()
    cur = conn.cursor()
    cur.execute(_sql(conn, """INSERT INTO telegram_link_challenges
        (user_id, kind, token, chat_id, created_at, expires_at, attempts)
        VALUES (?, ?, ?, ?, ?, ?, 0) ON CONFLICT(user_id, kind) DO UPDATE SET
        token=excluded.token, chat_id=excluded.chat_id, created_at=excluded.created_at,
        expires_at=excluded.expires_at, attempts=0"""), (uid, kind, token, chat_id, now, now + ttl))


def _manual_code_hash(uid, chat_id, code):
    return hmac.new(TARGET_BOT_TOKEN.encode(), f"{uid}:{chat_id}:{code}".encode(), hashlib.sha256).hexdigest()


def run_price_monitoring_cycle(user_id: Optional[int] = None) -> dict[str, int]:
    if not _MONITOR_LOCK.acquire(blocking=False):
        return {"targets_checked": 0, "target_alerts": 0, "favorites_checked": 0, "favorite_alerts": 0, "busy": 1}
    try:
        with sf.monitor_lock() as acquired:
            if not acquired:
                return {"targets_checked": 0, "target_alerts": 0, "favorites_checked": 0, "favorite_alerts": 0, "busy": 1}
            stats = _run_price_monitoring_cycle(user_id)
            stats["target_alerts"] += sf.deliver_pending(user_id)
            try:
                stats["web_push_sent"] = seeda_v5.deliver_push()
            except Exception:
                logging.warning("Web Push cycle failed")
            if user_id is None:
                sf.monitor_health(stats)
            return stats
    finally:
        _MONITOR_LOCK.release()


def _run_price_monitoring_cycle(user_id: Optional[int] = None) -> dict[str, int]:
    ensure_db_ready()
    sync_telegram_bot_links()
    conn = get_db()
    cur = conn.cursor()
    now = time.time()
    stats = {"targets_checked": 0, "target_alerts": 0, "favorites_checked": 0, "favorite_alerts": 0}

    try:
        cur.execute(_sql(conn, "SELECT watched_targets.*, (SELECT MAX(l.checked_at) FROM watched_price_logs l WHERE l.target_id = watched_targets.id AND l.source_kind = 'target') AS last_price_at FROM watched_targets WHERE COALESCE(is_active, 1) = 1" + (" AND user_id = ?" if user_id is not None else "") + " ORDER BY COALESCE(last_checked_at, 0) ASC LIMIT 120"), (user_id,) if user_id is not None else ())
        targets = [_row_to_dict(r) for r in cur.fetchall()]
    except Exception:
        targets = []

    cycle_cache = {}
    for t in targets:
        stats["targets_checked"] += 1
        t_id = int(t["id"])
        u_id = int(t["user_id"])
        url_str = str(t.get("product_url") or "")
        prev_price = float(t["current_price"]) if t.get("current_price") is not None else None
        last_notified = float(t["last_notified_price"]) if t.get("last_notified_price") is not None else None
        notify_on = str(t.get("notify_on") or "any_change")
        linked_tg = _get_linked_telegram_for_user(conn, u_id)
        chat_id = str(linked_tg.get("telegram_chat_id") or "")

        last_price_at = float(t.get("last_price_at") or 0)
        conn.commit()  # no long-running DB transaction during network I/O
        cache_key = (url_str, last_price_at)
        # Prefer a successful observation already fetched for this exact URL during this cycle.
        res = cycle_cache.get(cache_key) or cycle_cache.get((url_str, "fresh"))
        if res is None or (res.get("ok") and float(res.get("observed_at") or 0) <= last_price_at):
            res = dict(scrape_product_from_url(url_str, min_observed_at=last_price_at))
            if res.get("ok"):
                res.setdefault("observed_at", time.time())
                cycle_cache[(url_str, "fresh")] = res
            cycle_cache[cache_key] = res
        cur.execute(_sql(conn,"SELECT watched_targets.*, (SELECT MAX(l.checked_at) FROM watched_price_logs l WHERE l.target_id=watched_targets.id AND l.source_kind='target') AS last_price_at FROM watched_targets WHERE id=? AND user_id=?" + (" FOR UPDATE" if getattr(conn,"kind","")=="pg" else "")),(t_id,u_id))
        t = _row_to_dict(cur.fetchone())
        if not t or not t.get("is_active"):
            conn.commit()
            continue
        prev_price = float(t["current_price"]) if t.get("current_price") is not None else None
        last_notified = float(t["last_notified_price"]) if t.get("last_notified_price") is not None else None
        notify_on = str(t.get("notify_on") or "any_change")
        last_price_at = float(t.get("last_price_at") or 0)
        chat_id = str(_get_linked_telegram_for_user(conn,u_id).get("telegram_chat_id") or "")
        if not res.get("ok") or res.get("price") is None:
            try:
                refreshed_title = (
                    str(res.get("product_title") or "").strip()
                    if res.get("title_extracted") else ""
                )
                refreshed_image = str(res.get("image_url") or "").strip()
                if prev_price is not None:
                    refreshed_title = "" if t.get("product_title") else refreshed_title
                    refreshed_image = "" if t.get("image_url") else refreshed_image
                cur.execute(
                    _sql(
                        conn,
                        """
                        UPDATE watched_targets
                        SET last_status = ?, last_error = ?, last_checked_at = ?,
                            image_url = COALESCE(NULLIF(?, ''), image_url),
                            product_title = COALESCE(NULLIF(?, ''), product_title)
                        WHERE id = ?
                        """,
                    ),
                    (
                        "retry" if prev_price is not None else "pending",
                        str(res.get("error") or "تعذّر قراءة السعر؛ ستستمر المحاولات")[:240],
                        time.time(),
                        refreshed_image,
                        refreshed_title,
                        t_id,
                    ),
                )
                conn.commit()
            except Exception:
                logging.exception("Target retry update failed for id=%s", t_id)
                getattr(conn,"conn",conn).rollback()
            continue

        new_price = float(res["price"])
        now = time.time()
        observed_at = float(res.get("observed_at") or now)
        status = "catalog" if res.get("source") == "seeda_catalog" else "ok"
        new_observation = not last_price_at or observed_at > last_price_at
        if last_price_at and observed_at < last_price_at:
            conn.commit()
            continue
        curr_code = str(res.get("currency") or t.get("currency") or _infer_currency_from_url(url_str, urlparse(url_str).hostname or ""))
        store_lbl = str(res.get("store_name") or t.get("store_name") or "متجر")
        extracted_title = str(res.get("product_title") or "").strip()
        prod_title = (
            extracted_title
            if res.get("title_extracted") and extracted_title
            else str(t.get("product_title") or extracted_title or url_str)
        )
        prod_image = str(res.get("image_url") or t.get("image_url") or "")

        if new_observation:
            try:
                cur.execute(
                    _sql(conn, "INSERT INTO watched_price_logs (target_id, user_id, source_kind, ref_key, price, currency, checked_at) VALUES (?, ?, 'target', ?, ?, ?, ?)"),
                    (t_id, u_id, str(t_id), new_price, curr_code, observed_at),
                )
            except Exception:
                logging.exception("Target price history insert failed for id=%s", t_id)
                try:
                    getattr(conn, "conn", conn).rollback()
                except Exception:
                    logging.exception("Target transaction rollback failed")
                continue

        new_notified_price = last_notified
        try:
            if new_observation and sf.should_alert(t, new_price, curr_code):
                sf.queue_price_alert(conn, cur, t, new_price, curr_code, observed_at, prod_title, store_lbl, prod_image, url_str)
                new_notified_price = new_price  # recorded in durable outbox; delivery tracked separately
            if notify_on == "drop_pct" and (not t.get("rule_baseline") or str(t.get("rule_baseline_currency") or "").upper() != curr_code.upper()):
                cur.execute(_sql(conn, "UPDATE watched_targets SET rule_baseline=?,rule_baseline_currency=? WHERE id=?"), (new_price,curr_code,t_id))
        except Exception:
            logging.exception("Target alert queue failed for id=%s", t_id)
            getattr(conn, "conn", conn).rollback()
            continue

        try:
            cur.execute(
                _sql(
                    conn,
                    """
                    UPDATE watched_targets
                    SET store_name = ?, product_title = ?, image_url = ?, currency = ?,
                        current_price = ?, last_notified_price = ?, telegram_chat_id = ?,
                        last_status = ?, last_error = NULL,
                        last_checked_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                ),
                (store_lbl, prod_title, prod_image, curr_code, new_price, new_notified_price, chat_id, status, now, now, t_id),
            )
            conn.commit()
        except Exception:
            logging.exception("Target update failed for id=%s", t_id)
            getattr(conn,"conn",conn).rollback()

    try:
        cur.execute(
            _sql(
                conn,
                """
                SELECT s.id, s.user_id, s.deal_key, s.title, s.price AS saved_price_str,
                       s.url, s.target_price, s.last_notified_price, s.notify_on,
                       p.current_price AS live_price, p.store AS live_store, p.product_url AS live_url
                FROM saved_deals s
                LEFT JOIN products p ON p.sku = s.deal_key
                """ + (" WHERE s.user_id = ?" if user_id is not None else "") + " ORDER BY s.id LIMIT 200",
            ), (user_id,) if user_id is not None else ()
        )
        fav_rows = [_row_to_dict(r) for r in cur.fetchall()]
    except Exception:
        fav_rows = []

    for fav in fav_rows:
        stats["favorites_checked"] += 1
        fav_id = int(fav["id"])
        u_id = int(fav["user_id"])
        deal_key = str(fav.get("deal_key") or "")
        title_s = str(fav.get("title") or deal_key)
        prod_url = str(fav.get("live_url") or fav.get("url") or "")
        notify_on = str(fav.get("notify_on") or "any_change")
        last_notified = float(fav["last_notified_price"]) if fav.get("last_notified_price") is not None else None

        current_p: Optional[float] = None
        if fav.get("live_price") is not None:
            current_p = float(fav["live_price"])
        elif prod_url.startswith("http"):
            sc = scrape_product_from_url(prod_url)
            if sc.get("ok") and sc.get("price") is not None:
                current_p = float(sc["price"])

        if current_p is None:
            continue

        prev_p = _parse_price_number(fav.get("saved_price_str"))
        if _should_notify_price_change(prev_p, current_p, last_notified, notify_on):
            assert prev_p is not None
            user_email = ""
            try:
                cur.execute(_sql(conn, "SELECT email FROM users WHERE id = ?"), (u_id,))
                u_row = _row_to_dict(cur.fetchone())
                user_email = str(u_row.get("email") or "").strip()
            except Exception:
                user_email = ""

            diff_val = round(current_p - prev_p, 3)
            subject = f"تغير سعر منتج في المفضلة: {title_s[:60]}"
            body_text = (
                f"تغير سعر المنتج المحفوظ في مفضلتك:\n"
                f"المنتج: {title_s}\n"
                f"السعر السابق: {prev_p:.3f} BHD\n"
                f"السعر الحالي: {current_p:.3f} BHD ({diff_val:+.3f} BHD)\n"
                f"الرابط: {prod_url}"
            )
            body_html = (
                f"<div dir='rtl' style='font-family:Cairo,sans-serif;'>"
                f"<h3>⭐ تنبيه تغير سعر منتج في المفضلة</h3>"
                f"<p><b>المنتج:</b> {html.escape(title_s)}</p>"
                f"<p><b>السعر السابق:</b> {prev_p:.3f} BHD</p>"
                f"<p><b>السعر الحالي:</b> <strong style='color:#CE1126;'>{current_p:.3f} BHD</strong> ({diff_val:+.3f} BHD)</p>"
                f"<p><a href='{html.escape(prod_url)}'>فتح المنتج في المتجر</a></p>"
                f"</div>"
            )
            if send_favorite_email_alert(user_email, subject, body_text, body_html, str(_get_linked_telegram_for_user(conn, u_id).get("telegram_chat_id") or "")):
                stats["favorite_alerts"] += 1
                try:
                    cur.execute(
                        _sql(conn, "UPDATE saved_deals SET price = ?, last_notified_price = ? WHERE id = ?"),
                        (f"{current_p:.3f} BHD", current_p, fav_id),
                    )
                    conn.commit()
                except Exception:
                    pass

    conn.close()
    return stats


def _background_monitor_loop() -> None:
    while not _MONITOR_STOP_EVENT.is_set():
        try:
            run_price_monitoring_cycle()
        except Exception:
            logging.exception("Background price monitoring cycle failed")
        _MONITOR_STOP_EVENT.wait(max(60, PRICE_CHECK_INTERVAL_SECONDS))


def _telegram_poll_loop() -> None:
    while not _MONITOR_STOP_EVENT.is_set():
        sync_telegram_bot_links()
        _MONITOR_STOP_EVENT.wait(5)


def _web_push_loop() -> None:
    while not _MONITOR_STOP_EVENT.is_set():
        try:
            seeda_v5.deliver_push(limit=5)
        except Exception:
            logging.warning("Web Push delivery loop failed")
        _MONITOR_STOP_EVENT.wait(30)


_PUSH_THREAD = None

def start_background_monitor() -> None:
    global _MONITOR_THREAD, _TG_POLL_THREAD, _PUSH_THREAD
    _MONITOR_STOP_EVENT.clear()
    if seeda_v5.push_ready() and not (_PUSH_THREAD and _PUSH_THREAD.is_alive()):
        _PUSH_THREAD = threading.Thread(target=_web_push_loop,name="seeda-web-push",daemon=True)
        _PUSH_THREAD.start()
    if os.getenv("SEEDA_MONITOR_MODE", "embedded") != "external" and not (_MONITOR_THREAD and _MONITOR_THREAD.is_alive()):
        _MONITOR_THREAD = threading.Thread(target=_background_monitor_loop, name="seeda-price-monitor", daemon=True)
        _MONITOR_THREAD.start()
    if os.getenv("SEEDA_TELEGRAM_POLL", "1") != "0" and TARGET_BOT_TOKEN and not TG_WEBHOOK_SECRET and not (_TG_POLL_THREAD and _TG_POLL_THREAD.is_alive()):
        _TG_POLL_THREAD = threading.Thread(target=_telegram_poll_loop, name="seeda-telegram-poll", daemon=True)
        _TG_POLL_THREAD.start()


def stop_background_monitor() -> None:
    _MONITOR_STOP_EVENT.set()


def ensure_db_ready():
    conn = get_db()
    cur = conn.cursor()
    pg_mode = getattr(conn, "kind", "") == "pg" or is_pg()
    if pg_mode:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS products (
                sku TEXT PRIMARY KEY,
                store TEXT DEFAULT 'noon_bh',
                name TEXT NOT NULL,
                category TEXT,
                image_url TEXT,
                product_url TEXT NOT NULL,
                current_price DOUBLE PRECISION NOT NULL,
                old_price DOUBLE PRECISION,
                discount_pct DOUBLE PRECISION DEFAULT 0,
                lowest_price DOUBLE PRECISION NOT NULL,
                highest_price DOUBLE PRECISION NOT NULL,
                avg_price DOUBLE PRECISION NOT NULL,
                is_real_deal INTEGER DEFAULT 0,
                in_stock INTEGER DEFAULT 1,
                last_alert_at DOUBLE PRECISION DEFAULT 0,
                last_alert_price DOUBLE PRECISION,
                last_price_change_at DOUBLE PRECISION NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS price_history (
                id SERIAL PRIMARY KEY,
                sku TEXT NOT NULL REFERENCES products(sku),
                price DOUBLE PRECISION NOT NULL,
                recorded_at DOUBLE PRECISION NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS saved_deals (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                deal_key TEXT NOT NULL,
                title TEXT,
                price TEXT,
                url TEXT,
                target_price DOUBLE PRECISION,
                created_at DOUBLE PRECISION NOT NULL,
                UNIQUE(user_id, deal_key)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS used_listings (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                seller_name TEXT,
                seller_email TEXT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                condition TEXT NOT NULL DEFAULT 'good',
                area TEXT NOT NULL,
                price DOUBLE PRECISION NOT NULL,
                negotiable INTEGER DEFAULT 1,
                has_box INTEGER DEFAULT 0,
                has_warranty INTEGER DEFAULT 0,
                whatsapp TEXT,
                telegram TEXT,
                images_json TEXT DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'pending',
                is_sold INTEGER DEFAULT 0,
                admin_note TEXT,
                views_count INTEGER DEFAULT 0,
                created_at DOUBLE PRECISION NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL
            )
        """)
    else:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS products (
                sku TEXT PRIMARY KEY,
                store TEXT DEFAULT 'noon_bh',
                name TEXT NOT NULL,
                category TEXT,
                image_url TEXT,
                product_url TEXT NOT NULL,
                current_price REAL NOT NULL,
                old_price REAL,
                discount_pct REAL DEFAULT 0,
                lowest_price REAL NOT NULL,
                highest_price REAL NOT NULL,
                avg_price REAL NOT NULL,
                is_real_deal INTEGER DEFAULT 0,
                in_stock INTEGER DEFAULT 1,
                last_alert_at REAL DEFAULT 0,
                last_alert_price REAL,
                last_price_change_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT NOT NULL,
                price REAL NOT NULL,
                recorded_at REAL NOT NULL,
                FOREIGN KEY (sku) REFERENCES products(sku)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS saved_deals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                deal_key TEXT NOT NULL,
                title TEXT,
                price TEXT,
                url TEXT,
                target_price REAL,
                created_at REAL NOT NULL,
                UNIQUE(user_id, deal_key)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS used_listings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                seller_name TEXT,
                seller_email TEXT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                condition TEXT NOT NULL DEFAULT 'good',
                area TEXT NOT NULL,
                price REAL NOT NULL,
                negotiable INTEGER DEFAULT 1,
                has_box INTEGER DEFAULT 0,
                has_warranty INTEGER DEFAULT 0,
                whatsapp TEXT,
                telegram TEXT,
                images_json TEXT DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'pending',
                is_sold INTEGER DEFAULT 0,
                admin_note TEXT,
                views_count INTEGER DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
        """)

    # Add target_price column safely if saved_deals existed before
    try:
        if pg_mode:
            cur.execute("ALTER TABLE saved_deals ADD COLUMN IF NOT EXISTS target_price DOUBLE PRECISION")
        else:
            cur.execute("ALTER TABLE saved_deals ADD COLUMN target_price REAL")
    except Exception:
        pass

    # Performance indexes
    index_statements = [
        "CREATE INDEX IF NOT EXISTS idx_products_store ON products(store)",
        "CREATE INDEX IF NOT EXISTS idx_products_category ON products(category)",
        "CREATE INDEX IF NOT EXISTS idx_products_in_stock ON products(in_stock)",
        "CREATE INDEX IF NOT EXISTS idx_products_real_deal ON products(is_real_deal)",
        "CREATE INDEX IF NOT EXISTS idx_products_discount ON products(discount_pct DESC)",
        "CREATE INDEX IF NOT EXISTS idx_products_price ON products(current_price)",
        "CREATE INDEX IF NOT EXISTS idx_products_change_at ON products(last_price_change_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_products_updated_at ON products(updated_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_price_history_sku_time ON price_history(sku, recorded_at ASC)",
        "CREATE INDEX IF NOT EXISTS idx_saved_deals_user ON saved_deals(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_used_listings_status_time ON used_listings(status, is_sold, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_used_listings_user ON used_listings(user_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_used_listings_cat_area ON used_listings(category, area)",
    ]
    for stmt in index_statements:
        try:
            cur.execute(stmt)
        except Exception:
            pass

    if pg_mode:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS user_telegram_links (
                id SERIAL PRIMARY KEY,
                user_id INTEGER UNIQUE NOT NULL,
                telegram_chat_id TEXT NOT NULL,
                telegram_username TEXT,
                telegram_first_name TEXT,
                linked_at DOUBLE PRECISION NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS telegram_link_challenges (
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                chat_id TEXT,
                created_at DOUBLE PRECISION NOT NULL,
                expires_at DOUBLE PRECISION NOT NULL,
                attempts INTEGER DEFAULT 0,
                PRIMARY KEY(user_id, kind)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS telegram_link_used_tokens (
                nonce TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                used_at DOUBLE PRECISION NOT NULL,
                expires_at DOUBLE PRECISION NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS watched_targets (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                user_email TEXT,
                telegram_chat_id TEXT,
                product_url TEXT NOT NULL,
                store_name TEXT,
                product_title TEXT,
                image_url TEXT,
                currency TEXT DEFAULT 'BHD',
                current_price DOUBLE PRECISION,
                last_notified_price DOUBLE PRECISION,
                notify_on TEXT DEFAULT 'any_change',
                is_active INTEGER DEFAULT 1,
                last_status TEXT DEFAULT 'pending',
                last_error TEXT,
                last_checked_at DOUBLE PRECISION,
                created_at DOUBLE PRECISION NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL,
                UNIQUE(user_id, product_url)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS watched_price_logs (
                id SERIAL PRIMARY KEY,
                target_id INTEGER,
                user_id INTEGER NOT NULL,
                source_kind TEXT NOT NULL DEFAULT 'target',
                ref_key TEXT NOT NULL,
                price DOUBLE PRECISION NOT NULL,
                currency TEXT DEFAULT 'BHD',
                checked_at DOUBLE PRECISION NOT NULL
            )
        """)
    else:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS user_telegram_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER UNIQUE NOT NULL,
                telegram_chat_id TEXT NOT NULL,
                telegram_username TEXT,
                telegram_first_name TEXT,
                linked_at REAL NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS telegram_link_challenges (
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                chat_id TEXT,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                attempts INTEGER DEFAULT 0,
                PRIMARY KEY(user_id, kind)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS telegram_link_used_tokens (
                nonce TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                used_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS watched_targets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                user_email TEXT,
                telegram_chat_id TEXT,
                product_url TEXT NOT NULL,
                store_name TEXT,
                product_title TEXT,
                image_url TEXT,
                currency TEXT DEFAULT 'BHD',
                current_price REAL,
                last_notified_price REAL,
                notify_on TEXT DEFAULT 'any_change',
                is_active INTEGER DEFAULT 1,
                last_status TEXT DEFAULT 'pending',
                last_error TEXT,
                last_checked_at REAL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                UNIQUE(user_id, product_url)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS watched_price_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_id INTEGER,
                user_id INTEGER NOT NULL,
                source_kind TEXT NOT NULL DEFAULT 'target',
                ref_key TEXT NOT NULL,
                price REAL NOT NULL,
                currency TEXT DEFAULT 'BHD',
                checked_at REAL NOT NULL
            )
        """)

    for alter_stmt in (
        "ALTER TABLE watched_targets ADD COLUMN image_url TEXT" if not pg_mode else "ALTER TABLE watched_targets ADD COLUMN IF NOT EXISTS image_url TEXT",
        "ALTER TABLE saved_deals ADD COLUMN last_notified_price REAL" if not pg_mode else "ALTER TABLE saved_deals ADD COLUMN IF NOT EXISTS last_notified_price DOUBLE PRECISION",
        "ALTER TABLE saved_deals ADD COLUMN notify_on TEXT DEFAULT 'any_change'" if not pg_mode else "ALTER TABLE saved_deals ADD COLUMN IF NOT EXISTS notify_on TEXT DEFAULT 'any_change'",
    ):
        try:
            cur.execute(alter_stmt)
        except Exception:
            pass

    cur.execute("CREATE INDEX IF NOT EXISTS idx_watched_targets_user_active ON watched_targets(user_id, is_active)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_watched_price_logs_target_time ON watched_price_logs(target_id, checked_at)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_telegram_link_used_expiry ON telegram_link_used_tokens(expires_at)")
    sf.ensure_schema(conn)
    conn.commit()
    conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    MICROLESS_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    USED_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    ensure_used_image_watermarks()
    ensure_aivi_bh_image()
    ensure_soko_bh_image()
    ensure_talabat_mart_bh_image()
    ensure_flormar_bh_image()
    ensure_ninja_bh_image()
    ensure_asq_bh_image()
    ensure_almajed4oud_bh_image()
    ensure_bbw_bh_image()
    ensure_miniso_bh_image()
    ensure_db_ready()
    start_background_monitor()
    try:
        yield
    finally:
        stop_background_monitor()


app = FastAPI(title="صيدة — لقطات وخصومات وسوق المستعمل في البحرين", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
setup_google_auth(app)
app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/wishlist"]


def _get_user_targets(user_id: int) -> list[dict[str, Any]]:
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            _sql(conn, "SELECT watched_targets.*, (SELECT MAX(l.checked_at) FROM watched_price_logs l WHERE l.target_id = watched_targets.id AND l.source_kind = 'target') AS last_price_at FROM watched_targets WHERE user_id = ? ORDER BY created_at DESC"),
            (int(user_id),),
        )
        rows = []
        for raw_r in cur.fetchall():
            d = _row_to_dict(raw_r)
            d["checked_ago"] = format_time_ago(d.get("last_checked_at"))
            d["added_ago"] = format_time_ago(d.get("created_at"))
            d["last_price_ago"] = format_time_ago(d["last_price_at"]) if d.get("last_price_at") else None
            if d.get("last_status") not in {"ok", "catalog"}:
                d["last_status"] = "retry" if d.get("current_price") is not None else "pending"
            d["current_price_fmt"] = (
                f"{float(d['current_price']):.3f} {html.escape(str(d.get('currency') or 'BHD'))}"
                if d.get("current_price") is not None
                else "قاعدين نجلب البيانات"
            )
            rows.append(d)
        return rows
    finally:
        conn.close()


@app.get("/api/telegram/status")
def api_telegram_status(request: Request, sync: int = 0):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    if sync == 1:
        sync_telegram_bot_links()
    user_id = int(user["id"])
    bot_username = get_telegram_bot_username()
    deep_link = ""
    link_command = ""

    conn = get_db()
    try:
        link_info = _get_linked_telegram_for_user(conn, user_id)
        if bot_username and TARGET_BOT_TOKEN and not link_info.get("telegram_chat_id"):
            # A signed payload avoids false "expired" responses caused by a missing
            # challenge row on a different worker or after a process restart.
            token = _create_telegram_link_payload(user_id, ttl_seconds=1800)
            deep_link = f"https://t.me/{bot_username}?start=link_{token}"
            link_command = f"/start link_{token}"
    finally:
        conn.close()

    linked_chat_id = str(link_info.get("telegram_chat_id") or "").strip()
    return JSONResponse(headers={"Cache-Control": "no-store"}, content={
        "ok": True,
        "linked": bool(linked_chat_id),
        "telegram_chat_id": linked_chat_id,
        "telegram_username": str(link_info.get("telegram_username") or ""),
        "telegram_first_name": str(link_info.get("telegram_first_name") or ""),
        "bot_username": bot_username,
        "deep_link": deep_link,
        "link_command": link_command,
        "connection_state": ("webhook" if TG_WEBHOOK_SECRET else _TG_CONNECTION_STATE) if TARGET_BOT_TOKEN else "missing_token",
        "last_poll_at": _TG_LAST_POLL_OK or None,
        "poll_age_seconds": int(max(0, time.time() - _TG_LAST_POLL_OK)) if _TG_LAST_POLL_OK else None,
    })


@app.post("/api/telegram/link")
async def api_telegram_manual_link(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    chat_id = str(payload.get("telegram_chat_id") or "").strip()
    code = str(payload.get("code") or "").strip()
    if not re.fullmatch(r"[1-9]\d{4,19}", chat_id) or not TARGET_BOT_TOKEN:
        return JSONResponse(status_code=400, content={"ok": False, "error": "رقم المحادثة غير صحيح أو البوت غير مهيأ"})
    uid = int(user["id"])
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(_sql(conn, "SELECT * FROM telegram_link_challenges WHERE user_id = ? AND kind = 'manual'"), (uid,))
        row = _row_to_dict(cur.fetchone())
        now = time.time()
        if code:
            if not row or row.get("chat_id") != chat_id or float(row["expires_at"]) <= now or int(row.get("attempts") or 0) >= 5:
                return JSONResponse(status_code=400, content={"ok": False, "error": "انتهت صلاحية الرمز أو المحاولات. اطلب رمزاً جديداً."})
            cur.execute(_sql(conn, "UPDATE telegram_link_challenges SET attempts = attempts + 1 WHERE user_id = ? AND kind = 'manual' AND attempts < 5 AND token = ?"), (uid, row["token"]))
            if cur.rowcount != 1:
                conn.rollback()
                return JSONResponse(status_code=400, content={"ok": False, "error": "اطلب رمزاً جديداً"})
            if not hmac.compare_digest(str(row["token"]), _manual_code_hash(uid, chat_id, code)):
                conn.commit()
                return JSONResponse(status_code=400, content={"ok": False, "error": "رمز التحقق غير صحيح"})
            _save_telegram_link(conn, uid, chat_id)
            conn.commit()
        else:
            if row and now - float(row["created_at"]) < 60:
                return JSONResponse(status_code=429, content={"ok": False, "error": "انتظر دقيقة قبل طلب رمز آخر"})
            otp = f"{secrets.randbelow(1000000):06d}"
            _telegram_challenge(conn, uid, "manual", _manual_code_hash(uid, chat_id, otp), chat_id, 300)
            conn.commit()
            if not send_target_telegram_alert(chat_id, f"رمز ربط حساب صيدة: <code>{otp}</code>\nصالح لمدة 5 دقائق. لا تشاركه مع أحد."):
                return JSONResponse(status_code=400, content={"ok": False, "error": "تعذر إرسال الرمز. افتح البوت واضغط Start أولاً."})
            return {"ok": True, "verification_required": True}
    finally:
        conn.close()
    test_sent = send_target_telegram_alert(chat_id, "✅ <b>تم ربط حسابك في صيدة البحرين!</b>")
    return {"ok": True, "telegram_chat_id": chat_id, "test_sent": test_sent}


@app.post("/api/telegram/unlink")
def api_telegram_unlink(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    user_id = int(user["id"])
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(_sql(conn, "DELETE FROM user_telegram_links WHERE user_id = ?"), (user_id,))
        cur.execute(_sql(conn, "DELETE FROM telegram_link_challenges WHERE user_id = ?"), (user_id,))
        cur.execute(_sql(conn, "UPDATE watched_targets SET telegram_chat_id = NULL WHERE user_id = ?"), (user_id,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/telegram/webhook")
async def api_telegram_webhook(request: Request):
    supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not TG_WEBHOOK_SECRET or not hmac.compare_digest(supplied, TG_WEBHOOK_SECRET):
        return JSONResponse(status_code=403, content={"ok": False})
    try:
        upd = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"ok": False})
    processed = await run_in_threadpool(_process_telegram_update, upd)
    if processed is None:
        return JSONResponse(status_code=503, content={"ok":False,"error":"temporary_processing_failure"})
    return {"ok": True}


@app.post("/api/targets/preview")
async def api_targets_preview(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    try:
        payload = await request.json()
    except Exception:
        payload = {}

    raw_url = str(payload.get("product_url") or payload.get("url") or "").strip()
    if raw_url.startswith("//"):
        raw_url = "https:" + raw_url
    if not _validate_public_product_url(raw_url):
        return JSONResponse(status_code=400, content={"ok": False, "error": "رابط غير صالح — يجب أن يبدأ بـ http:// أو https://"})

    scraped = await run_in_threadpool(scrape_product_from_url, raw_url)
    return {
        "ok": True,
        "price_found": bool(scraped.get("ok")),
        "store_name": scraped.get("store_name") or _detect_store_name_from_url(raw_url),
        "product_title": scraped.get("product_title") or "",
        "image_url": scraped.get("image_url") or "",
        "price": scraped.get("price"),
        "currency": scraped.get("currency") or "BHD",
        "warning": None if scraped.get("ok") else scraped.get("error"),
    }


@app.get("/api/targets")
def api_targets_list(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized", "items": []})
    items = _get_user_targets(int(user["id"]))
    active_count = sum(1 for x in items if int(x.get("is_active") or 0) == 1)
    return JSONResponse({
        "ok": True,
        "count": len(items),
        "active_count": active_count,
        "max_allowed": MAX_TARGET_PRODUCTS_PER_USER,
        "account_id": int(user["id"]),
        "release": sf.RELEASE,
        "items": items,
    }, headers={"Cache-Control":"private, no-store"})


@app.post("/api/targets")
async def api_targets_add(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})

    try:
        payload = await request.json()
    except Exception:
        payload = {}

    if not isinstance(payload, dict):
        return JSONResponse(status_code=400, content={"ok":False,"error":"طلب غير صالح"})
    raw_url = str(payload.get("product_url") or payload.get("url") or "").strip()
    if raw_url.startswith("//"):
        raw_url = "https:" + raw_url
    if not _validate_public_product_url(raw_url):
        return JSONResponse(status_code=400, content={"ok": False, "error": "يرجى إدخال رابط منتج صحيح يبدأ بـ http:// أو https://"})

    # Parse the already-validated URL before using its hostname in diagnostics.
    parsed = urlparse(raw_url)

    if not sf.same_origin(request):
        return JSONResponse(status_code=403,content={"ok":False,"error":"طلب غير مسموح"})
    try:
        notify_on, target_price, target_drop_pct = sf.rule_settings(payload)
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"ok":False,"error":str(exc)})

    user_id = int(user["id"])
    conn = get_db()
    cur = conn.cursor()
    try:
        linked_tg = _get_linked_telegram_for_user(conn, user_id)
        tg_chat_id = str(linked_tg.get("telegram_chat_id") or "").strip()
        if not tg_chat_id:
            return JSONResponse(status_code=400, content={"ok": False, "error": "اربط حساب تيليجرام أولاً"})

        cur.execute(
            _sql(conn, "SELECT watched_targets.*, (SELECT MAX(l.checked_at) FROM watched_price_logs l WHERE l.target_id = watched_targets.id AND l.source_kind = 'target') AS last_price_at FROM watched_targets WHERE user_id = ? AND product_url = ?"),
            (user_id, raw_url),
        )
        existing = cur.fetchone()
        existing_data = _row_to_dict(existing)
        if not existing or not existing_data.get("is_active"):
            cur.execute(
                _sql(conn, "SELECT COUNT(*) AS cnt FROM watched_targets WHERE user_id = ? AND COALESCE(is_active, 1) = 1"),
                (user_id,),
            )
            active_cnt = int(_row_to_dict(cur.fetchone()).get("cnt") or 0)
            if active_cnt >= MAX_TARGET_PRODUCTS_PER_USER:
                return JSONResponse(
                    status_code=400,
                    content={
                        "ok": False,
                        "error": f"وصلت للحد الأقصى ({MAX_TARGET_PRODUCTS_PER_USER} منتجات مراقبة). احذف منتجاً قديماً أولاً ثم أضف الجديد.",
                    },
                )

        conn.commit()  # end the read transaction before the network request
        scraped = await run_in_threadpool(scrape_product_from_url, raw_url, min_observed_at=float(existing_data.get("last_price_at") or 0))
        # Recheck the quota and linkage after the slow fetch, under a short PG lock.
        cur.execute(_sql(conn, "SELECT id FROM users WHERE id=?" + (" FOR UPDATE" if getattr(conn,"kind","")=="pg" else "")), (user_id,))
        linked_tg = _get_linked_telegram_for_user(conn, user_id)
        tg_chat_id = str(linked_tg.get("telegram_chat_id") or "").strip()
        if not tg_chat_id:
            return JSONResponse(status_code=400, content={"ok":False,"error":"اربط حساب تيليجرام أولاً"})
        cur.execute(_sql(conn, "SELECT watched_targets.*, (SELECT MAX(l.checked_at) FROM watched_price_logs l WHERE l.target_id=watched_targets.id AND l.source_kind='target') AS last_price_at FROM watched_targets WHERE user_id=? AND product_url=?" + (" FOR UPDATE" if getattr(conn,"kind","")=="pg" else "")),(user_id,raw_url))
        existing = cur.fetchone()
        existing_data = _row_to_dict(existing)
        if not existing or not existing_data.get("is_active"):
            cur.execute(_sql(conn,"SELECT COUNT(*) AS cnt FROM watched_targets WHERE user_id=? AND COALESCE(is_active,1)=1"),(user_id,))
            if int(_row_to_dict(cur.fetchone()).get("cnt") or 0) >= MAX_TARGET_PRODUCTS_PER_USER:
                return JSONResponse(status_code=400,content={"ok":False,"error":"وصلت للحد الأقصى للمنتجات المستهدفة"})
        now = time.time()
        if float(scraped.get("observed_at") or now) < float(existing_data.get("last_price_at") or 0):
            scraped = {"ok":False,"error":"توجد قراءة أحدث محفوظة"}
        store_name = str(scraped.get("store_name") or _detect_store_name_from_url(raw_url))
        extracted_title = str(scraped.get("product_title") or "").strip()[:180]
        has_real_title = bool(scraped.get("title_extracted") and extracted_title)
        fallback_title = _fallback_product_title_from_url(raw_url, store_name)
        prod_title = (
            extracted_title if has_real_title
            else str(existing_data.get("product_title") or fallback_title).strip()[:180]
        )
        prod_image = str(scraped.get("image_url") or existing_data.get("image_url") or "").strip()
        curr_price = float(scraped["price"]) if scraped.get("ok") and scraped.get("price") is not None else None
        if curr_price is None and existing_data.get("current_price") is not None:
            prod_title = str(existing_data.get("product_title") or prod_title)
            prod_image = str(existing_data.get("image_url") or prod_image)
        curr_code = str((existing_data.get("currency") if curr_price is None else scraped.get("currency")) or scraped.get("currency") or existing_data.get("currency") or _infer_currency_from_url(raw_url, parsed.hostname or ""))
        status_txt = ("catalog" if scraped.get("source") == "seeda_catalog" else "ok") if curr_price is not None else ("retry" if existing_data.get("current_price") is not None else "pending")
        err_txt = None if status_txt in {"ok", "catalog"} else str(
            scraped.get("error") or "تم حفظ الرابط، وسيعاد فحص بيانات المنتج والسعر تلقائياً."
        )[:240]
        if curr_price is None:
            logging.warning(
                "Target saved as pending: host=%s source=%s title_extracted=%s image_found=%s static_error=%s render_error=%s",
                parsed.hostname or "",
                scraped.get("source") or "url_fallback",
                has_real_title,
                bool(prod_image),
                str(scraped.get("static_error") or "")[:120],
                str(scraped.get("render_error") or "")[:160],
            )

        if existing:
            t_id = int(existing_data["id"])
            cur.execute(
                _sql(
                    conn,
                    """
                    UPDATE watched_targets
                    SET store_name = ?, product_title = ?, image_url = COALESCE(NULLIF(?, ''), image_url),
                        currency = ?, current_price = COALESCE(?, current_price),
                        telegram_chat_id = ?, notify_on = ?, is_active = 1,
                        last_status = ?, last_error = ?, last_checked_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                ),
                (store_name, prod_title, prod_image, curr_code, curr_price, tg_chat_id, notify_on, status_txt, err_txt, now, now, t_id),
            )
        else:
            cur.execute(
                _sql(
                    conn,
                    """
                    INSERT INTO watched_targets (
                        user_id, user_email, telegram_chat_id, product_url,
                        store_name, product_title, image_url, currency, current_price,
                        last_notified_price, notify_on, is_active,
                        last_status, last_error, last_checked_at, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, 1, ?, ?, ?, ?, ?)
                    """,
                ),
                (
                    user_id,
                    str(user.get("email") or ""),
                    tg_chat_id,
                    raw_url,
                    store_name,
                    prod_title,
                    prod_image,
                    curr_code,
                    curr_price,
                    notify_on,
                    status_txt,
                    err_txt,
                    now,
                    now,
                    now,
                ),
            )
            cur.execute(_sql(conn, "SELECT id AS new_id FROM watched_targets WHERE user_id = ? AND product_url = ?"), (user_id, raw_url))
            t_id = int(_row_to_dict(cur.fetchone()).get("new_id") or 0)

        observed_at = float(scraped.get("observed_at") or now)
        if curr_price is not None and t_id > 0 and observed_at > float(existing_data.get("last_price_at") or 0):
            cur.execute(
                _sql(
                    conn,
                    """
                    INSERT INTO watched_price_logs (target_id, user_id, source_kind, ref_key, price, currency, checked_at)
                    VALUES (?, ?, 'target', ?, ?, ?, ?)
                    """,
                ),
                (t_id, user_id, str(t_id), curr_price, curr_code, observed_at),
            )

        if t_id > 0:
            # Persist rule and reference price in the same transaction as the target.
            same_rule = existing_data.get("notify_on") == notify_on and existing_data.get("target_price") == target_price and existing_data.get("target_drop_pct") == target_drop_pct
            reference = existing_data.get("rule_baseline") if same_rule and existing_data.get("rule_baseline_currency") == curr_code and existing_data.get("rule_baseline") else (curr_price if curr_price is not None else existing_data.get("current_price"))
            cur.execute(_sql(conn,"UPDATE watched_targets SET target_price=?,target_drop_pct=?,rule_baseline=?,rule_baseline_currency=? WHERE id=? AND user_id=?"), (target_price,target_drop_pct,reference if notify_on=="drop_pct" else None,curr_code if notify_on=="drop_pct" and reference is not None else None,t_id,user_id))
            if notify_on=="target_price" and curr_price is not None and curr_price<=target_price and (not same_rule or existing_data.get("current_price") is None or float(existing_data["current_price"])>target_price):
                rule_target={"id":t_id,"user_id":user_id,"notify_on":notify_on,"target_price":target_price,"current_price":None}
                sf.queue_price_alert(conn,cur,rule_target,curr_price,curr_code,observed_at,prod_title,store_name,prod_image,raw_url)
        conn.commit()
        return {
            "ok": True,
            "id": t_id,
            "product_title": prod_title,
            "image_url": prod_image,
            "store_name": store_name,
            "current_price": curr_price,
            "currency": curr_code,
            "last_status": status_txt,
            "initial_price_read": curr_price is not None,
            "message": (
                "تمت إضافة المنتج وبدأت مراقبة سعره."
                if curr_price is not None
                else "تم حفظ الرابط. سيواصل النظام محاولة استخراج بيانات المنتج والسعر تلقائياً."
            ),
            "error": err_txt,
        }
    finally:
        conn.close()


@app.get("/api/targets/{target_id}/history")
def api_targets_history(target_id: int, request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    uid = int(user["id"])
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(_sql(conn, "SELECT id FROM watched_targets WHERE id = ? AND user_id = ?"), (target_id, uid))
        if not cur.fetchone():
            return JSONResponse(status_code=404, content={"ok": False, "error": "ما حصلنا المنتج"})
        cur.execute(_sql(conn, "SELECT price, currency, checked_at FROM watched_price_logs WHERE target_id = ? AND user_id = ? AND source_kind = 'target' ORDER BY checked_at DESC LIMIT 30"), (target_id, uid))
        return {"ok": True, "items": [_row_to_dict(r) for r in cur.fetchall()]}
    finally:
        conn.close()


@app.post("/api/targets/{target_id}/delete")
def api_targets_delete(target_id: int, request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(_sql(conn, "DELETE FROM watched_price_logs WHERE target_id = ? AND user_id = ? AND source_kind = 'target'"), (int(target_id), int(user["id"])))
        cur.execute(
            _sql(conn, "DELETE FROM watched_targets WHERE id = ? AND user_id = ?"),
            (int(target_id), int(user["id"])),
        )
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/targets/run-check")
def api_targets_run_check(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    stats = run_price_monitoring_cycle(int(user["id"]))
    if stats.get("busy"):
        return JSONResponse(status_code=409, content={"ok": False, "error": "هناك فحص جارٍ بالفعل"})
    return {"ok": True, "stats": stats}


@app.get("/targets", response_class=HTMLResponse)
def page_targets(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        body = """
        <div class="wishlist-empty">
            <div style="font-size:2.4rem; margin-bottom:10px;">🎯</div>
            <h1 style="font-size:1.45rem; font-weight:900; margin-bottom:8px;">سجّل دخولك لفتح قسم استهداف ومراقبة المنتجات</h1>
            <p style="color:var(--text-secondary); font-size:0.94rem; margin-bottom:20px;">
                اربط حسابك في تيليجرام بنقرة واحدة، وأضف حتى 10 منتجات من أي متجر لمراقبة أسعارها لحظة بلحظة.
            </p>
            <div style="display:flex; justify-content:center; gap:10px; flex-wrap:wrap;">
                <a href="/login/google?next=%2Ftargets" class="btn-primary">دخول سريع بقوقل</a>
                <a href="/login" class="btn-outline">دخول بالإيميل</a>
            </div>
        </div>
        """
        return render_layout("استهداف ومراقبة منتج", "targets", body, user=None)

    body = f"""
    <section class="wishlist-banner">
        <div>
            <div class="hero-badge" style="margin-bottom:8px;">🎯 استهدف اللي تبيه • تنبيهات تيليجرام</div>
            <h1 class="sec-title" style="font-size:1.55rem;">رادار صيدة لمراقبة الأسعار</h1>
            <div class="sec-sub">أولاً اربط حسابك ببوت تيليجرام، ثم الصق رابط أي منتج لنجلب اسمه وصورته وسعره ونراقبه لك تلقائياً (حد أقصى {MAX_TARGET_PRODUCTS_PER_USER} منتجات).</div>
        </div>
        <div class="sec-head-actions">
            <span class="tag-pill" id="targetsQuotaPill">0 / {MAX_TARGET_PRODUCTS_PER_USER} منتجات</span>
            <button type="button" id="runCheckNowBtn" class="btn-outline">🔄 افحص الأسعار الحين</button>
        </div>
    </section>

    <section class="hero-showcase" style="margin-bottom:20px; border-color:rgba(56, 189, 248, 0.35);">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
            <div>
                <div style="display:flex; align-items:center; gap:8px; margin-bottom:4px;">
                    <span style="font-size:1.2rem;">✈️</span>
                    <strong style="font-size:1.05rem;">الخطوة 1: ربط إشعارات تيليجرام بحسابك</strong>
                    <span id="tgStatusBadge" class="badge-promo">جاري التحقق...</span>
                </div>
                <div id="tgStatusDesc" style="font-size:0.84rem; color:var(--text-secondary);">
                    اربط حسابك ببوت صيدة بنقرة واحدة لتصلك التنبيهات على حسابك الشخصي فور تغير الأسعار.
                </div>
            </div>
            <div id="tgConnectActions" style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                <a id="tgDeepLinkBtn" href="#" target="_blank" rel="noopener noreferrer" aria-disabled="true" class="btn-primary" style="background:linear-gradient(135deg,#0088cc,#229ED9); opacity:.65;">
                    جاري تجهيز رابط تيليجرام...
                </a>
                <button type="button" id="tgUnlinkBtn" class="btn-outline" style="color:#F87171; display:none;">فصل الربط</button>
            </div>
        </div>
        <div style="font-size:0.84rem; color:var(--text-secondary); margin-top:10px;">
            اضغط زر الربط، ثم اضغط Start (بدء) في بوت تيليجرام، وارجع لهذه الصفحة. يتم تأكيد الربط تلقائياً بدون إدخال أي أرقام.
        </div>
        <div id="tgFallback" style="display:none; margin-top:12px; border-top:1px solid var(--border-color); padding-top:10px;">
            <details>
                <summary style="cursor:pointer;">لم يتم الربط؟ طريقة احتياطية</summary>
                <p style="font-size:.85rem; margin:8px 0;">انسخ الأمر التالي وأرسله كاملاً في محادثة البوت. رمز الربط خاص بحسابك، لا تشاركه مع أي شخص.</p>
                <div style="display:flex; flex-wrap:wrap; gap:8px; align-items:center;">
                    <input id="tgLinkCommand" readonly dir="ltr" style="flex:1; min-width:220px;" aria-label="أمر الربط الخاص بك" />
                    <button type="button" class="btn-outline" id="tgCopyCommand">نسخ أمر الربط</button>
                    <a id="tgPlainBot" class="btn-outline" target="_blank" rel="noopener noreferrer">فتح البوت</a>
                </div>
            </details>
        </div>
        <p id="tgConnectionHint" role="status" style="font-size:.84rem; color:var(--text-secondary); margin-top:8px;"></p>
    </section>

    <section class="filter-bar" style="flex-direction:column; align-items:stretch; gap:12px; margin-bottom:22px;">
        <div style="display:flex; align-items:center; gap:8px;">
            <span style="font-size:1.1rem;">🔗</span>
            <strong style="font-size:0.98rem;">الخطوة 2: الصق رابط المنتج واضغط ابدأ المراقبة</strong>
        </div>
        <div style="display:flex; flex-wrap:wrap; gap:10px; align-items:center;">
            <input type="url" id="targetUrlInput" placeholder="الصق رابط المنتج هنا (من نون، أمازون، ميكروليس، شي إن، أو أي متجر...)" style="flex:2; min-width:240px;" />
            <select id="targetNotifyMode">
                <option value="any_change">تنبيه عند أي تغيير في السعر</option>
                <option value="drop_only">تنبيه عند نزول السعر فقط</option>
                <option value="target_price">عند الوصول لسعر محدد</option>
                <option value="drop_pct">عند انخفاض بنسبة محددة</option>
            </select>
            <input id="targetRuleValue" type="number" min="0.001" step="0.001" placeholder="السعر أو النسبة" style="display:none;width:155px;" />
            <button type="button" id="addTargetBtn" class="btn-primary">+ ابدأ المراقبة</button>
        </div>

        <div style="font-size:0.84rem; color:var(--text-secondary);">سيتم جلب اسم المنتج وصورته وسعره تلقائياً عند الضغط على ابدأ المراقبة.</div>
    </section>

    <div class="products-grid" id="targetsGrid"></div>
    <dialog id="targetSettingsDialog" dir="rtl" style="margin:auto;max-width:95vw;width:400px;background:var(--bg-card);color:var(--text-primary);border:1px solid var(--border-color);border-radius:16px;padding:20px;">
      <form id="targetSettingsForm" style="display:grid;gap:12px"><h3>إعدادات المراقبة</h3><label>نوع التنبيه<select name="mode"><option value="any_change">أي تغير</option><option value="drop_only">نزول فقط</option><option value="target_price">سعر مستهدف</option><option value="drop_pct">نسبة انخفاض</option></select></label><label>القيمة (سعر أو %)<input name="value" type="number" min="0.001" step="0.001"></label><label><input type="checkbox" name="active"> المراقبة مفعلة</label><p id="targetSettingsError" role="alert"></p><button class="btn-primary">حفظ</button><button type="button" class="btn-outline" onclick="document.getElementById('targetSettingsDialog').close()">إلغاء</button></form>
    </dialog>
    <section id="targetHistoryPanel" class="hero-showcase" style="display:none; margin-top:20px;">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <strong>📊 آخر 30 قراءة للسعر</strong>
            <button type="button" id="closeTargetHistory" class="btn-outline">إغلاق</button>
        </div>
        <div id="targetInsightSummary" style="margin-top:12px;"></div>
        <div style="height:200px;"><canvas id="targetTrendChart"></canvas></div>
        <div id="targetHistoryRows" style="margin-top:12px;"></div>
    </section>
    """

    script = r"""
    <script>
        let _tgLinked = false;
        let _tgStatusBusy = false;
        let _tgStatusKnown = false;
        let _tgUnlinkBusy = false;
        let _tgPollTimer = null;
        const deepBtn = document.getElementById('tgDeepLinkBtn');
        const unlinkBtn = document.getElementById('tgUnlinkBtn');
        const tgBadge = document.getElementById('tgStatusBadge');
        const tgDesc = document.getElementById('tgStatusDesc');
        const tgFallback = document.getElementById('tgFallback');
        const tgCommand = document.getElementById('tgLinkCommand');
        const tgHint = document.getElementById('tgConnectionHint');
        const tgPlainBot = document.getElementById('tgPlainBot');
        document.getElementById('tgCopyCommand').addEventListener('click', async () => {
            if (!tgCommand.value) return;
            try {
                await navigator.clipboard.writeText(tgCommand.value);
                showToast('تم نسخ أمر الربط، أرسله إلى البوت كاملاً');
            } catch (err) {
                tgCommand.focus(); tgCommand.select();
                showToast('انسخ الأمر المحدد وأرسله إلى البوت');
            }
        });

        async function loadTelegramStatus(syncNow = false) {
            if (_tgStatusBusy || _tgUnlinkBusy) return;
            _tgStatusBusy = true;
            try {
                const res = await fetch(syncNow ? '/api/telegram/status?sync=1' : '/api/telegram/status', {cache:'no-store'});
                if (!res.ok) throw new Error('status');
                const st = await res.json();
                if (!st.ok) throw new Error('status');
                const wasLinked = _tgLinked;
                _tgLinked = Boolean(st.linked);
                _tgStatusKnown = true;
                tgFallback.style.display = !_tgLinked && st.link_command ? 'block' : 'none';
                tgCommand.value = st.link_command || '';
                if (st.bot_username) tgPlainBot.href = 'https://t.me/' + encodeURIComponent(st.bot_username);
                const messages = {
                    missing_token: 'إعدادات اتصال البوت غير مكتملة. تواصل مع إدارة الموقع.',
                    invalid_token: 'توكن البوت غير صالح. يرجى مراجعة إعدادات الإدارة.',
                    wrong_bot: 'توكن البوت لا يطابق اسم البوت المحدد.',
                    webhook_conflict: 'تعارض Webhook مع Polling. يجب على الإدارة مراجعة إعدادات البوت.',
                    poll_conflict: 'يوجد تعارض في استقبال الرسائل. يجب تشغيل نسخة واحدة من مستقبِل البوت.',
                    processing_error: 'تعذر معالجة رسالة الربط مؤقتاً. يرجى المحاولة مجدداً.',
                    network_error: 'تعذر الاتصال بخدمة تيليجرام مؤقتاً.',
                    waiting: 'جاري التحقق من اتصال البوت...',
                    webhook: 'استقبال الرسائل مضبوط على Webhook.',
                    ok: 'اتصال خادم الموقع بتيليجرام يعمل.'
                };
                tgHint.textContent = messages[st.connection_state] || '';
                if (_tgLinked) {
                    tgBadge.className = 'badge-real';
                    tgBadge.textContent = '🟢 مربوط بنجاح';
                    const who = st.telegram_username ? '@' + st.telegram_username : (st.telegram_first_name || 'حسابك الشخصي');
                    tgDesc.textContent = 'تم ربط ' + who + ' بنجاح. إشعارات الأسعار مفعّلة.';
                    unlinkBtn.style.display = 'inline-flex';
                    deepBtn.style.display = 'none';
                    if (!wasLinked && syncNow) showToast('✅ تم ربط تيليجرام بنجاح');
                } else {
                    tgBadge.className = 'badge-promo';
                    tgBadge.textContent = 'غير مربوط بعد';
                    tgDesc.textContent = st.deep_link ? 'افتح بوت صيدة واضغط Start، وسيتم الربط هنا تلقائياً.' : 'رابط البوت غير متاح حالياً، سنحاول مجدداً.';
                    unlinkBtn.style.display = 'none';
                    deepBtn.style.display = 'inline-flex';
                    deepBtn.href = st.deep_link || '#';
                    deepBtn.setAttribute('aria-disabled', st.deep_link ? 'false' : 'true');
                    deepBtn.style.opacity = st.deep_link ? '1' : '.65';
                    deepBtn.textContent = st.deep_link ? '✈️ اربط حسابك بتيليجرام الآن' : 'جاري تجهيز رابط تيليجرام...';
                }
            } catch (err) {
                if (!_tgStatusKnown) {
                    tgBadge.textContent = 'تعذر التحقق مؤقتاً';
                    tgDesc.textContent = 'جاري إعادة محاولة الاتصال. تأكد من اتصالك بالإنترنت.';
                }
            } finally {
                _tgStatusBusy = false;
            }
        }

        function scheduleTelegramStatus() {
            clearTimeout(_tgPollTimer);
            _tgPollTimer = setTimeout(async () => {
                if (!_tgLinked && !document.hidden) await loadTelegramStatus(true);
                scheduleTelegramStatus();
            }, 5000);
        }
        deepBtn.addEventListener('click', function(event) {
            if (this.getAttribute('aria-disabled') === 'true') {
                event.preventDefault();
                loadTelegramStatus(false);
                return;
            }
            tgDesc.textContent = 'اضغط Start داخل تيليجرام ثم ارجع هنا. جاري انتظار الربط...';
            scheduleTelegramStatus();
        });
        window.addEventListener('focus', () => loadTelegramStatus(true));
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) loadTelegramStatus(true);
        });
        unlinkBtn.addEventListener('click', async function() {
            if (_tgStatusBusy || _tgUnlinkBusy) return;
            _tgUnlinkBusy = true;
            this.disabled = true;
            try {
                const res = await fetch('/api/telegram/unlink', {method:'POST'});
                const d = await res.json();
                if (!res.ok || !d.ok) throw new Error('unlink');
                _tgLinked = false;
                showToast('تم فصل حساب تيليجرام');
            } catch (err) {
                showToast('⚠️ تعذر فصل الحساب، جرّب مرة ثانية');
            } finally {
                _tgUnlinkBusy = false;
                this.disabled = false;
                await loadTelegramStatus(false);
            }
        });

        let targetItems = [];
        let targetTrend = null;
        const ruleInput = document.getElementById('targetRuleValue');
        const ruleMode = document.getElementById('targetNotifyMode');
        function changeRuleVisibility(){ruleInput.style.display=['target_price','drop_pct'].includes(ruleMode.value)?'':'none';ruleInput.placeholder=ruleMode.value==='drop_pct'?'نسبة %':'السعر بعملة المنتج';ruleInput.max=ruleMode.value==='drop_pct'?'99.999':'1000000';}
        ruleMode.addEventListener('change',changeRuleVisibility);changeRuleVisibility();
        const prefill = new URLSearchParams(location.search).get('url');
        if(prefill && /^https?:\/\//i.test(prefill)) document.getElementById('targetUrlInput').value=prefill;
        async function editTargetSettings(id){
            const t=targetItems.find(x=>Number(x.id)===Number(id));if(!t)return;
            const dlg=document.getElementById('targetSettingsDialog');const f=document.getElementById('targetSettingsForm');
            f.elements.mode.value=t.notify_on||'any_change';f.elements.value.value=t.target_price??t.target_drop_pct??'';f.elements.active.checked=Number(t.is_active)===1;
            f.onsubmit=async ev=>{ev.preventDefault();const mode=f.elements.mode.value;const val=f.elements.value.value;try{let r=await fetch('/api/targets/'+id+'/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({notify_on:mode,target_price:mode==='target_price'?val:null,target_drop_pct:mode==='drop_pct'?val:null,is_active:f.elements.active.checked})});let d=await r.json();if(!d.ok){document.getElementById('targetSettingsError').textContent=d.error;return;}dlg.close();await loadTargets();showToast('تم حفظ الإعدادات');}catch(e){document.getElementById('targetSettingsError').textContent='تعذر الحفظ';}};
            document.getElementById('targetSettingsError').textContent='';dlg.showModal();
        }
        async function loadTargets() {
            const res = await fetch('/api/targets', {cache:'no-store'});
            if (!res.ok) return;
            const data = await res.json();
            targetItems=data.items||[];
            const quotaEl = document.getElementById('targetsQuotaPill');
            if (quotaEl) {
                quotaEl.textContent = `${data.active_count} / ${data.max_allowed} منتجات • حساب #${data.account_id} • V${data.release}`;
            }
            const grid = document.getElementById('targetsGrid');
            if (!data.items || !data.items.length) {
                grid.innerHTML = `
                    <div class="wishlist-empty" style="grid-column: 1 / -1;">
                        <div style="font-size:2.3rem; margin-bottom:10px;">🎯</div>
                        <h2 style="font-size:1.25rem; font-weight:900; margin-bottom:8px;">ما في منتجات مستهدفة حالياً</h2>
                        <p style="color:var(--text-secondary); font-size:0.92rem;">الصق رابط أي منتج في الخانة بالأعلى لنجلب اسمه وصورته ونبدأ مراقبته فوراً.</p>
                    </div>
                `;
                return;
            }
            grid.innerHTML = data.items.map(item => {
                const statusBadge = item.last_status === 'ok'
                    ? `<span class="badge-real">🟢 نشط</span>`
                    : item.last_status === 'catalog'
                        ? `<span class="badge-real">🔄 سعر من صيدة</span>`
                        : item.current_price != null
                            ? `<span class="badge-promo" title="${escapeHtml(item.last_error || '')}">آخر سعر محفوظ • إعادة المحاولة</span>`
                            : `<span class="badge-promo" title="${escapeHtml(item.last_error || '')}">🕓 بانتظار أول قراءة</span>`;
                const modeLabel = item.notify_on === 'target_price' ? `سعر مستهدف: ${Number(item.target_price).toFixed(3)} ${escapeHtml(item.currency||'')}` : item.notify_on === 'drop_pct' ? `انخفاض ${Number(item.target_drop_pct)}%` : item.notify_on === 'drop_only' ? 'نزول السعر فقط' : 'أي تغيير في السعر';
                const imgSrc = (item.image_url && /^https?:\/\//i.test(item.image_url)) ? item.image_url : '/favicon.svg';
                return `
                    <article class="deal-card">
                        <div class="deal-thumb" style="height:175px;">
                            <div class="badges-top-right">${Number(item.is_active)===0?'<span class="badge-promo">متوقف مؤقتاً</span>':statusBadge}</div>
                            <span class="badge-store">${escapeHtml(item.store_name || 'متجر')}</span>
                            <img src="${escapeHtml(imgSrc)}" alt="${escapeHtml(item.product_title || '')}" loading="lazy" onerror="this.onerror=null; this.src='/favicon.svg';" />
                        </div>
                        <div class="deal-body">
                            <div class="deal-cat">آخر محاولة: ${escapeHtml(item.checked_ago || 'الآن')}</div>
                            ${item.last_price_ago ? `<div class="deal-cat">آخر سعر مقروء: ${escapeHtml(item.last_price_ago)}</div>` : ''}
                            <h3 class="deal-title" title="${escapeHtml(item.product_title || item.product_url)}">${escapeHtml(item.product_title || item.product_url)}</h3>
                            <div class="price-row" style="background:var(--bg-input); padding:9px 11px; border-radius:11px; border:1px solid var(--border-color); justify-content:space-between;">
                                <span class="price-now">${escapeHtml(item.current_price_fmt)}</span>
                                <span style="font-size:0.74rem; color:var(--text-secondary); font-weight:700;">${modeLabel}</span>
                            </div>
                            <div class="card-actions target-card-actions">
                                <a href="${escapeHtml(item.product_url)}" target="_blank" rel="noopener" class="btn-buy">فتح المنتج ↗</a>
                                <button type="button" class="btn-hist" onclick="loadTargetHistory(${item.id})">📊 السجل</button>
                                <button type="button" class="btn-hist" data-share-title="${escapeHtml(item.product_title || item.product_url)}" data-share-price="${escapeHtml(item.current_price_fmt)}" data-share-store="${escapeHtml(item.store_name)}" data-share-url="${escapeHtml(item.product_url)}" onclick="shareDeal(this.dataset.shareTitle,this.dataset.sharePrice,this.dataset.shareStore,this.dataset.shareUrl)">📤 مشاركة</button>
                                <button type="button" class="btn-hist btn-save saved" onclick="deleteTarget(${item.id}, this)">🗑 حذف</button>
                            </div>
                            <button class="btn-outline" type="button" onclick="editTargetSettings(${item.id})">⚙ إعدادات التنبيه / إيقاف</button>
                            <button class="btn-outline" type="button" onclick="testTargetAlert(${item.id}, this)">🔔 إرسال تنبيه تجريبي</button>
                        </div>
                    </article>
                `;
            }).join('');
        }

        document.getElementById('addTargetBtn').addEventListener('click', async function() {
            const urlInp = document.getElementById('targetUrlInput');
            const modeSel = document.getElementById('targetNotifyMode');
            const product_url = (urlInp.value || '').trim();
            if (!_tgLinked) { showToast('⚠️ اربط تيليجرام أولاً'); return; }
            if (!/^https?:\/\//i.test(product_url)) {
                showToast('⚠️ يرجى لصق رابط منتج صحيح أولاً');
                return;
            }
            if (['target_price','drop_pct'].includes(modeSel.value) && (!ruleInput.value || Number(ruleInput.value)<=0)) {showToast('حدد السعر أو نسبة الانخفاض');return;}
            this.disabled = true;
            ruleInput.disabled = true;
            urlInp.disabled = true;
            modeSel.disabled = true;
            this.textContent = 'جاري جلب بيانات المنتج وبدء المراقبة...';
            try {
                const res = await fetch('/api/targets', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ product_url, notify_on: modeSel.value, target_price:modeSel.value==='target_price'?ruleInput.value:null,target_drop_pct:modeSel.value==='drop_pct'?ruleInput.value:null })
                });
                const d = await res.json();
                if (!res.ok || !d.ok) {
                    showToast('⚠️ ' + (d.error || 'تعذرت الإضافة'));
                } else {
                    urlInp.value = '';
                    showToast(d.last_status === 'catalog' ? '✅ تمت الإضافة باستخدام آخر قراءة من صيدة' : d.initial_price_read ? '✅ تمت إضافة المنتج وبدأت مراقبة السعر!' : '🕓 تم حفظ الرابط، وسيواصل النظام محاولة قراءة المنتج والسعر تلقائياً.');
                    await loadTargets();
                }
            } catch (err) {
                showToast('⚠️ تعذر الاتصال، جرّب مرة ثانية');
            } finally {
                this.disabled = false;
                urlInp.disabled = false;
                ruleInput.disabled = false;
                modeSel.disabled = false;
                this.textContent = '+ ابدأ المراقبة';
            }
        });

        async function loadTargetHistory(id) {
            try {
                const res = await fetch('/api/targets/' + id + '/insights');
                const d = await res.json();
                if (!res.ok || !d.ok) { showToast('⚠️ تعذر جلب السجل'); return; }
                const panel = document.getElementById('targetHistoryPanel');
                const rows = document.getElementById('targetHistoryRows');
                rows.replaceChildren();
                const analysis=d.analysis||{};
                const readings=d.history||[];
                document.getElementById('targetInsightSummary').textContent=(analysis.score==null?'مؤشر الصيدة: بيانات غير كافية':`مؤشر الصيدة: ${analysis.score}/100 — ${analysis.label}`)+(analysis.low==null?'':` | أقل سعر: ${Number(analysis.low).toFixed(3)} ${d.currency||''} | المتوسط: ${Number(analysis.average).toFixed(3)}`);
                if(targetTrend)targetTrend.destroy();
                if(window.Chart && readings.length){targetTrend=new Chart(document.getElementById('targetTrendChart'),{type:'line',data:{labels:readings.map(x=>new Date(Number(x.checked_at)*1000).toLocaleString('ar-BH')),datasets:[{label:'السعر',data:readings.map(x=>Number(x.price)),borderColor:'#FF2A44',tension:.2}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}}}});}
                for (const item of readings.slice().reverse()) {
                    const line = document.createElement('div');
                    line.style.cssText = 'padding:8px 0;border-bottom:1px solid var(--border-color);';
                    line.textContent = new Date(Number(item.checked_at) * 1000).toLocaleString('ar-BH') + ' — ' + Number(item.price).toFixed(3) + ' ' + (d.currency || 'BHD');
                    rows.appendChild(line);
                }
                if (!readings.length) rows.textContent = 'لا توجد قراءات بعد';
                panel.style.display = 'block';
                panel.scrollIntoView({behavior:'smooth', block:'nearest'});
            } catch (err) { showToast('⚠️ تعذر الاتصال'); }
        }
        document.getElementById('closeTargetHistory').addEventListener('click', () => document.getElementById('targetHistoryPanel').style.display = 'none');

        async function deleteTarget(id, btn) {
            const res = await fetch('/api/targets/' + id + '/delete', { method: 'POST' });
            const d = await res.json();
            if (d.ok) {
                showToast('انحذف المنتج من المراقبة');
                await loadTargets();
            }
        }

        document.getElementById('runCheckNowBtn').addEventListener('click', async function() {
            this.disabled = true;
            this.textContent = 'جاري الفحص...';
            try {
                const res = await fetch('/api/targets/run-check', { method: 'POST' });
                const d = await res.json();
                if (d.ok) {
                    showToast(`✅ تم فحص ${d.stats.targets_checked} منتج مستهدف و ${d.stats.favorites_checked} عنصر مفضلة`);
                    await loadTargets();
                } else { showToast('⚠️ ' + (d.error || 'تعذر الفحص')); }
            } finally {
                this.disabled = false;
                this.textContent = '🔄 افحص الأسعار الحين';
            }
        });

        async function testTargetAlert(id, btn) {
            btn.disabled=true;
            try { const r=await fetch('/api/targets/'+id+'/test-alert',{method:'POST'});const d=await r.json();showToast(d.message||d.error||'تعذر إرسال التنبيه'); }
            catch(e){showToast('تعذر الاتصال بالخادم');} finally{btn.disabled=false;}
        }
        loadTelegramStatus(false);
        scheduleTelegramStatus();
        loadTargets();
        function refreshVisibleTargets(){if(!document.hidden && !document.querySelector('dialog[open]')) loadTargets().catch(()=>{});}
        window.addEventListener('focus',refreshVisibleTargets);
        setInterval(refreshVisibleTargets,15000);
    </script>
    """
    return render_layout("استهداف ومراقبة منتج", "targets", body, script, user=user)


def apply_affiliate(raw_url: str) -> str:
    if not raw_url or not AFFILIATE_CODE.strip():
        return raw_url
    parts = urlsplit(raw_url)
    q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != AFFILIATE_PARAM]
    q.append((AFFILIATE_PARAM, AFFILIATE_CODE.strip()))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), parts.fragment))


def format_time_ago(ts: Optional[float]) -> str:
    if not ts:
        return "الحين"
    try:
        if isinstance(ts, datetime):
            observed = (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)).timestamp()
        else:
            try: observed = float(ts)
            except (ValueError, TypeError):
                dt = datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
                observed = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
        diff = max(0, int(time.time() - observed))
    except (ValueError, TypeError, OverflowError):
        return "وقت غير متاح"
    if diff < 60:
        return "من شوي"
    if diff < 3600:
        return f"من {diff // 60} دقايق"
    if diff < 86400:
        return f"من {diff // 3600} ساعات"
    return f"من {diff // 86400} أيام"


def get_user_saved_keys(user_id: Optional[int]) -> list[str]:
    if not user_id:
        return []
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(_sql(conn, "SELECT deal_key FROM saved_deals WHERE user_id = ?"), (int(user_id),))
        keys = [_row_to_dict(r).get("deal_key") for r in cur.fetchall()]
        return [str(k) for k in keys if k is not None]
    except Exception:
        return []
    finally:
        conn.close()


def build_header_auth_html(user: Optional[dict]) -> str:
    """Text-first account actions; the strip itself is horizontally scrollable."""
    if not user:
        return '''
        <a href="/login/google" class="btn-primary nav-action-btn" aria-label="تسجيل الدخول بحساب جوجل">تسجيل الدخول بجوجل</a>
        <a href="/login" class="btn-outline nav-action-btn" aria-label="دخول إلى الحساب">دخول</a>
        '''
    display_name = user.get("name") or "حسابي"
    profile_conn = None
    try:
        profile_conn = get_db()
        profile_cur = profile_conn.cursor()
        profile_cur.execute("SELECT display_name FROM v5_profiles WHERE user_id=?", (int(user.get("id") or 0),))
        profile_row = profile_cur.fetchone()
        if profile_row and profile_row.get("display_name"):
            display_name = profile_row.get("display_name")
    except Exception:
        pass
    finally:
        if profile_conn is not None:
            try: profile_conn.close()
            except Exception: pass
    safe_name = html.escape(str(display_name))
    return f'''
        <a href="/used/new" class="btn-primary nav-action-btn" aria-label="إضافة إعلان مستعمل">إضافة إعلان</a>
        <a href="/my-used" class="btn-outline nav-action-btn" aria-label="إعلاناتي">إعلاناتي</a>
        <a href="/messages" class="btn-outline nav-action-btn" aria-label="محادثاتي">محادثاتي</a>
        <a href="/wishlist" class="btn-outline nav-action-btn" aria-label="المفضلة">المفضلة</a>
        <a class="nav-user-chip" href="/profile" title="ملفي الشخصي" aria-label="الملف الشخصي">الملف الشخصي · {safe_name}</a>
        <a href="/logout" class="btn-outline nav-action-btn" aria-label="تسجيل الخروج">خروج</a>
    '''

def build_notification_bell_html(user: Optional[dict]) -> str:
    if not user:
        return ""
    return '''
    <div class="seeda-notice-wrap" id="seedaNoticeWrap">
        <button type="button" class="seeda-notice-bell" id="seedaNoticeBell" aria-label="الإشعارات" aria-expanded="false" title="الإشعارات">
            <svg class="seeda-bell-icon" viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/></svg>
            <span class="seeda-notice-count" id="seedaNoticeCount" hidden></span>
        </button>
        <section class="seeda-notice-panel" id="seedaNoticePanel" hidden>
            <header><div><strong>إشعاراتك ✨</strong><small>كل جديد يوصلك هنا</small></div><a href="/notifications">عرض الكل</a></header>
            <div class="seeda-notice-list" id="seedaNoticeList"><p class="muted">جاري تحميل الإشعارات...</p></div>
            <a class="seeda-notice-footer" href="/notifications">فتح مركز الإشعارات ←</a>
        </section>
    </div>
    '''


NOTIFICATION_WIDGET_SCRIPT = r'''<script>(()=>{const bell=document.getElementById('seedaNoticeBell'),panel=document.getElementById('seedaNoticePanel'),badge=document.getElementById('seedaNoticeCount'),list=document.getElementById('seedaNoticeList'),wrap=document.getElementById('seedaNoticeWrap');if(!bell||!panel||!list)return;let busy=false;const icons={message:'💬',used_offer:'🤝',listing:'📦',price:'🎯',test:'🧪',system:'✨'};function badgeCount(n){const count=Math.max(0,Number(n)||0);badge.textContent=count>99?'99+':String(count);badge.hidden=count===0;bell.classList.toggle('has-unread',count>0)}function render(items){list.replaceChildren();if(!items||!items.length){const p=document.createElement('p');p.className='muted notice-empty';p.textContent='ما عندك إشعارات جديدة';list.append(p);return}for(const item of items.slice(0,12)){const row=document.createElement('a');row.className='seeda-notice-item '+(!item.read_at?'unread':'');const icon=document.createElement('span');icon.className='seeda-notice-icon';icon.textContent=icons[item.kind]||'🔔';const copy=document.createElement('span');copy.className='seeda-notice-copy';const title=document.createElement('strong');title.textContent=item.title||'إشعار جديد';const body=document.createElement('small');body.textContent=item.body||'';const time=document.createElement('small');try{time.textContent=new Date(Number(item.created_at)*1000).toLocaleString('ar-BH',{dateStyle:'short',timeStyle:'short'})}catch{time.textContent=''}copy.append(title,body,time);row.append(icon,copy);const link=String(item.link||'');row.href=(link.startsWith('/')&&!link.startsWith('//'))?link:'/notifications';list.append(row)}}async function refresh(markSeen){if(busy)return;busy=true;try{const r=await fetch('/api/notifications',{cache:'no-store'});if(!r.ok)throw Error();const d=await r.json();render(d.items||[]);badgeCount(d.unread||0);if(markSeen&&Number(d.unread||0)>0){const m=await fetch('/api/notifications/read',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});if(m.ok){badgeCount(0);list.querySelectorAll('.seeda-notice-item').forEach(row=>row.classList.remove('unread'))}}}catch{list.textContent='تعذر تحميل الإشعارات، جرّب مرة ثانية.'}finally{busy=false}}bell.addEventListener('click',async ev=>{ev.preventDefault();ev.stopPropagation();const open=panel.hidden;panel.hidden=!open;bell.setAttribute('aria-expanded',String(open));if(open){panel.style.zIndex='10050';if(window.matchMedia&&window.matchMedia('(max-width:640px)').matches){panel.style.position='fixed';panel.style.top='calc(env(safe-area-inset-top, 0px) + 62px)';panel.style.right='10px';panel.style.left='10px';panel.style.width='auto';panel.style.maxHeight='calc(100dvh - 82px)'}await refresh(true)}});document.addEventListener('click',ev=>{if(wrap&&!wrap.contains(ev.target)){panel.hidden=true;bell.setAttribute('aria-expanded','false')}});document.addEventListener('keydown',ev=>{if(ev.key==='Escape'){panel.hidden=true;bell.setAttribute('aria-expanded','false')}});refresh(false);})();</script>'''



def resolve_local_product_image(sku: Any, store: Any) -> str:
    sku_str = str(sku or "").strip()
    store_str = str(store or "").strip().lower()
    if sku_str and store_str:
        safe_sku = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in sku_str)
        safe_store = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in store_str)
        if safe_sku and safe_store:
            prod_dir = STATIC_DIR / "products" / safe_store
            if prod_dir.exists():
                match_img = next(prod_dir.glob(f"{safe_sku}_*.*"), None)
                if match_img and match_img.is_file() and match_img.stat().st_size > 300:
                    return f"/static/products/{safe_store}/{match_img.name}"
    if store_str == "microless_bh":
        if sku_str:
            safe_sku = "".join(ch for ch in sku_str if ch.isalnum() or ch in {"_", "-"})
            if safe_sku:
                for ext in (".jpg", ".jpeg", ".png", ".webp"):
                    img_file = MICROLESS_IMAGES_DIR / f"{safe_sku}{ext}"
                    if img_file.exists() and img_file.stat().st_size > 500:
                        return f"/static/images/microless/{safe_sku}{ext}"
        if (STATIC_DIR / "microless_bh.png").exists():
            return "/static/microless_bh.png"
    elif store_str == "aivi_bh":
        ensure_aivi_bh_image()
        if AIVI_IMAGE_PATH.exists():
            return "/static/aivi_bh.png"
    elif store_str == "soko_bh":
        ensure_soko_bh_image()
        if SOKO_IMAGE_PATH.exists():
            return "/static/soko_bh.png"
    elif store_str == "talabat_mart_bh":
        ensure_talabat_mart_bh_image()
        if TALABAT_MART_IMAGE_PATH.exists():
            return "/static/talabat_mart_bh.png"
    elif store_str == "flormar_bh":
        ensure_flormar_bh_image()
        if FLORMAR_IMAGE_PATH.exists():
            return "/static/flormar_bh.png"
    elif store_str == "ninja_bh":
        ensure_ninja_bh_image()
        if NINJA_IMAGE_PATH.exists():
            return "/static/ninja_bh.png"
    elif store_str == "asq_bh":
        ensure_asq_bh_image()
        if ASQ_IMAGE_PATH.exists():
            return "/static/asq_bh.png"
    elif store_str == "almajed4oud_bh":
        ensure_almajed4oud_bh_image()
        if ALMAJED_IMAGE_PATH.exists():
            return "/static/almajed4oud_bh.png"
    elif store_str == "bbw_bh":
        ensure_bbw_bh_image()
        if BBW_IMAGE_PATH.exists():
            return "/static/bbw_bh.png"
    elif store_str == "miniso_bh":
        ensure_miniso_bh_image()
        if MINISO_IMAGE_PATH.exists():
            return "/static/miniso_bh.png"
    return ""


def _parse_images_json(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw if x]
    try:
        arr = json.loads(str(raw))
        if isinstance(arr, list):
            return [str(x) for x in arr if x]
    except Exception:
        pass
    return []


def _delete_used_image_files(images_raw: Any) -> None:
    for img_url in _parse_images_json(images_raw):
        if not img_url.startswith("/static/uploads/used/"):
            continue
        fname = Path(img_url).name
        if not fname:
            continue
        target = (USED_UPLOADS_DIR / fname).resolve()
        try:
            if target.parent == USED_UPLOADS_DIR.resolve() and target.is_file():
                target.unlink(missing_ok=True)
        except Exception:
            pass


def _save_uploaded_used_image(upload: UploadFile) -> Optional[str]:
    """Validate, normalize and persist an actual image; never save HEIC bytes with a .jpg suffix."""
    if not upload or not upload.filename:
        return None
    ctype = (upload.content_type or "").lower().split(";", 1)[0].strip()
    ext_orig = Path(upload.filename).suffix.lower()
    # Accept image/* from modern phones/cameras. The actual bytes are still
    # decoded by Pillow (or an optional HEIF/AVIF plugin) before saving.
    known_image_ext = {
        ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff",
        ".heic", ".heif", ".avif"
    }
    if not (ctype.startswith("image/") or ext_orig in known_image_ext or ctype == "application/octet-stream"):
        return None
    try:
        raw_bytes = upload.file.read(8 * 1024 * 1024 + 1)
    except Exception:
        return None
    if not raw_bytes or len(raw_bytes) > 8 * 1024 * 1024:
        return None

    uid = f"{int(time.time())}_{uuid.uuid4().hex[:10]}"
    USED_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

    # Prefer Pillow so the saved file is verified, EXIF-rotated, browser-compatible,
    # and watermarked with the official root logo when that asset exists.
    if Image is not None:
        try:
            with Image.open(BytesIO(raw_bytes)) as probe:
                probe.verify()
            with Image.open(BytesIO(raw_bytes)) as source:
                if ImageOps is not None:
                    source = ImageOps.exif_transpose(source)
                if source.mode in ("RGBA", "P", "LA"):
                    rgba = source.convert("RGBA")
                    background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                    background.alpha_composite(rgba)
                    image = background.convert("RGB")
                else:
                    image = source.convert("RGB")
                if max(image.size) > 1600:
                    image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)

                logo_path = _seeda_logo_path()
                if logo_path and logo_path.is_file():
                    try:
                        with Image.open(logo_path) as logo_source:
                            mark = logo_source.convert("RGBA")
                        max_mark_w = max(54, int(image.width * 0.16))
                        max_mark_h = max(42, int(image.height * 0.16))
                        mark.thumbnail((max_mark_w, max_mark_h), Image.Resampling.LANCZOS)
                        alpha = mark.getchannel("A")
                        alpha = alpha.point(lambda value: int(value * 0.82))
                        mark.putalpha(alpha)
                        canvas = image.convert("RGBA")
                        margin = max(10, int(min(image.size) * 0.025))
                        canvas.alpha_composite(mark, (max(margin, image.width - mark.width - margin),
                                                      max(margin, image.height - mark.height - margin)))
                        image = canvas.convert("RGB")
                    except Exception:
                        pass
                elif ImageDraw is not None:
                    try:
                        draw = ImageDraw.Draw(image, "RGBA")
                        font_size = max(16, int(image.width * 0.035))
                        try:
                            font = ImageFont.truetype("DejaVuSans-Bold.ttf", font_size) if ImageFont else None
                        except Exception:
                            font = ImageFont.load_default() if ImageFont else None
                        label = "صيدة"
                        bbox = draw.textbbox((0, 0), label, font=font)
                        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
                        pad = max(7, int(font_size * 0.35))
                        margin = max(10, int(min(image.size) * 0.025))
                        x0 = max(margin, image.width - tw - pad * 2 - margin)
                        y0 = max(margin, image.height - th - pad * 2 - margin)
                        draw.rounded_rectangle((x0, y0, x0 + tw + pad * 2, y0 + th + pad * 2),
                                               radius=max(6, pad), fill=(15, 23, 42, 175),
                                               outline=(255, 255, 255, 150), width=1)
                        draw.text((x0 + pad, y0 + pad), label, font=font, fill=(255, 255, 255, 235))
                    except Exception:
                        pass

                out_name = f"{uid}.webp"
                out_path = USED_UPLOADS_DIR / out_name
                image.save(out_path, format="WEBP", quality=84, method=4)
                if out_path.is_file() and out_path.stat().st_size > 100:
                    return f"/static/uploads/used/{out_name}"
        except Exception:
            pass

    # Optional conversion fallback (for example, HEIC on an environment with a
    # configured image service). Validate the returned extension and output.
    if _service_compress_image is not None:
        try:
            compressed_bytes, ext = _service_compress_image(
                raw_bytes, output_format="WEBP", quality=82, max_width=1600
            )
            ext = str(ext or "webp").lower().lstrip(".")
            if ext not in {"jpg", "jpeg", "png", "webp"}:
                ext = "webp"
            if compressed_bytes:
                if Image is not None:
                    try:
                        with Image.open(BytesIO(compressed_bytes)) as converted:
                            image = converted.convert("RGB")
                        logo_path = _seeda_logo_path()
                        if logo_path and logo_path.is_file():
                            try:
                                with Image.open(logo_path) as logo_source:
                                    mark = logo_source.convert("RGBA")
                                mark.thumbnail((max(54, int(image.width * .16)), max(42, int(image.height * .16))), Image.Resampling.LANCZOS)
                                alpha = mark.getchannel("A").point(lambda value: int(value * .82))
                                mark.putalpha(alpha)
                                canvas = image.convert("RGBA")
                                margin = max(10, int(min(image.size) * .025))
                                canvas.alpha_composite(mark, (max(margin, image.width-mark.width-margin), max(margin, image.height-mark.height-margin)))
                                image = canvas.convert("RGB")
                            except Exception:
                                pass
                        elif ImageDraw is not None:
                            draw = ImageDraw.Draw(image, "RGBA")
                            font = ImageFont.load_default() if ImageFont else None
                            label = "صيدة"
                            bbox = draw.textbbox((0,0), label, font=font)
                            tw,th=bbox[2]-bbox[0],bbox[3]-bbox[1]
                            pad=8;margin=max(10,int(min(image.size)*.025))
                            x0=max(margin,image.width-tw-pad*2-margin);y0=max(margin,image.height-th-pad*2-margin)
                            draw.rounded_rectangle((x0,y0,x0+tw+pad*2,y0+th+pad*2),radius=8,fill=(15,23,42,175),outline=(255,255,255,150))
                            draw.text((x0+pad,y0+pad),label,font=font,fill=(255,255,255,235))
                        out_name = f"{uid}.webp"
                        out_path = USED_UPLOADS_DIR / out_name
                        image.save(out_path, format="WEBP", quality=84, method=4)
                        if out_path.is_file() and out_path.stat().st_size > 100:
                            return f"/static/uploads/used/{out_name}"
                    except Exception:
                        pass
                out_name = f"{uid}.{ext}"
                out_path = USED_UPLOADS_DIR / out_name
                out_path.write_bytes(compressed_bytes)
                if out_path.is_file() and out_path.stat().st_size > 100:
                    return f"/static/uploads/used/{out_name}"
        except Exception:
            pass

    # Without a decoder/converter, only accept files whose bytes match a safe
    # browser image signature. Unsupported HEIC is rejected instead of mislabelled.
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        safe_ext = ".jpg"
    elif raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        safe_ext = ".png"
    elif len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        safe_ext = ".webp"
    else:
        return None
    out_name = f"{uid}{safe_ext}"
    out_path = USED_UPLOADS_DIR / out_name
    try:
        out_path.write_bytes(raw_bytes)
        if out_path.is_file() and out_path.stat().st_size == len(raw_bytes):
            return f"/static/uploads/used/{out_name}"
    except Exception:
        pass
    return None


def _apply_seeda_watermark(image):
    """Apply a small official logo watermark, with a branded text fallback."""
    image = image.convert("RGB")
    logo_path = _seeda_logo_path()
    if logo_path and logo_path.is_file():
        try:
            with Image.open(logo_path) as logo_source:
                mark = logo_source.convert("RGBA")
            mark.thumbnail((max(54, int(image.width * .16)), max(42, int(image.height * .16))), Image.Resampling.LANCZOS)
            mark.putalpha(mark.getchannel("A").point(lambda value: int(value * .82)))
            canvas = image.convert("RGBA")
            margin = max(10, int(min(image.size) * .025))
            canvas.alpha_composite(mark, (max(margin, image.width-mark.width-margin),
                                          max(margin, image.height-mark.height-margin)))
            return canvas.convert("RGB")
        except Exception:
            pass
    if ImageDraw is not None:
        try:
            draw = ImageDraw.Draw(image, "RGBA")
            font_size = max(16, int(image.width * .035))
            try:
                font = ImageFont.truetype("DejaVuSans-Bold.ttf", font_size) if ImageFont else None
            except Exception:
                font = ImageFont.load_default() if ImageFont else None
            label = "صيدة"
            bbox = draw.textbbox((0, 0), label, font=font)
            tw, th = bbox[2]-bbox[0], bbox[3]-bbox[1]
            pad = max(7, int(font_size * .35))
            margin = max(10, int(min(image.size) * .025))
            x0 = max(margin, image.width-tw-pad*2-margin)
            y0 = max(margin, image.height-th-pad*2-margin)
            draw.rounded_rectangle((x0,y0,x0+tw+pad*2,y0+th+pad*2), radius=max(6,pad),
                                   fill=(15,23,42,175), outline=(255,255,255,150), width=1)
            draw.text((x0+pad,y0+pad), label, font=font, fill=(255,255,255,235))
        except Exception:
            pass
    return image


def ensure_used_image_watermarks():
    """One-time migration for used-market images uploaded before watermarking was enforced."""
    if Image is None:
        return
    USED_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    marker = USED_UPLOADS_DIR / ".seeda-watermark-v1"
    if marker.exists():
        return
    for path in USED_UPLOADS_DIR.iterdir():
        if not path.is_file() or path.name.startswith(".") or path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
            continue
        try:
            with Image.open(path) as source:
                image = ImageOps.exif_transpose(source) if ImageOps is not None else source.copy()
                image = _apply_seeda_watermark(image)
                fmt = {".jpg":"JPEG",".jpeg":"JPEG",".png":"PNG",".webp":"WEBP"}[path.suffix.lower()]
                temp_path = path.with_name(path.stem + ".watermark-tmp" + path.suffix.lower())
                save_options = {"quality": 84, "optimize": True} if fmt in {"JPEG","WEBP"} else {"optimize": True}
                image.save(temp_path, format=fmt, **save_options)
            os.replace(temp_path, path)
        except Exception:
            logging.getLogger(__name__).warning("Used-market watermark migration skipped %s", path.name)
    try:
        marker.write_text("v1", encoding="utf-8")
    except Exception:
        pass


def _clean_bh_phone(raw_phone: str) -> str:
    digits = re.sub(r"\D+", "", str(raw_phone or ""))
    if not digits:
        return ""
    if digits.startswith("00973"):
        digits = digits[2:]
    elif len(digits) == 8:
        digits = "973" + digits
    return digits


def _find_matching_new_products(title: str, limit: int = 3) -> list[dict[str, Any]]:
    words = [w.strip() for w in re.split(r"[\s\-_/|,()]+", str(title or "")) if len(w.strip()) >= 3]
    stop = {"للبيع", "مستعمل", "نظيف", "جديد", "بحالة", "ممتازة", "جيدة", "كرتون", "ضمان", "used", "for", "sale", "with", "box", "new"}
    keywords = [w for w in words if w.lower() not in stop][:4]
    if not keywords:
        return []
    conn = get_db()
    cur = conn.cursor()
    like_op = "ILIKE" if (getattr(conn, "kind", "") == "pg" or is_pg()) else "LIKE"
    try:
        clauses = [f"name {like_op} ?" for _ in keywords]
        params: list[Any] = [f"%{kw}%" for kw in keywords]
        sql_q = f"""
            SELECT sku, store, name, current_price, old_price, discount_pct, product_url, image_url
            FROM products
            WHERE COALESCE(in_stock, 1) = 1 AND ({' AND '.join(clauses)})
            ORDER BY current_price ASC
            LIMIT ?
        """
        cur.execute(_sql(conn, sql_q), params + [limit])
        rows = [_row_to_dict(r) for r in cur.fetchall()]
        if not rows and len(keywords) >= 2:
            clauses2 = [f"name {like_op} ?" for _ in keywords[:2]]
            params2: list[Any] = [f"%{kw}%" for kw in keywords[:2]]
            sql_q2 = f"""
                SELECT sku, store, name, current_price, old_price, discount_pct, product_url, image_url
                FROM products
                WHERE COALESCE(in_stock, 1) = 1 AND ({' AND '.join(clauses2)})
                ORDER BY current_price ASC
                LIMIT ?
            """
            cur.execute(_sql(conn, sql_q2), params2 + [limit])
            rows = [_row_to_dict(r) for r in cur.fetchall()]
        for r in rows:
            st_k = (r.get("store") or "noon_bh").strip()
            dec = STORE_META.get(st_k, {}).get("decimals", 2)
            r["store_label"] = STORE_META.get(st_k, {}).get("label", st_k)
            r["price_fmt"] = f"{float(r.get('current_price') or 0):.{dec}f}"
            r["affiliate_url"] = apply_affiliate(str(r.get("product_url") or ""))
        return rows
    except Exception:
        return []
    finally:
        conn.close()


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok", "service": "seeda_bh"}


@app.get("/img-proxy", include_in_schema=False)
def img_proxy(url: str = Query(..., min_length=5)):
    target = url.strip()
    if target.startswith("//"):
        target = "https:" + target
    parsed = urlparse(target)
    if parsed.scheme not in {"http", "https"}:
        return Response(status_code=400)
    host = (parsed.netloc or "").lower()
    if (
        host not in ALLOWED_PROXY_HOSTS
        and not host.endswith(".microless.com")
        and not host.endswith(".alershadonline.com")
        and not host.endswith(".alnasser.net")
        and not host.endswith(".randbfashion.com")
        and not host.endswith(".shopify.com")
        and not host.endswith(".albayanperfumes.com")
        and not host.endswith(".akinoncloudcdn.com")
        and not host.endswith(".ramezshopping.com")
        and not host.endswith(".hypermax.com.bh")
        and not host.endswith(".mafrservices.com")
        and not host.endswith(".mafretailproxy.com")
        and not host.endswith(".amazonaws.com")
        and not host.endswith(".ansargallery.bh")
        and not host.endswith(".baraka-sports.com")
        and not host.endswith(".namshi.com")
        and not host.endswith(".nooncdn.com")
        and not host.endswith(".aivi.com")
        and not host.endswith(".sokostore.com")
        and not host.endswith(".talabat.com")
        and not host.endswith(".dhmedia.io")
        and not host.endswith(".flormarbh.com")
        and not host.endswith(".ananinja.com")
        and not host.endswith(".abdulsamadalqurashi.com")
        and not host.endswith(".almajed4oud.com")
        and not host.endswith(".salla.sa")
        and not host.endswith(".bathandbodyworks.com.bh")
        and not host.endswith(".alshaya.com")
        and not host.endswith(".miniso-bh.com")
    ):
        return Response(status_code=403)

    if "microless.com" in host:
        referer = "https://bahrain.microless.com/"
    elif "alershadonline.com" in host:
        referer = "https://bahrain.alershadonline.com/"
    elif "alnasser.net" in host:
        referer = "https://bh.alnasser.net/"
    elif "randbfashion.com" in host:
        referer = "https://randbfashion.com/"
    elif "albayanperfumes.com" in host:
        referer = "https://albayanperfumes.com/"
    elif "ansargallery.bh" in host:
        referer = "https://www.ansargallery.bh/"
    elif "baraka-sports.com" in host:
        referer = "https://baraka-sports.com/"
    elif "hypermax.com.bh" in host or "mafrservices.com" in host or "mafretailproxy.com" in host:
        referer = "https://www.hypermax.com.bh/"
    elif "ramezshopping.com" in host or "amazonaws.com" in host:
        referer = "https://ramezshopping.com/"
    elif "akinoncloudcdn.com" in host or "luluhypermarket.com" in host:
        referer = "https://gcc.luluhypermarket.com/"
    elif "namshi.com" in host or "nooncdn.com" in host:
        referer = "https://www.namshi.com/"
    elif "aivi.com" in host:
        referer = "https://ar-bh.aivi.com/"
    elif "sokostore.com" in host:
        referer = "https://sokostore.com/"
    elif "talabat.com" in host or "dhmedia.io" in host:
        referer = "https://www.talabat.com/"
    elif "flormarbh.com" in host or "shopify.com" in host:
        referer = "https://flormarbh.com/"
    elif "ananinja.com" in host:
        referer = "https://ananinja.com/bh/ar"
    elif "almajed4oud.com" in host:
        referer = "https://bh.almajed4oud.com/"
    elif "abdulsamadalqurashi.com" in host or "salla.sa" in host:
        referer = "https://bh.abdulsamadalqurashi.com/"
    elif "bathandbodyworks.com.bh" in host or "alshaya.com" in host:
        referer = "https://www.bathandbodyworks.com.bh/"
    elif "miniso-bh.com" in host:
        referer = "https://miniso-bh.com/"
    else:
        referer = f"{parsed.scheme}://{host}/"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Referer": referer,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }

    content = b""
    content_type = "image/jpeg"
    fetched_ok = False

    try:
        from curl_cffi import requests as c_req
        c_resp = c_req.get(target, headers=headers, impersonate="chrome124", timeout=15)
        ctype = (c_resp.headers.get("Content-Type") or "").lower()
        if c_resp.status_code == 200 and c_resp.content and "text/html" not in ctype:
            content = c_resp.content
            content_type = c_resp.headers.get("Content-Type") or "image/jpeg"
            fetched_ok = True
    except Exception:
        fetched_ok = False

    if not fetched_ok:
        try:
            resp = requests.get(target, headers=headers, timeout=12)
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if resp.ok and resp.content and "text/html" not in ctype:
                content = resp.content
                content_type = resp.headers.get("Content-Type") or "image/jpeg"
                fetched_ok = True
        except Exception:
            fetched_ok = False

    if not fetched_ok or not content:
        return Response(status_code=502)

    return Response(
        content=content,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/favicon.ico", include_in_schema=False)
@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    logo_path = BASE_DIR / "logo.png"
    if logo_path.is_file():
        return FileResponse(str(logo_path), media_type="image/png")
    svg = r"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
      <rect width="64" height="64" rx="16" fill="#CE1126"/>
      <path d="M0 0 H22 L34 10.6 L22 21.3 L34 32 L22 42.6 L34 53.3 L22 64 H0 Z" fill="#FFFFFF"/>
      <circle cx="43" cy="32" r="10" fill="#FFD166"/>
      <circle cx="43" cy="32" r="4" fill="#CE1126"/>
    </svg>"""
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/logo.png", include_in_schema=False)
def serve_logo():
    logo_path = BASE_DIR / "logo.png"
    if logo_path.is_file():
        return FileResponse(str(logo_path), media_type="image/png")
    return Response(status_code=404)


def normalize_search_text(value: Any) -> str:
    """Normalize Arabic/English search input without requiring exact spelling."""
    text = str(value or "").strip().lower()
    text = text.translate(str.maketrans({
        "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
        "ؤ": "و", "ئ": "ي", "ى": "ي", "ة": "ه", "ـ": "",
    }))
    text = re.sub(r"[\u064b-\u065f\u0670]", "", text)
    text = re.sub(r"[^\w\u0600-\u06ff]+", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def _sql_normalized_search_expression(expression: str) -> str:
    """SQLite/PostgreSQL-compatible Arabic normalization for catalog search."""
    replacements = [("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ٱ", "ا"),
                    ("ؤ", "و"), ("ئ", "ي"), ("ى", "ي"), ("ة", "ه"), ("ـ", "")]
    for source, target in replacements:
        expression = f"REPLACE({expression}, '{source}', '{target}')"
    for mark in "ًٌٍَُِّْٰ":
        expression = f"REPLACE({expression}, '{mark}', '')"
    return f"LOWER({expression})"


_SEARCH_SYNONYMS = {
    "ايفون": ("ايفون", "iphone", "ابل", "apple"),
    "iphone": ("iphone", "ايفون", "ابل", "apple"),
    "ابل": ("ابل", "apple", "ايفون", "iphone"),
    "apple": ("apple", "ابل", "ايفون", "iphone"),
    "برو": ("برو", "pro"), "pro": ("pro", "برو"),
    "ماكس": ("ماكس", "max"), "max": ("max", "ماكس"),
    "سامسونج": ("سامسونج", "samsung", "galaxy", "جالاكسي"),
    "samsung": ("samsung", "سامسونج", "galaxy", "جالاكسي"),
    "جالاكسي": ("جالاكسي", "galaxy", "samsung", "سامسونج"),
    "galaxy": ("galaxy", "جالاكسي", "samsung", "سامسونج"),
}

_PHONE_ACCESSORY_TERMS = (
    "جراب", "كفر", "حافظة", "غطاء", "واقي", "حمايه", "شاشه", "زجاج",
    "case", "cover", "protector", "screen", "charger", "شاحن", "كابل",
    "كابلات", "cable", "adapter", "محول", "باور بنك", "power bank",
    "سماعه", "سماعات", "headphone", "earbuds", "holder", "stand",
    "عدسه", "lens", "battery", "بطاريه", "اكسسوار", "اكسسوارات", "accessory",
)


def _search_variants(term: str) -> tuple[str, ...]:
    variants = _SEARCH_SYNONYMS.get(term, (term,))
    return tuple(dict.fromkeys(normalize_search_text(v) for v in variants if v))


def _is_specific_iphone_model(terms: list[str]) -> bool:
    has_iphone = any(t in {"ايفون", "iphone", "ابل", "apple"} for t in terms)
    has_model_number = any(re.fullmatch(r"(?:1[0-9]|[2-9])", t) for t in terms)
    return has_iphone and has_model_number


def _query_requests_accessory(terms: list[str]) -> bool:
    accessory_terms = {normalize_search_text(term) for term in _PHONE_ACCESSORY_TERMS}
    return any(normalize_search_text(term) in accessory_terms for term in terms)


def _store_where_clause(store: str) -> tuple[str, list[Any]]:
    st_clean = (store or "").strip().lower()
    if not st_clean:
        return "", []
    if st_clean == "sharafdg_bh":
        return " AND LOWER(TRIM(COALESCE(store, ''))) IN ('sharafdg_bh', 'sharaf_bh')", []
    return " AND LOWER(TRIM(COALESCE(store, ''))) = ?", [st_clean]


@app.get("/api/summary")
def api_summary(store: str = "", include_oos: int = 0):
    cache_key = f"{store.strip().lower()}|{int(include_oos)}"
    now = time.time()
    cached = _SUMMARY_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _SUMMARY_CACHE_TTL:
        return JSONResponse(content=cached[1], headers={"Cache-Control": "public, max-age=30"})

    conn = get_db()
    cur = conn.cursor()
    stock_where = "" if include_oos == 1 else "WHERE COALESCE(in_stock, 1) = 1"
    stock_and = "" if include_oos == 1 else "AND COALESCE(in_stock, 1) = 1"

    cur.execute(_sql(conn, """
        SELECT
            COUNT(*) AS total_all,
            SUM(CASE WHEN COALESCE(in_stock, 1) = 1 THEN 1 ELSE 0 END) AS total_in_stock,
            SUM(CASE WHEN is_real_deal = 1 AND COALESCE(in_stock, 1) = 1 THEN 1 ELSE 0 END) AS real_in_stock,
            SUM(CASE WHEN is_real_deal = 1 THEN 1 ELSE 0 END) AS real_all
        FROM products
    """))
    agg = _row_to_dict(cur.fetchone())
    total_all = int(agg.get("total_all") or 0)
    total_active = total_all if include_oos == 1 else int(agg.get("total_in_stock") or 0)
    real_deals = int((agg.get("real_all") if include_oos == 1 else agg.get("real_in_stock")) or 0)

    cur.execute(_sql(conn, f"SELECT COALESCE(MAX(discount_pct), 0) AS max_d, MAX(updated_at) AS last_u FROM products {stock_where}"))
    row = _row_to_dict(cur.fetchone())
    max_disc = round(float(row.get("max_d") or 0), 1)
    last_updated = row.get("last_u")

    cur.execute(_sql(conn, f"""
        SELECT store, COUNT(*) AS cnt, COALESCE(MAX(discount_pct), 0) AS max_disc, MAX(updated_at) AS last_u
        FROM products
        {stock_where}
        GROUP BY store
    """))
    stores_stats = {}
    for raw_r in cur.fetchall():
        r = _row_to_dict(raw_r)
        st_key = (r.get("store") or "noon_bh").strip()
        stores_stats[st_key] = {
            "count": int(r.get("cnt") or 0),
            "max_discount": round(float(r.get("max_disc") or 0), 1),
            "last_updated_text": format_time_ago(r.get("last_u")),
        }

    st_clause, st_params = _store_where_clause(store)
    cur.execute(
        _sql(conn, f"""
            SELECT category, COUNT(*) AS cnt, COALESCE(MAX(discount_pct), 0) AS max_disc
            FROM products
            WHERE category IS NOT NULL AND category != '' {stock_and} {st_clause}
            GROUP BY category
            ORDER BY cnt DESC
        """),
        st_params,
    )
    categories = []
    for raw_r in cur.fetchall():
        r = _row_to_dict(raw_r)
        categories.append({
            "name": r.get("category"),
            "count": int(r.get("cnt") or 0),
            "max_discount": round(float(r.get("max_disc") or 0), 0),
        })

    try:
        cur.execute(_sql(conn, "SELECT COUNT(*) AS cnt FROM used_listings WHERE status = 'approved' AND COALESCE(is_sold, 0) = 0"))
        used_active_count = int(_row_to_dict(cur.fetchone()).get("cnt") or 0)
    except Exception:
        used_active_count = 0

    conn.close()
    payload = {
        "total_all": total_all,
        "total_active": total_active,
        "real_deals": real_deals,
        "used_active_count": used_active_count,
        "max_discount": max_disc,
        "last_updated_text": format_time_ago(last_updated),
        "stores": stores_stats,
        "categories": categories,
    }
    _SUMMARY_CACHE[cache_key] = (now, payload)
    return JSONResponse(content=payload, headers={"Cache-Control": "public, max-age=30"})


@app.get("/api/products")
def api_products(
    request: Request,
    q: str = "",
    category: str = "",
    store: str = "",
    real_only: int = 0,
    lowest_only: int = 0,
    include_oos: int = 0,
    min_discount: float = 0,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    drop_24h: int = 0,
    sort: str = "recent",
    page: int = Query(1, ge=1),
    limit: int = Query(24, ge=1, le=100),
):
    user = get_current_user(request)
    saved_keys = set(get_user_saved_keys(user["id"] if user else None))

    conn = get_db()
    cur = conn.cursor()

    like_op = "ILIKE" if (getattr(conn, "kind", "") == "pg" or is_pg()) else "LIKE"
    where: list[str] = [] if include_oos == 1 else ["COALESCE(in_stock, 1) = 1"]
    params: list[Any] = []

    search_order_prefix = ""
    search_order_params: list[Any] = []
    if q.strip():
        normalized_q = normalize_search_text(q)
        search_terms = [term for term in re.findall(r"[\w]+", normalized_q, flags=re.UNICODE) if term]
        search_terms = list(dict.fromkeys(search_terms[:8]))
        if search_terms:
            name_expr = _sql_normalized_search_expression("COALESCE(name, '')")
            all_fields_expr = _sql_normalized_search_expression(
                "COALESCE(name, '') || ' ' || COALESCE(sku, '') || ' ' || "
                "COALESCE(category, '') || ' ' || COALESCE(store, '')"
            )
            specific_iphone = _is_specific_iphone_model(search_terms)
            target_expr = name_expr if specific_iphone else all_fields_expr
            term_clauses = []
            for term in search_terms:
                variants = _search_variants(term)
                variant_clauses = []
                for variant in variants:
                    escaped = variant.replace("!", "!!").replace("%", "!%").replace("_", "!_")
                    variant_clauses.append(f"{target_expr} LIKE ? ESCAPE '!'")
                    params.append(f"%{escaped}%")

                # Arabic store names are not always present in the product row; allow
                # their internal store key only as the match for that particular token.
                if not specific_iphone:
                    matched_store_keys = []
                    for store_key, meta in STORE_META.items():
                        store_text = normalize_search_text(
                            f"{meta.get('label', '')} {meta.get('badge', '')} {store_key}"
                        )
                        if any(variant and variant in store_text for variant in variants):
                            matched_store_keys.append(store_key)
                    if matched_store_keys:
                        placeholders = ",".join("?" for _ in matched_store_keys)
                        variant_clauses.append(f"LOWER(TRIM(COALESCE(store, ''))) IN ({placeholders})")
                        params.extend(matched_store_keys)
                term_clauses.append("(" + " OR ".join(variant_clauses) + ")")

            # Every meaningful search token must match. Specific iPhone model searches
            # match product titles only, so 'pro'/'max' cannot pull in unrelated departments.
            where.append("(" + " AND ".join(term_clauses) + ")")

            if specific_iphone and not _query_requests_accessory(search_terms):
                accessory_checks = []
                for word in _PHONE_ACCESSORY_TERMS:
                    accessory_checks.append(f"{name_expr} NOT LIKE ? ESCAPE '!'")
                    normalized_word = normalize_search_text(word)
                    escaped = normalized_word.replace("!", "!!").replace("%", "!%").replace("_", "!_")
                    params.append(f"%{escaped}%")
                where.append("(" + " AND ".join(accessory_checks) + ")")

            escaped_phrase = normalized_q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
            search_order_prefix = f"CASE WHEN {name_expr} LIKE ? ESCAPE '!' THEN 0 ELSE 1 END, "
            search_order_params.append(f"%{escaped_phrase}%")
    if category.strip():
        where.append("category = ?")
        params.append(category.strip())
    if store.strip():
        st_clean = store.strip().lower()
        if st_clean == "sharafdg_bh":
            where.append("LOWER(TRIM(COALESCE(store, ''))) IN ('sharafdg_bh', 'sharaf_bh')")
        else:
            where.append("LOWER(TRIM(COALESCE(store, ''))) = ?")
            params.append(st_clean)
    if real_only == 1:
        where.append("is_real_deal = 1")
    if lowest_only == 1:
        where.append("current_price <= lowest_price AND lowest_price < highest_price")
    if drop_24h == 1:
        where.append("last_price_change_at >= ? AND discount_pct > 0")
        params.append(time.time() - 86400)
    if min_discount > 0:
        where.append("discount_pct >= ?")
        params.append(min_discount)
    if min_price is not None and min_price >= 0:
        where.append("current_price >= ?")
        params.append(float(min_price))
    if max_price is not None and max_price > 0:
        where.append("current_price <= ?")
        params.append(float(max_price))

    where_sql = (" WHERE " + " AND ".join(where)) if where else ""

    order_map = {
        "recent": "last_price_change_at DESC, updated_at DESC, sku ASC",
        "discount": "discount_pct DESC, current_price ASC, sku ASC",
        "price_asc": "current_price ASC, sku ASC",
        "price_desc": "current_price DESC, sku ASC",
        "real": "is_real_deal DESC, discount_pct DESC, sku ASC",
    }
    order_sql = order_map.get(sort, order_map["recent"])
    if search_order_prefix:
        order_sql = search_order_prefix + order_sql

    cur.execute(_sql(conn, f"SELECT COUNT(*) AS cnt FROM products{where_sql}"), params)
    total = int(_row_to_dict(cur.fetchone()).get("cnt", 0) or 0)

    offset = (page - 1) * limit
    cur.execute(
        _sql(conn, f"""
            SELECT sku, store, name, category, image_url, product_url,
                   current_price, old_price, discount_pct,
                   lowest_price, highest_price, avg_price,
                   is_real_deal, COALESCE(in_stock, 1) AS in_stock,
                   last_price_change_at, updated_at
            FROM products
            {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
        """),
        params + search_order_params + [limit, offset],
    )
    items = []
    for raw_r in cur.fetchall():
        d = _row_to_dict(raw_r)
        st_key = (d.get("store") or ("ansar_bh" if str(d.get("sku") or "").startswith("ANSAR_") else "noon_bh")).strip()
        dec = STORE_META.get(st_key, {}).get("decimals", 2)
        d["store"] = st_key
        local_img = resolve_local_product_image(d.get("sku"), st_key)
        if local_img:
            d["image_url"] = local_img
        elif st_key == "microless_bh" and (STATIC_DIR / "microless_bh.png").exists():
            d["image_url"] = "/static/microless_bh.png"
        elif st_key == "aivi_bh" and not (d.get("image_url") or "").strip():
            d["image_url"] = "/static/aivi_bh.png"
        elif st_key == "soko_bh" and not (d.get("image_url") or "").strip():
            d["image_url"] = "/static/soko_bh.png"
        elif st_key == "talabat_mart_bh" and not (d.get("image_url") or "").strip():
            d["image_url"] = "/static/talabat_mart_bh.png"
        elif st_key == "flormar_bh" and not (d.get("image_url") or "").strip():
            d["image_url"] = "/static/flormar_bh.png"
        elif st_key == "ninja_bh" and not (d.get("image_url") or "").strip():
            d["image_url"] = "/static/ninja_bh.png"
        elif st_key == "asq_bh" and not (d.get("image_url") or "").strip():
            d["image_url"] = "/static/asq_bh.png"
        elif st_key == "almajed4oud_bh" and not (d.get("image_url") or "").strip():
            d["image_url"] = "/static/almajed4oud_bh.png"
        elif st_key == "bbw_bh" and not (d.get("image_url") or "").strip():
            d["image_url"] = "/static/bbw_bh.png"
        elif st_key == "miniso_bh" and not (d.get("image_url") or "").strip():
            d["image_url"] = "/static/miniso_bh.png"

        curr_p = round(float(d.get("current_price") or 0), dec)
        low_p = round(float(d.get("lowest_price") or curr_p), dec)
        high_p = round(float(d.get("highest_price") or curr_p), dec)
        avg_p = round(float(d.get("avg_price") or curr_p), dec)

        d["current_price"] = curr_p
        d["old_price"] = round(float(d["old_price"]), dec) if d.get("old_price") is not None else None
        d["discount_pct"] = float(d.get("discount_pct") or 0)
        d["lowest_price"] = low_p
        d["highest_price"] = high_p
        d["avg_price"] = avg_p
        d["vs_avg_pct"] = round(((avg_p - curr_p) / avg_p) * 100, 1) if avg_p > 0 and curr_p < avg_p else 0.0
        d["affiliate_url"] = apply_affiliate(d.get("product_url") or "")
        d["updated_ago"] = format_time_ago(d.get("last_price_change_at") or d.get("updated_at"))
        d["is_lowest_now"] = 1 if curr_p <= low_p and low_p < high_p else 0
        d["is_saved"] = 1 if str(d.get("sku")) in saved_keys else 0
        items.append(d)

    conn.close()
    return {
        "total": total,
        "page": page,
        "limit": limit,
        "pages": max(1, (total + limit - 1) // limit),
        "items": items,
    }


@app.get("/api/history/{sku}")
def api_history(sku: str):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(_sql(conn, "SELECT * FROM products WHERE sku = ?"), (sku,))
    prod = cur.fetchone()
    if not prod:
        conn.close()
        return JSONResponse(status_code=404, content={"error": "هالمنتج مو موجود الحين"})

    prod_dict = _row_to_dict(prod)
    st_key = (prod_dict.get("store") or ("ansar_bh" if str(prod_dict.get("sku") or "").startswith("ANSAR_") else "noon_bh")).strip()
    dec = STORE_META.get(st_key, {}).get("decimals", 2)

    cur.execute(
        _sql(conn, "SELECT price, recorded_at FROM price_history WHERE sku = ? ORDER BY recorded_at ASC"),
        (sku,),
    )
    hist = []
    last_price_seen = None
    last_ts_seen = 0.0
    for raw_r in cur.fetchall():
        r = _row_to_dict(raw_r)
        p_val = round(float(r.get("price") or 0), dec)
        ts_val = float(r.get("recorded_at") or 0)
        if last_price_seen is not None and p_val == last_price_seen and (ts_val - last_ts_seen) < 600:
            continue
        last_price_seen = p_val
        last_ts_seen = ts_val
        hist.append({
            "price": p_val,
            "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(ts_val)),
        })
    conn.close()

    curr_p = float(prod_dict.get("current_price") or 0)
    avg_p = float(prod_dict.get("avg_price") or curr_p)
    low_p = float(prod_dict.get("lowest_price") or curr_p)
    vs_avg_pct = round(((avg_p - curr_p) / avg_p) * 100, 1) if avg_p > 0 and curr_p < avg_p else 0.0

    if prod_dict.get("is_real_deal") or vs_avg_pct >= 12:
        verdict = f"🔥 صيدة حقيقية — أقل من متوسط السعر بـ {vs_avg_pct}%"
    elif curr_p <= low_p and len(hist) > 1:
        verdict = "📉 واصل لأرخص سعر مسجّل له"
    elif avg_p > 0 and curr_p > avg_p * 1.05:
        verdict = "⚠️ السعر الحين أعلى من متوسطه المعتاد"
    else:
        verdict = "📊 سعر طبيعي ضمن النطاق المعتاد"

    prod_dict["store"] = st_key
    prod_dict["vs_avg_pct"] = vs_avg_pct
    prod_dict["verdict"] = verdict
    prod_dict["affiliate_url"] = apply_affiliate(prod_dict.get("product_url") or "")
    return {"product": prod_dict, "history": hist}


@app.get("/api/wishlist")
def api_wishlist_list(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized", "items": []})

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            _sql(
                conn,
                """
                SELECT s.deal_key, s.title, s.price, s.url, s.target_price, s.created_at,
                       p.current_price AS live_price, p.store AS live_store, p.image_url AS image_url
                FROM saved_deals s
                LEFT JOIN products p ON p.sku = s.deal_key
                WHERE s.user_id = ?
                ORDER BY s.created_at DESC
                """,
            ),
            (int(user["id"]),),
        )
        items = []
        for raw_r in cur.fetchall():
            r = _row_to_dict(raw_r)
            r["url"] = apply_affiliate(sf.safe_url(r.get("url")))
            r["image_url"] = sf.safe_url(r.get("image_url")) or resolve_local_product_image(r.get("deal_key"), r.get("live_store")) or "/favicon.svg"
            r["saved_ago"] = format_time_ago(r.get("created_at"))
            items.append(r)
        from fastapi.encoders import jsonable_encoder
        return JSONResponse(jsonable_encoder({"ok": True, "count": len(items), "items": items}), headers={"Cache-Control":"private, no-store"})
    finally:
        conn.close()


@app.post("/api/wishlist/toggle")
async def api_wishlist_toggle(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})

    try:
        payload = await request.json()
    except Exception:
        payload = {}

    if not isinstance(payload, dict) or not sf.same_origin(request):
        return JSONResponse(status_code=400, content={"ok": False, "error": "invalid_request"})
    deal_key = str(payload.get("deal_key") or "").strip()
    if not deal_key:
        return JSONResponse(status_code=400, content={"ok": False, "error": "missing_deal_key"})

    user_id = int(user["id"])
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            _sql(conn, "SELECT id FROM saved_deals WHERE user_id = ? AND deal_key = ?"),
            (user_id, deal_key),
        )
        existing = cur.fetchone()
        if existing:
            cur.execute(
                _sql(conn, "DELETE FROM saved_deals WHERE user_id = ? AND deal_key = ?"),
                (user_id, deal_key),
            )
            saved = False
        else:
            # Older auth schema uses TIMESTAMP, whereas the later app schema uses epoch seconds.
            created_at = time.time()
            if getattr(conn, "kind", "") == "pg" or is_pg():
                cur.execute("SELECT a.atttypid::regtype::text AS data_type FROM pg_attribute a WHERE a.attrelid = to_regclass('saved_deals') AND a.attname = 'created_at' AND NOT a.attisdropped")
                col = _row_to_dict(cur.fetchone())
                if str(col.get('data_type') or '').startswith('timestamp'):
                    created_at = datetime.now(timezone.utc) if 'with time zone' in col['data_type'] and 'without' not in col['data_type'] else datetime.now(timezone.utc).replace(tzinfo=None)
            cur.execute(
                _sql(
                    conn,
                    """
                    INSERT INTO saved_deals (user_id, deal_key, title, price, url, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                ),
                (
                    user_id,
                    deal_key,
                    str(payload.get("title") or ""),
                    str(payload.get("price") or ""),
                    sf.safe_url(payload.get("url")),
                    created_at,
                ),
            )
            saved = True
        conn.commit()
        return {"ok": True, "saved": saved}
    except Exception as exc:
        logging.exception("Wishlist update failed")
        return JSONResponse(status_code=500, content={"ok": False, "error": "تعذر حفظ المفضلة. جرّب مرة ثانية."})
    finally:
        conn.close()


@app.post("/api/wishlist/target")
async def api_wishlist_target(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})

    try:
        payload = await request.json()
    except Exception:
        payload = {}

    deal_key = str(payload.get("deal_key") or "").strip()
    if not deal_key:
        return JSONResponse(status_code=400, content={"ok": False, "error": "missing_deal_key"})

    raw_tp = payload.get("target_price")
    target_val: Optional[float] = None
    if raw_tp is not None and str(raw_tp).strip() != "":
        try:
            v = float(raw_tp)
            if v > 0:
                target_val = round(v, 3)
        except Exception:
            return JSONResponse(status_code=400, content={"ok": False, "error": "invalid_target_price"})

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            _sql(conn, "UPDATE saved_deals SET target_price = ? WHERE user_id = ? AND deal_key = ?"),
            (target_val, int(user["id"]), deal_key),
        )
        conn.commit()
        return {"ok": True, "target_price": target_val}
    finally:
        conn.close()


# ==============================================================================
# USED MARKETPLACE APIs & PAGES (/used)
# ==============================================================================

@app.get("/api/used")
def api_used_list(
    q: str = "",
    category: str = "",
    area: str = "",
    condition: str = "",
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    sort: str = "recent",
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=60),
):
    conn = get_db()
    cur = conn.cursor()
    like_op = "ILIKE" if (getattr(conn, "kind", "") == "pg" or is_pg()) else "LIKE"
    where = ["status = 'approved'", "COALESCE(is_sold, 0) = 0"]
    params: list[Any] = []

    if q.strip():
        where.append(f"(title {like_op} ? OR description {like_op} ?)")
        params.extend([f"%{q.strip()}%", f"%{q.strip()}%"])
    if category.strip():
        where.append("category = ?")
        params.append(category.strip())
    if area.strip():
        where.append("area = ?")
        params.append(area.strip())
    if condition.strip():
        where.append("condition = ?")
        params.append(condition.strip())
    if min_price is not None and min_price >= 0:
        where.append("price >= ?")
        params.append(float(min_price))
    if max_price is not None and max_price > 0:
        where.append("price <= ?")
        params.append(float(max_price))

    where_sql = " WHERE " + " AND ".join(where)
    order_map = {
        "recent": "created_at DESC, id DESC",
        "price_asc": "price ASC, id DESC",
        "price_desc": "price DESC, id DESC",
    }
    order_sql = order_map.get(sort, order_map["recent"])

    try:
        cur.execute(_sql(conn, f"SELECT COUNT(*) AS cnt FROM used_listings{where_sql}"), params)
        total = int(_row_to_dict(cur.fetchone()).get("cnt") or 0)
        offset = (page - 1) * limit
        cur.execute(
            _sql(
                conn,
                f"""
                SELECT id, seller_name, title, category, condition, area, price,
                       negotiable, has_box, has_warranty, images_json, created_at
                FROM used_listings
                {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
            ),
            params + [limit, offset],
        )
        items = []
        for raw_r in cur.fetchall():
            d = _row_to_dict(raw_r)
            imgs = _parse_images_json(d.get("images_json"))
            d["cover_image"] = imgs[0] if imgs else "/favicon.svg"
            d["images_count"] = len(imgs)
            d["condition_label"] = USED_CONDITIONS.get(str(d.get("condition") or "good"), "مستعمل")
            d["price_fmt"] = f"{float(d.get('price') or 0):.3f}".rstrip("0").rstrip(".")
            if "." not in d["price_fmt"]:
                d["price_fmt"] += ".00"
            d["posted_ago"] = format_time_ago(d.get("created_at"))
            d.pop("images_json", None)
            items.append(d)
        return {
            "total": total,
            "page": page,
            "pages": max(1, (total + limit - 1) // limit),
            "items": items,
        }
    finally:
        conn.close()


@app.post("/api/used/{listing_id}/mark-sold")
def api_used_mark_sold(listing_id: int, request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            _sql(conn, "UPDATE used_listings SET is_sold = 1, updated_at = ? WHERE id = ? AND user_id = ?"),
            (time.time(), int(listing_id), int(user["id"])),
        )
        conn.commit()
        _invalidate_summary_cache()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/used/{listing_id}/delete")
def api_used_delete(listing_id: int, request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return JSONResponse(status_code=401, content={"ok": False, "error": "unauthorized"})
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            _sql(conn, "SELECT images_json FROM used_listings WHERE id = ? AND user_id = ?"),
            (int(listing_id), int(user["id"])),
        )
        row = _row_to_dict(cur.fetchone())
        cur.execute(
            _sql(conn, "DELETE FROM used_listings WHERE id = ? AND user_id = ?"),
            (int(listing_id), int(user["id"])),
        )
        conn.commit()
        if row:
            _delete_used_image_files(row.get("images_json"))
        _invalidate_summary_cache()
        return {"ok": True}
    finally:
        conn.close()


def render_layout(
    page_title: str,
    active_nav: str,
    body_html: str,
    extra_script: str = "",
    user: Optional[dict] = None,
) -> str:
    has_custom_logo = (BASE_DIR / "logo.png").exists()
    logo_visual = (
        '<img src="/logo.png" alt="صيدة" class="brand-logo-img" />'
        if has_custom_logo
        else r"""
        <div class="bahrain-chili-mark" aria-hidden="true">
            <svg viewBox="0 0 64 64" width="46" height="46">
                <defs>
                    <linearGradient id="bhRed" x1="0" y1="0" x2="1" y2="1">
                        <stop offset="0%" stop-color="#E11D38"/>
                        <stop offset="100%" stop-color="#A80B1E"/>
                    </linearGradient>
                </defs>
                <rect width="64" height="64" rx="16" fill="url(#bhRed)"/>
                <path d="M0 0 H20 L31 10.6 L20 21.3 L31 32 L20 42.6 L31 53.3 L20 64 H0 Z" fill="#FFFFFF"/>
                <circle cx="43" cy="32" r="10" fill="#FFD166"/>
                <circle cx="43" cy="32" r="4" fill="#A80B1E"/>
            </svg>
        </div>
        """
    )

    def nav_cls(key: str) -> str:
        return "nav-link active" if active_nav == key else "nav-link"

    auth_buttons_html = build_header_auth_html(user)
    notification_bell_html = build_notification_bell_html(user)
    notification_script = NOTIFICATION_WIDGET_SCRIPT if user else ''

    return f"""<!DOCTYPE html>
<html lang="ar-BH" dir="rtl" data-theme="dark">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover" />
    <title>{html.escape(page_title)} | صيدة 🎯</title>
    {sf.seo_head(active_nav, page_title)}
    <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;800;900&display=swap" rel="stylesheet" />
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        #seedaInstall[hidden] {{display:none !important;}}
        :root {{
            --bh-red: #CE1126;
            --bh-red-bright: #FF2A44;
            --bh-red-soft: rgba(255, 42, 68, 0.16);
            --bh-gold: #F59E0B;
            --bh-green: #10B981;
            --bh-cyan: #38BDF8;
            --radius-xl: 24px;
            --radius-lg: 18px;
            --radius-md: 12px;
            --transition: all 0.25s cubic-bezier(0.22, 1, 0.36, 1);
        }}

        html[data-theme="dark"] {{
            --bg-main: #070A10;
            --bg-surface: #0F1522;
            --bg-card: #151D2E;
            --bg-card-hover: #1D2840;
            --bg-input: #0A0E17;
            --border-color: rgba(255, 255, 255, 0.09);
            --border-strong: rgba(255, 42, 68, 0.45);
            --text-primary: #F8FAFC;
            --text-secondary: #94A3B8;
            --text-muted: #64748B;
            --shadow-card: 0 16px 38px rgba(0, 0, 0, 0.46);
            --header-bg: rgba(10, 14, 23, 0.88);
        }}

        html[data-theme="light"] {{
            --bg-main: #F3F6FB;
            --bg-surface: #FFFFFF;
            --bg-card: #FFFFFF;
            --bg-card-hover: #FFF6F7;
            --bg-input: #EDF2F8;
            --border-color: rgba(15, 23, 42, 0.09);
            --border-strong: rgba(206, 17, 38, 0.38);
            --text-primary: #0F172A;
            --text-secondary: #475569;
            --text-muted: #64748B;
            --shadow-card: 0 14px 32px rgba(15, 23, 42, 0.08);
            --header-bg: rgba(255, 255, 255, 0.9);
        }}

        @keyframes pulseGlow {{
            0%, 100% {{ transform: scale(1); box-shadow: 0 0 0 0 rgba(255, 42, 68, 0.5); }}
            50% {{ transform: scale(1.16); box-shadow: 0 0 0 7px rgba(255, 42, 68, 0); }}
        }}

        @keyframes floatSoft {{
            0%, 100% {{ transform: translateY(0px); }}
            50% {{ transform: translateY(-5px); }}
        }}

        @keyframes seedaOrbDance {{
            0% {{ transform: translateY(0px) rotate(0deg) scale(1); box-shadow: 0 0 0 0 rgba(255, 42, 68, 0.45), 0 12px 28px rgba(255, 42, 68, 0.36); }}
            25% {{ transform: translateY(-8px) rotate(8deg) scale(1.05); }}
            50% {{ transform: translateY(0px) rotate(0deg) scale(1.09); box-shadow: 0 0 0 12px rgba(245, 158, 11, 0), 0 16px 32px rgba(255, 42, 68, 0.52); }}
            75% {{ transform: translateY(-7px) rotate(-8deg) scale(1.05); }}
            100% {{ transform: translateY(0px) rotate(0deg) scale(1); box-shadow: 0 0 0 0 rgba(255, 42, 68, 0), 0 12px 28px rgba(255, 42, 68, 0.36); }}
        }}

        @keyframes seedaOrbSpinRing {{
            from {{ transform: rotate(0deg); }}
            to {{ transform: rotate(360deg); }}
        }}

        @keyframes fadeUp {{
            from {{ opacity: 0; transform: translateY(10px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}

        * {{
            box-sizing: border-box;
            margin: 0;
            padding: 0;
            font-family: 'Cairo', sans-serif;
        }}

        body {{
            background:
                radial-gradient(circle at 10% 6%, rgba(255, 42, 68, 0.13), transparent 36%),
                radial-gradient(circle at 90% 14%, rgba(56, 189, 248, 0.10), transparent 36%),
                radial-gradient(circle at 50% 85%, rgba(245, 158, 11, 0.06), transparent 40%),
                var(--bg-main);
            color: var(--text-primary);
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            transition: background 0.25s ease, color 0.25s ease;
        }}

        a {{
            color: inherit;
            text-decoration: none;
        }}

        .container {{
            width: 100%;
            max-width: 1380px;
            margin: 0 auto;
            padding: 0 20px;
        }}

        .navbar {{
            position: sticky;
            top: 0;
            z-index: 60;
            backdrop-filter: blur(18px);
            background: var(--header-bg);
            border-bottom: 1px solid var(--border-color);
            box-shadow: 0 6px 24px rgba(0, 0, 0, 0.14);
        }}

        .navbar-inner {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            min-height: 76px;
            flex-wrap: wrap;
            padding: 10px 0;
        }}

        .brand-link {{
            display: flex;
            align-items: center;
            gap: 12px;
            flex-shrink: 0;
            transition: var(--transition);
        }}

        .brand-link:hover {{
            transform: translateY(-1px) scale(1.03);
        }}

        .brand-logo-img {{
            height: 50px;
            width: auto;
            max-width: 150px;
            border-radius: 13px;
            object-fit: contain;
            filter: drop-shadow(0 6px 14px rgba(255, 42, 68, 0.28));
            transition: var(--transition);
        }}

        .bahrain-chili-mark {{
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 8px 20px rgba(206, 17, 38, 0.38);
            border-radius: 14px;
        }}

        .brand-text {{
            display: flex;
            flex-direction: column;
            line-height: 1.15;
        }}

        .brand-title {{
            font-size: 1.38rem;
            font-weight: 900;
            letter-spacing: -0.3px;
            display: flex;
            align-items: center;
            gap: 6px;
        }}

        .brand-title span {{
            background: linear-gradient(135deg, #FF2A44, #FF7A45);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}

        .brand-sub {{
            font-size: 0.74rem;
            color: var(--text-secondary);
            font-weight: 600;
        }}

        .seeda-animated-orb {{
            position: relative;
            width: 96px;
            height: 96px;
            border-radius: 50%;
            background: linear-gradient(135deg, rgba(255, 42, 68, 0.24), rgba(245, 158, 11, 0.24));
            border: 3px solid var(--bh-red-bright);
            display: inline-flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            animation: seedaOrbDance 3.2s ease-in-out infinite;
            transition: transform 0.3s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.3s ease, border-color 0.3s ease;
            flex-shrink: 0;
        }}

        .seeda-animated-orb::before {{
            content: "";
            position: absolute;
            inset: -8px;
            border-radius: 50%;
            border: 2.5px dashed rgba(255, 42, 68, 0.72);
            animation: seedaOrbSpinRing 6s linear infinite;
            pointer-events: none;
        }}

        .seeda-orb-img {{
            width: 76px;
            height: 76px;
            border-radius: 50%;
            object-fit: cover;
            display: block;
        }}

        .seeda-orb-svg {{
            width: 72px;
            height: 72px;
            display: block;
        }}

        .nav-search {{
            flex: 1;
            min-width: 200px;
            max-width: 360px;
            position: relative;
        }}

        .nav-search input {{
            width: 100%;
            background: var(--bg-input);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 9px 42px 9px 14px;
            border-radius: 999px;
            font-size: 0.86rem;
            outline: none;
            transition: var(--transition);
        }}

        .nav-search input:focus {{
            border-color: var(--bh-red-bright);
            box-shadow: 0 0 0 4px var(--bh-red-soft);
        }}

        .nav-search button {{
            position: absolute;
            right: 12px;
            top: 50%;
            transform: translateY(-50%);
            background: none;
            border: none;
            color: var(--text-secondary);
            cursor: pointer;
            font-size: 1rem;
        }}

        .nav-links {{
            display: flex;
            align-items: center;
            gap: 5px;
            flex-wrap: wrap;
        }}

        .nav-link {{
            padding: 7px 12px;
            border-radius: 12px;
            font-size: 0.86rem;
            font-weight: 700;
            color: var(--text-secondary);
            transition: var(--transition);
            display: inline-flex;
            align-items: center;
            gap: 5px;
            flex-shrink: 0;
        }}

        .nav-link:hover {{
            color: var(--text-primary);
            background: var(--bg-card);
            transform: translateY(-2px);
        }}

        .nav-link.active {{
            color: #FFFFFF;
            background: linear-gradient(135deg, #CE1126, #FF2A44);
            box-shadow: 0 8px 20px rgba(206, 17, 38, 0.38);
        }}

        .live-dot {{
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #FF2A44;
            display: inline-block;
            animation: pulseGlow 1.9s infinite;
        }}

        .nav-actions {{
            display: flex;
            align-items: center;
            gap: 7px;
            flex-shrink: 0;
            flex-wrap: wrap;
        }}

        .theme-btn {{
            width: 36px;
            height: 36px;
            border-radius: 11px;
            border: 1px solid var(--border-color);
            background: var(--bg-card);
            color: var(--text-primary);
            cursor: pointer;
            font-size: 1rem;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            transition: var(--transition);
        }}

        .theme-btn:hover {{
            border-color: var(--bh-red-bright);
            transform: translateY(-2px) rotate(12deg);
        }}

        .btn-outline {{
            padding: 8px 13px;
            border-radius: 12px;
            border: 1px solid var(--border-color);
            background: var(--bg-card);
            color: var(--text-primary);
            font-weight: 700;
            font-size: 0.82rem;
            transition: var(--transition);
            white-space: nowrap;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 5px;
        }}

        .btn-outline:hover {{
            border-color: var(--bh-red-bright);
            background: var(--bg-card-hover);
            transform: translateY(-2px);
        }}

        .btn-primary {{
            padding: 8px 14px;
            border-radius: 12px;
            border: none;
            background: linear-gradient(135deg, #CE1126, #FF2A44);
            color: #FFFFFF;
            font-weight: 800;
            font-size: 0.82rem;
            cursor: pointer;
            box-shadow: 0 8px 22px rgba(206, 17, 38, 0.36);
            transition: var(--transition);
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 5px;
            white-space: nowrap;
        }}

        .btn-primary:hover {{
            transform: translateY(-2px) scale(1.02);
            box-shadow: 0 12px 26px rgba(255, 42, 68, 0.48);
        }}

        main {{
            flex: 1;
            padding: 24px 0 68px;
            animation: fadeUp 0.38s ease;
        }}

        .hero-box {{
            position: relative;
            overflow: visible;
            border-radius: 28px;
            background:
                radial-gradient(circle at 85% 20%, rgba(255, 42, 68, 0.22), transparent 45%),
                linear-gradient(135deg, rgba(255, 42, 68, 0.14) 0%, var(--bg-surface) 52%, rgba(56, 189, 248, 0.09) 100%);
            border: 1px solid var(--border-strong);
            padding: 36px 34px;
            margin-bottom: 38px;
            box-shadow: var(--shadow-card);
            display: grid;
            grid-template-columns: 1.45fr 1fr;
            gap: 28px;
            align-items: center;
            transition: var(--transition);
        }}

        .hero-badge {{
            display: inline-flex;
            align-items: center;
            gap: 8px;
            background: var(--bh-red-soft);
            color: var(--bh-red-bright);
            border: 1px solid rgba(255, 42, 68, 0.35);
            padding: 6px 14px;
            border-radius: 999px;
            font-size: 0.82rem;
            font-weight: 800;
            margin-bottom: 14px;
        }}

        .hero-title {{
            font-size: 2.2rem;
            font-weight: 900;
            line-height: 1.25;
            margin-bottom: 12px;
        }}

        .hero-title span {{
            background: linear-gradient(135deg, #FF2A44, #FF8A3D);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}

        .hero-desc {{
            color: var(--text-secondary);
            font-size: 0.98rem;
            line-height: 1.75;
            margin-bottom: 22px;
            max-width: 620px;
        }}

        .hero-cta-group {{
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
            margin-bottom: 24px;
        }}

        .hero-stats {{
            display: grid;
            grid-template-columns: repeat(4, minmax(110px, 1fr));
            gap: 12px;
            padding-top: 18px;
            border-top: 1px solid var(--border-color);
        }}

        .stat-item {{
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 15px;
            padding: 12px 14px;
            transition: var(--transition);
        }}

        .stat-item:hover {{
            transform: translateY(-3px);
            border-color: var(--bh-red-bright);
        }}

        .stat-item strong {{
            display: block;
            font-size: 1.28rem;
            font-weight: 900;
            color: var(--text-primary);
        }}

        .stat-item span {{
            font-size: 0.76rem;
            color: var(--text-secondary);
        }}

        .hero-showcase {{
            position: relative;
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 22px;
            padding: 22px 20px 20px;
            display: flex;
            flex-direction: column;
            gap: 14px;
            box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.06);
        }}

        .showcase-orb-banner {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 14px;
            background: linear-gradient(135deg, rgba(255, 42, 68, 0.12), rgba(245, 158, 11, 0.08));
            border: 1px solid rgba(255, 42, 68, 0.25);
            border-radius: 18px;
            padding: 14px 16px;
        }}

        .showcase-orb-info {{
            display: flex;
            flex-direction: column;
            gap: 6px;
            align-items: flex-start;
        }}

        .showcase-top {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
        }}

        .tag-pill {{
            background: rgba(16, 185, 129, 0.15);
            color: var(--bh-green);
            border: 1px solid rgba(16, 185, 129, 0.3);
            padding: 5px 12px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 800;
            white-space: nowrap;
        }}

        .showcase-row {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            background: var(--bg-input);
            padding: 12px 14px;
            border-radius: 15px;
            border: 1px solid var(--border-color);
            transition: var(--transition);
        }}

        .showcase-row:hover {{
            transform: translateX(-4px);
            border-color: var(--bh-red-bright);
            background: var(--bg-card-hover);
        }}

        .sec-head {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            margin-bottom: 18px;
            flex-wrap: wrap;
        }}

        .sec-title {{
            font-size: 1.38rem;
            font-weight: 900;
            display: flex;
            align-items: center;
            gap: 8px;
        }}

        .sec-sub {{
            font-size: 0.86rem;
            color: var(--text-secondary);
            margin-top: 2px;
        }}

        .sec-head-actions {{
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }}

        .strip-wrap {{
            position: relative;
            margin-bottom: 38px;
        }}

        .strip-controls {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
        }}

        .strip-arrow {{
            width: 36px;
            height: 36px;
            border-radius: 11px;
            border: 1px solid var(--border-color);
            background: var(--bg-card);
            color: var(--text-primary);
            font-weight: 900;
            font-size: 1rem;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            transition: var(--transition);
        }}

        .strip-arrow:hover {{
            border-color: var(--bh-red-bright);
            background: var(--bg-card-hover);
        }}

        .stores-strip {{
            display: flex;
            flex-direction: row;
            flex-wrap: nowrap;
            gap: 14px;
            overflow-x: auto;
            overflow-y: hidden;
            scroll-snap-type: x mandatory;
            scroll-behavior: smooth;
            padding: 6px 4px 14px;
            cursor: grab;
            -webkit-overflow-scrolling: touch;
            scrollbar-width: thin;
            scrollbar-color: rgba(255, 42, 68, 0.45) transparent;
        }}

        .stores-strip:active {{
            cursor: grabbing;
        }}

        .stores-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
            gap: 16px;
            margin-bottom: 32px;
        }}

        .stores-grid .store-card {{
            flex: none;
            min-width: 0;
            width: 100%;
        }}

        .store-card {{
            flex: 0 0 212px;
            min-width: 212px;
            scroll-snap-align: start;
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: var(--radius-lg);
            padding: 18px 14px;
            text-align: center;
            transition: var(--transition);
            position: relative;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            box-shadow: var(--shadow-card);
            user-select: none;
        }}

        .store-card:hover {{
            transform: translateY(-6px) scale(1.025);
            border-color: var(--bh-red-bright);
            background: var(--bg-card-hover);
            box-shadow: 0 18px 34px rgba(255, 42, 68, 0.22);
        }}

        .store-icon-box {{
            width: 66px;
            height: 66px;
            border-radius: 18px;
            margin: 0 auto 12px;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 7px;
            overflow: hidden;
            background: #FFFFFF;
            border: 2px solid rgba(255, 255, 255, 0.14);
            box-shadow: 0 8px 18px rgba(0, 0, 0, 0.25);
        }}

        .store-logo-img {{
            width: 100%;
            height: 100%;
            object-fit: contain;
            display: block;
        }}

        .store-fallback-badge {{
            width: 100%;
            height: 100%;
            border-radius: 12px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: 900;
            font-size: 0.78rem;
            text-align: center;
            padding: 2px;
        }}

        .store-name {{
            font-weight: 800;
            font-size: 0.98rem;
            margin-bottom: 4px;
            line-height: 1.3;
        }}

        .store-meta {{
            font-size: 0.78rem;
            color: var(--bh-green);
            font-weight: 700;
        }}

        .cats-strip {{
            display: flex;
            flex-direction: row;
            flex-wrap: nowrap;
            gap: 14px;
            overflow-x: auto;
            overflow-y: hidden;
            scroll-snap-type: x mandatory;
            scroll-behavior: smooth;
            padding: 6px 4px 14px;
            cursor: grab;
            -webkit-overflow-scrolling: touch;
            scrollbar-width: thin;
            scrollbar-color: rgba(255, 42, 68, 0.45) transparent;
        }}

        .categories-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(265px, 1fr));
            gap: 16px;
            margin-bottom: 32px;
        }}

        .categories-grid .cat-card {{
            flex: none;
            min-width: 0;
            width: 100%;
        }}

        .cat-card {{
            flex: 0 0 268px;
            min-width: 268px;
            scroll-snap-align: start;
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: var(--radius-lg);
            padding: 15px 17px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            transition: var(--transition);
            box-shadow: var(--shadow-card);
            user-select: none;
        }}

        .cat-card:hover {{
            border-color: var(--bh-red-bright);
            background: var(--bg-card-hover);
            transform: translateY(-5px) scale(1.02);
        }}

        .cat-badge-icon {{
            width: 46px;
            height: 46px;
            border-radius: 14px;
            background: var(--bh-red-soft);
            color: var(--bh-red-bright);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 1.25rem;
            flex-shrink: 0;
        }}

        .cat-arrow {{
            font-weight: 900;
            color: var(--bh-red-bright);
        }}

        .directory-search-box {{
            position: relative;
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 16px;
            padding: 12px 16px;
            margin-bottom: 20px;
            display: flex;
            align-items: center;
            gap: 10px;
            box-shadow: var(--shadow-card);
        }}

        .directory-search-box input {{
            flex: 1;
            background: var(--bg-input);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 10px 14px;
            border-radius: 12px;
            font-size: 0.92rem;
            outline: none;
        }}

        .products-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(255px, 1fr));
            gap: 18px;
        }}

        .deal-card {{
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 20px;
            overflow: hidden;
            display: flex;
            flex-direction: column;
            transition: var(--transition);
            box-shadow: var(--shadow-card);
            animation: fadeUp 0.35s ease;
        }}

        .deal-card:hover {{
            transform: translateY(-7px) scale(1.015);
            border-color: var(--bh-red-bright);
            box-shadow: 0 20px 38px rgba(255, 42, 68, 0.2);
        }}

        .deal-thumb {{
            position: relative;
            height: 205px;
            background: #FFFFFF;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 14px;
            overflow: hidden;
        }}

        .deal-thumb img {{
            max-width: 100%;
            max-height: 100%;
            object-fit: contain;
            transition: transform 0.35s cubic-bezier(0.22, 1, 0.36, 1);
        }}

        .deal-card:hover .deal-thumb img {{
            transform: scale(1.08);
        }}

        .badges-top-right {{
            position: absolute;
            top: 10px;
            right: 10px;
            display: flex;
            flex-direction: column;
            gap: 5px;
            z-index: 2;
        }}

        .badge-disc {{
            background: linear-gradient(135deg, #CE1126, #FF2A44);
            color: #FFFFFF;
            font-weight: 900;
            font-size: 0.78rem;
            padding: 3px 9px;
            border-radius: 8px;
            box-shadow: 0 4px 10px rgba(206, 17, 38, 0.35);
            width: fit-content;
        }}

        .badge-promo {{
            background: linear-gradient(135deg, #D97706, #F59E0B);
            color: #111827;
            font-weight: 900;
            font-size: 0.74rem;
            padding: 3px 9px;
            border-radius: 8px;
            width: fit-content;
        }}

        .badge-real {{
            background: #10B981;
            color: #FFFFFF;
            font-weight: 800;
            font-size: 0.74rem;
            padding: 3px 9px;
            border-radius: 8px;
            width: fit-content;
        }}

        .badge-used {{
            background: linear-gradient(135deg, #0284C7, #38BDF8);
            color: #FFFFFF;
            font-weight: 800;
            font-size: 0.74rem;
            padding: 3px 9px;
            border-radius: 8px;
            width: fit-content;
        }}

        .badge-oos {{
            background: #64748B;
            color: #FFFFFF;
            font-weight: 800;
            font-size: 0.72rem;
            padding: 3px 9px;
            border-radius: 8px;
            width: fit-content;
        }}

        .badge-store {{
            position: absolute;
            bottom: 10px;
            left: 10px;
            background: rgba(15, 23, 42, 0.88);
            color: #FDE047;
            font-size: 0.72rem;
            font-weight: 800;
            padding: 4px 10px;
            border-radius: 8px;
            z-index: 2;
        }}

        .deal-body {{
            padding: 15px;
            display: flex;
            flex-direction: column;
            flex: 1;
            gap: 10px;
        }}

        .deal-cat {{
            font-size: 0.76rem;
            color: var(--text-secondary);
            font-weight: 700;
        }}

        .deal-title {{
            font-size: 0.94rem;
            font-weight: 700;
            line-height: 1.45;
            display: -webkit-box;
            -webkit-line-clamp: 2;
            -webkit-box-orient: vertical;
            overflow: hidden;
            min-height: 2.7em;
        }}

        .price-row {{
            display: flex;
            align-items: baseline;
            gap: 8px;
            margin-top: auto;
            flex-wrap: wrap;
        }}

        .price-now {{
            font-size: 1.25rem;
            font-weight: 900;
            color: var(--bh-red-bright);
        }}

        .price-old {{
            font-size: 0.85rem;
            color: var(--text-muted);
            text-decoration: line-through;
        }}

        .vs-avg-pill {{
            font-size: 0.72rem;
            font-weight: 800;
            color: #10B981;
            background: rgba(16, 185, 129, 0.14);
            border: 1px solid rgba(16, 185, 129, 0.3);
            padding: 2px 8px;
            border-radius: 999px;
        }}

        .history-mini {{
            display: flex;
            justify-content: space-between;
            font-size: 0.75rem;
            color: var(--text-secondary);
            background: var(--bg-input);
            padding: 8px 10px;
            border-radius: 10px;
            border: 1px solid var(--border-color);
        }}

        .card-actions {{
            display: grid;
            grid-template-columns: 1fr auto auto auto;
            gap: 5px;
        }}

        .btn-buy {{
            background: linear-gradient(135deg, #CE1126, #FF2A44);
            color: #FFFFFF;
            text-align: center;
            padding: 9px 10px;
            border-radius: 10px;
            font-weight: 800;
            font-size: 0.82rem;
            transition: var(--transition);
        }}

        .btn-buy:hover {{
            transform: translateY(-2px);
            box-shadow: 0 8px 18px rgba(255, 42, 68, 0.38);
        }}

        .btn-hist {{
            background: var(--bg-input);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 9px 9px;
            border-radius: 10px;
            font-weight: 700;
            font-size: 0.8rem;
            cursor: pointer;
            transition: var(--transition);
        }}

        .btn-hist:hover {{
            border-color: var(--bh-red-bright);
            transform: translateY(-2px);
        }}

        .btn-save.saved {{
            background: rgba(16, 185, 129, 0.18);
            border-color: #10B981;
            color: #10B981;
        }}

        .wishlist-banner {{
            background:
                radial-gradient(circle at 15% 20%, rgba(255, 42, 68, 0.2), transparent 45%),
                linear-gradient(135deg, var(--bg-surface) 0%, var(--bg-card) 65%, rgba(245, 158, 11, 0.12) 100%);
            border: 1px solid var(--border-strong);
            border-radius: 26px;
            padding: 26px 28px;
            margin-bottom: 24px;
            box-shadow: var(--shadow-card);
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 16px;
        }}

        .wishlist-card {{
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 20px;
            padding: 18px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            gap: 14px;
            box-shadow: var(--shadow-card);
            transition: var(--transition);
        }}

        .wishlist-top-row {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
        }}

        .wishlist-badge {{
            background: rgba(245, 158, 11, 0.16);
            color: #FBBF24;
            border: 1px solid rgba(245, 158, 11, 0.35);
            padding: 4px 10px;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 800;
        }}

        .wishlist-empty {{
            background: var(--bg-card);
            border: 1px dashed var(--border-strong);
            border-radius: 24px;
            padding: 46px 24px;
            text-align: center;
            box-shadow: var(--shadow-card);
        }}

        .filter-bar {{
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 18px;
            padding: 16px;
            margin-bottom: 16px;
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
            align-items: center;
            box-shadow: var(--shadow-card);
        }}

        .filter-bar select, .filter-bar input {{
            background: var(--bg-input);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 9px 13px;
            border-radius: 11px;
            font-size: 0.86rem;
            outline: none;
            transition: var(--transition);
        }}

        .filter-bar select:focus, .filter-bar input:focus {{
            border-color: var(--bh-red-bright);
        }}

        .quick-chips-bar {{
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 20px;
            align-items: center;
        }}

        .chip-toggle {{
            padding: 8px 13px;
            border-radius: 11px;
            border: 1px solid var(--border-color);
            background: var(--bg-card);
            color: var(--text-secondary);
            font-weight: 700;
            font-size: 0.83rem;
            cursor: pointer;
            transition: var(--transition);
        }}

        .chip-toggle:hover {{
            transform: translateY(-2px);
            border-color: var(--bh-red-bright);
            color: var(--text-primary);
        }}

        .chip-toggle.active {{
            background: rgba(16, 185, 129, 0.16);
            border-color: #10B981;
            color: #10B981;
        }}

        .coupon-card {{
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-top: 4px solid var(--bh-red-bright);
            border-radius: 18px;
            padding: 20px;
            display: flex;
            flex-direction: column;
            gap: 14px;
            box-shadow: var(--shadow-card);
        }}

        .coupon-code-box {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: var(--bh-red-soft);
            border: 1.5px dashed var(--bh-red-bright);
            padding: 11px 16px;
            border-radius: 12px;
            cursor: pointer;
            font-weight: 900;
            font-size: 1.1rem;
            color: var(--bh-red-bright);
        }}

        .auth-wrap {{
            max-width: 460px;
            margin: 24px auto;
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 22px;
            padding: 30px;
            box-shadow: var(--shadow-card);
        }}

        .form-card {{
            max-width: 760px;
            margin: 0 auto;
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 24px;
            padding: 28px;
            box-shadow: var(--shadow-card);
        }}

        .form-grid-2 {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 14px;
        }}

        .form-group {{
            margin-bottom: 14px;
        }}

        .form-group label {{
            display: block;
            font-size: 0.85rem;
            font-weight: 700;
            margin-bottom: 6px;
            color: var(--text-secondary);
        }}

        .form-group input, .form-group select, .form-group textarea {{
            width: 100%;
            background: var(--bg-input);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 11px 14px;
            border-radius: 12px;
            font-size: 0.92rem;
            outline: none;
        }}

        .form-group input:focus, .form-group select:focus, .form-group textarea:focus {{
            border-color: var(--bh-red-bright);
        }}

        .modal-backdrop {{
            position: fixed;
            inset: 0;
            background: rgba(0, 0, 0, 0.72);
            backdrop-filter: blur(6px);
            display: none;
            align-items: center;
            justify-content: center;
            z-index: 999;
            padding: 16px;
        }}

        .modal-backdrop.open {{
            display: flex;
        }}

        .modal-card {{
            background: var(--bg-surface);
            border: 1px solid var(--border-color);
            border-radius: 22px;
            width: 100%;
            max-width: 680px;
            padding: 24px;
            box-shadow: 0 24px 60px rgba(0, 0, 0, 0.5);
            animation: fadeUp 0.25s ease;
        }}

        .toast-bar {{
            position: fixed;
            bottom: 22px;
            right: 22px;
            z-index: 1200;
            background: #10B981;
            color: #FFFFFF;
            padding: 11px 18px;
            border-radius: 12px;
            font-weight: 800;
            font-size: 0.88rem;
            box-shadow: 0 12px 28px rgba(0, 0, 0, 0.35);
            display: none;
        }}

        .float-tg {{
            position: fixed;
            bottom: 20px;
            left: 20px;
            z-index: 90;
            background: linear-gradient(135deg, #0088cc, #229ED9);
            color: #FFFFFF;
            padding: 11px 17px;
            border-radius: 999px;
            font-weight: 800;
            font-size: 0.85rem;
            box-shadow: 0 12px 26px rgba(0, 136, 204, 0.44);
            display: inline-flex;
            align-items: center;
            gap: 8px;
            transition: var(--transition);
            animation: floatSoft 3.2s ease-in-out infinite;
        }}

        footer {{
            background: var(--bg-surface);
            border-top: 1px solid var(--border-color);
            padding: 36px 0 24px;
            margin-top: auto;
        }}

        .footer-grid {{
            display: grid;
            grid-template-columns: 1.4fr 1fr 1fr 1.3fr;
            gap: 24px;
            margin-bottom: 24px;
        }}

        .footer-col h4 {{
            font-size: 1rem;
            font-weight: 800;
            margin-bottom: 12px;
            color: var(--text-primary);
        }}

        .footer-col ul {{
            list-style: none;
            display: flex;
            flex-direction: column;
            gap: 8px;
            font-size: 0.86rem;
            color: var(--text-secondary);
        }}

        .footer-bottom {{
            border-top: 1px solid var(--border-color);
            padding-top: 16px;
            text-align: center;
            font-size: 0.8rem;
            color: var(--text-muted);
        }}

        @media (max-width: 920px) {{
            .hero-box {{
                grid-template-columns: 1fr;
            }}
            .hero-stats {{
                grid-template-columns: repeat(2, minmax(120px, 1fr));
            }}
            .footer-grid {{
                grid-template-columns: 1fr 1fr;
            }}
        }}

        @media (max-width: 640px) {{
            .form-grid-2 {{
                grid-template-columns: 1fr;
            }}
            .float-tg {{
                bottom: 14px;
                left: 12px;
                padding: 9px 12px;
                font-size: 0.78rem;
            }}
            .container {{
                padding: 0 10px;
            }}
            .navbar-inner {{
                min-height: auto;
                gap: 8px;
                padding: 8px 0;
            }}
            .brand-logo-img {{
                height: 38px;
            }}
            .brand-title {{
                font-size: 1.12rem;
            }}
            .brand-sub {{
                display: none;
            }}
            .nav-actions {{
                gap: 5px;
            }}
            .btn-outline, .btn-primary {{
                padding: 6px 9px;
                font-size: 0.75rem;
                border-radius: 9px;
            }}
            .nav-search {{
                order: 3;
                flex: 0 0 100%;
                max-width: 100%;
                min-width: 0;
            }}
            .nav-links {{
                order: 4;
                flex: 0 0 100%;
                flex-wrap: nowrap;
                overflow-x: auto;
                -webkit-overflow-scrolling: touch;
                scrollbar-width: none;
                gap: 6px;
                padding-bottom: 2px;
            }}
            .nav-links::-webkit-scrollbar {{
                display: none;
            }}
            .nav-link {{
                padding: 5px 10px;
                font-size: 0.8rem;
                white-space: nowrap;
            }}
            .products-grid {{
                grid-template-columns: repeat(2, minmax(0, 1fr));
                gap: 10px;
            }}
            .deal-thumb {{
                height: 142px;
                padding: 8px;
            }}
            .deal-body {{
                padding: 9px;
                gap: 6px;
            }}
            .deal-title {{
                font-size: 0.8rem;
                line-height: 1.35;
                min-height: 2.15em;
            }}
            .price-now {{
                font-size: 0.96rem;
            }}
            .history-mini {{
                flex-direction: column;
                gap: 2px;
                font-size: 0.65rem;
                padding: 5px 7px;
            }}
            .card-actions {{
                grid-template-columns: 1fr auto auto;
                gap: 4px;
            }}
            .btn-buy, .btn-hist {{
                padding: 6px 6px;
                font-size: 0.68rem;
                border-radius: 8px;
            }}
            .footer-grid {{
                grid-template-columns: 1fr;
            }}
            .hero-title {{
                font-size: 1.65rem;
            }}
        }}
    </style>
    {seeda_ui.CSS}
</head>
<body>
    <header class="navbar">
        <div class="container navbar-inner">
            <a href="/" class="brand-link" title="ارجع للرئيسية">
                {logo_visual}
                <div class="brand-text">
                    <div class="brand-title"><span>صيدة</span> 🎯</div>
                    <div class="brand-sub">صيد الأسعار في البحرين (BHD)</div>
                </div>
            </a>

            <div class="nav-actions" id="navActionsStrip" aria-label="اختصارات الحساب والإعدادات">
                <button type="button" class="theme-btn" id="themeToggleBtn" title="التبديل إلى الوضع الفاتح" aria-label="التبديل إلى الوضع الفاتح"><span class="theme-icon" id="themeToggleIcon" aria-hidden="true">☀️</span></button>
                {notification_bell_html}
                {auth_buttons_html}
                <button type="button" class="btn-outline" id="seedaInstall" hidden>تثبيت التطبيق</button>
            </div>

            <form class="nav-search" action="/deals" method="get">
                <input type="text" name="q" id="globalSearchInput" placeholder="دوّر عن أي شي في البحرين (آيفون، لابتوب، عطور...)" />
                <button type="submit" aria-label="بحث">🔍</button>
            </form>

            <nav class="nav-links" aria-label="التنقل الرئيسي">
                <a href="/" class="{nav_cls('home')}">الرئيسية</a>
                <a href="/deals" class="{nav_cls('deals')}"><span class="live-dot"></span> الحين</a>
                <a href="/used" class="{nav_cls('used')}">♻️ المستعمل</a>
                <a href="/targets" class="{nav_cls('targets')}">🎯 استهداف</a>
                <a href="/categories" class="{nav_cls('categories')}">الأقسام</a>
                <a href="/coupons" class="{nav_cls('coupons')}">🎟️ كوبونات</a>
                <a href="/stores" class="{nav_cls('stores')}">المتاجر</a>
                <a href="/play" class="{nav_cls('play')}">🎮 سلي وقتك</a>
</nav>
        </div>
    </header>

    <main class="container">
        {body_html}
    </main>

    <div id="seedaToast" class="toast-bar"></div>

    {f'<a href="{TELEGRAM_CHANNEL_URL}" target="_blank" rel="noopener noreferrer" class="float-tg" aria-label="قناة صيدة على تيليجرام" title="قناة صيدة على تيليجرام"><span class="float-tg-label">قناة صيدة على تيليجرام</span></a>' if active_nav == 'home' else ''}

    <div class="modal-backdrop" id="historyModal" onclick="if(event.target===this) closeHistoryModal()">
        <div class="modal-card">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
                <h3 id="modalTitle" style="font-size:1.05rem; font-weight:800; line-height:1.4;">تاريخ سعر المنتج</h3>
                <button onclick="closeHistoryModal()" style="background:none; border:none; color:var(--text-secondary); font-size:1.4rem; cursor:pointer;">✕</button>
            </div>
            <div id="modalVerdict" style="margin-bottom:12px; font-size:0.86rem; font-weight:800; padding:9px 12px; border-radius:11px; background:var(--bg-input); border:1px solid var(--border-color);"></div>
            <div id="modalStats" style="display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin-bottom:16px;"></div>
            <div style="height:250px;">
                <canvas id="priceChartCanvas"></canvas>
            </div>
            <div style="margin-top:16px; display:flex; justify-content:flex-end; gap:10px;">
                <button onclick="closeHistoryModal()" class="btn-outline">سكّر</button>
                <a id="modalBuyLink" href="#" target="_blank" rel="noopener" class="btn-primary">روح للمتجر ↗</a>
            </div>
        </div>
    </div>

    {seeda_ui.footer(logo_visual, TELEGRAM_CHANNEL_URL if active_nav == 'home' else '', html.escape)}

    <script>
        (function() {{
            const saved = localStorage.getItem('seeda_bh_theme') || 'dark';
            document.documentElement.setAttribute('data-theme', saved);
            const btn = document.getElementById('themeToggleBtn');
            if (btn) {{ const icon=btn.querySelector('#themeToggleIcon'); if(icon)icon.textContent=saved==='dark'?'☀️':'🌙'; btn.title=saved==='dark'?'التبديل إلى الوضع الفاتح':'التبديل إلى الوضع الداكن'; btn.setAttribute('aria-label',btn.title); }}
            const qParam = new URLSearchParams(window.location.search).get('q');
            const gInput = document.getElementById('globalSearchInput');
            if (qParam && gInput && !gInput.value && window.location.pathname === '/deals') gInput.value = qParam;
        }})();

        document.getElementById('themeToggleBtn').addEventListener('click', function() {{
            const current = document.documentElement.getAttribute('data-theme');
            const next = current === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', next);
            localStorage.setItem('seeda_bh_theme', next);
            const icon=this.querySelector('#themeToggleIcon');if(icon)icon.textContent=next==='dark'?'☀️':'🌙';this.title=next==='dark'?'التبديل إلى الوضع الفاتح':'التبديل إلى الوضع الداكن';this.setAttribute('aria-label',this.title);
        }});

        function showToast(msg) {{
            const t = document.getElementById('seedaToast');
            if (!t) return;
            t.textContent = msg;
            t.style.display = 'block';
            clearTimeout(window._toastTimer);
            window._toastTimer = setTimeout(() => {{ t.style.display = 'none'; }}, 2600);
        }}

        function escapeHtml(str) {{
            if (!str) return '';
            return String(str)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;');
        }}

        const STORE_VISUALS = {{
            noon_bh: {{ label: 'نون البحرين', badge: 'noon', logo: '/static/noon_bh.png', bg: '#FACC15', fg: '#111827' }},
            namshi_bh: {{ label: 'نمشي البحرين', badge: 'Namshi', logo: '/static/namshi_bh.png', bg: '#111827', fg: '#FFFFFF' }},
            extra_bh: {{ label: 'إكسترا البحرين', badge: 'eXtra', logo: '/static/extra_bh.png', bg: '#1D4ED8', fg: '#FFFFFF' }},
            microless_bh: {{ label: 'ميكروليس البحرين', badge: 'Microless', logo: '/static/microless_bh.png', bg: '#EA580C', fg: '#FFFFFF' }},
            alershad_bh: {{ label: 'الإرشاد البحرين', badge: 'AlErshad', logo: '/static/alershad_bh.png', bg: '#92400E', fg: '#FFFFFF' }},
            alnasser_bh: {{ label: 'النصر البحرين', badge: 'AlNasser', logo: '/static/alnasser_bh.png', bg: '#B91C1C', fg: '#FFFFFF' }},
            randb_bh: {{ label: 'آر أند بي البحرين', badge: 'R&B', logo: '/static/randb_bh.png', bg: '#111827', fg: '#FFFFFF' }},
            max_bh: {{ label: 'ماكس البحرين', badge: 'MAX', logo: '/static/max_bh.png', bg: '#DC2626', fg: '#FFFFFF' }},
            splash_bh: {{ label: 'سبلاش البحرين', badge: 'Splash', logo: '/static/splash_bh.png', bg: '#E11D48', fg: '#FFFFFF' }},
            ramez_bh: {{ label: 'رامز البحرين', badge: 'Ramez', logo: '/static/ramez_bh.png', bg: '#B91C1C', fg: '#FFFFFF' }},
            hypermax_bh: {{ label: 'هايبرماكس البحرين', badge: 'HyperMax', logo: '/static/hypermax_bh.png', bg: '#DC2626', fg: '#FFFFFF' }},
            ansar_bh: {{ label: 'أنصار جاليري البحرين', badge: 'Ansar', logo: '/static/ansar_bh.png', bg: '#DB2777', fg: '#FFFFFF' }},
            baraka_bh: {{ label: 'البركة للرياضة البحرين', badge: 'Baraka', logo: '/static/albaraka_bh.png', bg: '#0F766E', fg: '#FFFFFF' }},
            albayan_bh: {{ label: 'البيان البحرين', badge: 'AlBayan', logo: '/static/Albayan_bh.png', bg: '#991B1B', fg: '#FFFFFF' }},
            zain_bh: {{ label: 'زين البحرين', badge: 'zain', logo: '/static/zain_bh.png', bg: '#7E22CE', fg: '#FFFFFF' }},
            stc_bh: {{ label: 'stc البحرين', badge: 'stc', logo: '/static/stc_bh.png', bg: '#4F008C', fg: '#FFFFFF' }},
            batelco_bh: {{ label: 'باتلكو البحرين', badge: 'Batelco', logo: '/static/batelco_bh.png', bg: '#E11D48', fg: '#FFFFFF' }},
            virgin_bh: {{ label: 'فيرجن ميجاستور البحرين', badge: 'Virgin', logo: '/static/virgin_bh.png', bg: '#B91C1C', fg: '#FFFFFF' }},
            jarir_bh: {{ label: 'مكتبة جرير البحرين', badge: 'جرير', logo: '/static/jarir_bh.png', bg: '#DC2626', fg: '#FFFFFF' }},
            sharafdg_bh: {{ label: 'شرف DG البحرين', badge: 'SDG', logo: '/static/sharafdg_bh.png', bg: '#D97706', fg: '#FFFFFF' }},
            sharaf_bh: {{ label: 'شرف DG البحرين', badge: 'SDG', logo: '/static/sharafdg_bh.png', bg: '#D97706', fg: '#FFFFFF' }},
            ourshopee_bh: {{ label: 'أور شوبي البحرين', badge: 'OurShopee', logo: '/static/ourshopee_bh.png', bg: '#6D28D9', fg: '#FFFFFF' }},
            advancedpc_bh: {{ label: 'أدفانسد بي سي البحرين', badge: 'AdvPC', logo: '/static/advancedpc_bh.png', bg: '#1E40AF', fg: '#FFFFFF' }},
            lulu_bh: {{ label: 'لولو هايبرماركت البحرين', badge: 'LuLu', logo: '/static/lulu_bh.png', bg: '#15803D', fg: '#FFFFFF' }},
            ishop_bh: {{ label: 'آي شوب البحرين', badge: 'iShop', logo: '/static/ishop_bh.png', bg: '#0F172A', fg: '#FFFFFF' }},
            aivi_bh: {{ label: 'أيفي البحرين', badge: 'AIVI', logo: '/static/aivi_bh.png', bg: '#111827', fg: '#FFFFFF' }},
            soko_bh: {{ label: 'سوكو البحرين', badge: 'SOKO', logo: '/static/soko_bh.png', bg: '#2563EB', fg: '#FFFFFF' }},
            talabat_mart_bh: {{ label: 'طلبات مارت البحرين', badge: 'Mart', logo: '/static/talabat_mart_bh.png', bg: '#FF5A00', fg: '#FFFFFF' }},
            flormar_bh: {{ label: 'فلورمار البحرين', badge: 'Flormar', logo: '/static/flormar_bh.png', bg: '#E11D48', fg: '#FFFFFF' }},
            ninja_bh: {{ label: 'نينجا البحرين', badge: 'Ninja', logo: '/static/ninja_bh.png', bg: '#7C3AED', fg: '#FFFFFF' }},
            asq_bh: {{ label: 'عبد الصمد القرشي البحرين', badge: 'ASQ', logo: '/static/asq_bh.png', bg: '#78350F', fg: '#FFFFFF' }},
            almajed4oud_bh: {{ label: 'الماجد للعود البحرين', badge: 'Almajed', logo: '/static/almajed4oud_bh.png', bg: '#7C2D12', fg: '#FFFFFF' }},
            bbw_bh: {{ label: 'باث آند بودي وركس البحرين', badge: 'BBW', logo: '/static/bbw_bh.png', bg: '#1D4ED8', fg: '#FFFFFF' }},
            miniso_bh: {{ label: 'مينيسو البحرين', badge: 'MINISO', logo: '/static/miniso_bh.png', bg: '#E11D2E', fg: '#FFFFFF' }}
        }};

        function getStoreLabel(storeKey) {{
            if (STORE_VISUALS[storeKey]) return STORE_VISUALS[storeKey].label;
            return 'نون البحرين';
        }}

        function getStoreLogo(storeKey) {{
            if (STORE_VISUALS[storeKey] && STORE_VISUALS[storeKey].logo) return STORE_VISUALS[storeKey].logo;
            return '/favicon.svg';
        }}

        function scrollHorizontalStrip(containerId, direction) {{
            const el = document.getElementById(containerId);
            if (!el) return;
            const amount = Math.max(260, Math.round(el.clientWidth * 0.72));
            el.scrollBy({{ left: direction * amount, behavior: 'smooth' }});
        }}

        function enableDragScroll(containerId) {{
            const el = document.getElementById(containerId);
            if (!el) return;
            let isDown = false, startX = 0, scrollLeft = 0, moved = false;
            el.addEventListener('mousedown', (e) => {{
                if (e.button !== 0) return;
                isDown = true; moved = false;
                startX = e.pageX - el.offsetLeft;
                scrollLeft = el.scrollLeft;
            }});
            window.addEventListener('mouseup', () => {{ isDown = false; }});
            el.addEventListener('mouseleave', () => {{ isDown = false; }});
            el.addEventListener('mousemove', (e) => {{
                if (!isDown) return;
                e.preventDefault();
                const x = e.pageX - el.offsetLeft;
                const walk = (x - startX) * 1.35;
                if (Math.abs(walk) > 6) moved = true;
                el.scrollLeft = scrollLeft + (getComputedStyle(el).direction === 'rtl' ? walk : -walk);
            }});
            el.addEventListener('click', (e) => {{
                if (moved) {{ e.preventDefault(); e.stopPropagation(); moved = false; }}
            }}, true);
        }}
        enableDragScroll('navActionsStrip');
        // Keep the page at its designed scale on touch devices; preserve normal one-finger scrolling.
        ['gesturestart','gesturechange','gestureend'].forEach(type=>document.addEventListener(type,ev=>ev.preventDefault(),{{passive:false,capture:true}}));
        document.addEventListener('touchstart',ev=>{{if(ev.touches&&ev.touches.length>1)ev.preventDefault();}},{{passive:false,capture:true}});
        document.addEventListener('touchmove',ev=>{{if(ev.touches&&ev.touches.length>1)ev.preventDefault();}},{{passive:false,capture:true}});
        let seedaLastTouchEnd=0;
        document.addEventListener('touchend',ev=>{{const now=Date.now();if(now-seedaLastTouchEnd<330&&!ev.target.closest('input,textarea,select,[contenteditable="true"]'))ev.preventDefault();seedaLastTouchEnd=now;}},{{passive:false,capture:true}});
        document.addEventListener('dblclick',ev=>{{if(!ev.target.closest('input,textarea,select,[contenteditable="true"]'))ev.preventDefault();}},true);

        function getDecimalsByStore(storeKey) {{
            return ['noon_bh', 'namshi_bh', 'virgin_bh', 'jarir_bh', 'ourshopee_bh'].includes(storeKey) ? 2 : 3;
        }}

        function fmtPrice(val, storeKey) {{
            return Number(val || 0).toFixed(getDecimalsByStore(storeKey));
        }}

        function isBannedBannerUrl(u) {{
            if (!u) return true;
            const s = String(u).trim().toLowerCase();
            if (s.startsWith('data:image') || s.includes('blob.core.windows.net')) return true;
            return s.includes('banner') || s.includes('placeholder') || s.includes('no-image') || s.includes('default');
        }}

        function handleProductImageError(imgEl) {{
            const step = Number(imgEl.dataset.imgStep || '0');
            if (step === 0 && imgEl.dataset.proxy) {{
                imgEl.dataset.imgStep = '1';
                imgEl.src = imgEl.dataset.proxy;
                return;
            }}
            if (step <= 1 && imgEl.dataset.origin) {{
                imgEl.dataset.imgStep = '2';
                imgEl.src = imgEl.dataset.origin;
                return;
            }}
            if (step <= 2 && imgEl.dataset.storeLogo) {{
                imgEl.dataset.imgStep = '3';
                imgEl.src = imgEl.dataset.storeLogo;
                return;
            }}
            imgEl.onerror = null;
            imgEl.src = '/favicon.svg';
        }}

        async function shareDeal(title, priceStr, storeLabel, url) {{
            try {{ if(window.seedaShareCard && await window.seedaShareCard(title,priceStr,storeLabel,url)) return; }} catch(e) {{}}
            const shareText = `🎯 صيدة في البحرين (${{storeLabel}}):\\n${{title}}\\n💰 السعر: ${{priceStr}} BHD\\n🔗 ${{url}}`;
            if (navigator.share) {{
                try {{
                    await navigator.share({{ title: 'صيدة البحرين', text: shareText, url }});
                    return;
                }} catch (e) {{}}
            }}
            try {{
                await navigator.clipboard.writeText(shareText);
                showToast('✅ تم نسخ تفاصيل الصيدة والرابط للمشاركة!');
            }} catch (e) {{
                window.open('https://wa.me/?text=' + encodeURIComponent(shareText), '_blank');
            }}
        }}

        async function toggleSaveDeal(btn, payload) {{
            try {{
                const res = await fetch('/api/wishlist/toggle', {{
                    method: 'POST',
                    headers: {{ 'Content-Type': 'application/json' }},
                    body: JSON.stringify(payload)
                }});
                if (res.status === 401) {{
                    const nextUrl = encodeURIComponent(window.location.pathname + window.location.search);
                    window.location.href = '/login/google?next=' + nextUrl;
                    return;
                }}
                const data = await res.json();
                if (data.ok) {{
                    btn.classList.toggle('saved', !!data.saved);
                    btn.textContent = data.saved ? '⭐' : '☆';
                    showToast(data.saved ? '⭐ انحفظت في المفضلة!' : 'تمت الإزالة من المفضلة');
                }} else {{ showToast(data.error || 'تعذر حفظ المفضلة'); }}
            }} catch (e) {{
                console.error(e); showToast('تعذر الاتصال بالمفضلة');
            }}
        }}

        function normalizeArabicDigitsJs(str) {{
            return String(str || '').replace(/[٠-٩۰-۹]/g, ch => {{
                const code = ch.charCodeAt(0);
                if (code >= 0x0660 && code <= 0x0669) return String(code - 0x0660);
                if (code >= 0x06F0 && code <= 0x06F9) return String(code - 0x06F0);
                return ch;
            }});
        }}

        function extractPromoFromTitle(rawName) {{
            const name = String(rawName || '').trim();
            const splitMatch = name.match(/^(.*?)\\s*\\|\\s*🎁\\s*(.+)$/);
            if (splitMatch) return {{ cleanTitle: splitMatch[1].trim(), promoText: splitMatch[2].trim() }};
            const normName = normalizeArabicDigitsJs(name);
            const inlinePatterns = [
                /(اشتري?\\s*\\d+\\s*\\+\\s*\\d+\\s*(?:مجان[اًا]?|free)?)/i,
                /(\\d+\\s*\\+\\s*\\d+\\s*(?:مجان[اًا]?|free)?)/i,
                /(اختر\\s*أي\\s*\\d+[^|،]{{2,32}})/i,
                /(اشترِ?\\s*\\d+[^|،]{{2,32}})/i,
                /(هدية\\s*مجان[اًا]?[^|،]{{0,22}})/i,
                /(كاش\\s*باك[^|،]{{0,22}})/i,
                /(شحن\\s*مجان[اًا]?[^|،]{{0,18}})/i
            ];
            for (const pat of inlinePatterns) {{
                const m = normName.match(pat);
                if (m) return {{ cleanTitle: name, promoText: m[1].trim() }};
            }}
            return {{ cleanTitle: name, promoText: '' }};
        }}

        function renderProductCard(p) {{
            const storeKey = p.store || (String(p.sku || '').startsWith('ANSAR_') ? 'ansar_bh' : 'noon_bh');
            const storeLabel = getStoreLabel(storeKey);
            const storeLogo = getStoreLogo(storeKey);
            const currStr = fmtPrice(p.current_price, storeKey);
            const oldStr = p.old_price ? fmtPrice(p.old_price, storeKey) : null;
            const lowStr = fmtPrice(p.lowest_price, storeKey);
            const avgStr = fmtPrice(p.avg_price, storeKey);
            const unitSuffix = 'د.ب';

            const parsedTitle = extractPromoFromTitle(p.name || '');
            const displayName = parsedTitle.cleanTitle || (p.name || '');
            const promoOffer = String(p.promo_offer || p.promo_text || parsedTitle.promoText || '').trim();

            const rawImg = String(p.image_url || '').trim();
            const isLocalImg = rawImg.startsWith('/static/') && !isBannedBannerUrl(rawImg);
            const isHttpImg = /^https?:\\/\\//i.test(rawImg) && !isBannedBannerUrl(rawImg);

            const localSrc = isLocalImg ? rawImg : '';
            const originImg = isHttpImg ? rawImg : '';
            const proxyImg = isHttpImg ? ('/img-proxy?url=' + encodeURIComponent(rawImg)) : '';

            const primaryImg = (storeKey === 'microless_bh')
                ? (localSrc || storeLogo || proxyImg || originImg || '/favicon.svg')
                : (proxyImg || originImg || localSrc || storeLogo || '/favicon.svg');
            const initialStep = localSrc ? '0' : (proxyImg ? '1' : (originImg ? '2' : (storeLogo ? '3' : '4')));

            const oldHtml = oldStr ? `<span class="price-old">${{oldStr}} ${{unitSuffix}}</span>` : '';
            const vsAvgHtml = Number(p.vs_avg_pct || 0) >= 8 ? `<span class="vs-avg-pill">أقل من المتوسط ${{p.vs_avg_pct}}%</span>` : '';
            const discHtml = p.discount_pct > 0 ? `<span class="badge-disc">-${{Math.round(p.discount_pct)}}%</span>` : '';
            const promoHtml = promoOffer ? `<span class="badge-promo">🎁 ${{escapeHtml(promoOffer)}}</span>` : '';
            const realHtml = p.is_real_deal ? `<span class="badge-real">🔥 خوش صيدة</span>` : (p.is_lowest_now ? `<span class="badge-real">📉 أرخص سعر</span>` : '');
            const oosHtml = Number(p.in_stock ?? 1) === 0 ? `<span class="badge-oos">غير متوفر</span>` : '';
            const isSaved = !!p.is_saved;
            const savePayload = JSON.stringify({{
                deal_key: String(p.sku),
                title: p.name || '',
                price: `${{currStr}} BHD`,
                url: p.affiliate_url || p.product_url || ''
            }});
            const shareArgs = [
                JSON.stringify(displayName),
                JSON.stringify(currStr),
                JSON.stringify(storeLabel),
                JSON.stringify(p.affiliate_url || p.product_url || '')
            ].join(',').replace(/"/g, '&quot;');

            const detailUrl = `/product/${{encodeURIComponent(String(p.sku || ''))}}`;
            const offerUrl = p.affiliate_url || p.product_url || '#';
            return `
                <article class="deal-card">
                    <div class="deal-thumb">
                        <div class="badges-top-right">${{discHtml}}${{promoHtml}}${{realHtml}}${{oosHtml}}</div>
                        <span class="badge-store">${{escapeHtml(storeLabel)}}</span>
                        <a class="product-image-link" href="${{detailUrl}}" aria-label="تفاصيل ${{escapeHtml(displayName)}}">
                            <img src="${{escapeHtml(primaryImg)}}" data-proxy="${{escapeHtml(proxyImg)}}" data-origin="${{escapeHtml(originImg)}}" data-store-logo="${{escapeHtml(storeLogo)}}" data-img-step="${{initialStep}}" alt="${{escapeHtml(displayName)}}" loading="lazy" onerror="handleProductImageError(this)" />
                        </a>
                    </div>
                    <div class="deal-body">
                        <div class="deal-cat">${{escapeHtml(p.category || 'عام')}} • ${{escapeHtml(p.updated_ago || '')}}</div>
                        <h3 class="deal-title" title="${{escapeHtml(p.name)}}"><a href="${{detailUrl}}">${{escapeHtml(displayName)}}</a></h3>
                        <div class="price-row">
                            <span class="price-now">${{currStr}} BHD</span>
                            ${{oldHtml}}
                            ${{vsAvgHtml}}
                        </div>
                        <div class="history-mini">
                            <span>الأقل: <b>${{lowStr}} ${{unitSuffix}}</b></span>
                            <span>المتوسط: <b>${{avgStr}} ${{unitSuffix}}</b></span>
                        </div>
                        <div class="card-actions">
                            <a href="${{escapeHtml(offerUrl)}}" target="_blank" rel="noopener" class="btn-buy" aria-label="روح للعرض"><span class="btn-buy-full">روح للعرض</span><span class="btn-buy-short">عرض</span> ↗</a>
                            <button type="button" class="btn-hist btn-save ${{isSaved ? 'saved' : ''}}" data-save="${{escapeHtml(savePayload)}}" onclick="toggleSaveDeal(this, JSON.parse(this.dataset.save))" title="احفظه في المفضلة" aria-label="المفضلة">${{isSaved ? '⭐' : '☆'}}</button>
                            <button type="button" class="btn-hist" onclick='shareDeal(${{shareArgs}})' title="مشاركة العرض" aria-label="مشاركة العرض">📤</button>
                        </div>
                    </div>
                </article>
            `;
        }}

        let chartInstance = null;
        async function openHistoryModal(sku) {{
            const modal = document.getElementById('historyModal');
            modal.classList.add('open');
            document.getElementById('modalTitle').textContent = 'قاعدين نحمّل تاريخ السعر...';
            document.getElementById('modalVerdict').textContent = '';
            try {{
                const res = await fetch('/api/history/' + encodeURIComponent(sku));
                const data = await res.json();
                if (!res.ok) return;
                const p = data.product;
                const storeKey = p.store || (String(p.sku || '').startsWith('ANSAR_') ? 'ansar_bh' : 'noon_bh');
                document.getElementById('modalTitle').textContent = p.name;
                document.getElementById('modalVerdict').textContent = p.verdict || '';
                document.getElementById('modalBuyLink').href = p.affiliate_url;
                document.getElementById('modalStats').innerHTML = `
                    <div style="background:var(--bg-input); padding:10px; border-radius:12px; text-align:center;">
                        <div style="font-size:0.75rem; color:var(--text-secondary);">السعر الحين</div>
                        <strong style="color:var(--bh-red-bright); font-size:1.05rem;">${{fmtPrice(p.current_price, storeKey)}} BHD</strong>
                    </div>
                    <div style="background:var(--bg-input); padding:10px; border-radius:12px; text-align:center;">
                        <div style="font-size:0.75rem; color:var(--text-secondary);">أرخص سعر مرصود</div>
                        <strong style="color:var(--bh-green); font-size:1.05rem;">${{fmtPrice(p.lowest_price, storeKey)}} BHD</strong>
                    </div>
                    <div style="background:var(--bg-input); padding:10px; border-radius:12px; text-align:center;">
                        <div style="font-size:0.75rem; color:var(--text-secondary);">متوسط السعر</div>
                        <strong style="font-size:1.05rem;">${{fmtPrice(p.avg_price, storeKey)}} BHD</strong>
                    </div>
                `;
                const labels = data.history.map(h => h.date);
                const prices = data.history.map(h => h.price);
                const ctx = document.getElementById('priceChartCanvas').getContext('2d');
                if (chartInstance) chartInstance.destroy();
                chartInstance = new Chart(ctx, {{
                    type: 'line',
                    data: {{
                        labels,
                        datasets: [{{
                            label: 'السعر (BHD)',
                            data: prices,
                            borderColor: '#FF2A44',
                            backgroundColor: 'rgba(255, 42, 68, 0.16)',
                            fill: true,
                            tension: 0.3,
                            pointRadius: 4
                        }}]
                    }},
                    options: {{
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {{ legend: {{ display: false }} }}
                    }}
                }});
            }} catch (e) {{
                console.error(e);
            }}
        }}

        function closeHistoryModal() {{
            document.getElementById('historyModal').classList.remove('open');
        }}
    </script>
    {notification_script}
    {extra_script}
    {sf.PWA_SCRIPT}
    {sf.seeda_chat.widget(user) if active_nav == 'home' else ''}
    {seeda_v5.SHARE_JS}
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def page_home(request: Request):
    user = get_current_user(request)
    has_custom_logo = (BASE_DIR / "logo.png").exists()
    orb_logo_html = (
        '<img src="/logo.png" alt="صيدة" class="seeda-orb-img" />'
        if has_custom_logo
        else r"""
        <svg viewBox="0 0 64 64" class="seeda-orb-svg" aria-hidden="true">
            <defs>
                <linearGradient id="homeOrbGrad" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stop-color="#FF2A44"/>
                    <stop offset="100%" stop-color="#F59E0B"/>
                </linearGradient>
            </defs>
            <circle cx="32" cy="32" r="28" fill="url(#homeOrbGrad)"/>
            <circle cx="32" cy="32" r="18" fill="none" stroke="#FFFFFF" stroke-width="2.5" stroke-dasharray="6 4"/>
            <circle cx="32" cy="32" r="7" fill="#FFFFFF"/>
            <circle cx="32" cy="32" r="3" fill="#CE1126"/>
        </svg>
        """
    )

    store_order = [
        "noon_bh", "namshi_bh", "extra_bh", "microless_bh", "alershad_bh",
        "alnasser_bh", "randb_bh", "max_bh", "splash_bh", "ramez_bh", "hypermax_bh", "ansar_bh",
        "baraka_bh", "albayan_bh", "zain_bh", "stc_bh", "batelco_bh",
        "virgin_bh", "jarir_bh", "sharafdg_bh", "ourshopee_bh",
        "advancedpc_bh", "lulu_bh", "ishop_bh", "aivi_bh", "soko_bh", "talabat_mart_bh",
        "flormar_bh", "ninja_bh", "asq_bh", "almajed4oud_bh", "bbw_bh", "miniso_bh"
    ]
    store_cards_parts = []
    for k in store_order:
        meta = STORE_META[k]
        icon_html = f"""
            <div class="store-icon-box">
                <img src="{meta['logo']}" alt="{html.escape(meta['badge'])}" class="store-logo-img"
                     onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';" />
                <span class="store-fallback-badge" style="display:none; background:{meta['accent']}; color:{'#111827' if meta['text_dark'] else '#FFFFFF'};">{html.escape(meta['badge'])}</span>
            </div>
        """
        store_cards_parts.append(f"""
            <a href="/deals?store={k}" class="store-card" style="border-color: rgba(255, 255, 255, 0.12);">
                {icon_html}
                <div class="store-name">{html.escape(meta['label'])}</div>
                <div class="store-meta" id="homeMeta_{k}">شغال الحين • BHD</div>
            </a>
        """)
    stores_cards_html = "".join(store_cards_parts)

    body = f"""
    <section class="hero-box">
        <div>
            <div class="hero-badge"><span class="live-dot"></span> صيدة البحرين • متابعة الأسعار وسوق المستعمل</div>
            <h1 class="hero-title">أقوى صيدات البحرين… <span>أول ما تنزل 🎯</span></h1>
            <p class="hero-desc">
                نراقب الأسعار بالدينار البحريني (BHD / د.ب) في متاجر البحرين ونوريك تاريخ السعر عشان تعرف إذا الخصم صج يسوى، وتقدر بعد تبيع وتشتري مستعمل بأمان.
            </p>
            <div class="hero-cta-group">
                <a href="/deals?real_only=1" class="btn-primary">🔥 الصيدات الحقيقية</a>
                <a href="/deals?drop_24h=1" class="btn-outline">⚡ هبوط آخر 24 ساعة</a>
                <a href="/used" class="btn-outline">♻️ سوق المستعمل</a>
                <a href="/used/new" class="btn-outline">+ اعرض مستعمل للبيع</a>
            </div>
            <div class="hero-stats">
                <div class="stat-item"><strong id="statTotal">--</strong><span id="statTotalSub">منتج متوفر في البحرين</span></div>
                <div class="stat-item"><strong id="statReal" style="color:var(--bh-green);">--</strong><span>خوش صيدة حسب القراءات</span></div>
                <div class="stat-item"><strong id="statUsed" style="color:var(--bh-cyan);">--</strong><span>إعلان مستعمل نشط</span></div>
                <div class="stat-item"><strong id="statUpdated" style="font-size:1rem;">--</strong><span>آخر تحديث للأسعار</span></div>
            </div>
        </div>

        <div class="hero-showcase">
            <div class="showcase-orb-banner">
                <div class="showcase-orb-info">
                    <span class="tag-pill">متابعة دورية</span>
                    <div style="font-weight:900; font-size:1rem; line-height:1.35;">رادار صيدة الذكي 🎯</div>
                    <div style="font-size:0.78rem; color:var(--text-secondary);">اضغط على شعار صيدة ودش على الصيدات الصجية</div>
                </div>
                <a href="/deals?real_only=1" class="seeda-animated-orb" title="لوجو صيدة المتحرك — چوف الصيدات">
                    {orb_logo_html}
                </a>
            </div>
            <div class="showcase-row">
                <div>
                    <div style="font-weight:800; font-size:0.9rem;">1. نكشف الخصومات الوهمية</div>
                    <div style="font-size:0.78rem; color:var(--text-secondary);">نقيس السعر الحالي على متوسط وأقل سعر مسجل</div>
                </div>
                <span style="color:var(--bh-green); font-weight:900;">✓ مضبوط</span>
            </div>
            <div class="showcase-row">
                <div>
                    <div style="font-weight:800; font-size:0.9rem;">2. سوق المستعمل المراجع ♻️</div>
                    <div style="font-size:0.78rem; color:var(--text-secondary);">نقارنلك سعر المستعمل بسعر الجديد في المتاجر</div>
                </div>
                <a href="/used" style="color:var(--bh-cyan); font-weight:800; font-size:0.84rem;">تصفح ↗</a>
            </div>
            <div class="showcase-row">
                <div>
                    <div style="font-weight:800; font-size:0.9rem;">3. تنبيهات على تيليجرام</div>
                    <div style="font-size:0.78rem; color:var(--text-secondary);">إذا رصدنا نزول السعر، يوصلك الخبر حسب إعداداتك</div>
                </div>
                <a href="{TELEGRAM_CHANNEL_URL}" target="_blank" style="color:#38BDF8; font-weight:800; font-size:0.84rem;">دش الحين ↗</a>
            </div>
        </div>
    </section>

    <section class="strip-wrap">
        <div class="sec-head">
            <div>
                <h2 class="sec-title">🏬 المتاجر في البحرين</h2>
                <div class="sec-sub">اسحب يمين ويسار في الشريط أو افتح صفحة كل المتاجر</div>
            </div>
            <div class="sec-head-actions">
                <div class="strip-controls">
                    <button type="button" class="strip-arrow" onclick="scrollHorizontalStrip('homeStoresStrip', 1)" aria-label="اللي عقبه">→</button>
                    <button type="button" class="strip-arrow" onclick="scrollHorizontalStrip('homeStoresStrip', -1)" aria-label="اللي قبله">←</button>
                </div>
                <a href="/stores" class="btn-outline">كل المتاجر ←</a>
            </div>
        </div>
        <div class="stores-strip" id="homeStoresStrip">
            {stores_cards_html}
        </div>
    </section>

    <section class="strip-wrap">
        <div class="sec-head">
            <div>
                <h2 class="sec-title">📂 الأقسام</h2>
                <div class="sec-sub">قلّب في شريط الأقسام وافتح القسم اللي تبيه بضغطة وحدة</div>
            </div>
            <div class="sec-head-actions">
                <div class="strip-controls">
                    <button type="button" class="strip-arrow" onclick="scrollHorizontalStrip('homeCatsGrid', 1)" aria-label="اللي عقبه">→</button>
                    <button type="button" class="strip-arrow" onclick="scrollHorizontalStrip('homeCatsGrid', -1)" aria-label="اللي قبله">←</button>
                </div>
                <a href="/categories" class="btn-outline">كل الأقسام ←</a>
            </div>
        </div>
        <div class="cats-strip" id="homeCatsGrid"></div>
    </section>

    <section style="margin-bottom: 38px;">
        <div class="sec-head">
            <div>
                <h2 class="sec-title"><span class="live-dot"></span> أقوى لقطات وهبوط آخر 24 ساعة</h2>
                <div class="sec-sub">أجدد المنتجات اللي نزلت أسعارها أو عليها خصم حقيقي يسوى</div>
            </div>
            <div style="display:flex; gap:8px;">
                <a href="/deals?drop_24h=1" class="btn-outline">⚡ هبوط 24 ساعة</a>
                <a href="/deals" class="btn-primary">چوف الكل ←</a>
            </div>
        </div>
        <div class="products-grid" id="homeDealsGrid"></div>
    </section>
    """

    script = """
    <script>
        enableDragScroll('homeStoresStrip');
        enableDragScroll('homeCatsGrid');

        function bindStoreMeta(sum) {
            const st = sum.stores || {};
            Object.keys(st).forEach(k => {
                const el = document.getElementById('homeMeta_' + k);
                if (el) {
                    el.textContent = `${st[k].count} منتج • خصم لحد ${st[k].max_discount}%`;
                }
            });
            const sdg = st.sharafdg_bh || st.sharaf_bh;
            const sdgEl = document.getElementById('homeMeta_sharafdg_bh');
            if (sdg && sdgEl) {
                sdgEl.textContent = `${sdg.count} منتج • خصم لحد ${sdg.max_discount}%`;
            }
        }

        async function loadHome() {
            try {
                const sumRes = await fetch('/api/summary');
                const sum = await sumRes.json();
                document.getElementById('statTotal').textContent = sum.total_active.toLocaleString('ar-BH');
                if (sum.total_all && sum.total_all > sum.total_active) {
                    document.getElementById('statTotalSub').textContent = `متوفر (من أصل ${sum.total_all.toLocaleString('ar-BH')})`;
                }
                document.getElementById('statReal').textContent = sum.real_deals.toLocaleString('ar-BH');
                document.getElementById('statUsed').textContent = (sum.used_active_count || 0).toLocaleString('ar-BH');
                document.getElementById('statUpdated').textContent = sum.last_updated_text;
                bindStoreMeta(sum);

                const catsGrid = document.getElementById('homeCatsGrid');
                catsGrid.innerHTML = sum.categories.map(c => `
                    <a href="/deals?category=${encodeURIComponent(c.name)}" class="cat-card">
                        <div style="display:flex; align-items:center; gap:12px; min-width:0;">
                            <div class="cat-badge-icon">🎯</div>
                            <div style="min-width:0;">
                                <div style="font-weight:800; font-size:0.95rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(c.name)}</div>
                                <div style="font-size:0.78rem; color:var(--text-secondary);">${c.count} منتج • خصم لحد ${c.max_discount}%</div>
                            </div>
                        </div>
                        <span class="cat-arrow">←</span>
                    </a>
                `).join('');

                const prodRes = await fetch('/api/products?sort=real&limit=12');
                const prodData = await prodRes.json();
                const grid = document.getElementById('homeDealsGrid');
                if (!prodData.items.length) {
                    grid.innerHTML = '<p style="color:var(--text-secondary);">ما حصلنا منتجات مسجلة للحين، جرّب مرة ثانية بعدين.</p>';
                } else {
                    grid.innerHTML = prodData.items.map(renderProductCard).join('');
                }
            } catch (e) {
                console.error(e);
            }
        }
        loadHome();
    </script>
    """
    return render_layout("الرئيسية", "home", body, script, user=user)


@app.get("/deals", response_class=HTMLResponse)
def page_deals(request: Request):
    user = get_current_user(request)
    body = """
    <div class="sec-head">
        <div>
            <h1 class="sec-title"><span class="live-dot"></span> العروض الحين في البحرين</h1>
            <div class="sec-sub">فلتر حسب المتجر، القسم، ميزانيتك بالدينار البحريني، أو الصيدات الحقيقية</div>
        </div>
        <div id="dealsCountBadge" class="tag-pill">قاعدين نحمّل...</div>
    </div>

    <div class="filter-bar">
        <input type="text" id="filterQ" placeholder="دوّر بالاسم..." style="flex:1; min-width:180px;" />
        <select id="filterStore">
            <option value="">كل المتاجر</option>
            <option value="noon_bh">نون البحرين</option>
            <option value="namshi_bh">نمشي البحرين</option>
            <option value="extra_bh">إكسترا البحرين</option>
            <option value="microless_bh">ميكروليس البحرين</option>
            <option value="alershad_bh">الإرشاد البحرين</option>
            <option value="alnasser_bh">النصر البحرين</option>
            <option value="randb_bh">آر أند بي البحرين</option>
            <option value="max_bh">ماكس البحرين</option>
            <option value="splash_bh">سبلاش البحرين</option>
            <option value="ramez_bh">رامز البحرين</option>
            <option value="hypermax_bh">هايبرماكس البحرين</option>
            <option value="ansar_bh">أنصار جاليري البحرين</option>
            <option value="baraka_bh">البركة للرياضة البحرين</option>
            <option value="albayan_bh">البيان البحرين</option>
            <option value="zain_bh">زين البحرين</option>
            <option value="stc_bh">stc البحرين</option>
            <option value="batelco_bh">باتلكو البحرين</option>
            <option value="virgin_bh">فيرجن ميجاستور البحرين</option>
            <option value="jarir_bh">مكتبة جرير البحرين</option>
            <option value="sharafdg_bh">شرف DG البحرين</option>
            <option value="ourshopee_bh">أور شوبي البحرين</option>
            <option value="advancedpc_bh">أدفانسد بي سي البحرين</option>
            <option value="lulu_bh">لولو هايبرماركت البحرين</option>
            <option value="ishop_bh">آي شوب البحرين</option>
            <option value="aivi_bh">أيفي البحرين</option>
            <option value="soko_bh">سوكو البحرين</option>
            <option value="talabat_mart_bh">طلبات مارت البحرين</option>
            <option value="flormar_bh">فلورمار البحرين</option>
            <option value="ninja_bh">نينجا البحرين</option>
            <option value="asq_bh">عبد الصمد القرشي البحرين</option>
            <option value="almajed4oud_bh">الماجد للعود البحرين</option>
            <option value="bbw_bh">باث آند بودي وركس البحرين</option>
            <option value="miniso_bh">مينيسو البحرين</option>
        </select>
        <select id="filterCat">
            <option value="">كل الأقسام</option>
        </select>
        <input type="number" id="filterMinPrice" placeholder="أقل سعر (BHD)" min="0" step="0.5" style="width:130px;" />
        <input type="number" id="filterMaxPrice" placeholder="أعلى سعر (BHD)" min="0" step="0.5" style="width:130px;" />
        <select id="filterSort">
            <option value="recent">الأجدد نزولاً</option>
            <option value="real">خوش صيدات أولاً</option>
            <option value="discount">أعلى خصم</option>
            <option value="price_asc">السعر: من الأرخص للأغلى</option>
            <option value="price_desc">السعر: من الأغلى للأرخص</option>
        </select>
        <button type="button" id="applyBtn" class="btn-primary">طبّق</button>
    </div>

    <div class="quick-chips-bar">
        <button type="button" id="toggleRealBtn" class="chip-toggle">🔥 صيدات حقيقية بس</button>
        <button type="button" id="toggleLowestBtn" class="chip-toggle">📉 وصل لأقل سعر تاريخياً</button>
        <button type="button" id="toggleDrop24Btn" class="chip-toggle">⚡ هبوط آخر 24 ساعة</button>
        <button type="button" id="chipDisc50Btn" class="chip-toggle">💥 خصم +50%</button>
        <button type="button" id="chipUnder10Btn" class="chip-toggle">💰 أقل من 10 د.ب</button>
        <button type="button" id="toggleOosBtn" class="chip-toggle">📦 شمل غير المتوفر</button>
        <button type="button" id="resetFiltersBtn" class="chip-toggle" style="color:var(--bh-red-bright);">✕ تصفير الفلاتر</button>
    </div>

    <div class="products-grid" id="dealsGrid"></div>
    <div id="paginationBox" style="display:flex; justify-content:center; gap:10px; margin-top:28px;"></div>
    """

    script = """
    <script>
        const urlParams = new URLSearchParams(window.location.search);
        let realOnly = urlParams.get('real_only') === '1' ? 1 : 0;
        let lowestOnly = urlParams.get('lowest_only') === '1' ? 1 : 0;
        let drop24h = urlParams.get('drop_24h') === '1' ? 1 : 0;
        let includeOos = urlParams.get('include_oos') === '1' ? 1 : 0;
        let minDiscount = Number(urlParams.get('min_discount') || 0);
        let currentPage = 1;
        let preferredCat = urlParams.get('category') || '';

        document.getElementById('filterQ').value = urlParams.get('q') || '';
        document.getElementById('filterStore').value = urlParams.get('store') || '';
        document.getElementById('filterSort').value = urlParams.get('sort') || 'recent';
        if (urlParams.get('min_price')) document.getElementById('filterMinPrice').value = urlParams.get('min_price');
        if (urlParams.get('max_price')) document.getElementById('filterMaxPrice').value = urlParams.get('max_price');

        function syncQuickChipStates() {
            document.getElementById('toggleRealBtn').classList.toggle('active', realOnly === 1);
            document.getElementById('toggleLowestBtn').classList.toggle('active', lowestOnly === 1);
            document.getElementById('toggleDrop24Btn').classList.toggle('active', drop24h === 1);
            document.getElementById('toggleOosBtn').classList.toggle('active', includeOos === 1);
            document.getElementById('chipDisc50Btn').classList.toggle('active', minDiscount >= 50);
            const maxP = Number(document.getElementById('filterMaxPrice').value || 0);
            document.getElementById('chipUnder10Btn').classList.toggle('active', maxP > 0 && maxP <= 10);
        }
        syncQuickChipStates();

        document.getElementById('toggleRealBtn').addEventListener('click', function() {
            realOnly = realOnly ? 0 : 1;
            syncQuickChipStates();
            applyFilters(1);
        });

        document.getElementById('toggleLowestBtn').addEventListener('click', function() {
            lowestOnly = lowestOnly ? 0 : 1;
            syncQuickChipStates();
            applyFilters(1);
        });

        document.getElementById('toggleDrop24Btn').addEventListener('click', function() {
            drop24h = drop24h ? 0 : 1;
            syncQuickChipStates();
            applyFilters(1);
        });

        document.getElementById('chipDisc50Btn').addEventListener('click', function() {
            minDiscount = minDiscount >= 50 ? 0 : 50;
            syncQuickChipStates();
            applyFilters(1);
        });

        document.getElementById('chipUnder10Btn').addEventListener('click', function() {
            const maxInput = document.getElementById('filterMaxPrice');
            if (Number(maxInput.value) === 10) {
                maxInput.value = '';
            } else {
                maxInput.value = '10';
            }
            syncQuickChipStates();
            applyFilters(1);
        });

        document.getElementById('toggleOosBtn').addEventListener('click', async function() {
            includeOos = includeOos ? 0 : 1;
            syncQuickChipStates();
            await initCategoriesFilter(document.getElementById('filterStore').value);
            applyFilters(1);
        });

        document.getElementById('resetFiltersBtn').addEventListener('click', async function() {
            realOnly = 0; lowestOnly = 0; drop24h = 0; includeOos = 0; minDiscount = 0; preferredCat = '';
            document.getElementById('filterQ').value = '';
            document.getElementById('filterStore').value = '';
            document.getElementById('filterMinPrice').value = '';
            document.getElementById('filterMaxPrice').value = '';
            document.getElementById('filterSort').value = 'recent';
            syncQuickChipStates();
            await initCategoriesFilter('');
            applyFilters(1);
        });

        document.getElementById('filterStore').addEventListener('change', async function() {
            preferredCat = '';
            await initCategoriesFilter(this.value);
            applyFilters(1);
        });

        document.getElementById('filterSort').addEventListener('change', () => applyFilters(1));
        document.getElementById('filterCat').addEventListener('change', () => applyFilters(1));
        document.getElementById('applyBtn').addEventListener('click', () => { syncQuickChipStates(); applyFilters(1); });

        ['filterQ', 'filterMinPrice', 'filterMaxPrice'].forEach(id => {
            document.getElementById(id).addEventListener('keydown', function(e) {
                if (e.key === 'Enter') {
                    e.preventDefault();
                    syncQuickChipStates();
                    applyFilters(1);
                }
            });
        });

        async function initCategoriesFilter(storeVal = '') {
            const params = new URLSearchParams();
            if (storeVal) params.set('store', storeVal);
            if (includeOos) params.set('include_oos', '1');
            const qs = params.toString() ? ('?' + params.toString()) : '';
            const res = await fetch('/api/summary' + qs);
            const data = await res.json();
            const sel = document.getElementById('filterCat');
            sel.innerHTML = '<option value="">كل الأقسام</option>';
            let matched = false;
            data.categories.forEach(c => {
                if (!c.name) return;
                const opt = document.createElement('option');
                opt.value = c.name;
                opt.textContent = `${c.name} (${c.count})`;
                if (preferredCat && c.name === preferredCat) {
                    opt.selected = true;
                    matched = true;
                }
                sel.appendChild(opt);
            });
            if (!matched) sel.value = '';
        }

        async function applyFilters(page = 1) {
            currentPage = page;
            const q = document.getElementById('filterQ').value;
            const store = document.getElementById('filterStore').value;
            const cat = document.getElementById('filterCat').value;
            const sort = document.getElementById('filterSort').value;
            const minP = document.getElementById('filterMinPrice').value;
            const maxP = document.getElementById('filterMaxPrice').value;

            const qs = new URLSearchParams({
                q, category: cat, store, sort,
                real_only: realOnly,
                lowest_only: lowestOnly,
                drop_24h: drop24h,
                include_oos: includeOos,
                min_discount: minDiscount,
                page, limit: 24
            });
            if (minP !== '') qs.set('min_price', minP);
            if (maxP !== '') qs.set('max_price', maxP);

            const res = await fetch('/api/products?' + qs.toString());
            const data = await res.json();

            document.getElementById('dealsCountBadge').textContent = `${data.total.toLocaleString('ar-BH')} عرض`;
            const grid = document.getElementById('dealsGrid');
            if (!data.items.length) {
                grid.innerHTML = '<p style="color:var(--text-secondary);">ما حصلنا شي يطابق بحثك الحين.</p>';
            } else {
                grid.innerHTML = data.items.map(renderProductCard).join('');
            }

            const pag = document.getElementById('paginationBox');
            pag.innerHTML = '';
            if (data.pages > 1) {
                if (page > 1) pag.innerHTML += `<button class="btn-outline" onclick="applyFilters(${page - 1})">اللي قبل</button>`;
                pag.innerHTML += `<span style="padding:8px 14px; font-weight:700;">صفحة ${page} من ${data.pages}</span>`;
                if (page < data.pages) pag.innerHTML += `<button class="btn-outline" onclick="applyFilters(${page + 1})">اللي عقبه</button>`;
            }
        }

        const initialStore = document.getElementById('filterStore').value;
        initCategoriesFilter(initialStore).then(() => applyFilters(1));
    </script>
    """
    return render_layout("العروض الحين", "deals", body, script, user=user)


# ==============================================================================
# USED MARKETPLACE ROUTES (/used, /used/new, /used/{id}, /my-used)
# ==============================================================================

@app.get("/used", response_class=HTMLResponse)
def page_used_market(request: Request):
    user = get_current_user(request)
    cat_opts = "".join(f'<option value="{html.escape(c)}">{html.escape(c)}</option>' for c in USED_CATEGORIES)
    area_opts = "".join(f'<option value="{html.escape(a)}">{html.escape(a)}</option>' for a in BAHRAIN_AREAS)
    cond_opts = "".join(f'<option value="{html.escape(k)}">{html.escape(v)}</option>' for k, v in USED_CONDITIONS.items())

    body = f"""
    <section class="hero-box" style="grid-template-columns:1.5fr 1fr; padding:26px 28px; margin-bottom:24px;">
        <div>
            <div class="hero-badge">♻️ سوق المستعمل في البحرين • إعلانات مراجعة</div>
            <h1 class="hero-title" style="font-size:1.85rem;">بيع واشترِ مستعمل في البحرين <span>بثقة 🎯</span></h1>
            <p class="hero-desc" style="margin-bottom:16px;">
                أي إعلان مستعمل يمر على مراجعة الإدارة قبل النشر لضمان الجدية، ونقارنلك السعر تلقائياً بسعر الجديد في متاجر البحرين!
            </p>
            <div class="hero-cta-group" style="margin-bottom:0;">
                <a href="/used/new" class="btn-primary">+ اعرض غرضك المستعمل للبيع</a>
                <a href="/my-used" class="btn-outline">📦 إدارة إعلاناتي</a>
            </div>
        </div>
        <div class="hero-showcase" style="padding:16px;">
            <div style="font-weight:900; font-size:0.95rem; color:#FBBF24;">🛡️ نصائح أمان قبل الشراء:</div>
            <div style="font-size:0.82rem; color:var(--text-secondary); line-height:1.65;">
                • عاين الغرض وجرّبه بنفسك في مكان عام في البحرين.<br/>
                • لا تحوّل أي عربون أو مبلغ مسبق قبل الاستلام.<br/>
                • قارن السعر المطلوب بسعر الجديد المعروض داخل صفحة الإعلان.
            </div>
        </div>
    </section>

    <div class="sec-head">
        <div>
            <h2 class="sec-title">🛒 أحدث إعلانات المستعمل المعتمدة</h2>
            <div class="sec-sub">فلتر حسب القسم أو المنطقة في البحرين أو الحالة</div>
        </div>
        <div id="usedCountBadge" class="tag-pill">قاعدين نحمّل...</div>
    </div>

    <div class="filter-bar">
        <input type="text" id="usedQ" placeholder="ابحث في المستعمل (آيفون، لابتوب، بلايستيشن...)" style="flex:1; min-width:190px;" />
        <select id="usedCat">
            <option value="">كل الأقسام</option>
            {cat_opts}
        </select>
        <select id="usedArea">
            <option value="">كل مناطق البحرين</option>
            {area_opts}
        </select>
        <select id="usedCond">
            <option value="">كل الحالات</option>
            {cond_opts}
        </select>
        <input type="number" id="usedMinPrice" placeholder="من (BHD)" min="0" step="1" style="width:110px;" />
        <input type="number" id="usedMaxPrice" placeholder="إلى (BHD)" min="0" step="1" style="width:110px;" />
        <select id="usedSort">
            <option value="recent">الأحدث نشراً</option>
            <option value="price_asc">السعر: الأقل أولاً</option>
            <option value="price_desc">السعر: الأعلى أولاً</option>
        </select>
        <button type="button" id="usedApplyBtn" class="btn-primary">بحث</button>
    </div>

    <div class="products-grid" id="usedGrid"></div>
    <div id="usedPaginationBox" style="display:flex; justify-content:center; gap:10px; margin-top:28px;"></div>
    """

    script = """
    <script>
        function renderUsedCard(item) {
            const negBadge = item.negotiable ? `<span class="badge-real">قابل للتفاوض</span>` : '';
            const condBadge = `<span class="badge-used">${escapeHtml(item.condition_label)}</span>`;
            const extraTags = [
                item.has_box ? '📦 بالكرتون' : '',
                item.has_warranty ? '🛡️ عليه ضمان' : ''
            ].filter(Boolean).join(' • ');

            return `
                <article class="deal-card">
                    <a href="/used/${item.id}" class="deal-thumb" style="background:var(--bg-input);">
                        <div class="badges-top-right">${condBadge}${negBadge}</div>
                        <span class="badge-store">📍 ${escapeHtml(item.area)}</span>
                        <img src="${escapeHtml(item.cover_image)}" alt="${escapeHtml(item.title)}" loading="lazy" onerror="this.src='/favicon.svg'" />
                    </a>
                    <div class="deal-body">
                        <div class="deal-cat">${escapeHtml(item.category)} • ${escapeHtml(item.posted_ago)}</div>
                        <a href="/used/${item.id}"><h3 class="deal-title">${escapeHtml(item.title)}</h3></a>
                        <div class="price-row">
                            <span class="price-now">${escapeHtml(item.price_fmt)} BHD</span>
                        </div>
                        <div class="history-mini">
                            <span>البائع: <b>${escapeHtml(item.seller_name || 'مستخدم صيدة')}</b></span>
                            <span>${escapeHtml(extraTags || 'معاينة في البحرين')}</span>
                        </div>
                        <div class="card-actions" style="grid-template-columns: 1fr;">
                            <a href="/used/${item.id}" class="btn-buy">چوف التفاصيل والتواصل ←</a>
                        </div>
                    </div>
                </article>
            `;
        }

        async function loadUsedListings(page = 1) {
            const qs = new URLSearchParams({
                q: document.getElementById('usedQ').value,
                category: document.getElementById('usedCat').value,
                area: document.getElementById('usedArea').value,
                condition: document.getElementById('usedCond').value,
                sort: document.getElementById('usedSort').value,
                page, limit: 20
            });
            const minP = document.getElementById('usedMinPrice').value;
            const maxP = document.getElementById('usedMaxPrice').value;
            if (minP !== '') qs.set('min_price', minP);
            if (maxP !== '') qs.set('max_price', maxP);

            const res = await fetch('/api/used?' + qs.toString());
            const data = await res.json();
            document.getElementById('usedCountBadge').textContent = `${data.total.toLocaleString('ar-BH')} إعلان متاح`;
            const grid = document.getElementById('usedGrid');
            if (!data.items.length) {
                grid.innerHTML = `
                    <div class="wishlist-empty" style="grid-column: 1 / -1;">
                        <div style="font-size:2.2rem; margin-bottom:8px;">♻️</div>
                        <h3 style="font-weight:900; margin-bottom:6px;">ما في إعلانات مستعمل تطابق بحثك الحين</h3>
                        <p style="color:var(--text-secondary); font-size:0.9rem; margin-bottom:16px;">عندك جهاز أو غرض نظيف ما تحتاجه؟ اعرضه الحين ببلاش!</p>
                        <a href="/used/new" class="btn-primary">+ أضف أول إعلان</a>
                    </div>
                `;
            } else {
                grid.innerHTML = data.items.map(renderUsedCard).join('');
            }

            const pag = document.getElementById('usedPaginationBox');
            pag.innerHTML = '';
            if (data.pages > 1) {
                if (page > 1) pag.innerHTML += `<button class="btn-outline" onclick="loadUsedListings(${page - 1})">اللي قبل</button>`;
                pag.innerHTML += `<span style="padding:8px 14px; font-weight:700;">صفحة ${page} من ${data.pages}</span>`;
                if (page < data.pages) pag.innerHTML += `<button class="btn-outline" onclick="loadUsedListings(${page + 1})">اللي عقبه</button>`;
            }
        }

        document.getElementById('usedApplyBtn').addEventListener('click', () => loadUsedListings(1));
        ['usedCat', 'usedArea', 'usedCond', 'usedSort'].forEach(id => {
            document.getElementById(id).addEventListener('change', () => loadUsedListings(1));
        });
        document.getElementById('usedQ').addEventListener('keydown', (e) => {
            if (e.key === 'Enter') { e.preventDefault(); loadUsedListings(1); }
        });

        loadUsedListings(1);
    </script>
    """
    return render_layout("سوق المستعمل في البحرين", "used", body, script, user=user)


@app.get("/used/new", response_class=HTMLResponse)
def page_used_new(request: Request, error: str = ""):
    user = get_current_user(request)
    if not user or not user.get("id"):
        body = """
        <div class="wishlist-empty">
            <div style="font-size:2.4rem; margin-bottom:10px;">♻️</div>
            <h1 style="font-size:1.45rem; font-weight:900; margin-bottom:8px;">سجّل دخولك عشان تنشر إعلان مستعمل</h1>
            <p style="color:var(--text-secondary); font-size:0.94rem; margin-bottom:20px;">
                التسجيل يحمي سوق المستعمل في صيدة ويخليك تدير إعلاناتك وتعدل حالتها لـ "تم البيع".
            </p>
            <div style="display:flex; justify-content:center; gap:10px; flex-wrap:wrap;">
                <a href="/login/google?next=%2Fused%2Fnew" class="btn-primary">دخول سريع بقوقل</a>
                <a href="/login" class="btn-outline">دخول بالإيميل</a>
            </div>
        </div>
        """
        return render_layout("أضف إعلان مستعمل", "used", body, user=None)

    cat_opts = "".join(f'<option value="{html.escape(c)}">{html.escape(c)}</option>' for c in USED_CATEGORIES)
    area_opts = "".join(f'<option value="{html.escape(a)}">{html.escape(a)}</option>' for a in BAHRAIN_AREAS)
    cond_opts = "".join(f'<option value="{html.escape(k)}">{html.escape(v)}</option>' for k, v in USED_CONDITIONS.items())
    err_html = (
        f'<div style="background:rgba(239,68,68,0.14);border:1px solid #EF4444;color:#FCA5A5;padding:11px 14px;border-radius:12px;margin-bottom:16px;font-weight:700;">{html.escape(error)}</div>'
        if error
        else ""
    )

    body = f"""
    <div class="form-card">
        <div class="hero-badge" style="margin-bottom:10px;">♻️ سوق المستعمل • مراجعة الأدمن</div>
        <h1 style="font-size:1.55rem; font-weight:900; margin-bottom:6px;">اعرض غرضك المستعمل للبيع في البحرين</h1>
        <p style="font-size:0.88rem; color:var(--text-secondary); margin-bottom:20px;">
            بعد الإرسال، إعلانك بيوصل للأدمن للمراجعة السريعة وبيظهر للكل في قسم المستعمل فور الموافقة عليه.
        </p>
        {err_html}
        <form action="/used/new" method="post" enctype="multipart/form-data">
            <div class="form-group">
                <label>عنوان الإعلان *</label>
                <input type="text" name="title" required maxlength="140" placeholder="مثال: آيفون 15 برو ماكس 256 جيجا تيتانيوم طبيعي نظيف جداً" />
            </div>

            <div class="form-grid-2">
                <div class="form-group">
                    <label>القسم *</label>
                    <select name="category" required>{cat_opts}</select>
                </div>
                <div class="form-group">
                    <label>حالة الغرض *</label>
                    <select name="condition" required>{cond_opts}</select>
                </div>
            </div>

            <div class="form-grid-2">
                <div class="form-group">
                    <label>السعر المطلوب بالدينار البحريني (BHD) *</label>
                    <input type="number" name="price" required min="0.5" step="0.1" placeholder="مثال: 265" />
                </div>
                <div class="form-group">
                    <label>المنطقة في البحرين *</label>
                    <select name="area" required>{area_opts}</select>
                </div>
            </div>

            <div class="form-group">
                <label>الوصف والتفاصيل *</label>
                <textarea name="description" rows="4" required maxlength="2000" placeholder="اذكر مدة الاستخدام، نسبة البطارية إن وجدت، الملحقات، وأي ملاحظات بكل صراحة..."></textarea>
            </div>

            <div style="display:flex; gap:18px; flex-wrap:wrap; margin-bottom:16px; background:var(--bg-input); padding:12px 14px; border-radius:12px; border:1px solid var(--border-color);">
                <label style="display:inline-flex; align-items:center; gap:7px; cursor:pointer; font-weight:700; font-size:0.86rem;">
                    <input type="checkbox" name="negotiable" value="1" checked /> السعر قابل للتفاوض
                </label>
                <label style="display:inline-flex; align-items:center; gap:7px; cursor:pointer; font-weight:700; font-size:0.86rem;">
                    <input type="checkbox" name="has_box" value="1" /> معه الكرتون الأصلي
                </label>
                <label style="display:inline-flex; align-items:center; gap:7px; cursor:pointer; font-weight:700; font-size:0.86rem;">
                    <input type="checkbox" name="has_warranty" value="1" /> عليه ضمان ساري
                </label>
            </div>

            <div class="form-grid-2">
                <div class="form-group">
                    <label>رقم الواتساب للتواصل (البحرين) *</label>
                    <input type="text" name="whatsapp" required placeholder="مثال: 33123456 أو +97333123456" />
                </div>
                <div class="form-group">
                    <label>يوزر تيليجرام (اختياري)</label>
                    <input type="text" name="telegram" placeholder="مثال: @username" />
                </div>
            </div>

            <div class="form-group">
                <label>صور الغرض الحقيقية (لحد 4 صور — JPG/PNG/WEBP/GIF/BMP/TIFF/HEIC/AVIF)</label>
                <input type="file" id="usedPhotosInput" name="photos" accept="image/*" multiple />
                <div id="usedPhotoPreview" class="used-photo-preview" aria-live="polite"></div>
                <small class="muted">اختر حتى 4 صور. صيدة بتحوّل صيغ الصور المدعومة تلقائياً إلى صيغة مناسبة للعرض على الموقع.</small>
            </div>

            <div style="display:flex; gap:10px; justify-content:flex-end; margin-top:20px;">
                <a href="/used" class="btn-outline">إلغاء</a>
                <button type="submit" class="btn-primary" style="padding:11px 22px; font-size:0.95rem;">إرسال الإعلان للمراجعة 🚀</button>
            </div>
        </form>
    </div>
    """
    preview_script = r"""<script>(()=>{const input=document.getElementById('usedPhotosInput'),host=document.getElementById('usedPhotoPreview');if(!input||!host)return;let urls=[];input.addEventListener('change',()=>{urls.forEach(URL.revokeObjectURL);urls=[];host.replaceChildren();const files=[...(input.files||[])];if(files.length>4){input.value='';const note=document.createElement('small');note.textContent='الحد الأقصى 4 صور في الإعلان الواحد.';host.append(note);return}for(const file of files){if(!file.type.startsWith('image/')&&!/\.(jpe?g|png|webp|gif|bmp|tiff?|heic|heif|avif)$/i.test(file.name)){const note=document.createElement('small');note.textContent='الملف ليس بصيغة صورة: '+file.name;host.append(note);continue}const url=URL.createObjectURL(file);urls.push(url);const wrap=document.createElement('div'),img=document.createElement('img'),name=document.createElement('small');img.src=url;img.alt='معاينة '+file.name;img.onerror=()=>{img.remove();const hint=document.createElement('span');hint.textContent='سيتم فحص وتحويل الصورة عند الرفع';hint.style.cssText='display:grid;place-items:center;width:82px;height:82px;padding:5px;text-align:center;font-size:11px;background:var(--bg-input);border-radius:12px';wrap.prepend(hint)};name.textContent=file.name;wrap.append(img,name);host.append(wrap)}});window.addEventListener('pagehide',()=>urls.forEach(URL.revokeObjectURL))})();</script>"""
    return render_layout("أضف إعلان مستعمل", "used", body, extra_script=preview_script, user=user)


@app.post("/used/new")
async def post_used_new(
    request: Request,
    title: str = Form(...),
    category: str = Form(...),
    condition: str = Form("good"),
    price: float = Form(...),
    area: str = Form(...),
    description: str = Form(...),
    negotiable: Optional[str] = Form(None),
    has_box: Optional[str] = Form(None),
    has_warranty: Optional[str] = Form(None),
    whatsapp: str = Form(""),
    telegram: str = Form(""),
    photos: list[UploadFile] = File(default=[]),
):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return RedirectResponse("/login/google?next=%2Fused%2Fnew", status_code=303)

    clean_title = title.strip()
    clean_desc = description.strip()
    clean_wa = _clean_bh_phone(whatsapp)
    clean_tg = telegram.strip().lstrip("@")

    if len(clean_title) < 4 or price <= 0:
        return RedirectResponse("/used/new?error=" + quote("تأكد من كتابة عنوان واضح وسعر صحيح بالدينار البحريني."), status_code=303)
    if not clean_wa and not clean_tg:
        return RedirectResponse("/used/new?error=" + quote("لازم تحط رقم واتساب بحريني صحيح أو حساب تيليجرام للتواصل."), status_code=303)

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            _sql(conn, "SELECT COUNT(*) AS cnt FROM used_listings WHERE user_id = ? AND status IN ('pending', 'approved') AND COALESCE(is_sold, 0) = 0"),
            (int(user["id"]),),
        )
        active_cnt = int(_row_to_dict(cur.fetchone()).get("cnt") or 0)
        if active_cnt >= 6:
            return RedirectResponse("/used/new?error=" + quote("وصلت للحد الأقصى (6 إعلانات نشطة أو قيد المراجعة)."), status_code=303)

        uploaded_files = [up for up in (photos or []) if up and up.filename][:4]
        saved_paths: list[str] = []
        for up in uploaded_files:
            saved_url = _save_uploaded_used_image(up)
            if not saved_url:
                _delete_used_image_files(saved_paths)
                return RedirectResponse("/used/new?error=" + quote("تعذر قراءة إحدى الصور. جرّب JPG أو PNG أو WEBP أو HEIC/AVIF، وتأكد أن حجم كل صورة أقل من 8 ميجابايت."), status_code=303)
            saved_paths.append(saved_url)

        now = time.time()
        cur.execute(
            _sql(
                conn,
                """
                INSERT INTO used_listings (
                    user_id, seller_name, seller_email, title, description, category,
                    condition, area, price, negotiable, has_box, has_warranty,
                    whatsapp, telegram, images_json, status, is_sold, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?, ?)
                """,
            ),
            (
                int(user["id"]),
                str(user.get("name") or "مستخدم صيدة"),
                str(user.get("email") or ""),
                clean_title,
                clean_desc,
                category.strip() if category.strip() in USED_CATEGORIES else "أخرى",
                condition.strip() if condition.strip() in USED_CONDITIONS else "good",
                area.strip() if area.strip() in BAHRAIN_AREAS else "المنامة",
                round(float(price), 3),
                1 if negotiable else 0,
                1 if has_box else 0,
                1 if has_warranty else 0,
                clean_wa,
                clean_tg,
                json.dumps(saved_paths, ensure_ascii=False),
                now,
                now,
            ),
        )
        conn.commit()
        cur.execute(_sql(conn, "SELECT MAX(id) AS new_id FROM used_listings WHERE user_id = ?"), (int(user["id"]),))
        new_id = int(_row_to_dict(cur.fetchone()).get("new_id") or 0)
    finally:
        conn.close()

    if new_id > 0:
        notify_admin_new_used_listing(new_id, {
            "title": clean_title,
            "description": clean_desc,
            "category": category,
            "area": area,
            "price": price,
            "seller_name": user.get("name") or "مستخدم صيدة",
            "whatsapp": clean_wa,
            "telegram": clean_tg,
        })

    return RedirectResponse("/my-used?submitted=1", status_code=303)


@app.get("/my-used", response_class=HTMLResponse)
def page_my_used(request: Request, submitted: int = 0):
    user = get_current_user(request)
    if not user or not user.get("id"):
        return RedirectResponse("/login/google?next=%2Fmy-used", status_code=303)

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            _sql(conn, "SELECT * FROM used_listings WHERE user_id = ? ORDER BY created_at DESC"),
            (int(user["id"]),),
        )
        rows = [_row_to_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()

    banner_ok = (
        '<div style="background:rgba(16,185,129,0.16); border:1px solid #10B981; color:#10B981; padding:14px 18px; border-radius:16px; margin-bottom:20px; font-weight:800;">✅ تم استلام إعلانك بنجاح! وهو الحين قيد مراجعة الأدمن، وبيظهر للكل أول ما يتم اعتماده.</div>'
        if submitted == 1
        else ""
    )

    if not rows:
        cards_html = """
        <div class="wishlist-empty" style="grid-column: 1 / -1;">
            <div style="font-size:2.3rem; margin-bottom:10px;">📦</div>
            <h2 style="font-size:1.25rem; font-weight:900; margin-bottom:8px;">ما عندك إعلانات مستعمل حالياً</h2>
            <p style="color:var(--text-secondary); font-size:0.9rem; margin-bottom:18px;">اعرض أغراضك النظيفة في البحرين ووصل للمشترين بسهولة.</p>
            <a href="/used/new" class="btn-primary">+ أضف إعلان مستعمل</a>
        </div>
        """
    else:
        status_map = {
            "pending": ("⏳ قيد المراجعة", "badge-promo"),
            "approved": ("🟢 معتمد ومنشور", "badge-real"),
            "rejected": ("🔴 مرفوض", "badge-disc"),
        }
        parts = []
        for r in rows:
            imgs = _parse_images_json(r.get("images_json"))
            cover = imgs[0] if imgs else "/favicon.svg"
            st_raw = str(r.get("status") or "pending")
            st_label, st_cls = status_map.get(st_raw, ("⏳ قيد المراجعة", "badge-promo"))
            sold_badge = '<span class="badge-oos">تم البيع</span>' if int(r.get("is_sold") or 0) == 1 else ""
            note_html = (
                f'<div style="font-size:0.78rem; color:#FCA5A5; background:rgba(239,68,68,0.12); padding:7px 10px; border-radius:9px;">سبب الرفض: {html.escape(str(r.get("admin_note") or ""))}</div>'
                if st_raw == "rejected" and r.get("admin_note")
                else ""
            )
            p_fmt = f"{float(r.get('price') or 0):.3f}".rstrip("0").rstrip(".")
            if "." not in p_fmt:
                p_fmt += ".00"
            lid = int(r["id"])
            parts.append(f"""
                <article class="wishlist-card">
                    <div style="display:flex; gap:12px; align-items:center;">
                        <img src="{html.escape(cover)}" style="width:74px; height:74px; object-fit:cover; border-radius:12px; background:#fff; flex-shrink:0;" onerror="this.src='/favicon.svg'" />
                        <div style="min-width:0; flex:1;">
                            <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:5px;">
                                <span class="{st_cls}">{st_label}</span>
                                {sold_badge}
                            </div>
                            <h3 style="font-size:0.98rem; font-weight:800; line-height:1.35;">{html.escape(str(r.get("title") or ""))}</h3>
                            <div style="font-size:0.8rem; color:var(--text-secondary); margin-top:3px;">📍 {html.escape(str(r.get("area") or ""))} • <strong style="color:var(--bh-red-bright);">{p_fmt} BHD</strong></div>
                        </div>
                    </div>
                    {note_html}
                    <div style="display:flex; gap:8px; flex-wrap:wrap;">
                        <a href="/used/{lid}" class="btn-outline">معاينة الإعلان</a>
                        <button type="button" class="btn-outline" onclick="markSold({lid})">✓ تم البيع</button>
                        <button type="button" class="btn-outline" style="color:#F87171;" onclick="deleteUsed({lid})">حذف</button>
                    </div>
                </article>
            """)
        cards_html = "".join(parts)

    body = f"""
    <section class="wishlist-banner">
        <div>
            <div class="hero-badge" style="margin-bottom:8px;">📦 لوحة إعلاناتي في سوق المستعمل</div>
            <h1 class="sec-title" style="font-size:1.5rem;">إدارة إعلاناتك المستعملة</h1>
            <div class="sec-sub">تابع حالة المراجعة، علّم الغرض كـ "تم البيع"، أو احذف الإعلان في أي وقت.</div>
        </div>
        <a href="/used/new" class="btn-primary">+ إعلان مستعمل جديد</a>
    </section>
    {banner_ok}
    <div class="products-grid" style="grid-template-columns: repeat(auto-fill, minmax(310px, 1fr));">
        {cards_html}
    </div>
    """

    script = """
    <script>
        async function markSold(id) {
            const res = await fetch('/api/used/' + id + '/mark-sold', { method: 'POST' });
            const d = await res.json();
            if (d.ok) { showToast('✅ تم تحديث حالة الإعلان إلى تم البيع'); location.reload(); }
        }
        async function deleteUsed(id) {
            if (!confirm('متأكد تبي تحذف هالإعلان نهائياً؟')) return;
            const res = await fetch('/api/used/' + id + '/delete', { method: 'POST' });
            const d = await res.json();
            if (d.ok) { showToast('تم حذف الإعلان'); location.reload(); }
        }
    </script>
    """
    return render_layout("إعلاناتي المستعملة", "used", body, script, user=user)


@app.get("/used/{listing_id}", response_class=HTMLResponse)
def page_used_detail(listing_id: int, request: Request):
    user = get_current_user(request)
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(_sql(conn, "SELECT * FROM used_listings WHERE id = ?"), (int(listing_id),))
        row = _row_to_dict(cur.fetchone())
    finally:
        conn.close()

    if not row:
        body = '<div class="wishlist-empty"><h1>هالإعلان مو موجود</h1><a href="/used" class="btn-primary" style="margin-top:14px;">ارجع لسوق المستعمل</a></div>'
        return render_layout("إعلان غير موجود", "used", body, user=user)

    st_status = str(row.get("status") or "pending")
    is_owner = bool(user and user.get("id") and int(user["id"]) == int(row.get("user_id") or 0))
    if st_status != "approved" and not is_owner:
        body = '<div class="wishlist-empty"><h1>هالإعلان قيد المراجعة حالياً</h1><a href="/used" class="btn-primary" style="margin-top:14px;">تصفح الإعلانات المعتمدة</a></div>'
        return render_layout("إعلان قيد المراجعة", "used", body, user=user)

    imgs = _parse_images_json(row.get("images_json"))
    main_img = imgs[0] if imgs else "/favicon.svg"
    thumbs_html = "".join(
        f'<img src="{html.escape(im)}" data-used-image-index="{i}" onclick="selectUsedImage({i})" alt="صورة {i + 1} للمنتج" style="width:68px;height:68px;object-fit:cover;border-radius:10px;cursor:pointer;border:2px solid var(--border-color);background:#fff;" onerror="this.style.display=\'none\'" />'
        for i, im in enumerate(imgs)
    )

    p_fmt = f"{float(row.get('price') or 0):.3f}".rstrip("0").rstrip(".")
    if "." not in p_fmt:
        p_fmt += ".00"
    cond_lbl = USED_CONDITIONS.get(str(row.get("condition") or "good"), "مستعمل")

    wa_clean = _clean_bh_phone(str(row.get("whatsapp") or ""))
    tg_clean = str(row.get("telegram") or "").strip().lstrip("@")
    wa_msg = quote(f"مرحباً، شفت إعلانك في صيدة البحرين: {row.get('title')} ({p_fmt} BHD)")
    wa_btn = f'<a href="https://wa.me/{wa_clean}?text={wa_msg}" target="_blank" rel="noopener" class="btn-primary" style="background:linear-gradient(135deg,#059669,#10B981);">💬 تواصل واتساب</a>' if wa_clean else ""
    tg_btn = f'<a href="https://t.me/{html.escape(tg_clean)}" target="_blank" rel="noopener" class="btn-outline">✈️ تيليجرام</a>' if tg_clean else ""

    sold_banner = '<div style="background:rgba(100,116,139,0.2);border:1px solid #94A3B8;padding:10px 14px;border-radius:12px;margin-bottom:14px;font-weight:800;">⚠️ تم تمييز هذا الغرض كـ "تم البيع"</div>' if int(row.get("is_sold") or 0) == 1 else ""

    body = f"""
    <div style="margin-bottom:14px;">
        <a href="/used" class="btn-outline">← رجوع لسوق المستعمل</a>
    </div>
    {sold_banner}
    <section class="used-detail-layout">
        <div class="used-detail-gallery">
            <div class="used-detail-main-image">
                <img id="mainUsedImg" src="{html.escape(main_img)}" alt="{html.escape(str(row.get('title') or ''))}" onclick="openUsedGallery(Number(this.dataset.index||0))" onerror="this.style.display='none';this.parentElement.classList.add('used-image-missing');this.parentElement.insertAdjacentText('beforeend','الصورة غير متاحة حالياً')" />
                {"<span class='used-zoom-hint'>اضغط للتكبير والتقليب</span>" if imgs else ""}
            </div>
            <div class="used-detail-thumbnails">{thumbs_html}</div>
        </div>

        <div class="used-detail-info">
            <div style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:10px;">
                <span class="badge-used">{html.escape(cond_lbl)}</span>
                <span class="badge-real">📍 {html.escape(str(row.get("area") or ""))}</span>
                <span class="tag-pill">{html.escape(str(row.get("category") or ""))}</span>
                {"<span class='badge-promo'>قابل للتفاوض</span>" if int(row.get("negotiable") or 0) == 1 else ""}
            </div>
            <h1 style="font-size:1.55rem; font-weight:900; line-height:1.35; margin-bottom:10px;">{html.escape(str(row.get("title") or ""))}</h1>
            <div style="font-size:1.85rem; font-weight:900; color:var(--bh-red-bright); margin-bottom:14px;">{p_fmt} BHD</div>

            <div style="background:var(--bg-card); border:1px solid var(--border-color); border-radius:16px; padding:14px 16px; margin-bottom:16px; line-height:1.75; font-size:0.92rem; white-space:pre-line;">
                {html.escape(str(row.get("description") or ""))}
            </div>

            <div class="history-mini" style="margin-bottom:16px; flex-wrap:wrap; gap:8px;">
                <span>البائع: <b>{html.escape(str(row.get("seller_name") or "مستخدم صيدة"))}</b></span>
                <span>{"📦 بالكرتون" if int(row.get("has_box") or 0) == 1 else "بدون كرتون"}</span>
                <span>{"🛡️ ضمان ساري" if int(row.get("has_warranty") or 0) == 1 else "بدون ضمان"}</span>
                <span>النشر: <b>{format_time_ago(row.get("created_at"))}</b></span>
            </div>

            <div style="display:flex; gap:10px; flex-wrap:wrap;">
                {wa_btn}
                {tg_btn}
            </div>

            {sf.used_controls(listing_id, user, is_owner, row)}
            {sf.used_edit_control(listing_id, user, is_owner, row)}
        </div>
    </section>
    {seeda_v5.seller_panel(listing_id,user,is_owner,row)}
    {sf.used_report_control(listing_id, user, is_owner, row)}
    <div id="usedGalleryModal" hidden role="dialog" aria-modal="true" aria-label="معرض صور المنتج">
      <div class="ug-stage">
        <button id="usedGalleryClose" type="button" aria-label="إغلاق">✕</button>
        <button id="usedGalleryPrev" type="button" aria-label="الصورة السابقة">‹</button>
        <img id="usedGalleryImage" alt="صورة مكبرة للمنتج" />
        <button id="usedGalleryNext" type="button" aria-label="الصورة التالية">›</button>
        <span id="usedGalleryCount"></span>
      </div>
    </div>
    """
    gallery_json = json.dumps(imgs, ensure_ascii=False).replace("<", "\\u003c")
    gallery_script = f"""<script>(()=>{{const images={gallery_json};const modal=document.getElementById('usedGalleryModal'),large=document.getElementById('usedGalleryImage'),count=document.getElementById('usedGalleryCount'),main=document.getElementById('mainUsedImg');if(!modal||!large)return;let index=0,touchX=0;window.selectUsedImage=i=>{{if(!images.length)return;index=Math.max(0,Math.min(images.length-1,Number(i)||0));if(main){{main.src=images[index];main.dataset.index=String(index)}}document.querySelectorAll('[data-used-image-index]').forEach(x=>x.classList.toggle('is-active',Number(x.dataset.usedImageIndex)===index))}};function show(){{if(!images.length)return;large.src=images[index];count.textContent=(index+1)+' / '+images.length;document.getElementById('usedGalleryPrev').hidden=images.length<2;document.getElementById('usedGalleryNext').hidden=images.length<2}}window.openUsedGallery=i=>{{if(!images.length)return;index=Math.max(0,Math.min(images.length-1,Number(i)||0));show();modal.hidden=false;document.body.style.overflow='hidden';document.getElementById('usedGalleryClose').focus()}};function close(){{modal.hidden=true;document.body.style.overflow=''}}function move(d){{if(!images.length)return;index=(index+d+images.length)%images.length;show();selectUsedImage(index)}}document.getElementById('usedGalleryClose').onclick=close;document.getElementById('usedGalleryPrev').onclick=()=>move(-1);document.getElementById('usedGalleryNext').onclick=()=>move(1);modal.addEventListener('click',e=>{{if(e.target===modal)close()}});document.addEventListener('keydown',e=>{{if(modal.hidden)return;if(e.key==='Escape')close();if(e.key==='ArrowLeft')move(1);if(e.key==='ArrowRight')move(-1)}});large.addEventListener('touchstart',e=>{{touchX=e.changedTouches[0].clientX}},{{passive:true}});large.addEventListener('touchend',e=>{{const dx=e.changedTouches[0].clientX-touchX;if(Math.abs(dx)>40)move(dx>0?-1:1)}},{{passive:true}});if(images.length)selectUsedImage(0)}})();</script>"""
    return render_layout(str(row.get("title") or "تفاصيل إعلان مستعمل"), "used", body, extra_script=gallery_script, user=user)


@app.get("/wishlist", response_class=HTMLResponse)
def page_wishlist(request: Request):
    user = get_current_user(request)
    if not user or not user.get("id"):
        body = """
        <div class="wishlist-empty">
            <div style="font-size:2.4rem; margin-bottom:10px;">⭐</div>
            <h1 style="font-size:1.45rem; font-weight:900; margin-bottom:8px;">سجّل دخولك عشان تچوف مفضلتك</h1>
            <p style="color:var(--text-secondary); font-size:0.94rem; margin-bottom:20px;">
                احفظ العروض واللقطات اللي تعجبك في حسابك وارجع لها في أي وقت من أي جهاز.
            </p>
            <div style="display:flex; justify-content:center; gap:10px; flex-wrap:wrap;">
                <a href="/login/google?next=%2Fwishlist" class="btn-primary">دخول سريع بقوقل</a>
                <a href="/login" class="btn-outline">دخول بالإيميل</a>
            </div>
        </div>
        """
        return render_layout("المفضلة", "wishlist", body, user=None)

    body = """
    <section class="wishlist-banner">
        <div>
            <div class="hero-badge" style="margin-bottom:8px;">⭐ قائمة المفضلة الخاصة بك</div>
            <h1 class="sec-title" style="font-size:1.55rem;">الصيدات المحفوظة</h1>
            <div class="sec-sub">كل المنتجات اللي حفظتها من المتاجر في البحرين مع وصول سريع للعرض وإزالة سهلة.</div>
        </div>
        <div class="sec-head-actions">
            <span class="tag-pill" id="wishlistCountPill">0 محفوظ</span>
            <a href="/deals" class="btn-outline">تصفح العروض ←</a>
        </div>
    </section>

    <div class="products-grid" id="wishlistGrid"></div>
    """

    script = """
    <script>
        async function loadWishlist() {
            const res = await fetch('/api/wishlist', {cache:'no-store'});
            if (!res.ok) { document.getElementById('wishlistGrid').textContent='تعذر تحميل المفضلة، أعد المحاولة.'; return; }
            const data = await res.json();
            const pill = document.getElementById('wishlistCountPill');
            if (pill) pill.textContent = `${data.count || 0} محفوظ`;

            const grid = document.getElementById('wishlistGrid');
            if (!data.items || !data.items.length) {
                grid.innerHTML = `
                    <div class="wishlist-empty" style="grid-column: 1 / -1;">
                        <div style="font-size:2.4rem; margin-bottom:10px;">☆</div>
                        <h2 style="font-size:1.3rem; font-weight:900; margin-bottom:8px;">قائمة المفضلة فاضية الحين</h2>
                        <p style="color:var(--text-secondary); font-size:0.92rem; margin-bottom:18px;">
                            اضغط على نجمة (☆) في أي بطاقة منتج عشان تحفظه هنا وترجع له بأي وقت.
                        </p>
                        <a href="/deals" class="btn-primary">اكتشف العروض الحين ←</a>
                    </div>
                `;
                return;
            }

            grid.innerHTML = data.items.map(item => {
                const storeKey = item.live_store || 'noon_bh';
                const storeLabel = getStoreLabel(storeKey);
                const priceText = item.live_price != null ? `${fmtPrice(item.live_price, storeKey)} BHD` : (item.price || '');
                const detailUrl = `/product/${encodeURIComponent(String(item.deal_key || ''))}`;
                const shareTitle = escapeHtml(item.title || 'منتج محفوظ');
                const sharePrice = escapeHtml(String(priceText).replace(/\\s*BHD$/i, ''));
                const shareStore = escapeHtml(storeLabel);
                const shareUrl = escapeHtml(item.url || '');
                return `
                    <article class="deal-card wishlist-match-card">
                        <div class="deal-thumb">
                            <span class="badge-store">${escapeHtml(storeLabel)}</span>
                            <a class="product-image-link" href="${detailUrl}" aria-label="تفاصيل ${shareTitle}">
                                <img src="${escapeHtml(item.image_url || '/favicon.svg')}" alt="${shareTitle}" loading="lazy" onerror="this.onerror=null;this.src='/favicon.svg'">
                            </a>
                            <span class="wishlist-star-decoration">⭐</span>
                        </div>
                        <div class="deal-body">
                            <div class="deal-cat">محفوظ في المفضلة • ${escapeHtml(item.saved_ago || '')}</div>
                            <h3 class="deal-title" title="${shareTitle}"><a href="${detailUrl}">${shareTitle}</a></h3>
                            <div class="price-row"><span class="price-now">${escapeHtml(priceText)}</span></div>
                            <div class="card-actions">
                                <a href="${escapeHtml(item.url || '#')}" target="_blank" rel="noopener" class="btn-buy" aria-label="روح للعرض"><span class="btn-buy-full">روح للعرض</span><span class="btn-buy-short">عرض</span> ↗</a>
                                <button type="button" class="btn-hist btn-save saved" data-key="${escapeHtml(String(item.deal_key))}" onclick="removeFromWishlist(this.dataset.key, this)" title="إزالة من المفضلة" aria-label="إزالة من المفضلة">⭐</button>
                                <button type="button" class="btn-hist" data-title="${shareTitle}" data-price="${sharePrice}" data-store="${shareStore}" data-url="${shareUrl}" onclick="shareDeal(this.dataset.title,this.dataset.price,this.dataset.store,this.dataset.url)" title="مشاركة العرض" aria-label="مشاركة العرض">📤</button>
                            </div>
                        </div>
                    </article>
                `;
            }).join('');
        }

        async function removeFromWishlist(dealKey, btn) {
            const res = await fetch('/api/wishlist/toggle', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ deal_key: dealKey })
            });
            const data = await res.json();
            if (data.ok && !data.saved) {
                showToast('تمت الإزالة من المفضلة');
                await loadWishlist();
            }
        }

        loadWishlist();
    </script>
    """
    return render_layout("المفضلة", "wishlist", body, script, user=user)


@app.get("/categories", response_class=HTMLResponse)
def page_categories(request: Request):
    user = get_current_user(request)
    body = """
    <div class="sec-head">
        <div>
            <h1 class="sec-title">📂 الأقسام في البحرين</h1>
            <div class="sec-sub">ابحث عن أي قسم أو اختاره مباشرة لچوفة عروضه</div>
        </div>
        <div id="catsCountBadge" class="tag-pill">قاعدين نحمّل...</div>
    </div>

    <div class="directory-search-box">
        <span>🔎</span>
        <input type="text" id="catSearchInput" placeholder="ابحث عن قسم (إلكترونيات، عطور، أزياء، منزل، ألعاب...)" />
    </div>

    <div class="categories-grid" id="allCatsGrid"></div>
    """

    script = """
    <script>
        let allCategories = [];

        function categoryEmoji(name) {
            const n = String(name || '').toLowerCase();
            const rules = [
                [/كتاب|كتب|قرطاسي|مكتبة|رواية|books?|novel|stationery/, '📚'],
                [/الكترون|إلكترون|موبايل|هاتف|لابتوب|كمبيوتر|حاسوب|electronics|mobile|phone|laptop|computer/, '📱'],
                [/عطر|تجميل|مكياج|عناية|بشرة|شعر|beauty|perfume|cosmetic|skincare/, '🧴'],
                [/ملابس|أزياء|ازياء|أحذية|احذية|شنط|موضة|fashion|clothing|shoes|bags/, '👕'],
                [/منزل|مطبخ|أثاث|اثاث|ديكور|أدوات منزلية|home|kitchen|furniture|decor/, '🏠'],
                [/ألعاب|العاب|جيمينج|بلايستيشن|اكس بوكس|games?|gaming|playstation|xbox/, '🎮'],
                [/رياضة|لياقة|جيم|تمارين|sports?|fitness|gym/, '⚽'],
                [/أطفال|اطفال|رضع|ألعاب أطفال|kids?|children|baby|toys?/, '🧸'],
                [/سيارات|سيارة|دراجات|إطارات|cars?|automotive|bikes?/, '🚗'],
                [/ساعات|ساعة|اكسسوارات|watches?|accessories/, '⌚'],
                [/طعام|أغذية|اغذية|مشروبات|بقالة|food|grocery|drink|beverage/, '🍔'],
                [/صحة|طبي|صيدلية|health|medical|pharmacy/, '🩺']
            ];
            for (const [pattern, emoji] of rules) if (pattern.test(n)) return emoji;
            return '🛍️';
        }

        function renderCategories(list) {
            const grid = document.getElementById('allCatsGrid');
            document.getElementById('catsCountBadge').textContent = `${list.length} قسم`;
            if (!list.length) {
                grid.innerHTML = '<p style="color:var(--text-secondary);">ما حصلنا قسم يطابق بحثك.</p>';
                return;
            }
            grid.innerHTML = list.map(c => `
                <a href="/deals?category=${encodeURIComponent(c.name)}" class="cat-card">
                    <div style="display:flex; align-items:center; gap:12px; min-width:0;">
                        <div class="cat-badge-icon">${categoryEmoji(c.name)}</div>
                        <div style="min-width:0;">
                            <div style="font-weight:800; font-size:0.98rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(c.name)}</div>
                            <div style="font-size:0.8rem; color:var(--text-secondary);">${c.count} منتج • خصم لحد ${c.max_discount}%</div>
                        </div>
                    </div>
                    <span class="cat-arrow">←</span>
                </a>
            `).join('');
        }

        function normalizeDirectoryText(value) {
            return String(value || '').toLowerCase()
                .replace(/[أإآٱ]/g, 'ا').replace(/[ؤ]/g, 'و').replace(/[ئ]/g, 'ي')
                .replace(/[ى]/g, 'ي').replace(/[ة]/g, 'ه').replace(/[ـ]/g, '')
                .replace(/[\u064b-\u065f\u0670]/g, '')
                .replace(/[^\\w\u0600-\u06ff]+/g, ' ').trim().replace(/\\s+/g, ' ');
        }

        document.getElementById('catSearchInput').addEventListener('input', function() {
            const tokens = normalizeDirectoryText(this.value).split(' ').filter(Boolean);
            if (!tokens.length) return renderCategories(allCategories);
            renderCategories(allCategories.filter(c => {
                const haystack = normalizeDirectoryText(c.name || '');
                return tokens.some(token => haystack.includes(token));
            }));
        });

        async function loadCats() {
            const res = await fetch('/api/summary?include_oos=1', {cache:'no-store'});
            const data = await res.json();
            allCategories = data.categories || [];
            renderCategories(allCategories);
        }
        loadCats();
    </script>
    """
    return render_layout("الأقسام", "categories", body, script, user=user)


@app.get("/coupons", response_class=HTMLResponse)
def page_coupons(request: Request):
    user = get_current_user(request)
    coupons = [
        {"store": "نون البحرين", "code": "BH20", "desc": "خصم إضافي على مختارات الإلكترونيات والأزياء في البحرين", "url": "https://www.noon.com/bahrain-ar/"},
        {"store": "نمشي البحرين", "code": "NAMSHIBH", "desc": "توفير إضافي على تشكيلة الأزياء والأحذية والشنط", "url": "https://bh.namshi.com/"},
        {"store": "إكسترا البحرين", "code": "EXTRA10", "desc": "عروض وتخفيضات الأجهزة المنزلية والإلكترونيات", "url": "https://bh.extra.com/"},
        {"store": "ميكروليس البحرين", "code": "MICROBH", "desc": "لقطات قطع الكمبيوتر والجيمنج والإكسسوارات في البحرين", "url": "https://bahrain.microless.com/"},
    ]
    cards = "".join([
        f"""
        <div class="coupon-card">
            <div style="display:flex; justify-content:space-between; align-items:center;">
                <strong style="font-size:1.05rem;">{html.escape(c['store'])}</strong>
                <span class="tag-pill">فعّال</span>
            </div>
            <p style="font-size:0.88rem; color:var(--text-secondary); line-height:1.6;">{html.escape(c['desc'])}</p>
            <div class="coupon-code-box" onclick="copyCoupon('{html.escape(c['code'])}')">
                <span>{html.escape(c['code'])}</span>
                <span style="font-size:0.8rem;">انسخ الكود 📋</span>
            </div>
            <a href="{html.escape(apply_affiliate(c['url']))}" target="_blank" rel="noopener" class="btn-buy">روح للمتجر واستخدم الكود ↗</a>
        </div>
        """
        for c in coupons
    ])
    body = f"""
    <div class="sec-head">
        <div>
            <h1 class="sec-title">🎟️ كوبونات الخصم في البحرين</h1>
            <div class="sec-sub">اضغط على أي كود عشان تنسخه وبعدين روح للمتجر</div>
        </div>
    </div>
    <div class="products-grid" style="grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));">
        {cards}
    </div>
    """
    script = """
    <script>
        function copyCoupon(code) {
            navigator.clipboard.writeText(code);
            showToast('تم نسخ الكود: ' + code);
        }
    </script>
    """
    return render_layout("كوبونات الخصم", "coupons", body, script, user=user)


@app.get("/stores", response_class=HTMLResponse)
def page_stores(request: Request):
    user = get_current_user(request)
    store_order = [
        "noon_bh", "namshi_bh", "extra_bh", "microless_bh", "alershad_bh",
        "alnasser_bh", "randb_bh", "max_bh", "splash_bh", "ramez_bh", "hypermax_bh", "ansar_bh",
        "baraka_bh", "albayan_bh", "zain_bh", "stc_bh", "batelco_bh",
        "virgin_bh", "jarir_bh", "sharafdg_bh", "ourshopee_bh",
        "advancedpc_bh", "lulu_bh", "ishop_bh", "aivi_bh", "soko_bh", "talabat_mart_bh",
        "flormar_bh", "ninja_bh", "asq_bh", "almajed4oud_bh", "bbw_bh", "miniso_bh"
    ]
    cards_parts = []
    for k in store_order:
        meta = STORE_META[k]
        icon_html = f"""
            <div class="store-icon-box">
                <img src="{meta['logo']}" alt="{html.escape(meta['badge'])}" class="store-logo-img"
                     onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';" />
                <span class="store-fallback-badge" style="display:none; background:{meta['accent']}; color:{'#111827' if meta['text_dark'] else '#FFFFFF'};">{html.escape(meta['badge'])}</span>
            </div>
        """
        cards_parts.append(f"""
            <a href="/deals?store={k}" class="store-card" data-store-search="{html.escape((meta['label'] + ' ' + meta['badge'] + ' ' + k).lower())}">
                {icon_html}
                <div class="store-name">{html.escape(meta['label'])}</div>
                <div class="store-meta" id="storeCount_{k}">جاري الحساب...</div>
            </a>
        """)
    cards = "".join(cards_parts)

    body = f"""
    <div class="sec-head">
        <div>
            <h1 class="sec-title">🏬 المتاجر اللي نراقبها في البحرين ({len(store_order)} متجر)</h1>
            <div class="sec-sub">ابحث عن أي متجر أو اختاره عشان تچوف عروضه وتاريخ أسعاره</div>
        </div>
        <div id="storesCountBadge" class="tag-pill">{len(store_order)} متجر</div>
    </div>

    <div class="directory-search-box">
        <span>🔎</span>
        <input type="text" id="storeSearchInput" placeholder="ابحث عن متجر (نون، نمشي، إكسترا، ميكروليس، لولو، طلبات مارت...)" />
    </div>

    <div class="stores-grid" id="allStoresGrid">{cards}</div>
    """
    script = """
    <script>
        function normalizeStoreSearch(value) {
            return String(value || '').toLowerCase().replace(/[أإآٱ]/g, 'ا').replace(/[ؤ]/g, 'و')
                .replace(/[ئ]/g, 'ي').replace(/[ى]/g, 'ي').replace(/[ة]/g, 'ه').replace(/[ـ]/g, '')
                .replace(/[\u064b-\u065f\u0670]/g, '').replace(/[^\\w\u0600-\u06ff]+/g, ' ').trim();
        }
        document.getElementById('storeSearchInput').addEventListener('input', function() {
            const tokens = normalizeStoreSearch(this.value).split(/\\s+/).filter(Boolean);
            const storeCards = Array.from(document.querySelectorAll('#allStoresGrid .store-card'));
            let visible = 0;
            storeCards.forEach(card => {
                const hay = normalizeStoreSearch(card.getAttribute('data-store-search') || '');
                const show = !tokens.length || tokens.some(token => hay.includes(token));
                card.style.display = show ? '' : 'none';
                if (show) visible++;
            });
            document.getElementById('storesCountBadge').textContent = `${visible} متجر`;
        });

        async function loadStoreCounts() {
            const res = await fetch('/api/summary');
            const data = await res.json();
            const st = data.stores || {};
            Object.keys(st).forEach(k => {
                const el = document.getElementById('storeCount_' + k);
                if (el) {
                    el.textContent = `${st[k].count} منتج • خصم لحد ${st[k].max_discount}%`;
                }
            });
            const sdg = st.sharafdg_bh || st.sharaf_bh;
            const sdgEl = document.getElementById('storeCount_sharafdg_bh');
            if (sdg && sdgEl) {
                sdgEl.textContent = `${sdg.count} منتج • خصم لحد ${sdg.max_discount}%`;
            }
        }
        loadStoreCounts();
    </script>
    """
    return render_layout("المتاجر", "stores", body, script, user=user)


sf.install(app, sys.modules[__name__])


if __name__ == "__main__":
    ensure_db_ready()
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), reload=False)
