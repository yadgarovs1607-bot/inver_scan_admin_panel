"""Алгоритм расчёта живых расхождений, Авто-Пересорта (инвертированный индекс) и экспорт Excel."""

import re
from typing import Dict, List

from control_core.config import normalize_code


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
