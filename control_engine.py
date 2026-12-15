import base64
import hashlib
import shutil
import time
import gzip
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def _resolve_bundle_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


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


def _api_get(path: str, timeout: int = 12) -> dict:
    cfg = load_config()
    base = str(cfg.get("cloud_base_url") or "https://inverscan-bot.onrender.com").rstrip("/")
    req = urllib.request.Request(f"{base}{path}", method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8", errors="ignore"))
            if isinstance(body, dict) and body.get("error"):
                raise RuntimeError(str(body["error"])) from None
        except RuntimeError:
            raise
        except Exception:
            pass
        raise RuntimeError(f"Ошибка сервера ({e.code})") from None


def _api_post(path: str, payload: dict, timeout: int = 15) -> dict:
    cfg = load_config()
    base = str(cfg.get("cloud_base_url") or "https://inverscan-bot.onrender.com").rstrip("/")
    req = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Upload-Secret": str(cfg.get("upload_secret") or ""),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8", errors="ignore"))
            if isinstance(body, dict) and body.get("error"):
                raise RuntimeError(str(body["error"])) from None
        except RuntimeError:
            raise
        except Exception:
            pass
        raise RuntimeError(f"Ошибка сервера ({e.code})") from None


def fetch_branches_with_status() -> Tuple[List[str], set]:
    try:
        data = _api_get("/api/branches", timeout=10)
        brs = [str(x) for x in (data.get("branches") or [])]
        opn = {str(x) for x in (data.get("open_branches") or [])}
        if brs:
            return brs, opn
    except Exception:
        pass
    return list(load_config().get("branches") or [f"S{i:02d}" for i in range(1, 22)]), set()


def fetch_branches() -> List[str]:
    brs, _opn = fetch_branches_with_status()
    return brs


def fetch_branch_status(branch: str) -> dict:
    qs = urllib.parse.urlencode({"branch": branch})
    return _api_get(f"/api/admin/branch-status?{qs}", timeout=10)


def send_session_action(action: str, session_id: str = "", branch: str = "", pin: str = "") -> dict:
    return _api_post(
        "/api/admin/session-action",
        {"action": action, "session_id": session_id, "branch": branch, "pin": pin},
        timeout=20,
    )


def fetch_live_lookup(branch: str, query: str) -> dict:
    qs = urllib.parse.urlencode({"branch": branch, "query": normalize_code(query)})
    return _api_get(f"/api/admin/live-lookup?{qs}", timeout=12)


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


def download_branch_excel(branch: str, target_dept: str = "__ALL__") -> Tuple[bytes, str, dict]:
    """Скачивает сводный Excel-файл филиала с сервера бота (идентично выгрузке из Telegram-бота)."""
    q = urllib.parse.urlencode({"branch": branch, "dept": target_dept})
    data = _api_get(f"/api/admin/download-branch?{q}", timeout=45)
    b64 = data.get("xlsx_b64") or ""
    if not b64:
        raise RuntimeError(data.get("error") or "Сервер не вернул Excel-файл.")
    return base64.b64decode(b64), str(data.get("filename") or f"InverScan_{branch}.xlsx"), (data.get("stats") or {})


def run_branch_reconcile(branch: str, ostatka_bytes: bytes, target_dept: str = "__ALL__") -> Tuple[bytes, str, dict]:
    """Отправляет ostatka.xlsx филиала на сервер бота и получает готовый Excel-файл Сверки 1С."""
    payload = {
        "branch": branch,
        "dept": target_dept,
        "ostatka_b64": base64.b64encode(ostatka_bytes).decode("ascii"),
    }
    data = _api_post("/api/admin/reconcile", payload, timeout=60)
    b64 = data.get("xlsx_b64") or ""
    if not b64:
        raise RuntimeError(data.get("error") or "Сервер не вернул файл сверки.")
    return base64.b64decode(b64), str(data.get("filename") or f"Sverka_{branch}.xlsx"), (data.get("stats") or {})


def get_cloud_base_url() -> str:
    cfg = load_config()
    return str(cfg.get("cloud_base_url") or "https://inverscan-bot.onrender.com").rstrip("/")


def send_admin_message(message: str, branch: str) -> dict:
    """Отправляет мгновенное сообщение на все активные ПК филиала."""
    return _api_post(
        "/api/admin/session-action",
        {
            "action": "send_msg",
            "branch": branch,
            "message": message.strip(),
        },
        timeout=12,
    )


def fetch_session_items(session_id: str) -> dict:
    """Получает все отсканированные позиции конкретного сеанса (живой просмотр)."""
    q = urllib.parse.urlencode({"session_id": session_id})
    return _api_get(f"/api/admin/session-items?{q}", timeout=20)


def fetch_shelf_map(branch: str) -> dict:
    """Получает карту стеллажей филиала (завершено / в работе / пропущено)."""
    q = urllib.parse.urlencode({"branch": branch})
    return _api_get(f"/api/admin/shelf-map?{q}", timeout=20)


def fetch_location_items(branch: str, loc: str) -> dict:
    """Получает список всех товаров, отсканированных на конкретном стеллаже."""
    q = urllib.parse.urlencode({"branch": branch, "loc": loc})
    return _api_get(f"/api/admin/location-items?{q}", timeout=20)


def fetch_branch_items(branch: str) -> dict:
    qs = urllib.parse.urlencode({"branch": branch})
    return _api_get(f"/api/admin/branch-items?{qs}", timeout=20)


_PERESORT_STOP = {
    "шт", "гр", "г", "кг", "мл", "л", "см", "мм", "уп", "пач", "бут", "бан",
    "для", "дет", "детск", "детский", "детская", "детское", "с", "и", "в", "на", "по",
}


def _name_tokens(name: str) -> List[str]:
    clean = re.sub(r"[^A-Za-zА-Яа-яЁё0-9]+", " ", (name or "").lower()).strip()
    out: List[str] = []
    for tok in clean.split():
        if len(tok) < 2 or tok.isdigit() or tok in _PERESORT_STOP:
            continue
        if re.fullmatch(r"\d+(?:г|гр|мл|л|кг|шт|см|мм|м)", tok):
            continue
        out.append(tok)
    return out


def _peresort_similarity(a: dict, b: dict) -> float:
    from difflib import SequenceMatcher

    lsp_a = float(a.get("lsp") or 0.0)
    lsp_b = float(b.get("lsp") or 0.0)
    # Если у обоих известна цена ЛСП — цены должны совпадать (допуск <= 2%)
    price_bonus = 0.0
    if lsp_a > 0 and lsp_b > 0:
        rel = abs(lsp_a - lsp_b) / max(lsp_a, lsp_b)
        if rel > 0.02:
            return 0.0
        price_bonus = 0.22 if rel <= 0.001 else 0.14

    art_a = re.sub(r"\s+", "", str(a.get("article") or "").upper())
    art_b = re.sub(r"\s+", "", str(b.get("article") or "").upper())
    art_score = 0.0
    if len(art_a) >= 6 and len(art_b) >= 6:
        pref_len = 0
        for ch1, ch2 in zip(art_a, art_b):
            if ch1 == ch2:
                pref_len += 1
            else:
                break
        if pref_len >= 6:
            art_score = min(0.95, 0.55 + 0.40 * (pref_len / max(len(art_a), len(art_b))))

    t_a = _name_tokens(a.get("product_name", ""))
    t_b = _name_tokens(b.get("product_name", ""))
    if not t_a or not t_b:
        return round(art_score, 3)

    s_a, s_b = set(t_a), set(t_b)
    inter = s_a & s_b
    if not inter and art_score < 0.65:
        return 0.0

    jaccard = len(inter) / max(1, len(s_a | s_b))
    lead_match = 0
    for w1, w2 in zip(t_a[:3], t_b[:3]):
        if w1 == w2:
            lead_match += 1
        else:
            break
    lead_bonus = 0.18 if lead_match >= 2 else (0.10 if lead_match == 1 else 0.0)
    seq = SequenceMatcher(None, " ".join(t_a), " ".join(t_b)).ratio()

    name_score = 0.45 * jaccard + 0.35 * seq + lead_bonus + price_bonus
    return round(min(0.99, max(name_score, art_score)), 3)


def compute_live_discrepancies_and_peresort(
    scanned_items: List[dict],
    ostatka_map: Dict[str, dict],
    catalog_by_bc: Dict[str, dict],
    dept_filter: str = "",
) -> dict:
    """Считает живые расхождения (Факт - 1С) и находит пары Авто-Пересорта за <0.05 сек через инвертированный индекс."""
    from difflib import SequenceMatcher

    scanned_by_bc: Dict[str, dict] = {}
    for it in (scanned_items or []):
        bc = normalize_code(it.get("barcode", ""))
        if not bc:
            continue
        scanned_by_bc[bc] = it

    ost_map = ostatka_map or {}
    cat_map = catalog_by_bc or {}
    all_bcs = set(scanned_by_bc.keys()) | set(ost_map.keys())
    rows: List[dict] = []
    depts_seen: set = set()
    df_low = (dept_filter or "").strip().lower()

    for bc in all_bcs:
        sc = scanned_by_bc.get(bc) or {}
        ost = ost_map.get(bc) or {}
        cat = cat_map.get(bc) or {}

        fact_qty = float(sc.get("qty") or 0.0)
        baza_qty = float(ost.get("qty") or 0.0)
        diff = round(fact_qty - baza_qty, 4)

        dept = str(sc.get("department") or cat.get("department") or ost.get("department") or "").strip()
        if dept:
            depts_seen.add(dept)
        if df_low and dept.lower() != df_low:
            continue
        if abs(diff) < 1e-6:
            continue

        pname = str(
            sc.get("product_name")
            or cat.get("product_name")
            or ost.get("product_name")
            or ost.get("name")
            or "Неизвестный товар"
        ).strip()
        art = str(sc.get("article") or cat.get("article") or ost.get("article") or "").strip()
        lsp = float(sc.get("lsp") or cat.get("lsp") or ost.get("lsp") or 0.0)
        locs = sc.get("locations") or []
        locs_str = ", ".join(locs[:4]) + (f" (+{len(locs)-4})" if len(locs) > 4 else "")

        rows.append({
            "barcode": bc,
            "article": art,
            "product_name": pname,
            "department": dept,
            "baza_qty": baza_qty,
            "fact_qty": fact_qty,
            "diff": diff,
            "lsp": lsp,
            "diff_lsp": round(diff * lsp, 2),
            "locations": locs_str,
        })

    rows.sort(key=lambda r: (abs(r["diff_lsp"]), abs(r["diff"])), reverse=True)
    surpluses = [r for r in rows if r["diff"] > 0]
    shortages = [r for r in rows if r["diff"] < 0]

    # Precompute tokens & normalized articles ONCE per item (O(N) instead of O(N^2))
    sh_pool = shortages[:400]
    su_pool = surpluses[:400]

    def _prep(item: dict):
        toks = _name_tokens(item["product_name"])
        art = re.sub(r"\s+", "", item["article"].upper())
        return (
            float(item["lsp"] or 0.0),
            item["department"].lower(),
            art,
            toks,
            set(toks),
            " ".join(toks),
        )

    sh_meta = [_prep(x) for x in sh_pool]
    su_meta = [_prep(x) for x in su_pool]

    # Inverted index on surplus tokens & 6-char article prefixes
    tok_to_su: Dict[str, List[int]] = {}
    art_to_su: Dict[str, List[int]] = {}
    for ui, (_lsp, _dept, art, _toks, tset, _joined) in enumerate(su_meta):
        for tk in tset:
            tok_to_su.setdefault(tk, []).append(ui)
        if len(art) >= 6:
            art_to_su.setdefault(art[:6], []).append(ui)

    candidates = []
    for si, (lsp_a, dept_a, art_a, toks_a, tset_a, joined_a) in enumerate(sh_meta):
        cand_uis: set = set()
        for tk in tset_a:
            hit = tok_to_su.get(tk)
            if hit and len(hit) <= 120:
                cand_uis.update(hit)
        if len(art_a) >= 6:
            hit_a = art_to_su.get(art_a[:6])
            if hit_a:
                cand_uis.update(hit_a)
        if not cand_uis:
            continue

        sh = sh_pool[si]
        for ui in cand_uis:
            lsp_b, dept_b, art_b, toks_b, tset_b, joined_b = su_meta[ui]
            if dept_a and dept_b and dept_a != dept_b:
                continue
            price_bonus = 0.0
            if lsp_a > 0 and lsp_b > 0:
                rel = abs(lsp_a - lsp_b) / max(lsp_a, lsp_b)
                if rel > 0.02:
                    continue
                price_bonus = 0.22 if rel <= 0.001 else 0.14

            art_score = 0.0
            if len(art_a) >= 6 and len(art_b) >= 6 and art_a[:6] == art_b[:6]:
                pref_len = 6
                for ch1, ch2 in zip(art_a[6:], art_b[6:]):
                    if ch1 == ch2:
                        pref_len += 1
                    else:
                        break
                art_score = min(0.95, 0.55 + 0.40 * (pref_len / max(len(art_a), len(art_b))))

            inter = tset_a & tset_b
            if not inter and art_score < 0.65:
                continue

            if toks_a and toks_b:
                jaccard = len(inter) / max(1, len(tset_a | tset_b))
                lead_match = 0
                for w1, w2 in zip(toks_a[:3], toks_b[:3]):
                    if w1 == w2:
                        lead_match += 1
                    else:
                        break
                lead_bonus = 0.18 if lead_match >= 2 else (0.10 if lead_match == 1 else 0.0)
                seq = SequenceMatcher(None, joined_a, joined_b).ratio()
                name_score = 0.45 * jaccard + 0.35 * seq + lead_bonus + price_bonus
                score = round(min(0.99, max(name_score, art_score)), 3)
            else:
                score = round(art_score, 3)

            if score >= 0.58:
                su = su_pool[ui]
                comp_qty = min(abs(sh["diff"]), su["diff"])
                unit_lsp = lsp_a or lsp_b
                candidates.append((score, comp_qty * max(unit_lsp, 1.0), si, ui, comp_qty, unit_lsp))

    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    used_sh: set = set()
    used_su: set = set()
    peresort_pairs: List[dict] = []
    for score, _w, si, ui, comp_qty, unit_lsp in candidates:
        if si in used_sh or ui in used_su:
            continue
        used_sh.add(si)
        used_su.add(ui)
        sh = sh_pool[si]
        su = su_pool[ui]
        peresort_pairs.append({
            "score_pct": int(round(score * 100)),
            "department": sh["department"] or su["department"],
            "short_bc": sh["barcode"],
            "short_name": sh["product_name"],
            "short_diff": sh["diff"],
            "surp_bc": su["barcode"],
            "surp_name": su["product_name"],
            "surp_diff": su["diff"],
            "lsp": unit_lsp,
            "comp_qty": comp_qty,
            "comp_lsp": round(comp_qty * unit_lsp, 2),
            "locations": su["locations"] or sh["locations"],
        })

    return {
        "all_diffs": rows,
        "surpluses": surpluses,
        "shortages": shortages,
        "peresort_pairs": peresort_pairs,
        "departments": sorted(depts_seen),
        "summary": {
            "surp_qty": sum(r["diff"] for r in surpluses),
            "surp_lsp": sum(r["diff_lsp"] for r in surpluses),
            "surp_cnt": len(surpluses),
            "short_qty": sum(abs(r["diff"]) for r in shortages),
            "short_lsp": sum(abs(r["diff_lsp"]) for r in shortages),
            "short_cnt": len(shortages),
            "peresort_cnt": len(peresort_pairs),
            "peresort_qty": sum(p["comp_qty"] for p in peresort_pairs),
            "peresort_lsp": sum(p["comp_lsp"] for p in peresort_pairs),
        },
    }


def export_peresort_xlsx(
    filepath: str,
    branch: str,
    dept_label: str,
    discrepancies: List[dict],
    peresort_pairs: List[dict],
) -> None:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = openpyxl.Workbook()
    hdr_fill = PatternFill("solid", fgColor="991B1B")
    hdr_font = Font(bold=True, color="FFFFFF", size=10)

    ws1 = wb.active
    ws1.title = "Авто-Пересорт"
    cols1 = [
        "Совпадение %", "Отдел", "Штрихкод (−)", "Товар Недостача (−)", "Нед. шт",
        "Штрихкод (+)", "Товар Излишек (+)", "Изл. шт", "Цена ЛСП", "Компенс. шт", "Сумма ЛСП", "Локации",
    ]
    ws1.append(cols1)
    for c in range(1, len(cols1) + 1):
        cell = ws1.cell(1, c)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for p in peresort_pairs:
        ws1.append([
            f"{p['score_pct']}%", p["department"], p["short_bc"], p["short_name"], p["short_diff"],
            p["surp_bc"], p["surp_name"], p["surp_diff"], p["lsp"], p["comp_qty"], p["comp_lsp"], p["locations"],
        ])

    ws2 = wb.create_sheet("Живые расхождения")
    cols2 = ["Штрихкод", "Артикул", "Наименование", "Отдел", "1С Остаток", "Факт", "Разница", "Цена ЛСП", "Сумма ЛСП", "Локации"]
    ws2.append(cols2)
    for c in range(1, len(cols2) + 1):
        cell = ws2.cell(1, c)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for r in discrepancies:
        ws2.append([
            r["barcode"], r["article"], r["product_name"], r["department"],
            r["baza_qty"], r["fact_qty"], r["diff"], r["lsp"], r["diff_lsp"], r["locations"],
        ])

    for ws in (ws1, ws2):
        ws.freeze_panes = "A2"
        for col in ws.columns:
            max_l = max(len(str(cell.value or "")) for cell in col[:200])
            ws.column_dimensions[col[0].column_letter].width = min(44, max(12, max_l + 3))

    wb.save(filepath)
