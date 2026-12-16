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


def _detect_ostatka_columns(preview_rows: list) -> tuple:
    """
    Определяет столбцы (bc_col, qty_col, art_col, name_col, dept_col, lsp_col, data_start_idx)
    для любых выгрузок остатков из 1С:
      - Простые 2 столбца: Штрихкод | Кол-во (с заголовком или без)
      - Сложные 2-строчные отчёты 1С: Территория | ... | Код магазина | Магазин | Штрихкод | ...
        с объединённой шапкой «Остаток» -> «Кво остаток» | «Кво в пути» | «Ожидаемый остаток» | «Сумма ...»
    """
    hdr_idx = -1
    bc_col = 0

    # 1. Сначала ищем строку с явным «Штрихкод» / «Barcode» (чтобы не спутать с «Код магазина»)
    for r_i, row in enumerate(preview_rows):
        if not row:
            continue
        lows = [str(c or "").strip().lower() for c in row]
        hit = next((i for i, h in enumerate(lows) if any(k in h for k in ("штрих", "shtrix", "barcode"))), -1)
        if hit >= 0:
            hdr_idx = r_i
            bc_col = hit
            break

    # 2. Резервный поиск заголовка, если нет «Штрихкод» (например, «Код | Кол-во»)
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

    # 3. Проверяем наличие 2-й строки подзаголовков (как «Остаток» -> «Кво остаток | Кво в пути | Ожидаемый остаток»)
    if hdr_idx + 1 < len(preview_rows):
        nxt = preview_rows[hdr_idx + 1] or []
        nxt_lows = [str(c or "").strip().lower() for c in nxt]
        bc_cell_nxt = nxt_lows[bc_col] if bc_col < len(nxt_lows) else ""
        has_sub_words = any(
            any(k in c for k in ("кво", "кол", "остат", "пути", "сумм", "ожидаем", "qty", "база"))
            for c in nxt_lows
        )
        if (not bc_cell_nxt or not any(ch.isdigit() for ch in bc_cell_nxt)) and has_sub_words:
            h2 = nxt_lows
            max_cols = max(max_cols, len(h2))
            data_start = hdr_idx + 2

    combined = []
    for i in range(max_cols):
        p1 = h1[i] if i < len(h1) else ""
        p2 = h2[i] if i < len(h2) else ""
        combined.append(f"{p1} {p2}".strip())

    # 4. Приоритетный выбор столбца количества (исключая «Сумма», «в пути», «Ожидаемый», цены)
    qty_col = None
    qty_bad = ("сумм", "sum", "в пути", "пути", "ожидаем", "себестоим", "fsp", "lsp", "цена")

    def _is_clean_qty(h: str) -> bool:
        return not any(b in h for b in qty_bad)

    # Приоритет 1: «кво остаток» / «кол-во остаток» (самое точное попадание в 1С)
    for i, h in enumerate(combined):
        if i == bc_col:
            continue
        if _is_clean_qty(h) and any(k in h for k in ("кво", "кол", "колич", "qty")) and ("остат" in h or "ostat" in h):
            qty_col = i
            break
    # Приоритет 2: просто «кол-во» / «количество» / «кво» / «qty»
    if qty_col is None:
        for i, h in enumerate(combined):
            if i == bc_col:
                continue
            if _is_clean_qty(h) and any(k in h for k in ("кво", "кол", "колич", "qty")):
                qty_col = i
                break
    # Приоритет 3: «остаток» / «база» (без сумм и «в пути»)
    if qty_col is None:
        for i, h in enumerate(combined):
            if i == bc_col:
                continue
            if _is_clean_qty(h) and any(k in h for k in ("остат", "ostat", "база", "baza")):
                qty_col = i
                break
    if qty_col is None:
        qty_col = 1 if bc_col != 1 else 0

    art_col = next((i for i, h in enumerate(combined) if any(k in h for k in ("артикул", "artikul", "article"))), None)
    dept_col = next((i for i, h in enumerate(combined) if any(k in h for k in ("отдел", "otdel", "depart"))), None)
    lsp_col = next(
        (
            i for i, h in enumerate(combined)
            if ("lsp" in h or "лсп" in h) and not any(b in h for b in ("сумм", "sum", "пути"))
        ),
        None,
    )
    name_bad = ("код", "артик", "штрих", "вид", "групп", "катег", "магаз", "регион", "террит")
    name_col = next(
        (
            i for i, h in enumerate(combined)
            if any(k in h for k in ("наимен", "номенклат", "name", "nomi"))
            and not any(b in h for b in name_bad)
        ),
        None,
    )
    if name_col is None:
        name_col = next(
            (
                i for i, h in enumerate(combined)
                if any(k in h for k in ("товар", "tovar"))
                and not any(b in h for b in name_bad)
            ),
            None,
        )

    return bc_col, qty_col, art_col, name_col, dept_col, lsp_col, data_start


def load_ostatka_xlsx(path: Path) -> Dict[str, dict]:
    """
    Читает файл остатков из 1C (.xlsx) любого формата:
      - Простые 2 столбца: Штрихкод | Кол-во
      - Полная 1С-выгрузка с 2-строчной шапкой («Код магазина», «Штрихкод», «Остаток» -> «Кво остаток»).
    Отрицательные остатки (-1, -5 и т.д.) полностью сохраняются.
    """
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)

    preview_rows = []
    for _ in range(15):
        try:
            preview_rows.append(next(rows_iter))
        except StopIteration:
            break

    bc_col, qty_col, art_col, name_col, dept_col, lsp_col, data_start = _detect_ostatka_columns(preview_rows)
    result: Dict[str, dict] = {}
    skip_words = ("итого", "всего", "total", "штрихкод", "barcode")

    def _consume(row_vals):
        if not row_vals or len(row_vals) <= max(bc_col, qty_col):
            return
        # Пропускаем итоговые строки («Итого» в 1-м или 2-м столбце)
        first_txt = str(row_vals[0] or "").strip().lower()
        if first_txt in ("итого", "всего", "total"):
            return
        bc = clean_barcode(row_vals[bc_col])
        if not bc or bc.lower() in skip_words:
            return
        if not any(ch.isdigit() for ch in bc):
            return
        qty = to_float(row_vals[qty_col], 0.0)
        art = str(row_vals[art_col] or "").strip() if (art_col is not None and len(row_vals) > art_col) else ""
        nm = str(row_vals[name_col] or "").strip() if (name_col is not None and len(row_vals) > name_col) else ""
        dept = str(row_vals[dept_col] or "").strip() if (dept_col is not None and len(row_vals) > dept_col) else ""
        lsp = to_float(row_vals[lsp_col], 0.0) if (lsp_col is not None and len(row_vals) > lsp_col) else 0.0
        if bc in result:
            result[bc]["qty"] += qty
            if art and not result[bc]["article"]:
                result[bc]["article"] = art
            if nm and not result[bc]["name"]:
                result[bc]["name"] = nm
            if dept and not result[bc].get("department"):
                result[bc]["department"] = dept
            if lsp > 0 and not result[bc].get("lsp"):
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

    for r in preview_rows[data_start:]:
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
