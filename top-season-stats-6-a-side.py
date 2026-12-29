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

import pandas as pd

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager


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
TOP_COACHES_CURRENT_TAB = "Top Coaches Current Season"
TOP_COACHES_ALL_TIME_TAB = "Top Coaches All Time"

PERSONAL_INFO_SS_ID = "1XVwxahQCx6DkVceeQn7nvvukobHgOMmVGlDA7w7MgyM"
PERSONAL_INFO_TAB = "Personal Info"

TOTS_SS_ID = "1a9kWXt5eE4Liel7dva2_RDZzQBk3im0fJMl1ZYzPc0w"
TOTS_AB_TAB = "A/B"
TOTS_CD_TAB = "C/D"
TOTS_AWARDS_TAB = "Season Awards"
TOTS_BACKGROUND_FILE_NAME = "6-a-side tots.png"
INDEX_TAB = "Index"


PLAYER_PHOTOS_ROOT_FOLDER_ID = "1xyUCnKlA_AQUU2g99y8D4jb2Yr4MOd1s"
FLAGS_FOLDER_ID = "1a86OhVTr1hr93ri2w67o7-nGZishLLS2"

TOP_STATS_ASSETS_FOLDER_ID = "1D9K5oyb57xp-AELwoD1w1i8TMKjGdAyz"
LOGOS_FOLDER_ID = "19NNyf1trl1LoA7Tth7PFMbRAv65oXeeR"
BACKGROUND_FILE_NAME = "6-a-side team.png"
BACKGROUND_RANKINGS_FILE_NAME = "6-a-side rankings.png"
FRAME_FILE_NAME = "6-a-side frame.png"

TEAM_SUMMARY_BACKGROUND_FILE_NAME = "6-a-side team.png"
TEAM_STANDINGS_BACKGROUND_FILE_NAME = "6-a-side rankings.png"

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
APP_TEST_STAT = "SEASON AWARDS"   # Change this to test another stat
APP_TEST_MAX_PLAYERS_PER_GROUP = 3 # Set to None to generate all

# Posting schedule: days after last League match of the season
FIRST_STAT_DELAY = 7

STAT_CONFIGS = [
    {
        "title": "MATCHES PLAYED",
        "source_title": "MATCHES PLAYED",
        "delay": FIRST_STAT_DELAY,
        "caption_title": "Most Matches Played",
        "value_suffix": "MATCHES PLAYED",
        "ascending": False,
    },
    {
        "title": "GOALS",
        "source_title": "GOALS",
        "delay": FIRST_STAT_DELAY + 1,
        "caption_title": "Most Goals",
        "value_suffix": "GOALS",
        "ascending": False,
    },
    {
        "title": "ASSISTS",
        "source_title": "ASSISTS",
        "delay": FIRST_STAT_DELAY + 2,
        "caption_title": "Most Assists",
        "value_suffix": "ASSISTS",
        "ascending": False,
    },
    {
        "title": "GOAL CONTRIBUTIONS",
        "source_title": "GOAL CONTRIBUTIONS",
        "delay": FIRST_STAT_DELAY + 3,
        "caption_title": "Most Goal Contributions",
        "value_suffix": "GOAL CONTRIBUTIONS",
        "ascending": False,
    },
    {
        "title": "GOALS ALLOWED / MATCH",
        "source_title": "GOALS ALLOWED PER MATCH",
        "delay": FIRST_STAT_DELAY + 4,
        "caption_title": "Least Goals Allowed per Match",
        "value_suffix": "GOALS ALLOWED / MATCH",
        "ascending": True,
    },
    {
        "title": "CLEAN SHEETS",
        "source_title": "CLEAN SHEETS",
        "delay": FIRST_STAT_DELAY + 5,
        "caption_title": "Most Clean Sheets",
        "value_suffix": "CLEAN SHEETS",
        "ascending": False,
    },
    {
        "title": "MOTM",
        "source_title": "MOTM",
        "delay": FIRST_STAT_DELAY + 6,
        "caption_title": "Most Man of the Match Awards",
        "value_suffix": "MOTM AWARDS",
        "ascending": False,
    },
    {
        "title": "WINS",
        "source_title": "WINS",
        "delay": FIRST_STAT_DELAY + 7,
        "caption_title": "Most Wins",
        "value_suffix": "WINS",
        "ascending": False,
    },
    {
        "title": "WIN %",
        "source_title": "WIN %",
        "delay": FIRST_STAT_DELAY + 8,
        "caption_title": "Best Win Percentage",
        "value_suffix": "WIN RATE",
        "ascending": False,
    },
]

TOTS_DELAY = FIRST_STAT_DELAY + 9
TEAM_SUMMARY_DELAY = FIRST_STAT_DELAY - 2
COACH_STATS_DELAY = FIRST_STAT_DELAY - 1

TOTS_TEAM_SOURCES = [
    {
        "tab": TOTS_AB_TAB,
        "title": "SEASON AWARDS",
        "subtitle_prefix": "TEAM OF THE SEASON",
        "output": "tots_6aside.png",
        "group_label": "Team of the Season",
    },
    {
        "tab": TOTS_CD_TAB,
        "title": "SEASON AWARDS",
        "subtitle_prefix": "TEAM OF THE SEASON C/D",
        "output": "tots_6aside_cd.png",
        "group_label": "Team of the Season C/D",
    },
]

RANKING_CONFIGS = [
    {
        "team": "6A",
        "source": "pkfl",
        "url": "https://pkfl.cz/liga/s183/s2vse/s365",
        "league_label": "PKFL",
    },
    {
        "team": "6B",
        "source": "psmf",
        "url": "https://www.psmf.cz/souteze/2026-hanspaulska-liga-podzim/6-j/",
        "league_label": "6.J",
    },
    {
        "team": "6C",
        "source": "psmf",
        "url": "https://www.psmf.cz/souteze/2026-hanspaulska-liga-podzim/8-b/",
        "league_label": "8.B",
    },
    {
        "team": "6D",
        "source": "pkfl",
        "url": "https://pkfl.cz/liga/s183/s2vse/s39",
        "league_label": "PKFL",
    },
    {
        "team": "VETs",
        "source": "psmf",
        "url": "https://www.psmf.cz/souteze/2026-veteranska-liga-podzim/3-d/",
        "league_label": "3.D",
    },
]

COACH_STAT_CONFIGS = [
    {
        "title": "MATCHES COACHED",
        "source_title": "MATCHES COACHED",
        "caption_title": "Most Matches Coached",
        "value_suffix": "MATCHES COACHED",
        "ascending": False,
    },
    {
        "title": "MATCHES WON",
        "source_title": "MATCHES WON",
        "caption_title": "Most Matches Won",
        "value_suffix": "MATCHES WON",
        "ascending": False,
    },
    {
        "title": "POINTS PER GAME",
        "source_title": "POINTS PER GAME",
        "caption_title": "Best Points Per Game",
        "value_suffix": "POINTS PER GAME",
        "ascending": False,
    },
]

chrome_options = Options()

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/121.0.0.0 Safari/537.36"
)

chrome_options.add_argument(f"user-agent={USER_AGENT}")
chrome_options.add_argument("--headless=new")
chrome_options.add_argument("--no-sandbox")
chrome_options.add_argument("--disable-dev-shm-usage")
chrome_options.add_argument("--disable-blink-features=AutomationControlled")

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

def find_league_logo_file(logo_files, logo_label):
    target = _norm(logo_label)

    for f in logo_files:
        stem = os.path.splitext(f["name"])[0]

        if _norm(stem) == target:
            return f

    for f in logo_files:
        stem = os.path.splitext(f["name"])[0]

        if target in _norm(stem):
            return f

    return None


def load_league_logo(drive, logo_files, league_label):
    logo_file = find_league_logo_file(logo_files, league_label)

    if not logo_file:
        print(f"  Warning: no league logo found for '{league_label}'")
        return None

    try:
        raw = download_file_bytes(drive, logo_file["id"])
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
        img.load()
        return img.convert("RGBA")
    except Exception as e:
        print(f"  Warning: could not load league logo '{logo_file['name']}': {e}")
        return None


def paste_logo_inside_box(base, logo, box):
    if logo is None:
        return

    x1, y1, x2, y2 = box
    box_w = x2 - x1
    box_h = y2 - y1

    max_w = int(box_w * 0.18)
    max_h = int(box_h * 0.30)

    logo = logo.copy()
    logo.thumbnail((max_w, max_h), Image.LANCZOS)

    cx = x2 - int(box_w * 0.115)
    cy = y1 + int(box_h * 0.245)

    px = int(cx - logo.width / 2)
    py = int(cy - logo.height / 2)

    base.alpha_composite(logo, (px, py))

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

            if row_tokens == target_tokens:
                candidates.append(row)

        if len(candidates) == 1:
            return candidates[0][nat_idx].strip() or None

        if len(candidates) > 1:
            raise RuntimeError(
                f"Multiple exact-token Personal Info nationality matches for '{player_name}'."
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

            if row_tokens == target_tokens:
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

def find_exact_flag_file(drive, parent_folder_id, nationality):
    files = list_children(drive, parent_folder_id, only_files=True)
    target = normalize_fuzzy(nationality)

    for f in files:
        stem = normalize_fuzzy(strip_extension(f["name"]))
        if stem == target:
            return f

    raise RuntimeError(f'No exact flag file found for nationality "{nationality}"')

def get_player_flag_image(client, drive, player_name):
    nationality = get_nationality_for_player(client, player_name)

    if not nationality:
        raise RuntimeError(f"Could not find nationality for player '{player_name}' in sheet")

    cache_key = normalize_fuzzy(nationality)

    if cache_key in _FLAG_IMAGE_CACHE:
        return _FLAG_IMAGE_CACHE[cache_key].copy()

    flag_file = find_exact_flag_file(drive, FLAGS_FOLDER_ID, nationality)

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

def get_player_photo(drive, player_name, preferred_stems=("motm", "bday", "front")):
    player_folders = list_children(drive, PLAYER_PHOTOS_ROOT_FOLDER_ID, only_folders=True)
    folder_id = find_player_folder_id(player_folders, player_name)

    if not folder_id:
        raise RuntimeError(f"No photo folder found for player: {player_name}")

    files = list_folder_files(drive, folder_id)

    preferred = []

    for stem in preferred_stems:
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

def fit_font_width(draw, text, max_w, start_size, min_size=16, stroke_width=0):
    text = str(text)

    for size in range(start_size, min_size - 1, -2):
        font = load_font(size)
        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
        tw = bbox[2] - bbox[0]

        if tw <= max_w:
            return font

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

    if today == last_match + timedelta(days=TOTS_DELAY):
        return {
            "kind": "team_of_the_season",
            "title": "TEAM OF THE SEASON",
            "source_title": "TEAM OF THE SEASON",
            "caption_title": "Team of the Season",
            "delay": TOTS_DELAY,
        }

    if today == last_match + timedelta(days=TEAM_SUMMARY_DELAY):
        return {
            "kind": "team_summary",
            "title": "SEASON SUMMARY",
            "source_title": "SEASON SUMMARY",
            "caption_title": "Season Summary",
            "delay": TEAM_SUMMARY_DELAY,
        }

    if today == last_match + timedelta(days=COACH_STATS_DELAY):
        return {
            "kind": "coach_stats",
            "title": "COACH STATS",
            "source_title": "COACH STATS",
            "caption_title": "Coach Stats",
            "delay": COACH_STATS_DELAY,
        }
    
    return None

# ============================================================
# TEAM OF THE SEASON DATA
# ============================================================

def tots_period_from_date(dt):
    if dt.month >= 7:
        return "Fall", dt.year
    return "Spring", dt.year


def parse_tots_timestamp(value):
    s = str(value or "").strip()
    if not s:
        return None

    formats = [
        "%m/%d/%Y %H:%M:%S",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue

    return None


def normalize_tots_position(value):
    p = normalize_fuzzy(value)

    if p in ("goalkeeper", "keeper", "gk", "goalie"):
        return "GK"

    if p in ("defender", "defence", "defense", "def", "back"):
        return "DEF"

    if p in ("midfielder", "midfield", "mid", "middle"):
        return "MID"

    if p in ("striker", "forward", "fw", "attacker", "attack"):
        return "FW"

    return str(value or "").strip().upper()


def tots_position_sort_key(pos):
    return {
        "FW": 1,
        "MID": 2,
        "DEF": 3,
        "GK": 4,
    }.get(pos, 99)


def load_tots_rows_from_tab(client, tab_name, season_info):
    ss = with_retry(client.open_by_key, TOTS_SS_ID)
    ws = with_retry(ss.worksheet, tab_name)
    values = with_retry(ws.get_all_values)

    if len(values) < 2:
        raise RuntimeError(f'Team of Season tab "{tab_name}" has no data rows.')

    target_period = (season_info["season"], season_info["year"])
    matching_rows = []

    for row in values[1:]:
        if not row:
            continue

        ts = parse_tots_timestamp(row[0] if len(row) > 0 else "")

        if not ts:
            continue

        row_period = tots_period_from_date(ts)

        if row_period == target_period:
            matching_rows.append((ts, row))

    if not matching_rows:
        raise RuntimeError(
            f'No Team of Season row in tab "{tab_name}" matching period '
            f'{season_info["label"]}.'
        )

    matching_rows.sort(key=lambda x: x[0], reverse=True)
    selected_ts, selected_row = matching_rows[0]

    by_position = {}

    # Timestamp | Player 1 | Position | Player 2 | Position | ...
    for c in range(1, len(selected_row), 2):
        player = str(selected_row[c] if c < len(selected_row) else "").strip()
        position = str(selected_row[c + 1] if c + 1 < len(selected_row) else "").strip()

        if not player or not position:
            continue

        pos_key = normalize_tots_position(position)

        if pos_key not in by_position:
            by_position[pos_key] = []

        by_position[pos_key].append(player)

    rows = []

    for pos_key in sorted(by_position.keys(), key=tots_position_sort_key):
        rows.append({
            "position": pos_key,
            "players": by_position[pos_key],
        })

    if not rows:
        raise RuntimeError(f'No player/position pairs found in selected row of tab "{tab_name}".')

    print(
        f'Loaded Team of Season tab "{tab_name}" for '
        f'{season_info["label"]} from timestamp {selected_ts}.'
    )

    return rows

def load_tots_awards_from_tab(client, season_info):
    ss = with_retry(client.open_by_key, TOTS_SS_ID)
    ws = with_retry(ss.worksheet, TOTS_AWARDS_TAB)
    values = with_retry(ws.get_all_values)

    if len(values) < 2:
        raise RuntimeError(f'Team of Season awards tab "{TOTS_AWARDS_TAB}" has no data rows.')

    headers = values[0]
    target_period = (season_info["season"], season_info["year"])

    matching_rows = []

    for row in values[1:]:
        if not row:
            continue

        ts = parse_tots_timestamp(row[0] if len(row) > 0 else "")

        if not ts:
            continue

        row_period = tots_period_from_date(ts)

        if row_period == target_period:
            matching_rows.append((ts, row))

    if not matching_rows:
        raise RuntimeError(
            f'No Season Awards row in tab "{TOTS_AWARDS_TAB}" matching period '
            f'{season_info["label"]}.'
        )

    matching_rows.sort(key=lambda x: x[0], reverse=True)
    selected_ts, selected_row = matching_rows[0]

    awards = []

    for c in range(1, len(headers)):
        award_title = str(headers[c] or "").strip()
        player_name = str(selected_row[c] if c < len(selected_row) else "").strip()

        if not award_title or not player_name:
            continue

        awards.append({
            "award": award_title,
            "player": player_name,
        })

    if not awards:
        raise RuntimeError(f'No awards found in selected row of tab "{TOTS_AWARDS_TAB}".')

    print(
        f'Loaded Season Awards for {season_info["label"]} '
        f'from timestamp {selected_ts}.'
    )

    return awards


def safe_award_filename(value):
    return re.sub(r"[^A-Za-z0-9]+", "_", str(value or "").strip()).strip("_")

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

def draw_center_fixed_y(draw, text, center_x, center_y, font, fill=WHITE, stroke_width=0, stroke_fill=BLACK):
    text = str(text)

    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
    tw = bbox[2] - bbox[0]

    try:
        ascent, descent = font.getmetrics()
        font_h = ascent + descent
    except Exception:
        font_h = bbox[3] - bbox[1]

    x = center_x - tw / 2 - bbox[0]
    y = center_y - font_h / 2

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
# TEAM SUMMARY / SEASON STANDINGS
# ============================================================

def clean_text(text):
    if not text:
        return ""

    cleaned = str(text).replace("\xa0", " ").replace("\n", " ").replace("\r", "")
    return re.sub(r"\s+", " ", cleaned).strip()


def is_galaksia_team_name(name):
    n = _norm(name)
    return "galaksia" in n or "gp23" in n


def parse_int(value):
    s = str(value or "").strip()

    try:
        return int(float(s.replace(",", ".")))
    except Exception:
        return 0


def parse_score(score):
    s = str(score or "").strip()

    m = re.search(r"(-?\d+)\s*[:\-]\s*(-?\d+)", s)

    if not m:
        return 0, 0

    return int(m.group(1)), int(m.group(2))


def score_diff(score):
    gf, ga = parse_score(score)
    return str(gf - ga)


def scrape_psmf_ranking_table(driver, url):
    ranking_rows = []

    try:
        print(f"[{time.strftime('%H:%M:%S')}] Scraping PSMF ranking: {url}")

        driver.get(url)

        wait = WebDriverWait(driver, 60)
        wait.until(EC.presence_of_element_located((By.CLASS_NAME, "component__inside")))

        time.sleep(2)

        tables_box = driver.find_element(By.CSS_SELECTOR, "div.ci-tables")

        vysledna_btn = None
        actions = tables_box.find_elements(By.CSS_SELECTOR, "a.tables-action")

        for btn in actions:
            title = clean_text(btn.text or btn.get_attribute("title"))

            if "výsledná" in title.lower():
                vysledna_btn = btn
                break

        if vysledna_btn:
            if "is-active" not in (vysledna_btn.get_attribute("class") or ""):
                driver.execute_script("arguments[0].scrollIntoView(true);", vysledna_btn)
                time.sleep(0.5)

                try:
                    vysledna_btn.click()
                except Exception:
                    driver.execute_script("arguments[0].click();", vysledna_btn)

                time.sleep(1.5)

        table = tables_box.find_element(By.CSS_SELECTOR, "table.tables-table")
        rows = table.find_elements(By.CSS_SELECTOR, "tbody tr")

        for row in rows:
            tds = row.find_elements(By.TAG_NAME, "td")

            if len(tds) < 8:
                continue

            position = clean_text(tds[0].get_attribute("textContent")).rstrip(".")
            team = clean_text(tds[1].get_attribute("textContent"))
            matches_played = clean_text(tds[2].get_attribute("textContent"))
            wins = clean_text(tds[3].get_attribute("textContent"))
            draws = clean_text(tds[4].get_attribute("textContent"))
            losses = clean_text(tds[5].get_attribute("textContent"))
            score = clean_text(tds[6].get_attribute("textContent"))
            points = clean_text(tds[7].get_attribute("textContent"))

            ranking_rows.append({
                "Position": parse_int(position),
                "Team": team,
                "Matches Played": parse_int(matches_played),
                "Wins": parse_int(wins),
                "Draws": parse_int(draws),
                "Losses": parse_int(losses),
                "Score": score,
                "Diff": score_diff(score),
                "Points": parse_int(points),
            })

    except Exception as e:
        print(f"  Warning: Could not extract PSMF ranking from {url} ({e})")

    return pd.DataFrame(ranking_rows)


def extract_pkfl_league_label(driver):
    try:
        league_titles = driver.find_elements(By.CSS_SELECTOR, "span.league-title")

        for title in league_titles:
            title_text = clean_text(title.get_attribute("textContent"))

            if "ligy" not in title_text.lower():
                continue

            parent = title.find_element(By.XPATH, "./parent::*")
            dropdowns = parent.find_elements(By.CSS_SELECTOR, "div.filter-dropdown")

            for dd in dropdowns:
                try:
                    strong = dd.find_element(By.CSS_SELECTOR, "button.dropbtn strong")
                    label = clean_text(strong.get_attribute("textContent"))

                    options = dd.find_elements(By.CSS_SELECTOR, "div.dropdown-content a")
                    option_texts = [
                        clean_text(a.get_attribute("textContent"))
                        for a in options
                    ]

                    if not any(re.search(r"\bliga\b", opt, re.I) for opt in option_texts):
                        continue

                    label = re.sub(r"\s*liga\s*$", "", label, flags=re.I).strip()

                    if label:
                        return label.upper()

                except Exception:
                    continue

    except Exception:
        pass

    return ""


def scrape_pkfl_ranking_table(driver, url):
    ranking_rows = []
    league_label = ""

    try:
        print(f"[{time.strftime('%H:%M:%S')}] Scraping PKFL ranking: {url}")

        driver.get(url)

        wait = WebDriverWait(driver, 30)
        wait.until(EC.presence_of_element_located((By.ID, "grounds")))

        time.sleep(1)

        league_label = extract_pkfl_league_label(driver)

        table = driver.find_element(By.ID, "grounds")
        rows = table.find_elements(By.CSS_SELECTOR, "tbody tr")

        for row in rows:
            tds = row.find_elements(By.TAG_NAME, "td")

            if len(tds) < 7:
                continue

            position = clean_text(tds[0].get_attribute("textContent")).rstrip(".")

            team_spans = tds[1].find_elements(By.TAG_NAME, "span")

            if team_spans:
                span_texts = [
                    clean_text(s.get_attribute("textContent"))
                    for s in team_spans
                    if clean_text(s.get_attribute("textContent"))
                ]

                team = max(span_texts, key=len) if span_texts else clean_text(tds[1].get_attribute("textContent"))
            else:
                team = clean_text(tds[1].get_attribute("textContent"))

            matches_played = clean_text(tds[2].get_attribute("textContent"))
            vrp_text = clean_text(tds[3].get_attribute("textContent"))

            wins = ""
            draws = ""
            losses = ""

            if "/" in vrp_text:
                parts = vrp_text.split("/")

                if len(parts) == 3:
                    wins = parts[0].strip()
                    draws = parts[1].strip()
                    losses = parts[2].strip()

            score = clean_text(tds[4].get_attribute("textContent"))
            points = clean_text(tds[6].get_attribute("textContent"))

            ranking_rows.append({
                "Position": parse_int(position),
                "Team": team,
                "Matches Played": parse_int(matches_played),
                "Wins": parse_int(wins),
                "Draws": parse_int(draws),
                "Losses": parse_int(losses),
                "Score": score,
                "Diff": score_diff(score),
                "Points": parse_int(points),
            })

    except Exception as e:
        print(f"  Warning: Could not extract PKFL ranking from {url} ({e})")

    return pd.DataFrame(ranking_rows), league_label


def get_galaksia_row(df):
    if df is None or df.empty:
        return None

    for _, row in df.iterrows():
        if is_galaksia_team_name(row.get("Team", "")):
            return row

    return None


def collect_team_summary_stats():
    totals = {
        "matches": 0,
        "wins": 0,
        "draws": 0,
        "losses": 0,
        "goals_scored": 0,
        "goals_conceded": 0,
    }

    print(f"[{time.strftime('%H:%M:%S')}] Initializing Chrome...")

    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=chrome_options,
    )

    try:
        for cfg in RANKING_CONFIGS:
            print("\n" + "=" * 50)
            print(f"Processing {cfg['team']}")

            if cfg["source"] == "pkfl":
                df, _ = scrape_pkfl_ranking_table(driver, cfg["url"])
            elif cfg["source"] == "psmf":
                df = scrape_psmf_ranking_table(driver, cfg["url"])
            else:
                print(f"  Unknown source: {cfg['source']}")
                continue

            if df.empty:
                print(f"  No ranking data found for {cfg['team']}")
                continue

            row = get_galaksia_row(df)

            if row is None:
                print(f"  No Galaksia row found for {cfg['team']}")
                print("  Teams found:")
                for team_name in df["Team"].tolist():
                    print(f"    - {team_name}")
                continue

            gf, ga = parse_score(row.get("Score", ""))

            matches = parse_int(row.get("Matches Played", 0))
            wins = parse_int(row.get("Wins", 0))
            draws = parse_int(row.get("Draws", 0))
            losses = parse_int(row.get("Losses", 0))

            totals["matches"] += matches
            totals["wins"] += wins
            totals["draws"] += draws
            totals["losses"] += losses
            totals["goals_scored"] += gf
            totals["goals_conceded"] += ga

            print(
                f"  {cfg['team']}: "
                f"M={matches}, W={wins}, D={draws}, L={losses}, GF={gf}, GA={ga}"
            )

    finally:
        driver.quit()
        print(f"[{time.strftime('%H:%M:%S')}] Chrome closed.")

    return totals


def format_rate(value):
    try:
        value = float(value)
    except Exception:
        return "0"

    return f"{value:.2f}".rstrip("0").rstrip(".")


def find_column(headers, candidates, required=True):
    headers_norm = [_norm(h) for h in headers]
    candidates_norm = [_norm(c) for c in candidates]

    for candidate in candidates_norm:
        for idx, header in enumerate(headers_norm):
            if header == candidate:
                return idx

    if required:
        raise RuntimeError(
            f"Missing expected column. Tried {candidates}. Headers found: {headers}"
        )

    return None


def find_player_stats_header_row(values):
    for idx, row in enumerate(values[:25]):
        row_norm = [_norm(c) for c in row]

        has_name = any(x in row_norm for x in ("name", "player", "playername"))
        has_stats = any(
            x in row_norm
            for x in (
                "matches",
                "matchesplayed",
                "apps",
                "appearances",
                "cleansheets",
                "yellowcards",
                "redcards",
            )
        )

        if has_name and has_stats:
            return idx, row

    raise RuntimeError("Could not find player stats header row.")


def collect_player_summary_stats(client, season_info):
    season_label = season_info["label"]

    tabs = [
        season_label,
        f"VETs {season_label}",
    ]

    player_keys = set()

    totals = {
        "clean_sheets": 0,
        "yellow_cards": 0,
        "red_cards": 0,
    }

    for tab_name in tabs:
        print(f"Reading player stats tab: {tab_name}")

        ws = with_retry(client.open_by_key(STATS_SS_ID).worksheet, tab_name)
        values = with_retry(ws.get_all_values)

        if not values:
            print(f"  Empty tab: {tab_name}")
            continue

        header_idx, headers = find_player_stats_header_row(values)

        name_idx = find_column(
            headers,
            ["Name", "Player", "Player Name"],
        )

        matches_idx = find_column(
            headers,
            ["Matches", "Matches Played", "Apps", "Appearances", "MP"],
            required=False,
        )

        clean_sheets_idx = find_column(
            headers,
            ["Clean Sheets", "Clean Sheet", "CS"],
            required=False,
        )

        yellow_idx = find_column(
            headers,
            ["Yellow Cards", "Yellow Card", "Yellows", "YC"],
            required=False,
        )

        red_idx = find_column(
            headers,
            ["Red Cards", "Red Card", "Reds", "RC"],
            required=False,
        )

        for row in values[header_idx + 1:]:
            if len(row) <= name_idx:
                continue

            player_name = str(row[name_idx] or "").strip()

            if not player_name:
                continue

            matches = 0

            if matches_idx is not None and len(row) > matches_idx:
                matches = parse_int(row[matches_idx])

            if matches_idx is None or matches > 0:
                player_keys.add(_norm(player_name))

            if clean_sheets_idx is not None and len(row) > clean_sheets_idx:
                totals["clean_sheets"] += parse_int(row[clean_sheets_idx])

            if yellow_idx is not None and len(row) > yellow_idx:
                totals["yellow_cards"] += parse_int(row[yellow_idx])

            if red_idx is not None and len(row) > red_idx:
                totals["red_cards"] += parse_int(row[red_idx])

    totals["players_used"] = len(player_keys)

    return totals


def build_second_summary_items(client, season_info, team_totals):
    player_totals = collect_player_summary_stats(client, season_info)

    matches = team_totals["matches"]

    if matches:
        goals_per_match = team_totals["goals_scored"] / matches
        goals_allowed_per_match = team_totals["goals_conceded"] / matches
    else:
        goals_per_match = 0
        goals_allowed_per_match = 0

    return [
        (format_rate(goals_per_match), "GOALS / MATCH"),
        (format_rate(goals_allowed_per_match), "GOALS ALLOWED / MATCH"),
        (player_totals["clean_sheets"], "CLEAN SHEETS"),
        (player_totals["players_used"], "PLAYERS USED"),
        (player_totals["yellow_cards"], "YELLOW CARDS"),
        (player_totals["red_cards"], "RED CARDS"),
    ]


def ordinal_upper(n):
    try:
        n = int(float(n))
    except Exception:
        return str(n).upper()

    if 10 <= n % 100 <= 20:
        suffix = "TH"
    else:
        suffix = {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH")

    return f"{n}{suffix}"


def team_display_name(team):
    team = str(team)

    return {
        "6A": "GP23 A TEAM",
        "6B": "GP23 B TEAM",
        "6C": "GP23 C TEAM",
        "6D": "GP23 D TEAM",
        "VETs": "GP23 VETERANS",
    }.get(team, team.upper())


def league_logo_label(cfg):
    return str(cfg.get("logo_label") or cfg.get("source") or "").strip().upper()

def format_standings_league_label(cfg, pkfl_division_label=""):
    team = cfg.get("team", "")
    source = cfg.get("source", "")
    division = str(cfg.get("league_label", "")).strip().upper()

    if source == "pkfl":
        pkfl_division_label = str(pkfl_division_label or "").strip().upper()

        if pkfl_division_label:
            return f"PKFL {pkfl_division_label}"

        return "PKFL"

    if source == "psmf":
        if str(team).lower() == "vets":
            return f"VETERÁNSKÁ LIGA {division}"

        return f"HANSPAULSKÁ LIGA {division}"

    return division


def collect_season_standings_items():
    items = []

    print(f"[{time.strftime('%H:%M:%S')}] Initializing Chrome for standings...")

    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=chrome_options,
    )

    try:
        for cfg in RANKING_CONFIGS:
            print("\n" + "=" * 50)
            print(f"Processing standings {cfg['team']}")

            pkfl_division_label = ""

            if cfg["source"] == "pkfl":
                df, pkfl_division_label = scrape_pkfl_ranking_table(driver, cfg["url"])
            elif cfg["source"] == "psmf":
                df = scrape_psmf_ranking_table(driver, cfg["url"])
            else:
                continue

            if df.empty:
                print(f"  No ranking data found for {cfg['team']}")
                continue

            row = get_galaksia_row(df)

            if row is None:
                print(f"  No Galaksia row found for {cfg['team']}")
                continue

            position = parse_int(row.get("Position", 0))
            wins = parse_int(row.get("Wins", 0))
            draws = parse_int(row.get("Draws", 0))
            losses = parse_int(row.get("Losses", 0))
            points = parse_int(row.get("Points", 0))

            item = {
                "team": cfg["team"],
                "team_display": team_display_name(cfg["team"]),
                "league_label": format_standings_league_label(cfg, pkfl_division_label),
                "logo_label": league_logo_label(cfg),
                "position": position,
                "position_text": f"{ordinal_upper(position)} IN LEAGUE",
                "record": f"{wins}-{draws}-{losses}",
                "points": points,
            }

            items.append(item)

            print(
                f"  {cfg['team']}: "
                f"{item['position_text']}, "
                f"{item['record']}, "
                f"{points} PTS"
            )

    finally:
        driver.quit()
        print(f"[{time.strftime('%H:%M:%S')}] Chrome closed.")

    return items


def standing_rank_colors(position):
    try:
        position = int(position)
    except Exception:
        position = 0

    if position == 1:
        return {
            "fill": (176, 130, 38, 215),
            "outline": (255, 205, 85, 255),
            "glow": (255, 190, 60, 95),
        }

    if position == 2:
        return {
            "fill": (150, 160, 165, 215),
            "outline": (230, 235, 240, 255),
            "glow": (220, 230, 240, 80),
        }

    if position == 3:
        return {
            "fill": (150, 92, 42, 215),
            "outline": (235, 155, 75, 255),
            "glow": (230, 130, 60, 85),
        }

    return {
        "fill": (40, 130, 75, 205),
        "outline": (85, 210, 120, 255),
        "glow": (60, 205, 95, 60),
    }


def draw_rank_banner(canvas, draw, box, text, position):
    x1, y1, x2, y2 = box
    box_w = x2 - x1
    box_h = y2 - y1

    colors = standing_rank_colors(position)

    banner_w = int(box_w * 0.74)
    banner_h = int(box_h * 0.22)

    cx = int((x1 + x2) / 2)
    cy = int(y1 + box_h * 0.56)

    bx1 = int(cx - banner_w / 2)
    by1 = int(cy - banner_h / 2)
    bx2 = int(cx + banner_w / 2)
    by2 = int(cy + banner_h / 2)

    tail_w = int(banner_w * 0.13)
    notch = int(banner_h * 0.35)

    glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)

    gd.rectangle(
        (bx1, by1, bx2, by2),
        fill=colors["glow"],
    )

    glow = glow.filter(ImageFilter.GaussianBlur(int(box_h * 0.055)))
    canvas.alpha_composite(glow)

    left_poly = [
        (bx1, by1),
        (bx1 - tail_w, by1),
        (bx1 - tail_w + notch, cy),
        (bx1 - tail_w, by2),
        (bx1, by2),
    ]

    right_poly = [
        (bx2, by1),
        (bx2 + tail_w, by1),
        (bx2 + tail_w - notch, cy),
        (bx2 + tail_w, by2),
        (bx2, by2),
    ]

    draw.polygon(left_poly, fill=colors["fill"], outline=colors["outline"])
    draw.polygon(right_poly, fill=colors["fill"], outline=colors["outline"])
    draw.rectangle((bx1, by1, bx2, by2), fill=colors["fill"], outline=colors["outline"], width=2)

    font = fit_font_box(
        draw,
        text,
        int(banner_w * 0.92),
        int(banner_h * 0.86),
        start_size=int(box_h * 0.175),
        min_size=12,
        stroke_width=2,
    )

    draw_center_in_box(
        draw,
        text,
        (bx1, by1, bx2, by2),
        font,
        fill=WHITE,
        stroke_width=2,
        stroke_fill=BLACK,
    )


def draw_standings_box(canvas, draw, box, item):
    x1, y1, x2, y2 = box
    box_w = x2 - x1
    box_h = y2 - y1

    team_text = item["team_display"].upper()
    league_text = item["league_label"].upper()
    pos_text = item["position_text"].upper()
    record_text = f'{item["record"]}   {item["points"]} PTS'

    has_logo = item.get("league_logo") is not None

    right_text_pad = 0.25 if has_logo else 0.07
    
    team_box = (
        x1 + int(box_w * 0.07),
        y1 + int(box_h * 0.08),
        x2 - int(box_w * right_text_pad),
        y1 + int(box_h * 0.27),
    )
    
    league_box = (
        x1 + int(box_w * 0.07),
        y1 + int(box_h * 0.27),
        x2 - int(box_w * right_text_pad),
        y1 + int(box_h * 0.42),
    )

    record_box = (
        x1 + int(box_w * 0.07),
        y1 + int(box_h * 0.710),
        x2 - int(box_w * 0.07),
        y2 - int(box_h * 0.08),
    )

    team_font = fit_font_box(
        draw,
        team_text,
        team_box[2] - team_box[0],
        team_box[3] - team_box[1],
        start_size=int(box_h * 0.20),
        min_size=14,
        stroke_width=2,
    )

    league_font = fit_font_box(
        draw,
        league_text,
        league_box[2] - league_box[0],
        league_box[3] - league_box[1],
        start_size=int(box_h * 0.135),
        min_size=10,
        stroke_width=1,
    )

    record_font = fit_font_box(
        draw,
        record_text,
        record_box[2] - record_box[0],
        record_box[3] - record_box[1],
        start_size=int(box_h * 0.175),
        min_size=12,
        stroke_width=2,
    )

    draw.text(
        (team_box[0], team_box[1]),
        team_text,
        font=team_font,
        fill=WHITE,
        stroke_width=2,
        stroke_fill=BLACK,
    )

    draw.text(
        (league_box[0], league_box[1]),
        league_text,
        font=league_font,
        fill=(120, 230, 150, 255),
        stroke_width=1,
        stroke_fill=BLACK,
    )
    
    paste_logo_inside_box(
        canvas,
        item.get("league_logo"),
        box,
    )
    
    draw_rank_banner(
        canvas,
        draw,
        box,
        pos_text,
        item["position"],
    )

    draw_center_in_box(
        draw,
        record_text,
        record_box,
        record_font,
        fill=WHITE,
        stroke_width=2,
        stroke_fill=BLACK,
    )


def draw_season_header(draw, W, H, title_text, season_label):
    title_box = (
        int(W * 0.045),
        int(H * 0.045),
        int(W * 0.955),
        int(H * 0.160),
    )

    subtitle_box = (
        int(W * 0.080),
        int(H * 0.165),
        int(W * 0.920),
        int(H * 0.245),
    )

    subtitle_text = str(season_label).upper()

    title_font = fit_font_box(
        draw,
        title_text,
        title_box[2] - title_box[0],
        title_box[3] - title_box[1],
        int(H * 0.115),
        min_size=32,
        stroke_width=3,
    )

    subtitle_font = fit_font_box(
        draw,
        subtitle_text,
        subtitle_box[2] - subtitle_box[0],
        subtitle_box[3] - subtitle_box[1],
        int(H * 0.075),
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


def draw_summary_box(canvas, draw, box, value, label, offset_x=0, offset_y=0, glow_color=None):
    x1, y1, x2, y2 = box
    box_w = x2 - x1
    box_h = y2 - y1

    value_text = str(value)
    label_text = str(label).upper()

    if glow_color:
        glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)

        cx = int((x1 + x2) / 2 + offset_x)
        cy = int((y1 + y2) / 2 + offset_y)

        rx = int(box_w * 0.38)
        ry = int(box_h * 0.32)

        r, g, b = glow_color

        gd.ellipse(
            (cx - rx, cy - ry, cx + rx, cy + ry),
            fill=(r, g, b, 80),
        )

        glow = glow.filter(ImageFilter.GaussianBlur(int(box_h * 0.18)))
        canvas.alpha_composite(glow)

    value_font = fit_font_box(
        draw,
        value_text,
        int(box_w * 0.86),
        int(box_h * 0.56),
        start_size=int(box_h * 0.72),
        min_size=24,
        stroke_width=3,
    )

    label_font = fit_font_box(
        draw,
        label_text,
        int(box_w * 0.86),
        int(box_h * 0.30),
        start_size=int(box_h * 0.30),
        min_size=12,
        stroke_width=2,
    )

    value_bbox = draw.textbbox((0, 0), value_text, font=value_font, stroke_width=3)
    label_bbox = draw.textbbox((0, 0), label_text, font=label_font, stroke_width=2)

    value_w = value_bbox[2] - value_bbox[0]
    value_h = value_bbox[3] - value_bbox[1]

    label_w = label_bbox[2] - label_bbox[0]
    label_h = label_bbox[3] - label_bbox[1]

    gap = int(box_h * 0.04)

    total_h = value_h + gap + label_h
    group_top = y1 + (box_h - total_h) / 2

    value_x = x1 + box_w / 2 - value_w / 2 - value_bbox[0] + offset_x
    value_y = group_top - value_bbox[1] + offset_y

    label_x = x1 + box_w / 2 - label_w / 2 - label_bbox[0] + offset_x
    label_y = group_top + value_h + gap - label_bbox[1] + offset_y

    draw.text(
        (value_x, value_y),
        value_text,
        font=value_font,
        fill=WHITE,
        stroke_width=3,
        stroke_fill=BLACK,
    )

    draw.text(
        (label_x, label_y),
        label_text,
        font=label_font,
        fill=WHITE,
        stroke_width=2,
        stroke_fill=BLACK,
    )


def build_team_summary_image(background, totals, season_label, out_path):
    canvas = background.copy().convert("RGBA")
    W, H = canvas.size
    draw = ImageDraw.Draw(canvas)

    draw_season_header(
        draw=draw,
        W=W,
        H=H,
        title_text="SEASON SUMMARY",
        season_label=season_label,
    )

    boxes = [
        (int(W * 0.100), int(H * 0.305), int(W * 0.480), int(H * 0.455)),
        (int(W * 0.520), int(H * 0.305), int(W * 0.900), int(H * 0.455)),
        (int(W * 0.100), int(H * 0.480), int(W * 0.480), int(H * 0.630)),
        (int(W * 0.520), int(H * 0.480), int(W * 0.900), int(H * 0.630)),
        (int(W * 0.100), int(H * 0.655), int(W * 0.480), int(H * 0.805)),
        (int(W * 0.520), int(H * 0.655), int(W * 0.900), int(H * 0.805)),
    ]

    if isinstance(totals, list):
        items = totals
    else:
        items = [
            (totals["matches"], "MATCHES"),
            (totals["wins"], "WINS"),
            (totals["draws"], "DRAWS"),
            (totals["losses"], "LOSSES"),
            (totals["goals_scored"], "GOALS SCORED"),
            (totals["goals_conceded"], "GOALS CONCEDED"),
        ]

    offsets = [
        (0, -int(H * 0.010)),
        (int(W * 0.020), -int(H * 0.010)),
        (0, 0),
        (int(W * 0.020), 0),
        (0, int(H * 0.010)),
        (int(W * 0.020), int(H * 0.010)),
    ]

    for box, item, offset in zip(boxes, items, offsets):
        value, label = item
        offset_x, offset_y = offset
        glow_color = None

        if str(label).upper() == "YELLOW CARDS":
            glow_color = (255, 220, 0)
        elif str(label).upper() == "RED CARDS":
            glow_color = (255, 40, 40)

        draw_summary_box(
            canvas,
            draw,
            box,
            value,
            label,
            offset_x=offset_x,
            offset_y=offset_y,
            glow_color=glow_color,
        )

    canvas.convert("RGB").save(out_path, "PNG", quality=95)


def build_season_standings_image(background, standings_items, season_label, out_path, league_logos):
    canvas = background.copy().convert("RGBA")
    W, H = canvas.size
    draw = ImageDraw.Draw(canvas)

    draw_season_header(
        draw=draw,
        W=W,
        H=H,
        title_text="SEASON STANDINGS",
        season_label=season_label,
    )

    box_by_team = {
        "6A": (int(W * 0.080), int(H * 0.296), int(W * 0.483), int(H * 0.447)),
        "6B": (int(W * 0.527), int(H * 0.296), int(W * 0.930), int(H * 0.447)),
        "6C": (int(W * 0.080), int(H * 0.479), int(W * 0.483), int(H * 0.630)),
        "6D": (int(W * 0.527), int(H * 0.479), int(W * 0.930), int(H * 0.630)),
        "VETs": (int(W * 0.302), int(H * 0.665), int(W * 0.707), int(H * 0.816)),
    }

    by_team = {item["team"]: item for item in standings_items}

    for item in standings_items:
        item["league_logo"] = league_logos.get(item.get("logo_label"))

    for team in ("6A", "6B", "6C", "6D", "VETs"):
        if team not in by_team:
            continue

        draw_standings_box(
            canvas,
            draw,
            box_by_team[team],
            by_team[team],
        )

    canvas.convert("RGB").save(out_path, "PNG", quality=95)


def build_team_summary_caption(season_info):
    return (
        f"⚫⚪🟢 Galaksia Praha 23 — Season Summary\n"
        f"📊 6-a-side Season Summary — {season_info['label']}\n\n"
        f"A look back at the full 6-a-side season across our teams.\n\n"
        f"Matches, results, goals, discipline, and final standings — all part of the journey.\n\n"
        f"Win as One Team\n"
        f"⚫⚪🟢 Galaksia Praha 23\n\n"
        f"#GalaksiaPraha23 #GP23 #SixASide #Football #PragueFootball "
        f"#SeasonSummary #TeamStats #LeagueStandings #WinAsOneTeam"
    )


def generate_team_summary_manifest(client, drive, season_info):
    summary_background = load_drive_image(
        drive,
        TOP_STATS_ASSETS_FOLDER_ID,
        TEAM_SUMMARY_BACKGROUND_FILE_NAME,
    )

    standings_background = load_drive_image(
        drive,
        TOP_STATS_ASSETS_FOLDER_ID,
        TEAM_STANDINGS_BACKGROUND_FILE_NAME,
    )

    season_label = f"{season_info['label']} Season"

    totals = collect_team_summary_stats()

    print("\nTeam summary totals:")
    print(totals)

    out_1 = os.path.join(OUTPUT_DIR, "team_season_summary.png")
    out_2 = os.path.join(OUTPUT_DIR, "team_season_summary_2.png")
    out_3 = os.path.join(OUTPUT_DIR, "team_season_standings.png")

    build_team_summary_image(
        background=summary_background,
        totals=totals,
        season_label=season_label,
        out_path=out_1,
    )

    story_1 = make_story_version(out_1)

    second_items = build_second_summary_items(
        client=client,
        season_info=season_info,
        team_totals=totals,
    )

    build_team_summary_image(
        background=summary_background,
        totals=second_items,
        season_label=season_label,
        out_path=out_2,
    )

    story_2 = make_story_version(out_2)

    standings_items = collect_season_standings_items()

    logo_files = list_folder_files(drive, LOGOS_FOLDER_ID)

    needed_logo_labels = sorted({
        item.get("logo_label")
        for item in standings_items
        if item.get("logo_label")
    })
    
    league_logos = {
        label: load_league_logo(drive, logo_files, label)
        for label in needed_logo_labels
    }

    build_season_standings_image(
        background=standings_background,
        standings_items=standings_items,
        season_label=season_label,
        out_path=out_3,
        league_logos=league_logos,
    )

    story_3 = make_story_version(out_3)

    items = [
        {
            "rank": "",
            "player": "Season Standings",
            "value": "",
            "flag_emoji": "",
            "instagram": "",
            "group_label": "Season Summary",
            "path": out_3,
            "story_path": story_3,
        },
        {
            "rank": "",
            "player": "Season Summary",
            "value": "",
            "flag_emoji": "",
            "instagram": "",
            "group_label": "Season Summary",
            "path": out_1,
            "story_path": story_1,
        },
        {
            "rank": "",
            "player": "Season Summary",
            "value": "",
            "flag_emoji": "",
            "instagram": "",
            "group_label": "Season Summary",
            "path": out_2,
            "story_path": story_2,
        },
    ]

    return [
        {
            "group_key": "team_summary",
            "group_label": "Season Summary",
            "stat_title": "Season Summary",
            "source_title": "SEASON SUMMARY",
            "caption": build_team_summary_caption(season_info),
            "items": items,
        }
    ]

# ============================================================
# TEAM OF THE SEASON IMAGE GENERATION
# ============================================================

def tots_fade_bottom(img, fade_frac=0.18):
    img = img.convert("RGBA")
    w, h = img.size
    fade_h = int(h * fade_frac)

    if fade_h <= 0:
        return img

    start_y = h - fade_h

    original_alpha = img.split()[3]
    alpha = original_alpha.copy()

    apx = alpha.load()
    oapx = original_alpha.load()

    shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    spx = shade.load()

    for y in range(start_y, h):
        t = (y - start_y) / max(1, fade_h - 1)

        alpha_factor = 1 - (0.25 * t)
        shade_strength = int(22 * t)

        for x in range(w):
            base_alpha = oapx[x, y]

            if base_alpha <= 0:
                continue

            apx[x, y] = int(base_alpha * alpha_factor)
            spx[x, y] = (0, 0, 0, int(shade_strength * (base_alpha / 255)))

    img.putalpha(alpha)

    return Image.alpha_composite(img, shade)


def tots_add_shadow(img, offset_x=7, offset_y=7, blur_radius=10, opacity=115):
    img = img.convert("RGBA")
    alpha = img.split()[3]

    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    shadow_alpha = alpha.filter(ImageFilter.GaussianBlur(blur_radius))
    shadow_alpha = shadow_alpha.point(lambda p: int(p * (opacity / 255)))
    shadow.putalpha(shadow_alpha)

    pad = blur_radius * 2 + max(abs(offset_x), abs(offset_y))
    out = Image.new("RGBA", (img.width + pad * 2, img.height + pad * 2), (0, 0, 0, 0))

    sx = pad + offset_x
    sy = pad + offset_y
    ix = pad
    iy = pad

    out.alpha_composite(shadow, (sx, sy))
    out.alpha_composite(img, (ix, iy))

    return crop_to_content(out)


def get_tots_player_photo(drive, player_name):
    player_folders = list_children(drive, PLAYER_PHOTOS_ROOT_FOLDER_ID, only_folders=True)
    folder_id = find_player_folder_id(player_folders, player_name)

    if not folder_id:
        raise RuntimeError(f"No photo folder found for player: {player_name}")

    files = list_folder_files(drive, folder_id)

    preferred = []

    for stem in ("motm", "bday", "front"):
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

    # Keep only the upper 3/12 after background removal.
    photo = photo.crop((0, 0, w, int(h * 3 / 12)))
    photo = crop_to_content(photo)

    photo = tots_fade_bottom(photo, fade_frac=0.18)

    photo = tots_add_shadow(
        photo,
        offset_x=7,
        offset_y=7,
        blur_radius=10,
        opacity=115,
    )

    return photo


def tots_is_gk_row(row):
    pos = str(row.get("position", "")).strip().lower()
    return pos in ("gk", "goalkeeper", "keeper")


def tots_distribute_x_positions(w, count):
    if count <= 1:
        return [w * 0.50]

    if count == 2:
        return [w * 0.315, w * 0.685]

    if count == 3:
        return [w * 0.245, w * 0.500, w * 0.755]

    left = w * 0.155
    right = w * 0.845
    step = (right - left) / (count - 1)

    return [left + i * step for i in range(count)]


def tots_calculate_row_tops(h, rows):
    has_gk = bool(rows) and tots_is_gk_row(rows[-1])

    if has_gk:
        outfield = rows[:-1]
        n = len(outfield)

        if n == 0:
            return [h * 0.655]

        if n == 1:
            tops = [
                h * 0.335,
            ]
        elif n == 2:
            tops = [
                h * 0.175,
                h * 0.385,
            ]
        elif n == 3:
            tops = [
                h * 0.215,
                h * 0.395,
                h * 0.535,
            ]
        elif n == 4:
            tops = [
                h * 0.140,
                h * 0.300,
                h * 0.435,
                h * 0.535,
            ]
        else:
            start = h * 0.130
            end = h * 0.535
            step = (end - start) / (n - 1)
            tops = [start + i * step for i in range(n)]

        tops.append(h * 0.680)
        return tops

    if len(rows) == 1:
        return [h * 0.340]

    start = h * 0.150
    end = h * 0.620
    step = (end - start) / (len(rows) - 1)

    return [start + i * step for i in range(len(rows))]


def tots_resize_to_height(img, target_h):
    scale = target_h / img.height

    return img.resize(
        (
            max(1, int(img.width * scale)),
            max(1, int(img.height * scale)),
        ),
        Image.LANCZOS
    )


def tots_paste_flag(canvas, flag_img, center_x, y_top, max_w, max_h):
    flag = flag_img.copy().convert("RGBA")
    scale = min(max_w / flag.width, max_h / flag.height)

    flag = flag.resize(
        (
            max(1, int(flag.width * scale)),
            max(1, int(flag.height * scale)),
        ),
        Image.LANCZOS
    )

    x = int(center_x - flag.width / 2)
    y = int(y_top)

    canvas.alpha_composite(flag, (x, y))


def draw_tots_player_unit(canvas, draw, client, drive, player_name, center_x, photo_top_y, is_gk=False):
    W, H = canvas.size

    photo = get_tots_player_photo(drive, player_name)

    if is_gk:
        old_target_h = int(H * 0.115)
        target_h = int(H * 0.128)
    else:
        old_target_h = int(H * 0.105)
        target_h = int(H * 0.118)

    photo = tots_resize_to_height(photo, target_h)

    px = int(center_x - photo.width / 2)

    old_bottom_y = int(photo_top_y + old_target_h)
    py = int(old_bottom_y - photo.height)

    canvas.alpha_composite(photo, (px, py))

    name_text = player_name.upper()

    name_w = int(W * 0.255)
    name_h = int(H * 0.036)

    name_top = old_bottom_y + int(H * 0.006)

    name_box = (
        int(center_x - name_w / 2),
        int(name_top),
        int(center_x + name_w / 2),
        int(name_top + name_h),
    )

    flag_img = get_player_flag_image(client, drive, player_name)

    tots_paste_flag(
        canvas,
        flag_img,
        center_x=center_x,
        y_top=name_box[1] - int(H * 0.016),
        max_w=int(W * 0.070),
        max_h=int(H * 0.028),
    )

    name_font = fit_font_box(
        draw,
        name_text,
        name_w,
        name_h,
        start_size=int(H * 0.026),
        min_size=9,
        stroke_width=2,
    )

    draw_center_in_box(
        draw,
        name_text,
        name_box,
        name_font,
        fill=WHITE,
        stroke_width=2,
        stroke_fill=BLACK,
    )


def build_tots_image(client, drive, background, team_cfg, out_path):
    canvas = background.copy().convert("RGBA")
    W, H = canvas.size

    draw = ImageDraw.Draw(canvas)

    title = str(team_cfg.get("title", "")).strip().upper()
    subtitle = str(team_cfg.get("subtitle", "")).strip().upper()

    if title:
        title_font = fit_font_width(
            draw,
            title,
            int(W * 0.890),
            start_size=int(H * 0.085),
            min_size=30,
            stroke_width=3,
        )

        draw_center_fixed_y(
            draw,
            title,
            center_x=W * 0.500,
            center_y=H * 0.082,
            font=title_font,
            fill=WHITE,
            stroke_width=3,
            stroke_fill=BLACK,
        )

    if subtitle:
        subtitle_font = fit_font_width(
            draw,
            subtitle,
            int(W * 0.860),
            start_size=int(H * 0.045),
            min_size=18,
            stroke_width=2,
        )

        draw_center_fixed_y(
            draw,
            subtitle,
            center_x=W * 0.500,
            center_y=H * 0.145,
            font=subtitle_font,
            fill=(220, 220, 220, 255),
            stroke_width=2,
            stroke_fill=BLACK,
        )

    rows = team_cfg["rows"]
    row_tops = tots_calculate_row_tops(H, rows)

    for row, row_top in zip(rows, row_tops):
        players = row.get("players", [])
        x_positions = tots_distribute_x_positions(W, len(players))
        gk = tots_is_gk_row(row)

        for player_name, x in zip(players, x_positions):
            print(f"  rendering TOTS {player_name}")
            draw_tots_player_unit(
                canvas=canvas,
                draw=draw,
                client=client,
                drive=drive,
                player_name=player_name,
                center_x=x,
                photo_top_y=row_top,
                is_gk=gk,
            )

    canvas.convert("RGB").save(out_path, "PNG", quality=95)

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

        gap = max(1, int(main_size * 0.015))

        total_w = main_w + suffix_w + gap
        total_h = max(main_h, int(main_h * 0.16) + suffix_h)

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

# ============================================================
# COACH STATS IMAGE GENERATION
# ============================================================

def find_coach_folder_id(coach_folders, coach_name):
    target = _norm(coach_name)

    if not target:
        return None

    def base_norm(name):
        return _norm(re.sub(r"\s*\([^)]*\)\s*$", "", name))

    for f in coach_folders:
        if base_norm(f["name"]) == target:
            return f["id"]

    for f in coach_folders:
        if _norm(f["name"]) == target:
            return f["id"]

    for f in coach_folders:
        fb = base_norm(f["name"])

        if fb.startswith(target) or target.startswith(fb) or target in fb:
            return f["id"]

    return None


def get_coach_photo(
    drive,
    coach_name,
    preferred_stems=(
        "coach front",
        "coach right",
        "coach left",
        "coach",
        "motm",
        "bday",
        "front",
    ),
):
    coach_folders = list_children(
        drive,
        PLAYER_PHOTOS_ROOT_FOLDER_ID,
        only_folders=True,
    )

    folder_id = find_coach_folder_id(coach_folders, coach_name)

    if not folder_id:
        raise RuntimeError(f"No photo folder found for coach: {coach_name}")

    files = list_folder_files(drive, folder_id)

    preferred = []

    for stem in preferred_stems:
        matches = [
            f for f in files
            if _norm(strip_extension(f["name"])) == _norm(stem)
        ]

        if matches:
            preferred.extend(matches)
            break

    if not preferred:
        raise RuntimeError(f"No coach/motm/bday/front photo found for coach: {coach_name}")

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


def paste_coach_photo(canvas, photo):
    canvas_w, canvas_h = canvas.size

    ph = photo.copy()

    target_top_y = int(canvas_h * 0.205)
    target_h = int((canvas_h - target_top_y) * 1.15)

    scale = target_h / ph.height

    ph = ph.resize(
        (
            max(1, int(ph.width * scale)),
            max(1, int(ph.height * scale)),
        ),
        Image.LANCZOS,
    )

    x = int((canvas_w - ph.width) / 2 + canvas_w * 0.10)
    y = target_top_y

    canvas.alpha_composite(ph, (x, y))

    coach_bottom_canvas = y + ph.height
    bg_fade_h = int(ph.height * PLAYER_FADE_FRAC)
    bg_fade_top = coach_bottom_canvas - bg_fade_h

    if bg_fade_h > 1 and bg_fade_top < canvas_h:
        overlay = Image.new("RGBA", (canvas_w, bg_fade_h), (0, 0, 0, 0))
        opx = overlay.load()

        for yy in range(bg_fade_h):
            a = int(255 * (yy / (bg_fade_h - 1)))

            for xx in range(canvas_w):
                opx[xx, yy] = (0, 0, 0, a)

        canvas.alpha_composite(overlay, (0, bg_fade_top))


def parse_coach_entries(data, source_title, top_n=None, max_rank=None):
    r, c = find_stat_block(data, source_title)
    if r is None:
        return []

    out = []
    started = False

    def value_key(value):
        s = str(value or "").strip().replace(",", ".")
        cleaned = re.sub(r"[^\d.\-]", "", s)

        if cleaned not in ("", "-", ".", "-."):
            try:
                return ("num", round(float(cleaned), 6))
            except Exception:
                pass

        return ("text", _norm(s))

    for rr in range(r + 2, len(data)):
        row = data[rr]

        rank = str(row[c] if len(row) > c else "").strip()
        coach = str(row[c + 1] if len(row) > c + 1 else "").strip()
        value = str(row[c + 2] if len(row) > c + 2 else "").strip()

        if not rank and not coach and not value:
            if started:
                break
            continue

        try:
            int(float(rank))
        except Exception:
            if started:
                break
            continue

        if not coach or not value:
            if started:
                break
            continue

        started = True

        out.append({
            "rank": "",
            "coach": coach,
            "value": value,
            "_value_key": value_key(value),
        })

        if top_n is not None and len(out) >= top_n:
            break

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

    if max_rank is not None:
        filtered = []
        for item in out:
            try:
                rank_num = int(float(item["rank"]))
            except Exception:
                continue

            if rank_num <= max_rank:
                filtered.append(item)

        out = filtered

    for item in out:
        item.pop("_value_key", None)

    return out


def build_coach_stat_image(background, frame, coach_photo, entry, stat_cfg, season_label, out_path, flag_img=None):
    bg = background.copy().convert("RGBA")
    frame = frame.copy().convert("RGBA")

    if frame.size != bg.size:
        frame = frame.resize(bg.size, Image.LANCZOS)

    canvas = bg.copy()
    W, H = canvas.size
    draw = ImageDraw.Draw(canvas)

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

    name_box = (
        int(W * 0.465),
        int(H * 0.775),
        int(W * 0.965),
        int(H * 0.845),
    )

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

    title_text = "COACHING STATS TOPS"
    subtitle_text = f"GALAKSIA {season_label.upper()} COACHING RECORDS"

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

    paste_coach_photo(canvas, coach_photo)

    canvas.alpha_composite(frame, (0, 0))
    draw = ImageDraw.Draw(canvas)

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
            Image.LANCZOS,
        )

        alpha = flag.split()[3]
        alpha = alpha.point(lambda p: int(p * 0.9))
        flag.putalpha(alpha)

        fx = int(flag_box[0] + (box_w - flag.width) / 2)
        fy = int(flag_box[1] + (box_h - flag.height) / 2)

        canvas.alpha_composite(flag, (fx, fy))

    coach_text = entry["coach"].upper()

    name_font = fit_font_box(
        draw,
        coach_text,
        name_box[2] - name_box[0],
        name_box[3] - name_box[1],
        int(H * 0.056),
        min_size=20,
        stroke_width=3,
    )

    draw_center_in_box(
        draw,
        coach_text,
        name_box,
        name_font,
        fill=WHITE,
        stroke_width=3,
        stroke_fill=BLACK,
    )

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


def safe_coach_filename(value):
    return re.sub(r"[^A-Za-z0-9]+", "_", str(value or "").strip()).strip("_")


def build_coach_stats_caption(season_info, group_label, items):
    lines = []

    for item in items:
        flag = item.get("flag_emoji", "").strip()
        flag_prefix = f"{flag} " if flag else ""

        instagram = normalize_instagram_handle(item.get("instagram", ""))
        tag_suffix = f" @{instagram}" if instagram else ""

        rank = item.get("rank", "")
        coach = item.get("player", "")
        value = item.get("value", "")
        suffix = item.get("value_suffix", "")

        lines.append(
            f"{flag_prefix}#{rank} {coach} — {value} {suffix}{tag_suffix}".rstrip()
        )

    coaches_block = "\n".join(lines)

    caption = (
        f"⚫⚪🟢 Coaching Stats Tops — {group_label}\n"
        f"🏆 Coaches — {season_info['label']}\n\n"
        f"{coaches_block}\n\n"
        f"👏 Congratulations to everyone included in this coaching ranking.\n\n"
        f"Win as One Team\n"
        f"⚫⚪🟢 Galaksia Praha 23\n\n"
        f"#GalaksiaPraha23 #GP23 #SixASide #Football #PragueFootball "
        f"#CoachStats #Coaching #TeamStats #WinAsOneTeam"
    )

    return caption


def generate_coach_image_item(background, frame, client, drive, cfg, entry, season_label, prefix):
    safe_stat = safe_coach_filename(cfg["source_title"])
    safe_rank = safe_coach_filename(entry["rank"])
    safe_coach = safe_coach_filename(entry["coach"])

    out_path = os.path.join(
        OUTPUT_DIR,
        f"{prefix}_{safe_stat}_{safe_rank}_{safe_coach}.png"
    )

    coach_name = entry["coach"]

    coach_photo = get_coach_photo(drive, coach_name)

    nationality = get_nationality_for_player(client, coach_name)
    flag_img = get_player_flag_image(client, drive, coach_name)
    flag_emoji = get_caption_flag_emoji(client, nationality)
    instagram = get_instagram_for_player(client, coach_name)

    build_coach_stat_image(
        background=background,
        frame=frame,
        coach_photo=coach_photo,
        entry=entry,
        stat_cfg=cfg,
        season_label=season_label,
        out_path=out_path,
        flag_img=flag_img,
    )

    story_path = make_story_version(out_path)

    print(f"  saved {out_path}")

    return {
        "rank": entry["rank"],
        "player": coach_name,
        "value": entry["value"],
        "value_suffix": cfg["value_suffix"],
        "flag_emoji": flag_emoji,
        "instagram": instagram,
        "group_label": "Coach Stats",
        "path": out_path,
        "story_path": story_path,
    }


def make_coach_manifest_group(group_key, group_label, season_info, items):
    return {
        "group_key": group_key,
        "group_label": group_label,
        "stat_title": group_label,
        "source_title": "COACH STATS",
        "caption": build_coach_stats_caption(season_info, group_label, items),
        "items": items,
    }


def generate_coach_stats_manifest(client, drive, season_info):
    background = load_drive_image(
        drive,
        TOP_STATS_ASSETS_FOLDER_ID,
        BACKGROUND_FILE_NAME,
    )

    frame = load_drive_image(
        drive,
        TOP_STATS_ASSETS_FOLDER_ID,
        FRAME_FILE_NAME,
    )

    manifest = []

    current_data = load_top_tab(client, TOP_COACHES_CURRENT_TAB)
    all_time_data = load_top_tab(client, TOP_COACHES_ALL_TIME_TAB)

    all_time_season_info = dict(season_info)
    all_time_season_info["label"] = "All Time"

    current_stats_to_post = [
        "MATCHES COACHED",
        "POINTS PER GAME",
    ]

    for stat_name in current_stats_to_post:
        cfg = next(
            x for x in COACH_STAT_CONFIGS
            if _norm(x["source_title"]) == _norm(stat_name)
        )

        entries = parse_coach_entries(
            current_data,
            cfg["source_title"],
            top_n=10,
        )

        items = []

        for entry in entries:
            item = generate_coach_image_item(
                background=background,
                frame=frame,
                drive=drive,
                cfg=cfg,
                entry=entry,
                season_label=season_info["label"],
                prefix="coach_current",
                client=client,
            )
            items.append(item)

        if items:
            manifest.append(
                make_coach_manifest_group(
                    f"coach_current_{safe_coach_filename(stat_name).lower()}",
                    f"Current Season Coaches — {cfg['caption_title']}",
                    season_info,
                    items,
                )
            )

    all_time_pairs = []

    for cfg in COACH_STAT_CONFIGS:
        entries = parse_coach_entries(
            all_time_data,
            cfg["source_title"],
            max_rank=3,
        )

        for entry in entries:
            all_time_pairs.append((cfg, entry))

    if len(all_time_pairs) <= 10:
        items = []

        for cfg, entry in all_time_pairs:
            item = generate_coach_image_item(
                background=background,
                frame=frame,
                drive=drive,
                cfg=cfg,
                entry=entry,
                season_label="All Time",
                prefix="coach_all_time",
                client=client,
            )
            items.append(item)

        if items:
            manifest.append(
                make_coach_manifest_group(
                    "coach_all_time",
                    "All-Time Coach Stats",
                    all_time_season_info,
                    items,
                )
            )

    else:
        main_items = []

        for cfg in COACH_STAT_CONFIGS:
            if _norm(cfg["source_title"]) == _norm("POINTS PER GAME"):
                continue

            entries = parse_coach_entries(
                all_time_data,
                cfg["source_title"],
                max_rank=3,
            )

            for entry in entries:
                item = generate_coach_image_item(
                    background=background,
                    frame=frame,
                    drive=drive,
                    cfg=cfg,
                    entry=entry,
                    season_label="All Time",
                    prefix="coach_all_time",
                    client=client,
                )
                main_items.append(item)

        if main_items:
            manifest.append(
                make_coach_manifest_group(
                    "coach_all_time",
                    "All-Time Coach Stats",
                    all_time_season_info,
                    main_items,
                )
            )

        ppg_cfg = next(
            cfg for cfg in COACH_STAT_CONFIGS
            if _norm(cfg["source_title"]) == _norm("POINTS PER GAME")
        )

        ppg_entries = parse_coach_entries(
            all_time_data,
            ppg_cfg["source_title"],
            top_n=10,
        )

        ppg_items = []

        for entry in ppg_entries:
            item = generate_coach_image_item(
                background=background,
                frame=frame,
                drive=drive,
                cfg=ppg_cfg,
                entry=entry,
                season_label="All Time",
                prefix="coach_all_time_ppg",
                client=client,
            )
            ppg_items.append(item)

        if ppg_items:
            manifest.append(
                make_coach_manifest_group(
                    "coach_all_time_ppg",
                    "All-Time Coach Points Per Game",
                    all_time_season_info,
                    ppg_items,
                )
            )

    return manifest

def build_award_image(background, frame, player_photo, player_name, award_title, season_info, out_path, flag_img=None):
    bg = background.copy().convert("RGBA")
    frame = frame.copy().convert("RGBA")

    if frame.size != bg.size:
        frame = frame.resize(bg.size, Image.LANCZOS)

    canvas = bg.copy()
    W, H = canvas.size
    draw = ImageDraw.Draw(canvas)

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

    name_box = (
        int(W * 0.465),
        int(H * 0.775),
        int(W * 0.965),
        int(H * 0.845),
    )

    award_box = (
        int(W * 0.385),
        int(H * 0.850),
        int(W * 0.965),
        int(H * 0.975),
    )

    title_text = "SEASON AWARDS"
    subtitle_text = f"{season_info['label'].upper()} SEASON"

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

    paste_player_photo(canvas, player_photo)

    canvas.alpha_composite(frame, (0, 0))
    draw = ImageDraw.Draw(canvas)

    rank_img = make_rank_image(
        "1",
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

    player_text = str(player_name or "").upper()

    name_font = fit_font_box(
        draw,
        player_text,
        name_box[2] - name_box[0],
        name_box[3] - name_box[1],
        int(H * 0.056),
        min_size=22,
        stroke_width=3,
    )

    draw_center_in_box(
        draw,
        player_text,
        name_box,
        name_font,
        fill=WHITE,
        stroke_width=3,
        stroke_fill=BLACK,
    )

    award_text = str(award_title or "").upper()

    award_font = fit_font_box(
        draw,
        award_text,
        award_box[2] - award_box[0],
        award_box[3] - award_box[1],
        int(H * 0.070),
        min_size=18,
        stroke_width=3,
    )

    draw_center_in_box(
        draw,
        award_text,
        award_box,
        award_font,
        fill=WHITE,
        stroke_width=3,
        stroke_fill=BLACK,
    )

    canvas.convert("RGB").save(out_path, "PNG", quality=95)

def generate_tots_manifest(client, drive, season_info):
    tots_background = load_drive_image(
        drive,
        TOP_STATS_ASSETS_FOLDER_ID,
        TOTS_BACKGROUND_FILE_NAME,
    )

    award_background = load_drive_image(
        drive,
        TOP_STATS_ASSETS_FOLDER_ID,
        BACKGROUND_FILE_NAME,
    )

    award_frame = load_drive_image(
        drive,
        TOP_STATS_ASSETS_FOLDER_ID,
        FRAME_FILE_NAME,
    )

    manifest = []

    tots_items = []
    tots_caption_groups = []

    for source in TOTS_TEAM_SOURCES:
        rows = load_tots_rows_from_tab(client, source["tab"], season_info)

        team_cfg = {
            "title": source["title"],
            "subtitle": f'{source["subtitle_prefix"]} {season_info["label"].upper()}',
            "rows": rows,
        }

        out_path = os.path.join(OUTPUT_DIR, source["output"])

        build_tots_image(
            client=client,
            drive=drive,
            background=tots_background,
            team_cfg=team_cfg,
            out_path=out_path,
        )

        story_path = make_story_version(out_path)

        tots_items.append({
            "rank": "",
            "player": source["group_label"],
            "value": "",
            "flag_emoji": "",
            "instagram": "",
            "group_label": source["group_label"],
            "path": out_path,
            "story_path": story_path,
        })

        caption_players = []

        for row in rows:
            for player_name in row.get("players", []):
                nationality = get_nationality_for_player(client, player_name)
                flag_emoji = get_caption_flag_emoji(client, nationality)
                instagram = get_instagram_for_player(client, player_name)

                caption_players.append({
                    "player": player_name,
                    "flag_emoji": flag_emoji,
                    "instagram": instagram,
                })

        tots_caption_groups.append((source["group_label"], caption_players))

        print(f"  saved {out_path}")

    tots_caption = build_tots_caption(
        season_info=season_info,
        caption_groups=tots_caption_groups,
        award_items=[],
    )

    manifest.append({
        "group_key": "team_of_the_season",
        "group_label": "Team of the Season",
        "stat_title": "Team of the Season",
        "source_title": "TEAM OF THE SEASON",
        "caption": tots_caption,
        "items": tots_items,
    })

    awards = load_tots_awards_from_tab(client, season_info)

    non_vets_award_items = []
    non_vets_caption_items = []

    vets_award_items = []
    vets_caption_items = []

    for idx, award in enumerate(awards, start=1):
        award_title = award["award"]
        player_name = award["player"]

        is_vets_award = "vets" in award_title.lower()

        safe_award = safe_award_filename(award_title)
        safe_player = safe_award_filename(player_name)

        prefix = "season_award_vets" if is_vets_award else "season_award"

        out_path = os.path.join(
            OUTPUT_DIR,
            f"{prefix}_{idx}_{safe_award}_{safe_player}.png"
        )

        is_boost_award = "boost" in award_title.lower()

        photo = get_player_photo(
            drive,
            player_name,
            preferred_stems=("bday", "motm", "front") if is_boost_award else ("motm", "bday", "front"),
        )
        nationality = get_nationality_for_player(client, player_name)
        flag_img = get_player_flag_image(client, drive, player_name)
        flag_emoji = get_caption_flag_emoji(client, nationality)
        instagram = get_instagram_for_player(client, player_name)

        build_award_image(
            background=award_background,
            frame=award_frame,
            player_photo=photo,
            player_name=player_name,
            award_title=award_title,
            season_info=season_info,
            out_path=out_path,
            flag_img=flag_img,
        )

        story_path = make_story_version(out_path)

        item = {
            "rank": "",
            "player": player_name,
            "value": award_title,
            "flag_emoji": flag_emoji,
            "instagram": instagram,
            "group_label": "VETs Season Awards" if is_vets_award else "Season Awards",
            "path": out_path,
            "story_path": story_path,
        }

        caption_item = {
            "award": award_title,
            "player": player_name,
            "flag_emoji": flag_emoji,
            "instagram": instagram,
        }

        if is_vets_award:
            vets_award_items.append(item)
            vets_caption_items.append(caption_item)
        else:
            non_vets_award_items.append(item)
            non_vets_caption_items.append(caption_item)

        print(f"  saved {out_path}")

    if non_vets_award_items:
        awards_caption = build_season_awards_caption(
            season_info,
            non_vets_caption_items,
            title_label="6-a-side Season Awards",
        )

        manifest.append({
            "group_key": "season_awards",
            "group_label": "Season Awards",
            "stat_title": "Season Awards",
            "source_title": "SEASON AWARDS",
            "caption": awards_caption,
            "items": non_vets_award_items,
        })

    if vets_award_items:
        vets_caption = build_season_awards_caption(
            season_info,
            vets_caption_items,
            title_label="VETs Season Awards",
        )

        manifest.append({
            "group_key": "vets_season_awards",
            "group_label": "VETs Season Awards",
            "stat_title": "VETs Season Awards",
            "source_title": "VETS SEASON AWARDS",
            "caption": vets_caption,
            "items": vets_award_items,
        })

    return manifest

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

def build_tots_caption(season_info, caption_groups, award_items=None):
    award_items = award_items or []

    blocks = []

    for group_label, players in caption_groups:
        lines = []

        for p in players:
            flag = p.get("flag_emoji", "").strip()
            flag_prefix = f"{flag} " if flag else ""

            instagram = normalize_instagram_handle(p.get("instagram", ""))
            tag_suffix = f" @{instagram}" if instagram else ""

            lines.append(f"{flag_prefix}{p['player']}{tag_suffix}")

        blocks.append(
            f"🏆 {group_label}\n" +
            "\n".join(lines)
        )

    if award_items:
        award_lines = []

        for item in award_items:
            flag = item.get("flag_emoji", "").strip()
            flag_prefix = f"{flag} " if flag else ""

            instagram = normalize_instagram_handle(item.get("instagram", ""))
            tag_suffix = f" @{instagram}" if instagram else ""

            award_lines.append(
                f"{item['award']} — {flag_prefix}{item['player']}{tag_suffix}"
            )

        blocks.append(
            "🏅 Season Awards\n" +
            "\n".join(award_lines)
        )

    players_block = "\n\n".join(blocks)

    caption = (
        f"⚫⚪🟢 Galaksia Praha 23 — Season Awards\n"
        f"🏆 6-a-side Team of the Season — {season_info['label']}\n\n"
        f"{players_block}\n\n"
        f"Congratulations to everyone selected.\n\n"
        f"Win as One Team\n"
        f"⚫⚪🟢 Galaksia Praha 23\n\n"
        f"#GalaksiaPraha23 #GP23 #SixASide #Football #PragueFootball "
        f"#TeamOfTheSeason #SeasonAwards #WinAsOneTeam"
    )

    return caption

def build_season_awards_caption(season_info, award_items, title_label="6-a-side Season Awards"):
    lines = []

    for item in award_items:
        flag = item.get("flag_emoji", "").strip()
        flag_prefix = f"{flag} " if flag else ""

        instagram = normalize_instagram_handle(item.get("instagram", ""))
        tag_suffix = f" @{instagram}" if instagram else ""

        lines.append(
            f"{item['award']} — {flag_prefix}{item['player']}{tag_suffix}"
        )

    awards_block = "\n".join(lines)

    caption = (
        f"⚫⚪🟢 Galaksia Praha 23 — Season Awards\n"
        f"🏅 {title_label} — {season_info['label']}\n\n"
        f"{awards_block}\n\n"
        f"Congratulations to everyone selected.\n\n"
        f"Win as One Team\n"
        f"⚫⚪🟢 Galaksia Praha 23\n\n"
        f"#GalaksiaPraha23 #GP23 #SixASide #Football #PragueFootball "
        f"#SeasonAwards #WinAsOneTeam"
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

        if _norm(APP_TEST_STAT) in (
            _norm("TEAM OF THE SEASON"),
            _norm("TOTS"),
            _norm("SEASON AWARDS"),
        ):
            stat_cfg = {
                "kind": "team_of_the_season",
                "title": "TEAM OF THE SEASON",
                "source_title": "TEAM OF THE SEASON",
                "caption_title": "Team of the Season",
                "delay": TOTS_DELAY,
            }

        elif _norm(APP_TEST_STAT) in (
            _norm("SEASON SUMMARY"),
            _norm("TEAM SUMMARY"),
            _norm("SEASON STANDINGS"),
        ):
            stat_cfg = {
                "kind": "team_summary",
                "title": "SEASON SUMMARY",
                "source_title": "SEASON SUMMARY",
                "caption_title": "Season Summary",
                "delay": TEAM_SUMMARY_DELAY,
            }

        elif _norm(APP_TEST_STAT) in (
            _norm("COACH STATS"),
            _norm("COACHES"),
            _norm("COACHING STATS"),
        ):
            stat_cfg = {
                "kind": "coach_stats",
                "title": "COACH STATS",
                "source_title": "COACH STATS",
                "caption_title": "Coach Stats",
                "delay": COACH_STATS_DELAY,
            }

        else:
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

    if stat_cfg.get("kind") == "team_of_the_season":
        print(f"Due today: Team of the Season / {season_info['label']}")

        manifest = generate_tots_manifest(client, drive, season_info)

        with open(MANIFEST_FILE, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

        print(f"Generation complete. Groups ready: {len(manifest)}")
        return

    if stat_cfg.get("kind") == "team_summary":
        print(f"Due today: Season Summary / {season_info['label']}")

        manifest = generate_team_summary_manifest(client, drive, season_info)

        with open(MANIFEST_FILE, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

        print(f"Generation complete. Groups ready: {len(manifest)}")
        return

    if stat_cfg.get("kind") == "coach_stats":
        print(f"Due today: Coach Stats / {season_info['label']}")

        manifest = generate_coach_stats_manifest(client, drive, season_info)

        with open(MANIFEST_FILE, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

        print(f"Generation complete. Groups ready: {len(manifest)}")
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
