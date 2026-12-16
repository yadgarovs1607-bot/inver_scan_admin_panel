"""Локальный кэш каталога и пофилиальное хранилище файлов остатков 1С (ostatka.xlsx)."""

import gzip
import hashlib
import shutil
import time
import urllib.request
from pathlib import Path
from typing import Dict, Optional, Tuple

from control_core.config import (
    CATALOG_CACHE_PATH,
    DATA_DIR,
    clean_barcode,
    load_config,
    load_prefs,
    save_prefs,
    to_float,
)


def sync_catalog_cache() -> Tuple[Dict[str, dict], Dict[str, dict], int]:
    """Скачивает и кеширует мастер-базу из бота для мгновенного отображения наименований."""
    cfg = load_config()
    base = str(cfg.get("cloud_base_url") or "https://inverscan-bot.onrender.com").rstrip("/")
    try:
        req = urllib.request.Request(f"{base}/api/catalog/download", method="GET")
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw_gz = resp.read()
        if raw_gz:
            CATALOG_CACHE_PATH.write_bytes(raw_gz)
    except Exception:
        pass
    return load_catalog_cache()


def load_catalog_cache() -> Tuple[Dict[str, dict], Dict[str, dict], int]:
    by_bc: Dict[str, dict] = {}
    by_art: Dict[str, dict] = {}
    if not CATALOG_CACHE_PATH.exists():
        return by_bc, by_art, 0
    try:
        raw = gzip.decompress(CATALOG_CACHE_PATH.read_bytes()).decode("utf-8", errors="ignore")
        for line in raw.splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            bc = clean_barcode(parts[0])
            art = parts[1].strip()
            name = parts[2].strip()
            dept = parts[3].strip() if len(parts) > 3 else ""
            if not bc:
                continue
            rec = {"barcode": bc, "article": art, "name": name, "department": dept}
            by_bc[bc] = rec
            if art:
                by_art[art.lower()] = rec
    except Exception:
        pass
    return by_bc, by_art, len(by_bc)


def load_ostatka_xlsx(path: Path) -> Dict[str, dict]:
    """
    Читает файл остатков из 1C (.xlsx): столбцы Штрихкод | Кол-во (+ опционально Артикул, Наименование).
    Возвращает словарь: barcode -> {"barcode": ..., "qty": float, "article": ..., "name": ...}
    """
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)

    bc_col = 0
    qty_col = 1
    art_col: Optional[int] = None
    name_col: Optional[int] = None
    header_found = False

    first_rows = []
    for _ in range(15):
        try:
            r = next(rows_iter)
        except StopIteration:
            break
        first_rows.append(r)
        lowered = [str(c or "").strip().lower() for c in r]
        if any("штрих" in c or "barcode" in c for c in lowered):
            header_found = True
            for idx, c in enumerate(lowered):
                if "штрих" in c or "barcode" in c:
                    bc_col = idx
                elif any(k in c for k in ("кол", "остат", "база", "qty", "колич")):
                    qty_col = idx
                elif "артикул" in c or "article" in c:
                    art_col = idx
                elif "наимен" in c or "товар" in c or "name" in c:
                    name_col = idx
            first_rows = []
            break

    result: Dict[str, dict] = {}

    def _consume(row_vals):
        if not row_vals or len(row_vals) <= max(bc_col, qty_col):
            return
        bc = clean_barcode(row_vals[bc_col])
        if not bc or bc.lower() in ("штрихкод", "barcode", "итого"):
            return
        qty = to_float(row_vals[qty_col], 0.0)
        art = str(row_vals[art_col] or "").strip() if (art_col is not None and len(row_vals) > art_col) else ""
        nm = str(row_vals[name_col] or "").strip() if (name_col is not None and len(row_vals) > name_col) else ""
        if bc in result:
            result[bc]["qty"] += qty
        else:
            result[bc] = {"barcode": bc, "qty": qty, "article": art, "name": nm}

    for r in first_rows:
        _consume(r)
    for r in rows_iter:
        _consume(r)
    wb.close()
    return result


# =============================================================================
# Per-Branch Persistent Ostatka Storage & Bot Excel / Reconcile Exports
# =============================================================================
def _ostatka_dir() -> Path:
    d = DATA_DIR / "ostatka"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _branch_ostatka_file(branch: str) -> Path:
    h = hashlib.sha1(branch.strip().lower().encode("utf-8")).hexdigest()[:16]
    return _ostatka_dir() / f"ost_{h}.xlsx"


def save_branch_ostatka(branch: str, source_xlsx: Path) -> Tuple[Dict[str, dict], dict]:
    """Парсит и сохраняет ostatka.xlsx строго для конкретного филиала."""
    ost_map = load_ostatka_xlsx(source_xlsx)
    if not ost_map:
        raise ValueError("В файле остатков не найдено ни одного штрихкода. Нужны столбцы: Штрихкод | Кол-во.")
    dst = _branch_ostatka_file(branch)
    shutil.copy2(source_xlsx, dst)
    meta = {
        "filename": source_xlsx.name,
        "count": len(ost_map),
        "loaded_at": time.strftime("%d.%m.%Y %H:%M"),
        "path": str(dst),
    }
    prefs = load_prefs()
    by_br = prefs.get("branch_ostatka")
    if not isinstance(by_br, dict):
        by_br = {}
    by_br[branch] = meta
    prefs["branch_ostatka"] = by_br
    save_prefs(prefs)
    return ost_map, meta


def load_branch_ostatka(branch: str) -> Tuple[Dict[str, dict], Optional[dict]]:
    """Загружает ранее сохранённый ostatka.xlsx именно для этого филиала (если есть)."""
    prefs = load_prefs()
    by_br = prefs.get("branch_ostatka") or {}
    meta = by_br.get(branch)
    dst = _branch_ostatka_file(branch)
    if not meta or not dst.exists():
        return {}, None
    try:
        ost_map = load_ostatka_xlsx(dst)
        return ost_map, meta
    except Exception:
        return {}, None


def get_branch_ostatka_bytes(branch: str) -> Optional[bytes]:
    dst = _branch_ostatka_file(branch)
    if not dst.exists():
        return None
    return dst.read_bytes()
