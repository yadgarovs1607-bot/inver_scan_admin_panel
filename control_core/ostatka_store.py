"""Локальный кэш каталога (включая Вид товара и цену LSP) и пофилиальное хранилище остатков 1С."""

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
    """Скачивает и кеширует мастер-базу из бота (Штрихкод, Артикул, Наименование, Отдел, Вид товара, LSP)."""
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
    """Загружает локальный TSV.GZ кэш каталога.

    Формат строк из server/catalog.py (8 колонок через TAB):
      0: barcode | 1: article | 2: product_name | 3: department
      4: purchase_group | 5: category | 6: product_type | 7: lsp
    """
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
            if not bc:
                continue
            art = parts[1].strip()
            name = parts[2].strip()
            dept = parts[3].strip() if len(parts) > 3 else ""
            pgroup = parts[4].strip() if len(parts) > 4 else ""
            cat = parts[5].strip() if len(parts) > 5 else ""
            ptype = parts[6].strip() if len(parts) > 6 else ""
            lsp_val = to_float(parts[7], 0.0) if len(parts) > 7 else 0.0
            rec = {
                "barcode": bc,
                "article": art,
                "name": name,
                "product_name": name,
                "department": dept,
                "purchase_group": pgroup,
                "category": cat,
                "product_type": ptype,
                "lsp": lsp_val,
            }
            by_bc[bc] = rec
            if art:
                by_art[art.lower()] = rec
    except Exception:
        pass
    return by_bc, by_art, len(by_bc)


def _detect_ostatka_columns(preview_rows: list) -> tuple:
    """Определяет столбцы (bc_col, qty_col, art_col, name_col, dept_col, lsp_col, data_start_idx)
    для любых выгрузок остатков из 1С:
      - Простые 2 столбца: Штрихкод | Кол-во / Кво остаток (с заголовком или без)
      - 2-строчные отчёты 1С с объединённой шапкой «Остаток» -> «Кво остаток» | «Кво в пути» | «Сумма ...»
    """
    hdr_idx = -1
    bc_col = 0

    for r_i, row in enumerate(preview_rows):
        if not row:
            continue
        lows = [str(c or "").strip().lower() for c in row]
        hit = next((i for i, h in enumerate(lows) if any(k in h for k in ("штрих", "shtrix", "barcode"))), -1)
        if hit >= 0:
            hdr_idx = r_i
            bc_col = hit
            break

    if hdr_idx < 0:
        for r_i, row in enumerate(preview_rows):
            if not row:
                continue
            lows = [str(c or "").strip().lower() for c in row]
            hit_bc = next(
                (
                    i for i, h in enumerate(lows)
                    if "код" in h and not any(b in h for b in ("магаз", "филиал", "склад", "отдел", "групп", "катег"))
                ),
                -1,
            )
            hit_qty = next(
                (
                    i for i, h in enumerate(lows)
                    if any(k in h for k in ("кол", "кво", "остат", "база", "qty"))
                    and not any(b in h for b in ("сумм", "sum", "пути", "ожидаем"))
                ),
                -1,
            )
            if hit_bc >= 0 and hit_qty >= 0:
                hdr_idx = r_i
                bc_col = hit_bc
                break

    if hdr_idx < 0:
        return 0, 1, None, None, None, None, 0

    h1 = [str(c or "").strip().lower() for c in preview_rows[hdr_idx]]
    max_cols = len(h1)
    h2 = []
    data_start = hdr_idx + 1

    if hdr_idx + 1 < len(preview_rows):
        cand = [str(c or "").strip().lower() for c in (preview_rows[hdr_idx + 1] or [])]
        if any(
            any(k in c for k in ("кво", "кол", "остат", "пути", "сумм", "ожидаем", "цена", "lsp"))
            for c in cand
        ):
            h2 = cand
            max_cols = max(max_cols, len(h2))
            data_start = hdr_idx + 2

    def _cell(arr: list, idx: int) -> str:
        return arr[idx] if idx < len(arr) else ""

    qty_col: Optional[int] = None
    art_col: Optional[int] = None
    name_col: Optional[int] = None
    dept_col: Optional[int] = None
    lsp_col: Optional[int] = None

    # Приоритет 1: явный подзаголовок «Кво остаток» во 2-й строке шапки 1С
    if h2:
        for i in range(max_cols):
            c2 = _cell(h2, i)
            if ("кво" in c2 or "кол" in c2) and "остат" in c2 and not any(b in c2 for b in ("сумм", "пути", "ожидаем")):
                qty_col = i
                break

    # Приоритет 2: объединённый просмотр 1-й и 2-й строк шапки
    for i in range(max_cols):
        if i == bc_col:
            continue
        c1 = _cell(h1, i)
        c2 = _cell(h2, i)
        comb = f"{c1} {c2}".strip()
        if not comb:
            continue
        if qty_col is None:
            if any(k in comb for k in ("кво остат", "кол-во", "колич", "кол", "qty", "база", "остат")):
                if not any(b in comb for b in ("сумм", "sum", "пути", "ожидаем", "цена", "себест", "lsp")):
                    qty_col = i
        if art_col is None and ("артикул" in comb or "artikul" in comb or "article" in comb):
            art_col = i
        if name_col is None and any(k in comb for k in ("наимен", "товар", "номенклат", "name")) and "вид" not in comb:
            name_col = i
        if dept_col is None and ("отдел" in comb or "otdel" in comb or "depart" in comb):
            dept_col = i
        if lsp_col is None and ("lsp" in comb or "лсп" in comb or ("цена" in comb and "сумм" not in comb)):
            lsp_col = i

    if qty_col is None:
        qty_col = 1 if bc_col != 1 else 0

    return bc_col, qty_col, art_col, name_col, dept_col, lsp_col, data_start


def load_ostatka_xlsx(path: Path) -> Dict[str, dict]:
    """Читает файл остатков из 1С (.xlsx) любой структуры (2-столбцовый, 4-столбцовый или полный отчёт 1С)."""
    rows_iter = None
    wb = None
    try:
        from python_calamine import CalamineWorkbook
        cwb = CalamineWorkbook.from_path(str(path))
        sheet_names = cwb.sheet_names
        if sheet_names:
            rows_iter = iter(cwb.get_sheet_by_name(sheet_names[0]).to_python())
    except Exception:
        rows_iter = None

    if rows_iter is None:
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        rows_iter = wb.active.iter_rows(values_only=True)

    preview = []
    for _ in range(25):
        try:
            preview.append(next(rows_iter))
        except StopIteration:
            break

    bc_col, qty_col, art_col, name_col, dept_col, lsp_col, data_start = _detect_ostatka_columns(preview)
    skip_words = {"штрихкод", "shtrix", "barcode", "код", "итого", "всего", "total", "результат"}
    result: Dict[str, dict] = {}

    def _consume(row_vals):
        if not row_vals or len(row_vals) <= max(bc_col, qty_col):
            return
        # Пропускаем итоговые строки (например, «Итого» в 1-м столбце или в столбце штрихкода)
        first_txt = str(row_vals[0] or "").strip().lower()
        if first_txt in ("итого", "всего", "total", "общий итог"):
            return
        bc = clean_barcode(row_vals[bc_col])
        if not bc or bc.lower() in skip_words:
            return
        qty = to_float(row_vals[qty_col], 0.0)
        art = str(row_vals[art_col] or "").strip() if (art_col is not None and len(row_vals) > art_col) else ""
        nm = str(row_vals[name_col] or "").strip() if (name_col is not None and len(row_vals) > name_col) else ""
        dept = str(row_vals[dept_col] or "").strip() if (dept_col is not None and len(row_vals) > dept_col) else ""
        lsp = to_float(row_vals[lsp_col], 0.0) if (lsp_col is not None and len(row_vals) > lsp_col) else 0.0
        if bc in result:
            result[bc]["qty"] += qty
            if not result[bc]["article"] and art:
                result[bc]["article"] = art
            if not result[bc]["name"] and nm:
                result[bc]["name"] = nm
            if not result[bc]["department"] and dept:
                result[bc]["department"] = dept
            if result[bc]["lsp"] <= 0 and lsp > 0:
                result[bc]["lsp"] = lsp
        else:
            result[bc] = {
                "barcode": bc,
                "qty": qty,
                "article": art,
                "name": nm,
                "department": dept,
                "lsp": lsp,
            }

    for r in preview[data_start:]:
        _consume(r)
    for r in rows_iter:
        _consume(r)

    if wb is not None:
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
