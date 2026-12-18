# ============================================================
# 6-a-side Top Season Stats Poster
# Galaksia Praha 23
# ============================================================

import io
import os
import re
import sys
import json
import time
import random
import unicodedata
import difflib
from datetime import datetime, timedelta

import requests
import gspread
import torch
from torchvision import transforms
from transformers import AutoModelForImageSegmentation

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

try:
    from pillow_heif import register_heif_opener, read_heif
    register_heif_opener()
except Exception as e:
    read_heif = None
    print("  [heic] pillow-heif not available: %s" % e)

try:
    import fitz
except ImportError:
    fitz = None


# ============================================================
# CONFIG
# ============================================================

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

CREDENTIALS_FILE = "credentials.json"
META_CONFIG_FILE = "meta_config_6aside.json"

FIXTURES_SS_ID = "1j6ZN3N8aXnB9vKFdWeXhY-fyo8aH1JlmhWZWHwzgu-E"
FIXTURES_TAB = "League & Cup Fixtures"

STATS_SS_ID = "1X2aHrrqzusSr8wbhwAPiCUUYaK7qyfzq9O9OwA1UVE0"
TOP_CURRENT_TAB = "Top Current Season"
TOP_VETS_TAB = "Top VETs Current Season"
TOP_ALL_TIME_TAB = "Top All Time"
TOP_VETS_ALL_TIME_TAB = "Top VETs All Time"

PERSONAL_INFO_SS_ID = "1XVwxahQCx6DkVceeQn7nvvukobHgOMmVGlDA7w7MgyM"
PERSONAL_INFO_TAB = "Personal Info"
INDEX_TAB = "Index"


PLAYER_PHOTOS_ROOT_FOLDER_ID = "1xyUCnKlA_AQUU2g99y8D4jb2Yr4MOd1s"
FLAGS_FOLDER_ID = "1a86OhVTr1hr93ri2w67o7-nGZishLLS2"

TOP_STATS_ASSETS_FOLDER_ID = "1D9K5oyb57xp-AELwoD1w1i8TMKjGdAyz"
BACKGROUND_FILE_NAME = "6-a-side.jpeg"
FRAME_FILE_NAME = "6-a-side frame.png"

OUTPUT_DIR = "output"
MANIFEST_FILE = os.path.join(OUTPUT_DIR, "top_season_stats_6aside_manifest.json")

GITHUB_REPO_RAW_BASE = (
    "https://raw.githubusercontent.com/"
    "expediansunited-coder/galaksia-top-season-stats-6-a-side/main/"
)

GRAPH = "https://graph.facebook.com/v20.0"

TEAMS = ["6A", "6B", "6C", "6D", "VETs"]

FONT_MAIN = "horta.otf"
FONT_FALLBACK = "DejaVuSans-Bold.ttf"

STORY_W = 1080
STORY_H = 1920

PHOTO_HEIGHT_RATIO = 0.90
PHOTO_TOP_CROP_FRACTION = 5 / 8
PLAYER_FADE_FRAC = 0.35

WHITE = (255, 255, 255, 255)
BLACK = (0, 0, 0, 255)
GREEN = (58, 205, 88, 255)

# --- Local app testing ---
APP_TEST_DESIGN_ONLY = False
APP_TEST_STAT = "ASSISTS"   # Change this to test another stat
APP_TEST_MAX_PLAYERS_PER_GROUP = 3 # Set to None to generate all

# Posting schedule: days after last League match of the season
STAT_CONFIGS = [
    {
        "title": "MATCHES PLAYED",
        "source_title": "MATCHES PLAYED",
        "delay": 7,
        "caption_title": "Most Matches Played",
        "value_suffix": "MATCHES PLAYED",
        "ascending": False,
    },
    {
        "title": "GOALS",
        "source_title": "GOALS",
        "delay": 8,
        "caption_title": "Most Goals",
        "value_suffix": "GOALS",
        "ascending": False,
    },
    {
        "title": "ASSISTS",
        "source_title": "ASSISTS",
        "delay": 9,
        "caption_title": "Most Assists",
        "value_suffix": "ASSISTS",
        "ascending": False,
    },
    {
        "title": "GOAL CONTRIBUTIONS",
        "source_title": "GOAL CONTRIBUTIONS",
        "delay": 10,
        "caption_title": "Most Goal Contributions",
        "value_suffix": "GOAL CONTRIBUTIONS",
        "ascending": False,
    },
    {
        "title": "GOALS ALLOWED / MATCH",
        "source_title": "GOALS ALLOWED PER MATCH",
        "delay": 11,
        "caption_title": "Least Goals Allowed per Match",
        "value_suffix": "GOALS ALLOWED / MATCH",
        "ascending": True,
    },
    {
        "title": "CLEAN SHEETS",
        "source_title": "CLEAN SHEETS",
        "delay": 12,
        "caption_title": "Most Clean Sheets",
        "value_suffix": "CLEAN SHEETS",
        "ascending": False,
    },
    {
        "title": "MOTM",
        "source_title": "MOTM",
        "delay": 13,
        "caption_title": "Most Man of the Match Awards",
        "value_suffix": "MOTM AWARDS",
        "ascending": False,
    },
    {
        "title": "WINS",
        "source_title": "WINS",
        "delay": 14,
        "caption_title": "Most Wins",
        "value_suffix": "WINS",
        "ascending": False,
    },
    {
        "title": "WIN %",
        "source_title": "WIN %",
        "delay": 15,
        "caption_title": "Best Win Percentage",
        "value_suffix": "WIN RATE",
        "ascending": False,
    },
]

# ============================================================
# AUTH
# ============================================================

def get_creds():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    return Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=scopes)


def get_gspread_client():
    return gspread.authorize(get_creds())


def get_drive_service():
    return build("drive", "v3", credentials=get_creds())


def load_meta_config():
    with open(META_CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


# ============================================================
# RETRY
# ============================================================

from gspread.exceptions import APIError

def with_retry(func, *args, retries=6, base_delay=3, **kwargs):
    for attempt in range(retries):
        try:
            return func(*args, **kwargs)
        except APIError as e:
            code = None
            try:
                code = e.response.status_code
            except Exception:
                pass

            transient = code in (429, 500, 502, 503) or code is None

            if not transient or attempt == retries - 1:
                raise

            delay = base_delay * (2 ** attempt) + random.uniform(0, 1)
            print("  [retry] API %s - attempt %d/%d, waiting %.1fs"
                  % (code, attempt + 1, retries, delay))
            time.sleep(delay)


# ============================================================
# NORMALIZATION
# ============================================================

def _norm(s):
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def normalize_fuzzy(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = s.encode("ascii", "ignore").decode("ascii")
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return s.strip()


def strip_extension(filename):
    return os.path.splitext(filename)[0]


# ============================================================
# DRIVE HELPERS
# ============================================================

def list_folder_files(drive, folder_id):
    out = []
    page_token = None

    while True:
        resp = drive.files().list(
            q=f"'{folder_id}' in parents and trashed = false",
            fields="nextPageToken, files(id,name,mimeType)",
            pageToken=page_token,
        ).execute()

        out.extend(resp.get("files", []))
        page_token = resp.get("nextPageToken")

        if not page_token:
            break

    return out


def list_children(drive, parent_id, only_folders=False, only_files=False):
    query = f"'{parent_id}' in parents and trashed = false"

    if only_folders:
        query += " and mimeType = 'application/vnd.google-apps.folder'"
    elif only_files:
        query += " and mimeType != 'application/vnd.google-apps.folder'"

    out = []
    page_token = None

    while True:
        resp = drive.files().list(
            q=query,
            fields="nextPageToken, files(id,name,mimeType)",
            pageToken=page_token,
        ).execute()

        out.extend(resp.get("files", []))
        page_token = resp.get("nextPageToken")

        if not page_token:
            break

    return out


def download_file_bytes(drive, file_id):
    request = drive.files().get_media(fileId=file_id)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, request)

    done = False
    while not done:
        status, done = downloader.next_chunk()

    return buf.getvalue()


def find_file_by_name(drive, folder_id, file_name):
    files = list_folder_files(drive, folder_id)
    target = _norm(strip_extension(file_name))

    for f in files:
        if _norm(strip_extension(f["name"])) == target:
            return f

    return None


def load_drive_image(drive, folder_id, file_name):
    f = find_file_by_name(drive, folder_id, file_name)
    if not f:
        raise RuntimeError(f'File "{file_name}" not found in Drive folder {folder_id}')

    raw = download_file_bytes(drive, f["id"])
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img)
    img.load()
    return img.convert("RGBA")

_NATIONALITY_ROWS_CACHE = None
_FLAG_IMAGE_CACHE = {}
_COUNTRY_CODE_CACHE = None


def find_file_by_stem(drive, parent_folder_id, target_stem):
    files = list_children(drive, parent_folder_id, only_files=True)

    if not files:
        return None

    target_norm = normalize_fuzzy(target_stem)

    exact = [
        f for f in files
        if normalize_fuzzy(strip_extension(f["name"])) == target_norm
    ]

    if exact:
        return exact[0]

    contains = [
        f for f in files
        if target_norm in normalize_fuzzy(strip_extension(f["name"]))
        or normalize_fuzzy(strip_extension(f["name"])) in target_norm
    ]

    if len(contains) == 1:
        return contains[0]

    if len(contains) > 1:
        return min(contains, key=lambda f: len(f["name"]))

    best_match, best_ratio = None, 0.0

    for f in files:
        ratio = difflib.SequenceMatcher(
            None,
            target_norm,
            normalize_fuzzy(strip_extension(f["name"]))
        ).ratio()

        if ratio > best_ratio:
            best_ratio, best_match = ratio, f

    if best_match and best_ratio >= 0.5:
        return best_match

    return None


def load_image_from_bytes(data, filename="", svg_width=1000):
    name = (filename or "").lower()

    if name.endswith(".svg"):
        fitz_err = None

        if fitz is not None:
            try:
                doc = fitz.open(stream=data, filetype="svg")
                page = doc[0]
                zoom = svg_width / page.rect.width
                matrix = fitz.Matrix(zoom, zoom)
                pix = page.get_pixmap(matrix=matrix, alpha=True)
                png_bytes = pix.tobytes("png")

                img = Image.open(io.BytesIO(png_bytes))
                img.load()
                return img.convert("RGBA")
            except Exception as e:
                fitz_err = e

        try:
            import cairosvg
            png_bytes = cairosvg.svg2png(bytestring=data, output_width=svg_width)
            img = Image.open(io.BytesIO(png_bytes))
            img.load()
            return img.convert("RGBA")
        except Exception as cairo_err:
            raise RuntimeError(
                f"Could not decode SVG '{filename}'. "
                f"PyMuPDF error: {fitz_err}; CairoSVG error: {cairo_err}"
            )

    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.load()
        return img.convert("RGBA")
    except Exception as pil_err:
        if read_heif is not None:
            try:
                heif = read_heif(data)
                img = Image.frombytes(
                    heif.mode,
                    heif.size,
                    heif.data,
                    "raw",
                )
                return img.convert("RGBA")
            except Exception as heif_err:
                raise RuntimeError(
                    f"Could not decode image '{filename}'. "
                    f"Pillow error: {pil_err}; HEIF error: {heif_err}"
                )

        raise RuntimeError(
            f"Could not decode image '{filename}'. Pillow error: {pil_err}"
        )


def get_nationality_for_player(client, player_name):
    global _NATIONALITY_ROWS_CACHE

    if _NATIONALITY_ROWS_CACHE is None:
        ws = with_retry(client.open_by_key(PERSONAL_INFO_SS_ID).worksheet, PERSONAL_INFO_TAB)
        _NATIONALITY_ROWS_CACHE = with_retry(ws.get_all_values)

    rows = _NATIONALITY_ROWS_CACHE

    if not rows:
        return None

    headers = rows[0]
    headers_norm = [h.strip().lower() for h in headers]

    try:
        name_idx = headers_norm.index("name")
        nat_idx = headers_norm.index("nationality")
    except ValueError as e:
        raise RuntimeError(f"Expected columns not found in Personal Info headers: {e}")

    target_norm = normalize_fuzzy(player_name)
    target_tokens = set(target_norm.split())

    for row in rows[1:]:
        if len(row) <= max(name_idx, nat_idx):
            continue

        row_name = row[name_idx].strip()
        row_norm = normalize_fuzzy(row_name)

        if row_norm == target_norm:
            return row[nat_idx].strip() or None

    if len(target_tokens) >= 2:
        candidates = []

        for row in rows[1:]:
            if len(row) <= max(name_idx, nat_idx):
                continue

            row_name = row[name_idx].strip()
            row_norm = normalize_fuzzy(row_name)
            row_tokens = set(row_norm.split())

            if target_tokens.issubset(row_tokens):
                candidates.append(row)

        if len(candidates) == 1:
            return candidates[0][nat_idx].strip() or None

        if len(candidates) > 1:
            raise RuntimeError(
                f"Multiple Personal Info nationality matches for '{player_name}'. "
                f"Please make the sheet name more exact."
            )

    return None

def normalize_instagram_handle(value):
    handle = str(value or "").strip()

    if not handle:
        return ""

    handle = handle.replace("https://www.instagram.com/", "")
    handle = handle.replace("https://instagram.com/", "")
    handle = handle.replace("http://www.instagram.com/", "")
    handle = handle.replace("http://instagram.com/", "")
    handle = handle.strip().strip("/")
    handle = handle.split("?")[0].strip()
    handle = handle.lstrip("@").strip()

    if not handle:
        return ""

    return handle


def get_instagram_for_player(client, player_name):
    global _NATIONALITY_ROWS_CACHE

    if _NATIONALITY_ROWS_CACHE is None:
        ws = with_retry(client.open_by_key(PERSONAL_INFO_SS_ID).worksheet, PERSONAL_INFO_TAB)
        _NATIONALITY_ROWS_CACHE = with_retry(ws.get_all_values)

    rows = _NATIONALITY_ROWS_CACHE

    if not rows:
        return ""

    headers = rows[0]
    headers_norm = [h.strip().lower() for h in headers]

    try:
        name_idx = headers_norm.index("name")
        instagram_idx = headers_norm.index("instagram")
    except ValueError:
        return ""

    target_norm = normalize_fuzzy(player_name)
    target_tokens = set(target_norm.split())

    for row in rows[1:]:
        if len(row) <= max(name_idx, instagram_idx):
            continue

        row_name = row[name_idx].strip()
        row_norm = normalize_fuzzy(row_name)

        if row_norm == target_norm:
            return normalize_instagram_handle(row[instagram_idx])

    if len(target_tokens) >= 2:
        candidates = []

        for row in rows[1:]:
            if len(row) <= max(name_idx, instagram_idx):
                continue

            row_name = row[name_idx].strip()
            row_norm = normalize_fuzzy(row_name)
            row_tokens = set(row_norm.split())

            if target_tokens.issubset(row_tokens):
                candidates.append(row)

        if len(candidates) == 1:
            return normalize_instagram_handle(candidates[0][instagram_idx])

    return ""

def normalize_country_name(value):
    return normalize_fuzzy(value)


def load_country_code_map(client):
    global _COUNTRY_CODE_CACHE

    if _COUNTRY_CODE_CACHE is not None:
        return _COUNTRY_CODE_CACHE

    ws = with_retry(client.open_by_key(PERSONAL_INFO_SS_ID).worksheet, INDEX_TAB)
    rows = with_retry(ws.get_all_values)

    country_map = {}

    for row in rows:
        country_name = row[3].strip() if len(row) > 3 else ""
        code = row[4].strip().upper() if len(row) > 4 else ""

        if not country_name or not code:
            continue

        if normalize_country_name(country_name) in ("country name", "country"):
            continue

        country_map[normalize_country_name(country_name)] = code

    _COUNTRY_CODE_CACHE = country_map
    return _COUNTRY_CODE_CACHE


def country_code_to_flag_emoji(code):
    code = str(code or "").strip().upper()

    if len(code) != 2 or not code.isalpha():
        return ""

    return "".join(chr(127397 + ord(ch)) for ch in code)


def get_caption_flag_emoji(client, nationality):
    if not nationality:
        return ""

    country_map = load_country_code_map(client)
    code = country_map.get(normalize_country_name(nationality), "")

    return country_code_to_flag_emoji(code)

def get_player_flag_image(client, drive, player_name):
    nationality = get_nationality_for_player(client, player_name)

    if not nationality:
        raise RuntimeError(f"Could not find nationality for player '{player_name}' in sheet")

    cache_key = normalize_fuzzy(nationality)

    if cache_key in _FLAG_IMAGE_CACHE:
        return _FLAG_IMAGE_CACHE[cache_key].copy()

    flag_file = find_file_by_stem(drive, FLAGS_FOLDER_ID, nationality)

    if not flag_file:
        raise RuntimeError(f"Could not find a flag file for nationality '{nationality}'")

    flag_bytes = download_file_bytes(drive, flag_file["id"])
    flag_img = load_image_from_bytes(flag_bytes, filename=flag_file["name"])

    _FLAG_IMAGE_CACHE[cache_key] = flag_img.copy()

    return flag_img

# ============================================================
# PLAYER PHOTO HELPERS
# ============================================================

def find_player_folder_id(player_folders, player_name):
    target = _norm(player_name)

    if not target:
        return None

    def base_norm(name):
        return _norm(re.sub(r"\s*\([^)]*\)\s*$", "", name))

    for f in player_folders:
        if base_norm(f["name"]) == target:
            return f["id"]

    for f in player_folders:
        if _norm(f["name"]) == target:
            return f["id"]

    for f in player_folders:
        fb = base_norm(f["name"])
        if fb.startswith(target) or target.startswith(fb) or target in fb:
            return f["id"]

    return None


def load_raster_photo_from_bytes(data, filename=""):
    name = (filename or "").lower()

    if name.endswith((".heic", ".heif")):
        if read_heif is None:
            raise RuntimeError("pillow-heif not available")

        try:
            try:
                heif = read_heif(data, apply_transformations=True)
            except TypeError:
                heif = read_heif(data)

            img = Image.frombytes(heif.mode, heif.size, heif.data, "raw")
            img.load()
            return img.convert("RGBA")
        except Exception as e:
            raise RuntimeError(f"Could not decode HEIF photo {filename}: {e}")

    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    img.load()
    return img.convert("RGBA")


# ============================================================
# BIREFNET
# ============================================================

BIR_DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
_BIR_MODEL = None

_BIR_TRANSFORM = transforms.Compose([
    transforms.Resize((1024, 1024)),
    transforms.ToTensor(),
    transforms.Normalize(
        [0.485, 0.456, 0.406],
        [0.229, 0.224, 0.225]
    )
])


def get_birefnet_model():
    global _BIR_MODEL

    if _BIR_MODEL is None:
        print(f"Loading BiRefNet on {BIR_DEVICE}...")

        _BIR_MODEL = AutoModelForImageSegmentation.from_pretrained(
            "ZhengPeng7/BiRefNet",
            trust_remote_code=True
        )

        _BIR_MODEL = _BIR_MODEL.to(BIR_DEVICE)
        _BIR_MODEL = _BIR_MODEL.float()
        _BIR_MODEL.eval()

    return _BIR_MODEL


def remove_bg_birefnet_from_image(image):
    image = image.convert("RGB")
    original_size = image.size

    model = get_birefnet_model()

    input_tensor = _BIR_TRANSFORM(image).unsqueeze(0)
    input_tensor = input_tensor.to(device=BIR_DEVICE, dtype=torch.float32)

    with torch.no_grad():
        pred = model(input_tensor)[-1].sigmoid().detach().cpu()[0].squeeze()

    mask = transforms.ToPILImage()(pred.float())
    mask = mask.resize(original_size, Image.LANCZOS)

    out = image.convert("RGBA")
    out.putalpha(mask)

    return out


def crop_to_content(img):
    img = img.convert("RGBA")
    alpha = img.split()[3]
    bbox = alpha.getbbox()
    return img.crop(bbox) if bbox else img


def fade_bottom(img, fade_frac=0.55):
    img = img.convert("RGBA")
    w, h = img.size
    fade_h = int(h * fade_frac)

    if fade_h <= 0:
        return img

    start_y = h - fade_h

    alpha = img.split()[3]
    apx = alpha.load()

    for y in range(start_y, h):
        factor = 1 - ((y - start_y) / fade_h)
        factor = max(0, min(1, factor))

        for x in range(w):
            apx[x, y] = int(apx[x, y] * factor)

    img.putalpha(alpha)
    return img

def add_right_shadow(img, offset_x=35, offset_y=8, blur_radius=22, opacity=115):
    img = img.convert("RGBA")

    alpha = img.split()[3]

    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    shadow_alpha = alpha.filter(ImageFilter.GaussianBlur(blur_radius))

    shadow_alpha = shadow_alpha.point(lambda p: int(p * (opacity / 255)))
    shadow.putalpha(shadow_alpha)

    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(shadow, (offset_x, offset_y))
    out.alpha_composite(img, (0, 0))

    return out

def get_player_photo(drive, player_name):
    player_folders = list_children(drive, PLAYER_PHOTOS_ROOT_FOLDER_ID, only_folders=True)
    folder_id = find_player_folder_id(player_folders, player_name)

    if not folder_id:
        raise RuntimeError(f"No photo folder found for player: {player_name}")

    files = list_folder_files(drive, folder_id)

    preferred = []

    for stem in ("bday", "front"):
        matches = [
            f for f in files
            if _norm(strip_extension(f["name"])) == _norm(stem)
        ]
        if matches:
            preferred.extend(matches)
            break

    if not preferred:
        raise RuntimeError(f"No bday/front photo found for player: {player_name}")

    choice = preferred[0]
    raw = download_file_bytes(drive, choice["id"])

    photo = load_raster_photo_from_bytes(raw, filename=choice["name"])
    photo = remove_bg_birefnet_from_image(photo)
    photo = crop_to_content(photo)

    w, h = photo.size
    photo = photo.crop((0, 0, w, int(h * PHOTO_TOP_CROP_FRACTION)))

    photo = fade_bottom(photo, fade_frac=0.55)

    photo = add_right_shadow(
        photo,
        offset_x=35,
        offset_y=8,
        blur_radius=22,
        opacity=115,
    )

    return photo


# ============================================================
# FONT / TEXT
# ============================================================

def load_font(size):
    candidates = [
        os.path.join(SCRIPT_DIR, "horta.otf"),
        "horta.otf",
        os.path.join(SCRIPT_DIR, FONT_MAIN),
        FONT_MAIN,
        FONT_FALLBACK,
    ]

    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue

    return ImageFont.load_default()


def text_size(draw, text, font, stroke_width=0):
    b = draw.textbbox((0, 0), str(text), font=font, stroke_width=stroke_width)
    return b[2] - b[0], b[3] - b[1]


def fit_font(draw, text, max_w, start_size, min_size=16, stroke_width=0):
    for size in range(start_size, min_size - 1, -2):
        f = load_font(size)
        w, h = text_size(draw, text, f, stroke_width=stroke_width)
        if w <= max_w:
            return f

    return load_font(min_size)


def draw_center(draw, text, xy, font, fill=WHITE, stroke_width=0, stroke_fill=BLACK):
    x, y = xy
    b = draw.textbbox((0, 0), str(text), font=font, stroke_width=stroke_width)
    w = b[2] - b[0]
    h = b[3] - b[1]

    draw.text(
        (x - w / 2 - b[0], y - h / 2 - b[1]),
        str(text),
        font=font,
        fill=fill,
        stroke_width=stroke_width,
        stroke_fill=stroke_fill,
    )


# ============================================================
# DATE / SEASON
# ============================================================

def parse_sheet_date(value):
    s = (value or "").strip()

    if not s:
        return None

    for fmt in ("%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue

    return None


def season_from_date(d):
    if d.month >= 7:
        return "Fall", d.year
    return "Spring", d.year


def current_or_last_season_from_fixtures(client):
    ss = with_retry(client.open_by_key, FIXTURES_SS_ID)
    ws = ss.worksheet(FIXTURES_TAB)
    rows = with_retry(ws.get_all_values)

    if len(rows) < 2:
        raise RuntimeError("Fixture sheet has no data.")

    headers = [h.strip() for h in rows[0]]

    idx_date = headers.index("Date")
    idx_home = headers.index("Home Team")
    idx_away = headers.index("Away Team")
    idx_type = headers.index("Match Type")
    idx_status = headers.index("Status")

    team_upper = {t.upper() for t in TEAMS}

    dates = []

    for row in rows[1:]:
        if len(row) <= max(idx_date, idx_home, idx_away, idx_type, idx_status):
            continue

        match_type = (row[idx_type] or "").strip().lower()
        if match_type != "league":
            continue

        status = (row[idx_status] or "").strip().lower()
        if status != "completed":
            continue

        home = (row[idx_home] or "").strip().upper()
        away = (row[idx_away] or "").strip().upper()

        if home not in team_upper and away not in team_upper:
            continue

        d = parse_sheet_date(row[idx_date])
        if d:
            dates.append(d)

    if not dates:
        raise RuntimeError("No completed League matches found for 6-a-side/VETs teams.")

    last_date = max(dates)
    season, year = season_from_date(last_date)

    return {
        "last_match_date": last_date,
        "season": season,
        "year": year,
        "label": f"{season} {year}",
    }


# ============================================================
# READ TOP TABLES
# ============================================================

def load_top_tab(client, tab_name):
    ss = with_retry(client.open_by_key, STATS_SS_ID)
    ws = ss.worksheet(tab_name)
    return with_retry(ws.get_all_values)


def find_stat_block(data, source_title):
    target = _norm(source_title)

    for r, row in enumerate(data):
        for c, val in enumerate(row):
            if _norm(val) == target:
                return r, c

    return None, None


def parse_stat_entries(data, source_title, all_time=False):
    r, c = find_stat_block(data, source_title)

    if r is None:
        return []

    out = []

    def value_key(value):
        s = str(value or "").strip().replace(",", ".")
        cleaned = re.sub(r"[^\d.\-]", "", s)

        if cleaned not in ("", "-", ".", "-."):
            try:
                return ("num", round(float(cleaned), 6))
            except Exception:
                pass

        return ("text", _norm(s))

    for rr in range(r + 2, min(r + 12, len(data))):
        row = data[rr]

        if len(row) <= c + 2:
            continue

        player = (row[c + 1] or "").strip()
        value = (row[c + 2] or "").strip()

        if not player or not value:
            continue

        out.append({
            "rank": "",
            "player": player,
            "value": value,
            "_value_key": value_key(value),
        })

    if not out:
        return []

    previous_key = None
    current_rank = 0

    for idx, item in enumerate(out):
        if idx == 0:
            current_rank = 1
        elif item["_value_key"] != previous_key:
            current_rank = idx + 1

        item["rank"] = str(current_rank)
        previous_key = item["_value_key"]

    if all_time:
        filtered = []

        for item in out:
            try:
                rank_num = int(float(item["rank"]))
            except Exception:
                continue

            if rank_num <= 3:
                filtered.append(item)

        out = filtered
    else:
        if len(out) >= 10:
            last_value_key = out[-1]["_value_key"]
            out = [x for x in out if x["_value_key"] != last_value_key]

    for item in out:
        item.pop("_value_key", None)

    return out


def due_stat_for_today(season_info):
    today = datetime.now().date()
    last_match = season_info["last_match_date"]

    for cfg in STAT_CONFIGS:
        if today == last_match + timedelta(days=cfg["delay"]):
            return cfg

    return None


# ============================================================
# IMAGE GENERATION
# ============================================================

def format_rank_text(rank):
    s = str(rank).strip()

    try:
        n = int(float(s))
    except Exception:
        return f"#{s}"

    if 10 <= n % 100 <= 20:
        suf = "TH"
    else:
        suf = {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH")

    return f"#{n}{suf}"


def paste_player_photo(canvas, photo):
    canvas_w, canvas_h = canvas.size

    ph = photo.copy()

    # Top of the player aligned with the top of the rank container.
    target_top_y = int(canvas_h * 0.205)
    target_h = int((canvas_h - target_top_y) * 1.15)

    scale = target_h / ph.height

    ph = ph.resize(
        (
            max(1, int(ph.width * scale)),
            max(1, int(ph.height * scale)),
        ),
        Image.LANCZOS
    )

    x = int((canvas_w - ph.width) / 2 + canvas_w * 0.10)

    # Keep the same top alignment.
    y = target_top_y

    canvas.alpha_composite(ph, (x, y))

    player_bottom_canvas = y + ph.height
    bg_fade_h = int(ph.height * PLAYER_FADE_FRAC)
    bg_fade_top = player_bottom_canvas - bg_fade_h

    if bg_fade_h > 1 and bg_fade_top < canvas_h:
        overlay = Image.new("RGBA", (canvas_w, bg_fade_h), (0, 0, 0, 0))
        opx = overlay.load()

        for yy in range(bg_fade_h):
            a = int(255 * (yy / (bg_fade_h - 1)))
            for xx in range(canvas_w):
                opx[xx, yy] = (0, 0, 0, a)

        canvas.alpha_composite(overlay, (0, bg_fade_top))

def fit_font_box(draw, text, box_w, box_h, start_size, min_size=12, stroke_width=0):
    text = str(text)

    for size in range(start_size, min_size - 1, -2):
        font = load_font(size)
        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]

        if tw <= box_w and th <= box_h:
            return font

    return load_font(min_size)


def draw_center_in_box(draw, text, box, font, fill=WHITE, stroke_width=0, stroke_fill=BLACK):
    x1, y1, x2, y2 = box
    text = str(text)

    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    x = x1 + ((x2 - x1) - tw) / 2 - bbox[0]
    y = y1 + ((y2 - y1) - th) / 2 - bbox[1]

    draw.text(
        (x, y),
        text,
        font=font,
        fill=fill,
        stroke_width=stroke_width,
        stroke_fill=stroke_fill,
    )

def draw_rank_compact(draw, rank, box, fill=GREEN):
    x1, y1, x2, y2 = box
    box_w = x2 - x1
    box_h = y2 - y1

    s = str(rank).strip()

    try:
        n = int(float(s))
    except Exception:
        n = 0

    if n:
        if 10 <= n % 100 <= 20:
            suffix = "TH"
        else:
            suffix = {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH")
        main_text = f"#{n}"
    else:
        suffix = ""
        main_text = f"#{s}"

    # Draw into its own transparent layer first, then center that layer in the box.
    for main_size in range(int(box_h * 0.58), 20, -2):
        suffix_size = max(12, int(main_size * 0.34))

        main_font = load_font(main_size)
        suffix_font = load_font(suffix_size)

        stroke_main = max(2, int(main_size * 0.055))
        stroke_suffix = max(1, int(suffix_size * 0.055))

        tmp = Image.new("RGBA", (box_w * 2, box_h * 2), (0, 0, 0, 0))
        td = ImageDraw.Draw(tmp)

        mb = td.textbbox((0, 0), main_text, font=main_font, stroke_width=stroke_main)
        sb = td.textbbox((0, 0), suffix, font=suffix_font, stroke_width=stroke_suffix)

        main_w = mb[2] - mb[0]
        main_h = mb[3] - mb[1]
        suffix_w = sb[2] - sb[0]
        suffix_h = sb[3] - sb[1]

        gap = max(2, int(main_size * 0.03))
        total_w = main_w + suffix_w + gap
        total_h = max(main_h, int(main_h * 0.18) + suffix_h)

        if total_w <= box_w * 0.86 and total_h <= box_h * 0.78:
            break

    tmp_w = int(total_w + 20)
    tmp_h = int(total_h + 20)
    tmp = Image.new("RGBA", (tmp_w, tmp_h), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)

    main_x = 10 - mb[0]
    main_y = 10 - mb[1] + (tmp_h - 20 - main_h) / 2

    suffix_x = main_x + main_w + gap
    suffix_y = main_y + main_h * 0.05

    td.text(
        (main_x, main_y),
        main_text,
        font=main_font,
        fill=fill,
        stroke_width=stroke_main,
        stroke_fill=BLACK,
    )

    if suffix:
        td.text(
            (suffix_x, suffix_y),
            suffix,
            font=suffix_font,
            fill=fill,
            stroke_width=stroke_suffix,
            stroke_fill=BLACK,
        )

    # Crop actual content and center it in the rank container.
    bbox = tmp.getbbox()
    if bbox:
        tmp = tmp.crop(bbox)

    paste_x = int(x1 + (box_w - tmp.width) / 2)
    paste_y = int(y1 + (box_h - tmp.height) / 2)

    # Need the parent image from the draw object.
    draw.im.paste(tmp.im, (paste_x, paste_y), tmp.im)

def build_stat_image(background, frame, player_photo, entry, stat_cfg, season_info, group_label, out_path, flag_img=None):
    bg = background.copy().convert("RGBA")
    frame = frame.copy().convert("RGBA")

    if frame.size != bg.size:
        frame = frame.resize(bg.size, Image.LANCZOS)

    canvas = bg.copy()
    W, H = canvas.size

    def fit_font_box(draw, text, box_w, box_h, start_size, min_size=12, stroke_width=0):
        text = str(text)

        for size in range(start_size, min_size - 1, -2):
            font = load_font(size)
            bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]

            if tw <= box_w and th <= box_h:
                return font

        return load_font(min_size)

    def draw_center_in_box(draw, text, box, font, fill=WHITE, stroke_width=0, stroke_fill=BLACK):
        x1, y1, x2, y2 = box
        text = str(text)

        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]

        x = x1 + ((x2 - x1) - tw) / 2 - bbox[0]
        y = y1 + ((y2 - y1) - th) / 2 - bbox[1]

        draw.text(
            (x, y),
            text,
            font=font,
            fill=fill,
            stroke_width=stroke_width,
            stroke_fill=stroke_fill,
        )

    def make_rank_image(rank, box_w, box_h):
        s = str(rank).strip()

        try:
            n = int(float(s))
        except Exception:
            n = 0

        if n:
            if 10 <= n % 100 <= 20:
                suffix = "TH"
            else:
                suffix = {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH")
            main_text = f"#{n}"
        else:
            suffix = ""
            main_text = f"#{s}"

        for main_size in range(int(box_h * 0.64), 20, -2):
            suffix_size = max(12, int(main_size * 0.34))

            main_font = load_font(main_size)
            suffix_font = load_font(suffix_size)

            stroke_main = max(2, int(main_size * 0.055))
            stroke_suffix = max(1, int(suffix_size * 0.055))

            tmp = Image.new("RGBA", (box_w * 2, box_h * 2), (0, 0, 0, 0))
            td = ImageDraw.Draw(tmp)

            mb = td.textbbox((0, 0), main_text, font=main_font, stroke_width=stroke_main)
            sb = td.textbbox((0, 0), suffix, font=suffix_font, stroke_width=stroke_suffix)

            main_w = mb[2] - mb[0]
            main_h = mb[3] - mb[1]

            suffix_w = sb[2] - sb[0]
            suffix_h = sb[3] - sb[1]

            # Suffix close to the number, not floating far away.
            gap = max(1, int(main_size * 0.015))

            total_w = main_w + suffix_w + gap
            total_h = max(main_h, int(main_h * 0.16) + suffix_h)

            # Shrink only if the whole composed rank would go out of the hexagon.
            if total_w <= box_w * 0.88 and total_h <= box_h * 0.82:
                break

        img_w = int(total_w + 40)
        img_h = int(total_h + 40)

        img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)

        main_x = 20 - mb[0]
        main_y = 20 - mb[1] + ((img_h - 40) - main_h) / 2

        suffix_x = main_x + main_w + gap
        suffix_y = main_y + main_h * 0.04

        d.text(
            (main_x, main_y),
            main_text,
            font=main_font,
            fill=GREEN,
            stroke_width=stroke_main,
            stroke_fill=BLACK,
        )

        if suffix:
            d.text(
                (suffix_x, suffix_y),
                suffix,
                font=suffix_font,
                fill=GREEN,
                stroke_width=stroke_suffix,
                stroke_fill=BLACK,
            )

        bbox = img.getbbox()
        if bbox:
            img = img.crop(bbox)

        return img

    draw = ImageDraw.Draw(canvas)

    # ========================================================
    # Containers matching the artwork
    # ========================================================
    title_box = (
        int(W * 0.055),
        int(H * 0.045),
        int(W * 0.945),
        int(H * 0.120),
    )

    subtitle_box = (
        int(W * 0.120),
        int(H * 0.125),
        int(W * 0.880),
        int(H * 0.175),
    )

    # Inner safe area of the hexagon/rank container.
    rank_box = (
        int(W * 0.105),
        int(H * 0.220),
        int(W * 0.315),
        int(H * 0.365),
    )

    flag_box = (
        int(W * 0.145),
        int(H * 0.390),
        int(W * 0.275),
        int(H * 0.450),
    )

    # Actual green name band, shifted right and constrained inside the band.
    name_box = (
        int(W * 0.465),
        int(H * 0.775),
        int(W * 0.965),
        int(H * 0.845),
    )

    # Bottom-right stat/value band.
    value_box = (
        int(W * 0.465),
        int(H * 0.850),
        int(W * 0.965),
        int(H * 0.915),
    )

    stat_box = (
        int(W * 0.465),
        int(H * 0.918),
        int(W * 0.965),
        int(H * 0.975),
    )

    # ========================================================
    # Top title/subtitle behind player photo
    # ========================================================
    title_text = "INDIVIDUAL STATS TOPS"
    if str(group_label).strip().upper() == "VETS":
        subtitle_text = f"GALAKSIA VETS {season_info['label'].upper()} RECORDS"
    else:
        subtitle_text = f"GALAKSIA {season_info['label'].upper()} RECORDS"

    title_font = fit_font_box(
        draw,
        title_text,
        title_box[2] - title_box[0],
        title_box[3] - title_box[1],
        int(H * 0.085),
        min_size=30,
        stroke_width=3,
    )

    subtitle_font = fit_font_box(
        draw,
        subtitle_text,
        subtitle_box[2] - subtitle_box[0],
        subtitle_box[3] - subtitle_box[1],
        int(H * 0.045),
        min_size=18,
        stroke_width=2,
    )

    draw_center_in_box(
        draw,
        title_text,
        title_box,
        title_font,
        fill=WHITE,
        stroke_width=3,
        stroke_fill=BLACK,
    )

    draw_center_in_box(
        draw,
        subtitle_text,
        subtitle_box,
        subtitle_font,
        fill=(220, 220, 220, 255),
        stroke_width=2,
        stroke_fill=BLACK,
    )

    # ========================================================
    # Player photo above background title, below frame
    # ========================================================
    paste_player_photo(canvas, player_photo)

    # Frame above photo
    canvas.alpha_composite(frame, (0, 0))

    draw = ImageDraw.Draw(canvas)

    # ========================================================
    # Rank
    # ========================================================
    rank_img = make_rank_image(
        entry["rank"],
        rank_box[2] - rank_box[0],
        rank_box[3] - rank_box[1],
    )

    rank_x = int(rank_box[0] + ((rank_box[2] - rank_box[0]) - rank_img.width) / 2)
    rank_y = int(rank_box[1] + ((rank_box[3] - rank_box[1]) - rank_img.height) / 2)

    canvas.alpha_composite(rank_img, (rank_x, rank_y))

    if flag_img:
        flag = flag_img.copy().convert("RGBA")

        box_w = flag_box[2] - flag_box[0]
        box_h = flag_box[3] - flag_box[1]

        scale = min(box_w / flag.width, box_h / flag.height) * 0.8

        flag = flag.resize(
            (
                max(1, int(flag.width * scale)),
                max(1, int(flag.height * scale)),
            ),
            Image.LANCZOS
        )

        alpha = flag.split()[3]
        alpha = alpha.point(lambda p: int(p * 0.9))
        flag.putalpha(alpha)

        fx = int(flag_box[0] + (box_w - flag.width) / 2)
        fy = int(flag_box[1] + (box_h - flag.height) / 2)

        canvas.alpha_composite(flag, (fx, fy))

    # ========================================================
    # Player name
    # ========================================================
    player_name = entry["player"].upper()

    name_font = fit_font_box(
        draw,
        player_name,
        name_box[2] - name_box[0],
        name_box[3] - name_box[1],
        int(H * 0.056),
        min_size=22,
        stroke_width=3,
    )

    draw_center_in_box(
        draw,
        player_name,
        name_box,
        name_font,
        fill=WHITE,
        stroke_width=3,
        stroke_fill=BLACK,
    )

    # ========================================================
    # Value and stat name
    # ========================================================
    value_text = str(entry["value"]).upper()
    stat_text = stat_cfg["value_suffix"].upper()

    value_font = fit_font_box(
        draw,
        value_text,
        value_box[2] - value_box[0],
        value_box[3] - value_box[1],
        int(H * 0.078),
        min_size=28,
        stroke_width=3,
    )

    stat_font = fit_font_box(
        draw,
        stat_text,
        stat_box[2] - stat_box[0],
        stat_box[3] - stat_box[1],
        int(H * 0.040),
        min_size=14,
        stroke_width=2,
    )

    draw_center_in_box(
        draw,
        value_text,
        value_box,
        value_font,
        fill=GREEN,
        stroke_width=3,
        stroke_fill=BLACK,
    )

    draw_center_in_box(
        draw,
        stat_text,
        stat_box,
        stat_font,
        fill=(235, 235, 235, 255),
        stroke_width=2,
        stroke_fill=BLACK,
    )

    canvas.convert("RGB").save(out_path, "PNG", quality=95)


def make_story_version(feed_img_path):
    feed = Image.open(feed_img_path).convert("RGB")

    bg = feed.copy()
    scale = max(STORY_W / bg.width, STORY_H / bg.height)
    bg = bg.resize((int(bg.width * scale), int(bg.height * scale)), Image.LANCZOS)

    left = (bg.width - STORY_W) // 2
    top = (bg.height - STORY_H) // 2

    bg = bg.crop((left, top, left + STORY_W, top + STORY_H))
    bg = bg.filter(ImageFilter.GaussianBlur(40))

    fg = feed.copy()
    fscale = min(STORY_W / fg.width, STORY_H / fg.height) * 0.92
    fg = fg.resize((int(fg.width * fscale), int(fg.height * fscale)), Image.LANCZOS)

    bg.paste(fg, ((STORY_W - fg.width) // 2, (STORY_H - fg.height) // 2))

    out = feed_img_path.replace(".png", "_story.png")
    bg.save(out, "PNG", quality=95)

    return out


# ============================================================
# CAPTIONS
# ============================================================

def build_caption(stat_cfg, season_info, entries, group_label):
    lines = []

    for e in entries:
        flag = e.get("flag_emoji", "").strip()
        flag_prefix = f"{flag} " if flag else ""

        instagram = normalize_instagram_handle(e.get("instagram", ""))
        tag_suffix = f" @{instagram}" if instagram else ""

        suffix = f" {stat_cfg['value_suffix']}".rstrip()
        lines.append(f"{flag_prefix}#{e['rank']} {e['player']} — {e['value']}{suffix}{tag_suffix}")

    players_block = "\n".join(lines)

    caption = (
        f"⚫⚪🟢 Individual Stats Tops — {stat_cfg['caption_title']}\n"
        f"🏆 {group_label} — {season_info['label']}\n\n"
        f"{players_block}\n\n"
        f"👏 Congratulations to everyone included in this ranking.\n\n"
        f"Win as One Team\n"
        f"⚫⚪🟢 Galaksia Praha 23\n\n"
        f"#GalaksiaPraha23 #GP23 #SixASide #Football #PragueFootball "
        f"#IndividualStats #TeamStats #WinAsOneTeam"
    )

    return caption

def build_all_time_caption(stat_cfg, caption_groups):
    blocks = []

    for group_label, entries in caption_groups:
        if not entries:
            continue

        lines = []

        for e in entries:
            flag = e.get("flag_emoji", "").strip()
            flag_prefix = f"{flag} " if flag else ""

            instagram = normalize_instagram_handle(e.get("instagram", ""))
            tag_suffix = f" @{instagram}" if instagram else ""

            suffix = f" {stat_cfg['value_suffix']}".rstrip()
            lines.append(f"{flag_prefix}#{e['rank']} {e['player']} — {e['value']}{suffix}{tag_suffix}")

        blocks.append(
            f"🏆 {group_label} — All Time\n\n" +
            "\n".join(lines)
        )

    players_block = "\n\n".join(blocks)

    caption = (
        f"⚫⚪🟢 Galaksia All-Time Individual Records — {stat_cfg['caption_title']}\n\n"
        f"{players_block}\n\n"
        f"👏 Legends of Galaksia.\n\n"
        f"Win as One Team\n"
        f"⚫⚪🟢 Galaksia Praha 23\n\n"
        f"#GalaksiaPraha23 #GP23 #SixASide #Football #PragueFootball "
        f"#AllTimeRecords #IndividualStats #TeamStats #WinAsOneTeam"
    )

    return caption


# ============================================================
# META
# ============================================================

def github_raw_url(local_path):
    rel = local_path.replace("\\", "/")
    return GITHUB_REPO_RAW_BASE + rel


def wait_for_url(url, retries=8, delay=5):
    for attempt in range(retries):
        try:
            r = requests.get(url, timeout=20)
            if r.status_code == 200:
                return True
            print(f"    [url-wait] {url} returned {r.status_code}, retrying...")
        except Exception as e:
            print(f"    [url-wait] {url} failed: {e}")
        time.sleep(delay)

    return False


def _get_page_token(page_id, user_token):
    r = requests.get(
        "%s/me/accounts" % GRAPH,
        params={"access_token": user_token, "limit": 200},
    )
    r.raise_for_status()

    for p in r.json().get("data", []):
        if str(p.get("id")) == str(page_id):
            return p["access_token"]

    raise RuntimeError("Page %s not found in me/accounts" % page_id)


def _fb_page_photo(page_id, token, image_url, caption="", published=True):
    r = requests.post(
        "%s/%s/photos" % (GRAPH, page_id),
        data={
            "url": image_url,
            "caption": caption,
            "published": "true" if published else "false",
            "access_token": token,
        },
    )
    r.raise_for_status()
    return r.json()


def _fb_story(page_id, token, photo_id):
    r = requests.post(
        "%s/%s/photo_stories" % (GRAPH, page_id),
        data={
            "photo_id": photo_id,
            "access_token": token,
        },
    )
    r.raise_for_status()
    return r.json()


def _fb_upload_unpublished_photo(page_id, token, image_url):
    photo = _fb_page_photo(page_id, token, image_url, "", published=False)
    return photo["id"]


def _fb_carousel_post(page_id, token, image_urls, caption=""):
    media_ids = [_fb_upload_unpublished_photo(page_id, token, url) for url in image_urls]
    attached_media = [{"media_fbid": mid} for mid in media_ids]

    r = requests.post(
        "%s/%s/feed" % (GRAPH, page_id),
        data={
            "message": caption,
            "attached_media": json.dumps(attached_media),
            "access_token": token,
        },
    )
    r.raise_for_status()
    return r.json()


def _ig_single_feed_post(ig_id, token, image_url, caption=""):
    c = requests.post(
        "%s/%s/media" % (GRAPH, ig_id),
        data={
            "image_url": image_url,
            "caption": caption,
            "access_token": token,
        },
    )
    meta_raise(c, "IG story container create")
    creation_id = c.json()["id"]

    for _ in range(20):
        st = requests.get(
            "%s/%s" % (GRAPH, creation_id),
            params={"fields": "status_code", "access_token": token},
        )
        meta_raise(st, "IG story status check")
        code = st.json().get("status_code")

        if code == "FINISHED":
            break
        if code == "ERROR":
            raise RuntimeError("IG single image container error: %s" % st.text)

        time.sleep(3)

    p = requests.post(
        "%s/%s/media_publish" % (GRAPH, ig_id),
        data={
            "creation_id": creation_id,
            "access_token": token,
        },
    )
    meta_raise(p, "IG story publish")
    return p.json()


def _ig_carousel_child(ig_id, token, image_url):
    r = requests.post(
        "%s/%s/media" % (GRAPH, ig_id),
        data={
            "image_url": image_url,
            "is_carousel_item": "true",
            "access_token": token,
        },
    )
    r.raise_for_status()
    return r.json()["id"]


def _ig_carousel_post(ig_id, token, image_urls, caption=""):
    child_ids = [_ig_carousel_child(ig_id, token, url) for url in image_urls]

    c = requests.post(
        "%s/%s/media" % (GRAPH, ig_id),
        data={
            "media_type": "CAROUSEL",
            "children": ",".join(child_ids),
            "caption": caption,
            "access_token": token,
        },
    )
    c.raise_for_status()
    creation_id = c.json()["id"]

    for _ in range(20):
        st = requests.get(
            "%s/%s" % (GRAPH, creation_id),
            params={"fields": "status_code", "access_token": token},
        )
        st.raise_for_status()
        code = st.json().get("status_code")

        if code == "FINISHED":
            break
        if code == "ERROR":
            raise RuntimeError("IG carousel container error: %s" % st.text)

        time.sleep(3)

    p = requests.post(
        "%s/%s/media_publish" % (GRAPH, ig_id),
        data={
            "creation_id": creation_id,
            "access_token": token,
        },
    )
    p.raise_for_status()
    return p.json()


def _ig_story_post(ig_id, token, image_url):
    c = requests.post(
        "%s/%s/media" % (GRAPH, ig_id),
        data={
            "image_url": image_url,
            "media_type": "STORIES",
            "access_token": token,
        },
    )
    c.raise_for_status()
    creation_id = c.json()["id"]

    for _ in range(20):
        st = requests.get(
            "%s/%s" % (GRAPH, creation_id),
            params={"fields": "status_code", "access_token": token},
        )
        st.raise_for_status()
        code = st.json().get("status_code")

        if code == "FINISHED":
            break
        if code == "ERROR":
            raise RuntimeError("IG story container error: %s" % st.text)

        time.sleep(3)

    p = requests.post(
        "%s/%s/media_publish" % (GRAPH, ig_id),
        data={
            "creation_id": creation_id,
            "access_token": token,
        },
    )
    p.raise_for_status()
    return p.json()

def meta_retry(label, func, attempts=3, base_delay=5):
    last_err = None

    for attempt in range(1, attempts + 1):
        try:
            print(f"    [meta] {label}: attempt {attempt}/{attempts}")
            result = func()
            print(f"    [meta] {label}: OK")
            return result
        except Exception as e:
            last_err = e
            print(f"    [meta] {label}: FAILED attempt {attempt}/{attempts}: {e}")

            if attempt < attempts:
                delay = base_delay * attempt
                print(f"    [meta] {label}: retrying in {delay}s")
                time.sleep(delay)

    raise RuntimeError(f"{label} failed after {attempts} attempts: {last_err}")


def meta_raise(response, label):
    if not response.ok:
        raise RuntimeError(
            f"{label} failed: HTTP {response.status_code}: {response.text}"
        )

def post_carousel_to_meta(image_urls, caption=""):
    cfg = load_meta_config()
    page_id = cfg["page_id"]
    ig_id = cfg["ig_user_id"]
    user_token = cfg["page_access_token"]

    token = meta_retry(
        "Page token",
        lambda: _get_page_token(page_id, user_token),
        attempts=3,
    )

    if len(image_urls) == 1:
        meta_retry(
            "IG single feed",
            lambda: _ig_single_feed_post(ig_id, user_token, image_urls[0], caption),
            attempts=3,
        )
    else:
        meta_retry(
            "IG carousel",
            lambda: _ig_carousel_post(ig_id, user_token, image_urls, caption),
            attempts=3,
        )

    meta_retry(
        "FB carousel",
        lambda: _fb_carousel_post(page_id, token, image_urls, caption),
        attempts=3,
    )


def post_story_to_meta(story_url):
    cfg = load_meta_config()
    page_id = cfg["page_id"]
    ig_id = cfg["ig_user_id"]
    user_token = cfg["page_access_token"]

    token = meta_retry(
        "Page token",
        lambda: _get_page_token(page_id, user_token),
        attempts=3,
    )

    def fb_story_op():
        photo = _fb_page_photo(page_id, token, story_url, "", published=False)
        return _fb_story(page_id, token, photo["id"])

    meta_retry(
        "FB story",
        fb_story_op,
        attempts=3,
    )

    meta_retry(
        "IG story",
        lambda: _ig_story_post(ig_id, user_token, story_url),
        attempts=3,
    )


# ============================================================
# MAIN
# ============================================================

def generate_due_top_stats():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    client = get_gspread_client()
    drive = get_drive_service()

    season_info = current_or_last_season_from_fixtures(client)
    stat_cfg = due_stat_for_today(season_info)

    if APP_TEST_DESIGN_ONLY:
        stat_cfg = None

        for cfg in STAT_CONFIGS:
            if _norm(cfg["source_title"]) == _norm(APP_TEST_STAT) or _norm(cfg["title"]) == _norm(APP_TEST_STAT):
                stat_cfg = cfg
                break

        if not stat_cfg:
            raise RuntimeError(f'Unknown APP_TEST_STAT: {APP_TEST_STAT}')

        print(f"APP TEST MODE: forcing stat {stat_cfg['caption_title']}")

    if not stat_cfg:
        print("No stat due today.")
        with open(MANIFEST_FILE, "w", encoding="utf-8") as f:
            json.dump([], f)
        return

    print(f"Due stat today: {stat_cfg['caption_title']} / {season_info['label']} + All Time")

    background = load_drive_image(drive, TOP_STATS_ASSETS_FOLDER_ID, BACKGROUND_FILE_NAME)
    frame = load_drive_image(drive, TOP_STATS_ASSETS_FOLDER_ID, FRAME_FILE_NAME)

    manifest = []

    current_groups = [
        {
            "group_key": "normal",
            "group_label": "6-a-side",
            "tab": TOP_CURRENT_TAB,
        },
        {
            "group_key": "vets",
            "group_label": "VETs",
            "tab": TOP_VETS_TAB,
        },
    ]

    all_time_groups = [
        {
            "group_key": "normal",
            "group_label": "6-a-side",
            "tab": TOP_ALL_TIME_TAB,
        },
        {
            "group_key": "vets",
            "group_label": "VETs",
            "tab": TOP_VETS_ALL_TIME_TAB,
        },
    ]

    for group in current_groups:
        data = load_top_tab(client, group["tab"])
        entries = parse_stat_entries(data, stat_cfg["source_title"], all_time=False)

        if not entries:
            print(f"No entries for {group['group_label']} / {stat_cfg['source_title']}")
            continue

        if APP_TEST_DESIGN_ONLY and APP_TEST_MAX_PLAYERS_PER_GROUP is not None:
            entries = entries[:APP_TEST_MAX_PLAYERS_PER_GROUP]

        image_items = []

        for entry in entries:
            player = entry["player"]
            rank = entry["rank"]

            safe_player = re.sub(r"[^A-Za-z0-9]+", "_", player)
            safe_stat = re.sub(r"[^A-Za-z0-9]+", "_", stat_cfg["source_title"])
            safe_group = group["group_key"]

            out_path = os.path.join(
                OUTPUT_DIR,
                f"current_{safe_group}_{safe_stat}_{rank}_{safe_player}.png"
            )

            try:
                photo = get_player_photo(drive, player)
                nationality = get_nationality_for_player(client, player)
                flag_img = get_player_flag_image(client, drive, player)
                flag_emoji = get_caption_flag_emoji(client, nationality)
                instagram = get_instagram_for_player(client, player)

                build_stat_image(
                    background=background,
                    frame=frame,
                    player_photo=photo,
                    entry=entry,
                    stat_cfg=stat_cfg,
                    season_info=season_info,
                    group_label=group["group_label"],
                    out_path=out_path,
                    flag_img=flag_img,
                )

                story_path = make_story_version(out_path)

                image_items.append({
                    "rank": rank,
                    "player": player,
                    "value": entry["value"],
                    "flag_emoji": flag_emoji,
                    "instagram": instagram,
                    "group_label": group["group_label"],
                    "path": out_path,
                    "story_path": story_path,
                })

                print(f"  saved {out_path}")

            except Exception as e:
                raise RuntimeError(f"Failed generating image for {player}: {e}") from e

        if not image_items:
            continue

        caption = build_caption(stat_cfg, season_info, image_items, group["group_label"])

        manifest.append({
            "group_key": group["group_key"],
            "group_label": group["group_label"],
            "stat_title": stat_cfg["caption_title"],
            "source_title": stat_cfg["source_title"],
            "caption": caption,
            "items": image_items,
        })

    all_time_season_info = dict(season_info)
    all_time_season_info["label"] = "All Time"

    all_time_items = []
    all_time_caption_groups = []

    for group in all_time_groups:
        data = load_top_tab(client, group["tab"])
        entries = parse_stat_entries(data, stat_cfg["source_title"], all_time=True)

        if not entries:
            print(f"No All Time entries for {group['group_label']} / {stat_cfg['source_title']}")
            continue

        image_items = []

        for entry in entries:
            player = entry["player"]
            rank = entry["rank"]

            safe_player = re.sub(r"[^A-Za-z0-9]+", "_", player)
            safe_stat = re.sub(r"[^A-Za-z0-9]+", "_", stat_cfg["source_title"])
            safe_group = group["group_key"]

            out_path = os.path.join(
                OUTPUT_DIR,
                f"all_time_{safe_group}_{safe_stat}_{rank}_{safe_player}.png"
            )

            try:
                photo = get_player_photo(drive, player)
                nationality = get_nationality_for_player(client, player)
                flag_img = get_player_flag_image(client, drive, player)
                flag_emoji = get_caption_flag_emoji(client, nationality)
                instagram = get_instagram_for_player(client, player)

                build_stat_image(
                    background=background,
                    frame=frame,
                    player_photo=photo,
                    entry=entry,
                    stat_cfg=stat_cfg,
                    season_info=all_time_season_info,
                    group_label=group["group_label"],
                    out_path=out_path,
                    flag_img=flag_img,
                )

                story_path = make_story_version(out_path)

                image_item = {
                    "rank": rank,
                    "player": player,
                    "value": entry["value"],
                    "flag_emoji": flag_emoji,
                    "instagram": instagram,
                    "group_label": group["group_label"],
                    "path": out_path,
                    "story_path": story_path,
                }

                image_items.append(image_item)
                all_time_items.append(image_item)

                print(f"  saved {out_path}")

            except Exception as e:
                raise RuntimeError(f"Failed generating image for {player}: {e}") from e

        if image_items:
            all_time_caption_groups.append((group["group_label"], image_items))

    if all_time_items:
        caption = build_all_time_caption(stat_cfg, all_time_caption_groups)

        manifest.append({
            "group_key": "all_time",
            "group_label": "All Time",
            "stat_title": stat_cfg["caption_title"],
            "source_title": stat_cfg["source_title"],
            "caption": caption,
            "items": all_time_items,
        })

    with open(MANIFEST_FILE, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"Generation complete. Groups ready: {len(manifest)}")


def post_due_top_stats():
    if not os.path.exists(MANIFEST_FILE):
        raise RuntimeError("Manifest not found. Run --generate-only first.")

    with open(MANIFEST_FILE, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    if not manifest:
        print("Nothing to post.")
        return

    for group in manifest:
        print(f"Posting {group['group_label']} / {group['stat_title']}")

        image_urls = [github_raw_url(item["path"]) for item in group["items"]]

        for url in image_urls:
            if not wait_for_url(url):
                raise RuntimeError(f"Image URL not available: {url}")

        post_carousel_to_meta(image_urls, group["caption"])

        for item in group["items"]:
            story_url = github_raw_url(item["story_path"])

            if not wait_for_url(story_url):
                raise RuntimeError(f"Story URL not available: {story_url}")

            post_story_to_meta(story_url)

        for item in group["items"]:
            for p in (item["path"], item["story_path"]):
                if p and os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception as e:
                        print(f"Could not remove {p}: {e}")

    try:
        os.remove(MANIFEST_FILE)
    except Exception:
        pass

    print("Posting complete.")


# ============================================================
# ENTRYPOINT
# ============================================================

GENERATE_ONLY = "--generate-only" in sys.argv
POST_ONLY = "--post-only" in sys.argv

if APP_TEST_DESIGN_ONLY:
    GENERATE_ONLY = True
    POST_ONLY = False

if not GENERATE_ONLY and not POST_ONLY:
    print("ERROR: pass either --generate-only or --post-only.")
    sys.exit(1)

if __name__ == "__main__":
    if GENERATE_ONLY:
        generate_due_top_stats()
    elif POST_ONLY:
        post_due_top_stats()
