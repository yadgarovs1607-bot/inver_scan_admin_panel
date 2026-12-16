"""Пути, нормализация штрихкодов, конфигурация и локальные настройки UI."""

import json
import os
import re
import sys
from pathlib import Path


def _resolve_bundle_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


BUNDLE_DIR = _resolve_bundle_dir()
DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "InverScanControl"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CATALOG_CACHE_PATH = DATA_DIR / "catalog_cache.tsv.gz"
PREFS_PATH = DATA_DIR / "ui_prefs.json"

_RU_TO_EN_TABLE = str.maketrans(
    "йцукенгшщзхъфывапролджэячсмитьбюЙЦУКЕНГШЩЗХЪФЫВАПРОЛДЖЭЯЧСМИТЬБЮёЁ",
    "qwertyuiop[]asdfghjkl;'zxcvbnm,.QWERTYUIOP{}ASDFGHJKL:\"ZXCVBNM<>`~",
)


def normalize_code(raw: str) -> str:
    txt = re.sub(r"\s+", "", str(raw or "")).strip()
    if txt and re.search(r"[А-Яа-яЁё]", txt):
        return txt.translate(_RU_TO_EN_TABLE)
    return txt


def clean_barcode(val) -> str:
    if val is None:
        return ""
    if isinstance(val, (int, float)):
        if isinstance(val, float) and val.is_integer():
            return str(int(val))
        return str(val).strip()
    s = str(val).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        return s[:-2]
    return re.sub(r"\s+", "", s)


def to_float(val, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return default


def load_config() -> dict:
    p = BUNDLE_DIR / "config.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "branches": [f"S{i:02d}" for i in range(1, 22)],
        "cloud_base_url": "https://inverscan-bot.onrender.com",
        "upload_secret": "INVER_SECRET_2026",
    }


def load_prefs() -> dict:
    if PREFS_PATH.exists():
        try:
            return json.loads(PREFS_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"dark_mode": False}


def save_prefs(prefs: dict) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        PREFS_PATH.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
