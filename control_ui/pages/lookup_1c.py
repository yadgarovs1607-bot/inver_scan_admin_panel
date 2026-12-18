"""Вкладка «Сверка 1С» (v1.1.0): авто-выгрузка терминалов, встроенная таблица сверки (как в Excel),
общая сумма расхождения по ЛСП в шапке, 4-я вкладка «Разбор ЛСП» (чистые расхождения после
автоматического взаимозачёта пересорта), миниатюрные нижние вкладки листов и детализация
штрихкода по локациям/сотрудникам (2× клик)."""

from __future__ import annotations

import io
import math
import re
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import openpyxl
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import control_engine
from control_ui.constants import fmt_qty
from ui_icons import make_icon, make_status_dot


_PERESORT_STOP = {
    "шт", "гр", "г", "кг", "мл", "л", "см", "мм", "уп", "пач", "бут", "бан",
    "для", "дет", "детск", "детский", "детская", "детское", "детские", "с", "и", "в", "на", "по",
}

_GENERIC_TYPE_TOKENS = {
    "зубная", "паста", "щетка", "щётка", "шампунь", "гель", "крем", "мыло", "порошок",
    "масло", "пюре", "каша", "смесь", "сок", "подгузники", "подгузник", "трусики",
    "салфетки", "салфетка", "бутылочка", "бутылочки", "бутылка", "пустышка", "пустышки",
    "соска", "соски", "освежитель", "воздуха", "баллон", "сменный", "дезодорант",
    "антиперспирант", "спрей", "роликовый", "жидкое", "кусковое", "влажные", "бумажные",
    "средство", "кондиционер", "бальзам", "молочко", "лосьон", "пена", "пенка", "тоник",
    "маска", "скраб", "лак", "краска", "бритва", "одноразовая", "мужская", "женская",
    "волос", "зубов", "тела", "лица", "рук", "душа", "стирки", "мытья", "посуды",
    "уборки", "носа", "ухода", "против", "без", "интимной", "гигиены", "купания",
    "рулет", "печенье", "вафли", "конфеты", "шоколад", "батончик", "чай", "сырок",
    "йогурт", "глазированный", "питьевой", "прорезыватели", "прорезыватель", "аспиратор",
    "молокоотсос", "посуда", "набор", "наборы", "держатель", "контейнер", "ложка",
    "сухая", "молочная", "подогреватель", "электрический", "стиральный", "автомат",
    "брюки", "трико", "футболка", "платье", "куртка", "костюм", "двойка", "комплект",
    "колготки", "носки", "шапка", "кепка", "обувь", "кроссовки", "сандалии", "тапочки",
    "игрушка", "машинка", "кукла", "мягкая", "батарейка", "батарейки", "тетрадь", "ручка",
}

_MODEL_COLOR_ART_RE = re.compile(r"^([A-Z]\d{4,6})[A-Z]{2}\d{2,3}$")
_PURE_NUM_OR_F_RE = re.compile(r"^(?:\d+|F\d{6,})$")


def _fmt_lsp_money(val: float, signed: bool = False) -> str:
    """Форматирует денежную сумму ЛСП с пробелами между разрядами (например, -13 000 000)."""
    try:
        num = int(round(float(val or 0.0)))
    except Exception:
        num = 0
    if num == 0:
        return "0"
    prefix = "+" if (signed and num > 0) else ("-" if num < 0 else "")
    return f"{prefix}{abs(num):,}".replace(",", " ")


def _name_tokens_local(name: str) -> List[str]:
    clean = re.sub(r"[^A-Za-zА-Яа-яЁё0-9]+", " ", (name or "").lower()).strip()
    out: List[str] = []
    for tok in clean.split():
        if len(tok) < 2 or tok.isdigit() or tok in _PERESORT_STOP:
            continue
        if re.fullmatch(r"\d+(?:г|гр|мл|л|кг|шт|см|мм|м|ml|gr|kg)", tok):
            continue
        out.append(tok)
    return out


def _model_art_prefix(art: str) -> str:
    """Возвращает модельный префикс только для структурированных артикулов (например, C00027BK001 -> C00027).
    Для последовательных числовых (8447472) и F-кодов (F203300700119) возвращает пустую строку,
    чтобы исключить ложные совпадения несвязанных товаров."""
    if not art or _PURE_NUM_OR_F_RE.fullmatch(art):
        return ""
    m = _MODEL_COLOR_ART_RE.fullmatch(art)
    if m:
        return m.group(1)
    if "_" in art:
        base = art.split("_", 1)[0]
        if len(base) >= 5:
            return base
    return ""


def _lookup_item_meta(
    bc: str,
    catalog_by_bc: Dict[str, dict],
    ostatka_map: Dict[str, dict],
    fallback_name: str = "",
) -> Tuple[str, str, str, str, float]:
    """Возвращает (product_name, article, department, product_type, unit_lsp) для штрихкода."""
    cat = catalog_by_bc.get(bc) or {}
    ost = ostatka_map.get(bc) or {}
    pname = str(
        fallback_name
        or cat.get("product_name")
        or cat.get("name")
        or ost.get("product_name")
        or ost.get("name")
        or ""
    ).strip()
    art = str(cat.get("article") or ost.get("article") or "").strip()
    dept = str(cat.get("department") or ost.get("department") or "").strip()
    ptype = str(cat.get("product_type") or cat.get("vid") or ost.get("product_type") or "").strip()
    try:
        lsp = float(cat.get("lsp") or ost.get("lsp") or 0.0)
    except Exception:
        lsp = 0.0
    return pname, art, dept, ptype, lsp


def compute_sverka_lsp_totals(
    rows_all: List[tuple],
    catalog_by_bc: Dict[str, dict],
    ostatka_map: Dict[str, dict],
) -> Tuple[float, float, float]:
    """Считает общие суммы (baza_lsp, fact_lsp, net_diff_lsp = fact_lsp - baza_lsp)."""
    baza_lsp = 0.0
    fact_lsp = 0.0
    for bc, b_qty, s_qty, _diff, _name in rows_all:
        cat = catalog_by_bc.get(bc) or {}
        ost = ostatka_map.get(bc) or {}
        try:
            unit_lsp = float(cat.get("lsp") or ost.get("lsp") or 0.0)
        except Exception:
            unit_lsp = 0.0
        if unit_lsp > 0.0:
            baza_lsp += float(b_qty) * unit_lsp
            fact_lsp += float(s_qty) * unit_lsp
    return round(baza_lsp, 2), round(fact_lsp, 2), round(fact_lsp - baza_lsp, 2)


def compute_net_lsp_discrepancies(
    rows_diff: List[tuple],
    catalog_by_bc: Dict[str, dict],
    ostatka_map: Dict[str, dict],
) -> dict:
    """Строгий алгоритм взаимозачёта Авто-Пересорта v2 (инвертированный индекс O(N)).

    Защита от ложных пар:
      - Разные отделы или разные виды товара (Вид товара) -> ВЕТО
      - Товар с ценой не закрывается товаром без цены; разница ЛСП > 2% -> ВЕТО
      - Последовательные артикулы 1С (F20330..., 8447...) не дают ложный префиксный бонус
      - Общие слова категории (зубная паста, шампунь, гель) не закрывают разные бренды
    """
    shortages: List[dict] = []
    surpluses: List[dict] = []

    for bc, b_qty, s_qty, diff, name in rows_diff:
        if abs(diff) < 1e-9:
            continue
        pname, art, dept, ptype, lsp = _lookup_item_meta(bc, catalog_by_bc, ostatka_map, name)
        is_unknown = (not pname) or pname.lower().startswith("неизвестный товар")
        rec = {
            "barcode": bc,
            "b_qty": float(b_qty),
            "s_qty": float(s_qty),
            "orig_diff": float(diff),
            "name": pname or "Неизвестный товар",
            "article": art,
            "department": dept,
            "product_type": ptype,
            "lsp": lsp,
            "is_unknown": is_unknown,
        }
        if diff < 0:
            shortages.append(rec)
        else:
            surpluses.append(rec)

    def _prep(item: dict):
        toks = _name_tokens_local(item["name"])
        spec_set = {t for t in toks if t not in _GENERIC_TYPE_TOKENS}
        art = re.sub(r"\s+", "", item["article"].upper())
        art_mod = _model_art_prefix(art)
        return (
            float(item["lsp"] or 0.0),
            item["department"].lower(),
            item["product_type"].lower(),
            art,
            art_mod,
            toks,
            set(toks),
            spec_set,
            " ".join(toks),
            bool(item["is_unknown"]),
        )

    sh_meta = [_prep(x) for x in shortages]
    su_meta = [_prep(x) for x in surpluses]

    # Инвертированный индекс: по словам, по точному артикулу и по модельному префиксу одежды
    tok_to_su: Dict[str, List[int]] = {}
    art_exact_to_su: Dict[str, List[int]] = {}
    art_mod_to_su: Dict[str, List[int]] = {}
    for ui, (_lsp, _dept, _pt, art, art_mod, _toks, tset, _spec, _joined, is_unk) in enumerate(su_meta):
        if is_unk:
            continue
        for tk in tset:
            tok_to_su.setdefault(tk, []).append(ui)
        if len(art) >= 4:
            art_exact_to_su.setdefault(art, []).append(ui)
        if art_mod:
            art_mod_to_su.setdefault(art_mod, []).append(ui)

    candidates: List[tuple] = []
    for si, (lsp_a, dept_a, pt_a, art_a, art_mod_a, toks_a, tset_a, spec_a, joined_a, is_unk_a) in enumerate(sh_meta):
        if is_unk_a:
            continue
        cand_uis: set = set()
        for tk in tset_a:
            hit = tok_to_su.get(tk)
            if hit and len(hit) <= 80:
                cand_uis.update(hit)
        if len(art_a) >= 4:
            hit_e = art_exact_to_su.get(art_a)
            if hit_e:
                cand_uis.update(hit_e)
        if art_mod_a:
            hit_m = art_mod_to_su.get(art_mod_a)
            if hit_m and len(hit_m) <= 60:
                cand_uis.update(hit_m)
        if not cand_uis:
            continue

        sh = shortages[si]
        for ui in cand_uis:
            lsp_b, dept_b, pt_b, art_b, art_mod_b, toks_b, tset_b, spec_b, joined_b, is_unk_b = su_meta[ui]
            if is_unk_b:
                continue

            # Вето №1: разные отделы
            if dept_a and dept_b and dept_a != dept_b:
                continue

            # Вето №2: строгий контроль ЛСП (цена vs без цены -> запрет; разница > 2% -> запрет)
            if (lsp_a > 0) != (lsp_b > 0):
                continue
            price_bonus = 0.0
            if lsp_a > 0 and lsp_b > 0:
                rel = abs(lsp_a - lsp_b) / max(lsp_a, lsp_b)
                if rel > 0.02:
                    continue
                price_bonus = 0.22 if rel <= 0.001 else 0.14

            exact_art_match = bool(len(art_a) >= 4 and art_a == art_b)

            # Вето №3: разные Виды товара (если известны из каталога и артикулы разные)
            if not exact_art_match and pt_a and pt_b and pt_a != pt_b:
                continue

            inter = tset_a & tset_b
            spec_inter = spec_a & spec_b

            # Вето №4: защита от разных брендов (если у обоих товаров есть отличительные/брендовые слова,
            # они обязаны пересекаться хотя бы по 1 отличительному слову — общие «зубная паста» не считаются)
            if not exact_art_match and spec_a and spec_b and not spec_inter:
                continue

            art_score = 0.0
            if exact_art_match:
                art_score = 0.96
            elif art_mod_a and art_mod_a == art_mod_b and inter:
                # Структурированный модельный артикул (например, C00027BK001 <-> C00027DB001) + общее слово в названии
                art_score = 0.88

            if not inter and art_score < 0.85:
                continue

            min_score = 0.68 if (lsp_a > 0 and lsp_b > 0) else 0.75

            if toks_a and toks_b:
                jaccard = len(inter) / max(1, len(tset_a | tset_b))
                # Бонус за совпадение начала названия даём только если среди совпавших слов
                # есть отличительное (брендовое) слово или оба названия состоят из общих слов
                lead_match = 0
                lead_has_spec = False
                for w1, w2 in zip(toks_a[:3], toks_b[:3]):
                    if w1 == w2:
                        lead_match += 1
                        if w1 not in _GENERIC_TYPE_TOKENS:
                            lead_has_spec = True
                    else:
                        break
                if lead_has_spec or (not spec_a and not spec_b) or len(spec_inter) >= 1:
                    lead_bonus = 0.18 if lead_match >= 2 else (0.10 if lead_match == 1 else 0.0)
                else:
                    lead_bonus = 0.0

                base_part = 0.45 * jaccard + lead_bonus + price_bonus
                if base_part + 0.35 < min_score and art_score < min_score:
                    continue
                if art_score >= 0.95:
                    score = round(art_score, 3)
                else:
                    sm = SequenceMatcher(None, joined_a, joined_b)
                    if base_part + 0.35 * sm.quick_ratio() < min_score and art_score < min_score:
                        continue
                    name_score = base_part + 0.35 * sm.ratio()
                    score = round(min(0.99, max(name_score, art_score)), 3)
            else:
                score = round(art_score, 3)

            if score >= min_score:
                su = surpluses[ui]
                comp_qty = min(abs(sh["orig_diff"]), su["orig_diff"])
                unit_lsp = lsp_a or lsp_b
                candidates.append((score, comp_qty * max(unit_lsp, 1.0), si, ui))

    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)

    rem_sh = [abs(x["orig_diff"]) for x in shortages]
    rem_su = [x["orig_diff"] for x in surpluses]
    closed_sh = [0.0] * len(shortages)
    closed_su = [0.0] * len(surpluses)
    closed_pairs = 0
    closed_qty_total = 0.0
    closed_lsp_total = 0.0
    closed_pairs_list: List[dict] = []

    for score_val, _w, si, ui in candidates:
        if rem_sh[si] <= 1e-9 or rem_su[ui] <= 1e-9:
            continue
        comp = min(rem_sh[si], rem_su[ui])
        rem_sh[si] = round(rem_sh[si] - comp, 4)
        rem_su[ui] = round(rem_su[ui] - comp, 4)
        closed_sh[si] = round(closed_sh[si] + comp, 4)
        closed_su[ui] = round(closed_su[ui] + comp, 4)
        closed_pairs += 1
        closed_qty_total += comp
        sh_it = shortages[si]
        su_it = surpluses[ui]
        unit_lsp = sh_it["lsp"] or su_it["lsp"]
        closed_lsp_total += comp * unit_lsp
        closed_pairs_list.append({
            "score_pct": int(round(score_val * 100)),
            "short_bc": sh_it["barcode"],
            "short_name": sh_it["name"],
            "short_lsp": sh_it["lsp"],
            "surp_bc": su_it["barcode"],
            "surp_name": su_it["name"],
            "surp_lsp": su_it["lsp"],
            "comp_qty": comp,
            "comp_lsp": round(comp * unit_lsp, 2),
        })

    net_rows: List[dict] = []
    short_lsp_sum = 0.0
    surp_lsp_sum = 0.0
    short_cnt = 0
    surp_cnt = 0

    for si, item in enumerate(shortages):
        if rem_sh[si] <= 1e-9:
            continue
        net_diff = -rem_sh[si]
        net_lsp = round(net_diff * item["lsp"], 2)
        short_lsp_sum += net_lsp
        short_cnt += 1
        net_rows.append({
            "barcode": item["barcode"],
            "b_qty": item["b_qty"],
            "s_qty": item["s_qty"],
            "orig_diff": item["orig_diff"],
            "net_diff": net_diff,
            "closed_qty": closed_sh[si],
            "unit_lsp": item["lsp"],
            "net_lsp": net_lsp,
            "name": item["name"],
        })

    for ui, item in enumerate(surpluses):
        if rem_su[ui] <= 1e-9:
            continue
        net_diff = rem_su[ui]
        net_lsp = round(net_diff * item["lsp"], 2)
        surp_lsp_sum += net_lsp
        surp_cnt += 1
        net_rows.append({
            "barcode": item["barcode"],
            "b_qty": item["b_qty"],
            "s_qty": item["s_qty"],
            "orig_diff": item["orig_diff"],
            "net_diff": net_diff,
            "closed_qty": closed_su[ui],
            "unit_lsp": item["lsp"],
            "net_lsp": net_lsp,
            "name": item["name"],
        })

    net_rows.sort(key=lambda r: (abs(r["net_lsp"]), abs(r["net_diff"])), reverse=True)
    zero_lsp_cnt = sum(1 for r in net_rows if float(r.get("unit_lsp") or 0.0) <= 0.0)

    return {
        "rows": net_rows,
        "closed_pairs": closed_pairs,
        "closed_pairs_list": closed_pairs_list,
        "closed_qty": round(closed_qty_total, 4),
        "closed_lsp": round(closed_lsp_total, 2),
        "short_cnt": short_cnt,
        "surp_cnt": surp_cnt,
        "short_lsp": round(short_lsp_sum, 2),
        "surp_lsp": round(surp_lsp_sum, 2),
        "net_lsp": round(short_lsp_sum + surp_lsp_sum, 2),
        "zero_lsp_cnt": zero_lsp_cnt,
    }


def build_sverka_export_xlsx(base_xlsx_bytes: bytes, lsp_res: dict) -> bytes:
    """Добавляет в готовый Excel сверки листы «Разбор_ЛСП» (чистые расхождения без пересорта)
    и «Пересорт_Закрыто» (взаимозачтённые пары), сохраняя исходные листы сверки без изменений."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.load_workbook(io.BytesIO(base_xlsx_bytes))
    try:
        # Удаляем старые листы разбора, если они уже присутствовали
        for old_name in ("Разбор_ЛСП", "Пересорт_Закрыто"):
            if old_name in wb.sheetnames:
                del wb[old_name]

        thin = Side(style="thin", color="CBD5E1")
        border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
        hdr_fill = PatternFill("solid", fgColor="1E3A5F")
        hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        tot_fill = PatternFill("solid", fgColor="F1F5F9")
        tot_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
        red_fill = PatternFill("solid", fgColor="FEE2E2")
        red_font = Font(name="Calibri", size=10, bold=True, color="B91C1C")
        blu_fill = PatternFill("solid", fgColor="DBEAFE")
        blu_font = Font(name="Calibri", size=10, bold=True, color="005A9E")
        grn_font = Font(name="Calibri", size=10, bold=True, color="15803D")
        reg_font = Font(name="Calibri", size=10, color="0F172A")

        # ------------------------------------------------------------------
        # Лист 3: Разбор_ЛСП (чистые расхождения после авто-пересорта)
        # ------------------------------------------------------------------
        ws_lsp = wb.create_sheet(title="Разбор_ЛСП")
        headers_lsp = [
            "Штрихкод",
            "База",
            "Подсчёт",
            "Разница",
            "Цена ЛСП",
            "Сумма ЛСП",
            "Закрыто пересортом",
            "Наименование",
        ]
        ws_lsp.append(headers_lsp)
        ws_lsp.row_dimensions[1].height = 24
        for col_i in range(1, len(headers_lsp) + 1):
            c = ws_lsp.cell(row=1, column=col_i)
            c.fill = hdr_fill
            c.font = hdr_font
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = border_all

        net_rows = list((lsp_res or {}).get("rows") or [])
        for r_idx, it in enumerate(net_rows, start=2):
            net_diff = float(it.get("net_diff") or 0.0)
            unit_lsp = float(it.get("unit_lsp") or 0.0)
            net_lsp = float(it.get("net_lsp") or 0.0)
            closed_qty = float(it.get("closed_qty") or 0.0)

            vals = (
                str(it.get("barcode") or ""),
                float(it.get("b_qty") or 0.0),
                float(it.get("s_qty") or 0.0),
                net_diff,
                unit_lsp,
                net_lsp,
                closed_qty if closed_qty > 1e-9 else 0.0,
                str(it.get("name") or ""),
            )
            for col_i, val in enumerate(vals, start=1):
                cell = ws_lsp.cell(row=r_idx, column=col_i, value=val)
                cell.font = reg_font
                cell.border = border_all
                if col_i == 1:
                    cell.number_format = "@"
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                elif col_i in (2, 3, 7):
                    cell.number_format = "#,##0.###"
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif col_i == 4:
                    cell.number_format = "+#,##0.###;-#,##0.###;0"
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif col_i == 5:
                    cell.number_format = "#,##0"
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif col_i == 6:
                    cell.number_format = "+#,##0;-#,##0;0"
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")

                if col_i in (4, 6):
                    if net_diff < -1e-9:
                        cell.fill = red_fill
                        cell.font = red_font
                    elif net_diff > 1e-9:
                        cell.fill = blu_fill
                        cell.font = blu_font

        # Строка ИТОГО для Разбор_ЛСП
        tot_r = len(net_rows) + 2
        ws_lsp.cell(row=tot_r, column=1, value="ИТОГО").font = tot_font
        if net_rows:
            ws_lsp.cell(row=tot_r, column=2, value=f"=SUM(B2:B{tot_r - 1})").number_format = "#,##0.###"
            ws_lsp.cell(row=tot_r, column=3, value=f"=SUM(C2:C{tot_r - 1})").number_format = "#,##0.###"
            ws_lsp.cell(row=tot_r, column=4, value=f"=SUM(D2:D{tot_r - 1})").number_format = "+#,##0.###;-#,##0.###;0"
            ws_lsp.cell(row=tot_r, column=6, value=f"=SUM(F2:F{tot_r - 1})").number_format = "+#,##0;-#,##0;0"
            ws_lsp.cell(row=tot_r, column=7, value=f"=SUM(G2:G{tot_r - 1})").number_format = "#,##0.###"
        else:
            ws_lsp.cell(row=tot_r, column=6, value=0).number_format = "#,##0"
        closed_pairs_cnt = int((lsp_res or {}).get("closed_pairs") or 0)
        ws_lsp.cell(
            row=tot_r,
            column=8,
            value=f"Чистых позиций: {len(net_rows)} • Скрыто пересортом: {closed_pairs_cnt} пар",
        )
        for col_i in range(1, len(headers_lsp) + 1):
            c = ws_lsp.cell(row=tot_r, column=col_i)
            c.fill = tot_fill
            c.font = tot_font
            c.border = border_all
            if col_i in (2, 3, 4, 5, 6, 7):
                c.alignment = Alignment(horizontal="right", vertical="center")
        ws_lsp.freeze_panes = "A2"
        ws_lsp.auto_filter.ref = f"A1:{get_column_letter(len(headers_lsp))}{max(1, len(net_rows) + 1)}"
        for col_i, width in enumerate((18, 11, 11, 12, 13, 16, 18, 52), start=1):
            ws_lsp.column_dimensions[get_column_letter(col_i)].width = width

        # ------------------------------------------------------------------
        # Лист 4: Пересорт_Закрыто (все взаимозачтённые пары для прозрачности)
        # ------------------------------------------------------------------
        ws_pr = wb.create_sheet(title="Пересорт_Закрыто")
        headers_pr = [
            "Совп. %",
            "Штрихкод (−)",
            "Недостача (−)",
            "ЛСП (−)",
            "Штрихкод (+)",
            "Излишек (+)",
            "ЛСП (+)",
            "Закрыто шт",
            "Сумма ЛСП",
        ]
        ws_pr.append(headers_pr)
        ws_pr.row_dimensions[1].height = 24
        for col_i in range(1, len(headers_pr) + 1):
            c = ws_pr.cell(row=1, column=col_i)
            c.fill = hdr_fill
            c.font = hdr_font
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = border_all

        pairs = list((lsp_res or {}).get("closed_pairs_list") or [])
        for r_idx, p in enumerate(pairs, start=2):
            vals = (
                int(p.get("score_pct") or 0),
                str(p.get("short_bc") or ""),
                str(p.get("short_name") or ""),
                float(p.get("short_lsp") or 0.0),
                str(p.get("surp_bc") or ""),
                str(p.get("surp_name") or ""),
                float(p.get("surp_lsp") or 0.0),
                float(p.get("comp_qty") or 0.0),
                float(p.get("comp_lsp") or 0.0),
            )
            for col_i, val in enumerate(vals, start=1):
                cell = ws_pr.cell(row=r_idx, column=col_i, value=val)
                cell.font = reg_font
                cell.border = border_all
                if col_i == 1:
                    cell.number_format = '0"%"'
                    cell.font = blu_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_i in (2, 5):
                    cell.number_format = "@"
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                elif col_i in (4, 7):
                    cell.number_format = "#,##0"
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif col_i == 8:
                    cell.number_format = "#,##0.###"
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_i == 9:
                    cell.number_format = "#,##0"
                    cell.font = grn_font
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")

        tot_p = len(pairs) + 2
        ws_pr.cell(row=tot_p, column=1, value="ИТОГО")
        ws_pr.cell(row=tot_p, column=3, value=f"Закрыто пар пересорта: {len(pairs)}")
        if pairs:
            ws_pr.cell(row=tot_p, column=8, value=f"=SUM(H2:H{tot_p - 1})").number_format = "#,##0.###"
            ws_pr.cell(row=tot_p, column=9, value=f"=SUM(I2:I{tot_p - 1})").number_format = "#,##0"
        else:
            ws_pr.cell(row=tot_p, column=8, value=0)
            ws_pr.cell(row=tot_p, column=9, value=0)
        for col_i in range(1, len(headers_pr) + 1):
            c = ws_pr.cell(row=tot_p, column=col_i)
            c.fill = tot_fill
            c.font = tot_font
            c.border = border_all
            if col_i == 8:
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif col_i == 9:
                c.alignment = Alignment(horizontal="right", vertical="center")
        ws_pr.freeze_panes = "A2"
        ws_pr.auto_filter.ref = f"A1:{get_column_letter(len(headers_pr))}{max(1, len(pairs) + 1)}"
        for col_i, width in enumerate((10, 17, 42, 12, 17, 42, 12, 13, 15), start=1):
            ws_pr.column_dimensions[get_column_letter(col_i)].width = width

        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()
    finally:
        wb.close()


class _OneCSpinnerWidget(QWidget):
    """Классический жёлтый сегментный спиннер в стиле 1С («Отчет формируется...»)."""

    def __init__(self, parent: Optional[QWidget] = None, size: int = 34) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._step = 0
        self._timer = QTimer(self)
        self._timer.setInterval(95)
        self._timer.timeout.connect(self._advance)

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _advance(self) -> None:
        self._step = (self._step + 1) % 10
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r_outer = min(cx, cy) - 2.0
        r_inner = r_outer * 0.52
        segments = 10
        for i in range(segments):
            dist = (self._step - i) % segments
            if dist == 0:
                color = QColor("#FACC15")
            elif dist == 1:
                color = QColor("#FDE047")
            elif dist == 2:
                color = QColor("#FEF08A")
            else:
                color = QColor("#FEF9C3")
            angle = (i * 360.0 / segments) * math.pi / 180.0
            x1 = cx + r_inner * math.cos(angle)
            y1 = cy + r_inner * math.sin(angle)
            x2 = cx + r_outer * math.cos(angle)
            y2 = cy + r_outer * math.sin(angle)
            pen = QPen(color, 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.drawLine(int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2)))


class _ReportLoadingOverlay(QFrame):
    """Плавающая карточка поверх таблицы в стиле 1С: спиннер + «Отчет формируется...»."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("OneCLoadingCard")
        self._dark = False
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(14)
        shadow.setOffset(0, 3)
        shadow.setColor(QColor(15, 23, 42, 55))
        self.setGraphicsEffect(shadow)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 12, 22, 12)
        lay.setSpacing(14)

        self.spinner = _OneCSpinnerWidget(self, size=34)
        self.lbl_text = QLabel("Отчет формируется...")
        self.lbl_text.setStyleSheet(
            "color: #1E293B; font-size: 10.5pt; font-weight: 600; background: transparent; border: none;"
        )
        lay.addWidget(self.spinner)
        lay.addWidget(self.lbl_text)
        self.setFixedHeight(58)
        self.setMinimumWidth(260)
        self.set_dark_mode(False)
        self.hide()

    def set_dark_mode(self, dark: bool) -> None:
        self._dark = bool(dark)
        if dark:
            self.setStyleSheet(
                "QFrame#OneCLoadingCard { background: #20242C; border: 1px solid #3B404E; border-radius: 4px; }"
            )
            self.lbl_text.setStyleSheet(
                "color: #F3F4F6; font-size: 10.5pt; font-weight: 600; background: transparent; border: none;"
            )
        else:
            self.setStyleSheet(
                "QFrame#OneCLoadingCard { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 4px; }"
            )
            self.lbl_text.setStyleSheet(
                "color: #111827; font-size: 10.5pt; font-weight: 600; background: transparent; border: none;"
            )

    def show_message(self, text: str = "Отчет формируется...") -> None:
        self.lbl_text.setText(text)
        self.adjustSize()
        self.reposition()
        self.spinner.start()
        self.show()
        self.raise_()

    def hide_overlay(self) -> None:
        self.spinner.stop()
        self.hide()

    def reposition(self) -> None:
        p = self.parentWidget()
        if not p:
            return
        w = max(260, self.sizeHint().width())
        h = self.height()
        x = max(16, (p.width() - w) // 2)
        y = max(16, min(90, (p.height() - h) // 3))
        self.setGeometry(x, y, w, h)


class _OverlayHostWidget(QFrame):
    """Контейнер таблицы, который автоматически центрирует _ReportLoadingOverlay при resize."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.overlay: Optional[_ReportLoadingOverlay] = None

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.overlay and self.overlay.isVisible():
            self.overlay.reposition()


def _parse_sverka_xlsx_rows(xlsx_bytes: bytes) -> Tuple[List[tuple], List[tuple]]:
    """Читает оба листа (Tafovut и Faqat_Farqlar) из готового Excel-файла сверки."""
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True, data_only=False)
    try:
        sheets = wb.sheetnames
        rows_all: List[tuple] = []
        rows_diff: List[tuple] = []

        def _read_sheet(ws) -> List[tuple]:
            out: List[tuple] = []
            for idx, r in enumerate(ws.iter_rows(values_only=True)):
                if idx == 0:
                    continue
                if not r or len(r) < 4:
                    continue
                bc = control_engine.clean_barcode(r[0])
                if not bc:
                    continue
                try:
                    b_qty = float(r[1] or 0.0)
                except Exception:
                    b_qty = 0.0
                try:
                    s_qty = float(r[2] or 0.0)
                except Exception:
                    s_qty = 0.0
                diff = round(s_qty - b_qty, 4)
                name = str(r[4] or "").strip() if len(r) > 4 else ""
                out.append((bc, b_qty, s_qty, diff, name))
            return out

        if sheets:
            rows_all = _read_sheet(wb[sheets[0]])
        if len(sheets) >= 2:
            rows_diff = _read_sheet(wb[sheets[1]])
        else:
            rows_diff = [r for r in rows_all if abs(r[3]) >= 1e-9]
        return rows_all, rows_diff
    finally:
        wb.close()


class Lookup1CMixin:
    def _build_lookup_tab(self) -> QWidget:
        self._sverka_rows_all: List[tuple] = []
        self._sverka_rows_diff: List[tuple] = []
        self._sverka_lsp_rows: List[dict] = []
        self._sverka_lsp_summary: dict = {}
        self._sverka_lsp_filter_mode: str = "all"  # "all" | "short" | "surp"
        self._sverka_baza_lsp: float = 0.0
        self._sverka_fact_lsp: float = 0.0
        self._sverka_net_lsp: float = 0.0
        self._sverka_xlsx_bytes: Optional[bytes] = None
        self._sverka_filename: str = ""
        self._sverka_stats: dict = {}
        self._sverka_in_progress: bool = False
        self._sverka_lsp_in_progress: bool = False
        self._sverka_poll_started: float = 0.0
        self._sverka_detail_bc: str = ""
        self._sverka_active_sheet: int = 0  # 0=Все позиции, 1=Только разницы, 2=Детали, 3=Разбор ЛСП

        self._sverka_sync_timer = QTimer(self)
        self._sverka_sync_timer.setInterval(1200)
        self._sverka_sync_timer.timeout.connect(self._poll_silent_upload_before_sverka)

        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)

        # 1. Шапка: Загрузка ostatka.xlsx + кнопка «Сделать сверку»
        ost_card = QFrame()
        ost_card.setObjectName("Card")
        ost_row = QHBoxLayout(ost_card)
        ost_row.setContentsMargins(12, 9, 12, 9)
        ost_row.setSpacing(10)

        self.btn_load_ost = QPushButton(" Загрузить ostatka.xlsx")
        self.btn_load_ost.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_ost.clicked.connect(self._on_load_ostatka)

        self.lbl_ost_status = QLabel("Остатки 1C не загружены")
        self.lbl_ost_status.setObjectName("SverkaMuted")

        self.btn_run_sverka = QPushButton(" Сделать сверку")
        self.btn_run_sverka.setObjectName("DangerPrimary")
        self.btn_run_sverka.setEnabled(False)
        self.btn_run_sverka.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run_sverka.setToolTip(
            "Автоматически выгрузить незавершённые терминалы в бот и построить таблицу сверки с 1С"
        )
        self.btn_run_sverka.clicked.connect(self._on_run_full_sverka)

        ost_row.addWidget(self.btn_load_ost)
        ost_row.addWidget(self.lbl_ost_status, 1)
        ost_row.addWidget(self.btn_run_sverka)
        lay.addWidget(ost_card)

        # 2. Зелёная лента успеха (выгрузка всех терминалов в бот)
        self.sverka_banner = QFrame()
        self.sverka_banner.setObjectName("SverkaBanner")
        self.sverka_banner.setVisible(False)
        b_lay = QHBoxLayout(self.sverka_banner)
        b_lay.setContentsMargins(12, 6, 10, 6)
        b_lay.setSpacing(8)
        self.lbl_sverka_banner_ic = QLabel()
        self.lbl_sverka_banner_ic.setFixedSize(16, 16)
        self.lbl_sverka_banner_ic.setStyleSheet("background: transparent; border: none;")
        self.lbl_sverka_banner = QLabel("")
        self.lbl_sverka_banner.setObjectName("SverkaBannerText")
        self.btn_close_sverka_banner = QPushButton()
        self.btn_close_sverka_banner.setObjectName("IconBtn")
        self.btn_close_sverka_banner.setFixedSize(22, 22)
        self.btn_close_sverka_banner.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close_sverka_banner.clicked.connect(lambda: self.sverka_banner.setVisible(False))
        b_lay.addWidget(self.lbl_sverka_banner_ic)
        b_lay.addWidget(self.lbl_sverka_banner, 1)
        b_lay.addWidget(self.btn_close_sverka_banner)
        lay.addWidget(self.sverka_banner)

        # 3. Основной контейнер отчёта (Тулбар + Таблицы + Нижние мини-листы как в Excel)
        self.sverka_host = _OverlayHostWidget()
        self.sverka_host.setObjectName("TableCard")
        host_lay = QVBoxLayout(self.sverka_host)
        host_lay.setContentsMargins(1, 1, 1, 1)
        host_lay.setSpacing(0)

        # 3.1 Верхняя панель над таблицей: Поиск + Сводка + Кликабельная сумма ЛСП + Экспорт в Excel
        tb_bar = QFrame()
        tb_bar.setObjectName("SverkaToolbar")
        tb_lay = QHBoxLayout(tb_bar)
        tb_lay.setContentsMargins(10, 6, 10, 6)
        tb_lay.setSpacing(8)

        self.inp_sverka_filter = QLineEdit()
        self.inp_sverka_filter.setFixedHeight(28)
        self.inp_sverka_filter.setMaximumWidth(260)
        self.inp_sverka_filter.setPlaceholderText("Фильтр по штрихкоду / названию...")
        self.inp_sverka_filter.setClearButtonEnabled(True)
        self.inp_sverka_filter.textChanged.connect(self._render_sverka_tables)

        self.lbl_sverka_stats = QLabel("Нажмите «Сделать сверку», чтобы построить отчёт по филиалу")
        self.lbl_sverka_stats.setObjectName("SverkaMuted")

        self.lbl_sverka_lsp_sep = QLabel("•")
        self.lbl_sverka_lsp_sep.setStyleSheet(
            "color: #94A3B8; font-size: 9pt; font-weight: 700; border: none; background: transparent;"
        )
        self.lbl_sverka_lsp_sep.setVisible(False)

        # Кликабельная ссылка общей суммы ЛСП рядом с «Излишков» (без фона кнопки)
        self.btn_sverka_lsp = QPushButton("")
        self.btn_sverka_lsp.setFlat(True)
        self.btn_sverka_lsp.setVisible(False)
        self.btn_sverka_lsp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sverka_lsp.clicked.connect(self._on_open_lsp_breakdown)

        self.btn_export_sverka_xlsx = QPushButton(" Экспорт в Excel")
        self.btn_export_sverka_xlsx.setObjectName("ExcelGreen")
        self.btn_export_sverka_xlsx.setFixedHeight(28)
        self.btn_export_sverka_xlsx.setEnabled(False)
        self.btn_export_sverka_xlsx.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_sverka_xlsx.setToolTip("Сохранить готовую сверку в файл Excel (.xlsx)")
        self.btn_export_sverka_xlsx.clicked.connect(self._on_export_sverka_excel)

        tb_lay.addWidget(self.inp_sverka_filter)
        tb_lay.addWidget(self.lbl_sverka_stats)
        tb_lay.addWidget(self.lbl_sverka_lsp_sep)
        tb_lay.addWidget(self.btn_sverka_lsp)
        tb_lay.addStretch(1)
        tb_lay.addWidget(self.btn_export_sverka_xlsx)
        host_lay.addWidget(tb_bar)

        # 3.2 Стек из 4 листов: [0] Все позиции, [1] Только разницы, [2] Детали, [3] Разбор ЛСП
        self.sverka_stack = QStackedWidget()

        self.tbl_sverka_all = self._create_sverka_table()
        self.tbl_sverka_diff = self._create_sverka_table()

        # Лист 3: Детализация выбранного штрихкода (кто и на каких локациях считал)
        detail_page = QWidget()
        det_lay = QVBoxLayout(detail_page)
        det_lay.setContentsMargins(10, 8, 10, 8)
        det_lay.setSpacing(8)

        det_hdr = QHBoxLayout()
        det_hdr.setSpacing(8)
        self.lbl_detail_title = QLabel("Выберите штрихкод двойным кликом в таблице сверки")
        self.lbl_detail_title.setStyleSheet("font-size: 10pt; font-weight: 700;")
        self.lbl_detail_metrics = QLabel("")
        self.lbl_detail_metrics.setObjectName("SverkaMuted")
        self.btn_detail_refresh = QPushButton(" Обновить")
        self.btn_detail_refresh.setFixedHeight(26)
        self.btn_detail_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_detail_refresh.clicked.connect(self._refresh_active_lookup)
        det_hdr.addWidget(self.lbl_detail_title, 1)
        det_hdr.addWidget(self.lbl_detail_metrics)
        det_hdr.addWidget(self.btn_detail_refresh)
        det_lay.addLayout(det_hdr)

        self.tbl_detail_locs = QTableWidget(0, 5)
        self.tbl_detail_locs.setHorizontalHeaderLabels(
            ["Локация", "Сотрудник", "Отдел", "Кол-во", "Статус сеанса"]
        )
        self.tbl_detail_locs.setAlternatingRowColors(True)
        self.tbl_detail_locs.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_detail_locs.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_detail_locs.verticalHeader().setVisible(False)
        self.tbl_detail_locs.verticalHeader().setDefaultSectionSize(28)
        dh = self.tbl_detail_locs.horizontalHeader()
        dh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        dh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        det_lay.addWidget(self.tbl_detail_locs, 1)

        # Лист 4: Чистый разбор ЛСП (без пересорта — только незакрытые товары 1-к-1)
        lsp_page = QWidget()
        lsp_lay = QVBoxLayout(lsp_page)
        lsp_lay.setContentsMargins(0, 0, 0, 0)
        lsp_lay.setSpacing(0)

        lsp_hdr_bar = QFrame()
        lsp_hdr_bar.setObjectName("SverkaLspBar")
        lsp_hdr_lay = QHBoxLayout(lsp_hdr_bar)
        lsp_hdr_lay.setContentsMargins(10, 5, 10, 5)
        lsp_hdr_lay.setSpacing(6)

        self.lbl_lsp_summary = QLabel("Нажмите на сумму ЛСП в шапке для расчёта чистых расхождений")
        self.lbl_lsp_summary.setObjectName("SverkaMuted")

        self.btn_lsp_flt_all = QPushButton("Все")
        self.btn_lsp_flt_short = QPushButton(" Недостачи")
        self.btn_lsp_flt_surp = QPushButton(" Излишки")
        self.btn_lsp_flt_closed = QPushButton(" Закрыто (0)")
        for mode_key, btn_f in (
            ("all", self.btn_lsp_flt_all),
            ("short", self.btn_lsp_flt_short),
            ("surp", self.btn_lsp_flt_surp),
            ("closed", self.btn_lsp_flt_closed),
        ):
            btn_f.setCheckable(True)
            btn_f.setFixedHeight(24)
            btn_f.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_f.clicked.connect(lambda _=False, m=mode_key: self._set_lsp_filter_mode(m))

        lsp_hdr_lay.addWidget(self.lbl_lsp_summary, 1)
        lsp_hdr_lay.addWidget(self.btn_lsp_flt_all)
        lsp_hdr_lay.addWidget(self.btn_lsp_flt_short)
        lsp_hdr_lay.addWidget(self.btn_lsp_flt_surp)
        lsp_hdr_lay.addWidget(self.btn_lsp_flt_closed)
        lsp_lay.addWidget(lsp_hdr_bar)

        self.tbl_sverka_lsp = QTableWidget(0, 6)
        self.tbl_sverka_lsp.setHorizontalHeaderLabels(
            ["Штрихкод", "База", "Подсчёт", "Разница", "Сумма ЛСП", "Наименование"]
        )
        self.tbl_sverka_lsp.setAlternatingRowColors(True)
        self.tbl_sverka_lsp.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_sverka_lsp.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_sverka_lsp.verticalHeader().setVisible(False)
        self.tbl_sverka_lsp.verticalHeader().setDefaultSectionSize(26)
        lh = self.tbl_sverka_lsp.horizontalHeader()
        lh.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        lh.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        lh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        lh.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        lh.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        lh.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.tbl_sverka_lsp.setColumnWidth(0, 140)
        self.tbl_sverka_lsp.setColumnWidth(1, 76)
        self.tbl_sverka_lsp.setColumnWidth(2, 76)
        self.tbl_sverka_lsp.setColumnWidth(3, 82)
        self.tbl_sverka_lsp.setColumnWidth(4, 128)
        self.tbl_sverka_lsp.cellDoubleClicked.connect(self._on_lsp_row_double_clicked)
        lsp_lay.addWidget(self.tbl_sverka_lsp, 1)

        self.sverka_stack.addWidget(self.tbl_sverka_all)
        self.sverka_stack.addWidget(self.tbl_sverka_diff)
        self.sverka_stack.addWidget(detail_page)
        self.sverka_stack.addWidget(lsp_page)
        host_lay.addWidget(self.sverka_stack, 1)

        # 3.3 Нижняя миниатюрная панель листов (в стиле Excel footer sheet tabs)
        sheet_bar = QFrame()
        sheet_bar.setObjectName("SverkaSheetBar")
        sheet_bar.setFixedHeight(28)
        sh_lay = QHBoxLayout(sheet_bar)
        sh_lay.setContentsMargins(6, 0, 8, 0)
        sh_lay.setSpacing(2)

        self.btn_sheet_all = QPushButton("Все позиции")
        self.btn_sheet_diff = QPushButton("Только разницы")
        self.btn_sheet_detail = QPushButton("Детали")
        self.btn_sheet_detail.setVisible(False)
        self.btn_sheet_lsp = QPushButton(" Разбор ЛСП")
        self.btn_sheet_lsp.setVisible(False)

        for idx, b in enumerate((
            self.btn_sheet_all,
            self.btn_sheet_diff,
            self.btn_sheet_detail,
            self.btn_sheet_lsp,
        )):
            b.setCheckable(True)
            b.setFixedHeight(26)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=idx: self._switch_sverka_sheet(i))
            sh_lay.addWidget(b)

        self.lbl_sheet_hint = QLabel("2× клик по штрихкоду — локации • Клик по ЛСП — разбор без пересорта")
        self.lbl_sheet_hint.setObjectName("SverkaMuted")
        sh_lay.addStretch(1)
        sh_lay.addWidget(self.lbl_sheet_hint)
        host_lay.addWidget(sheet_bar)

        # Плавающий 1С-индикатор «Отчет формируется...»
        self._sverka_overlay = _ReportLoadingOverlay(self.sverka_host)
        self.sverka_host.overlay = self._sverka_overlay

        lay.addWidget(self.sverka_host, 1)
        self._apply_lsp_filter_btn_styles()
        self._switch_sverka_sheet(0)
        return w

    def _create_sverka_table(self) -> QTableWidget:
        tbl = QTableWidget(0, 5)
        tbl.setHorizontalHeaderLabels(["Штрихкод", "База", "Подсчёт", "Разница", "Наименование"])
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tbl.verticalHeader().setVisible(False)
        tbl.verticalHeader().setDefaultSectionSize(26)
        h = tbl.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        tbl.setColumnWidth(0, 145)
        tbl.setColumnWidth(1, 88)
        tbl.setColumnWidth(2, 88)
        tbl.setColumnWidth(3, 94)
        tbl.cellDoubleClicked.connect(lambda r, c, t=tbl: self._on_sverka_row_double_clicked(t, r))
        return tbl

    def _refresh_lookup_theme(self, dark: bool) -> None:
        muted = "#9CA3AF" if dark else "#4B5563"
        red_ic = "#F87171" if dark else "#B91C1C"
        grn_ic = "#4ADE80" if dark else "#15803D"
        blu_ic = "#38BDF8" if dark else "#0284C7"

        if hasattr(self, "_sverka_overlay"):
            self._sverka_overlay.set_dark_mode(dark)
        if hasattr(self, "btn_load_ost"):
            self.btn_load_ost.setIcon(make_icon("folder_open", red_ic, 15))
        if hasattr(self, "btn_run_sverka"):
            ic_name = "clock" if getattr(self, "_sverka_in_progress", False) else "bar_chart"
            self.btn_run_sverka.setIcon(make_icon(ic_name, "#FFFFFF", 15))
        if hasattr(self, "btn_export_sverka_xlsx"):
            self.btn_export_sverka_xlsx.setIcon(make_icon("download", "#FFFFFF", 14))
        if hasattr(self, "btn_detail_refresh"):
            self.btn_detail_refresh.setIcon(make_icon("refresh", muted, 14))
        if hasattr(self, "lbl_sverka_banner_ic"):
            self.lbl_sverka_banner_ic.setPixmap(make_icon("check_circle", grn_ic, 15).pixmap(15, 15))
        if hasattr(self, "btn_close_sverka_banner"):
            self.btn_close_sverka_banner.setIcon(make_icon("x_close", grn_ic, 12))
        if hasattr(self, "btn_sheet_detail"):
            self.btn_sheet_detail.setIcon(make_icon("map_pin", red_ic, 13))
        if hasattr(self, "btn_sheet_lsp"):
            self.btn_sheet_lsp.setIcon(make_icon("coins", red_ic, 13))
        if hasattr(self, "btn_lsp_flt_short"):
            self.btn_lsp_flt_short.setIcon(make_status_dot("#EF4444" if dark else "#DC2626", 9))
        if hasattr(self, "btn_lsp_flt_surp"):
            self.btn_lsp_flt_surp.setIcon(make_status_dot(blu_ic, 9))
        if hasattr(self, "btn_lsp_flt_closed"):
            is_cl_act = getattr(self, "_sverka_lsp_filter_mode", "all") == "closed"
            self.btn_lsp_flt_closed.setIcon(make_icon("swap", "#FFFFFF" if is_cl_act else muted, 13))

        self._apply_sheet_tab_styles()
        self._apply_lsp_filter_btn_styles()
        if hasattr(self, "btn_sverka_lsp") and self.btn_sverka_lsp.isVisible():
            self._update_header_lsp_badge()
        if getattr(self, "_sverka_rows_all", None):
            self._render_sverka_tables()

    def _apply_sheet_tab_styles(self) -> None:
        dark = getattr(self, "_dark_mode", False)
        if dark:
            active_css = (
                "QPushButton { background: #181A1F; color: #FCA5A5; border: 1px solid #2E333E; "
                "border-top: none; border-bottom: 2px solid #EF4444; border-radius: 0px; "
                "padding: 2px 12px; font-size: 8.5pt; font-weight: 700; min-height: 0; }"
            )
            idle_css = (
                "QPushButton { background: #1C1F26; color: #9CA3AF; border: 1px solid transparent; "
                "border-radius: 0px; padding: 2px 12px; font-size: 8.5pt; font-weight: 600; min-height: 0; }"
                "QPushButton:hover { background: #262A34; color: #F3F4F6; }"
            )
        else:
            active_css = (
                "QPushButton { background: #FFFFFF; color: #B91C1C; border: 1px solid #CBD5E1; "
                "border-top: none; border-bottom: 2px solid #DC2626; border-radius: 0px; "
                "padding: 2px 12px; font-size: 8.5pt; font-weight: 700; min-height: 0; }"
            )
            idle_css = (
                "QPushButton { background: #E5E7EB; color: #4B5563; border: 1px solid transparent; "
                "border-radius: 0px; padding: 2px 12px; font-size: 8.5pt; font-weight: 600; min-height: 0; }"
                "QPushButton:hover { background: #F3F4F6; color: #111827; }"
            )
        for idx, b in enumerate((
            self.btn_sheet_all,
            self.btn_sheet_diff,
            self.btn_sheet_detail,
            self.btn_sheet_lsp,
        )):
            is_act = (idx == self._sverka_active_sheet)
            b.setChecked(is_act)
            b.setStyleSheet(active_css if is_act else idle_css)

    def _apply_lsp_filter_btn_styles(self) -> None:
        dark = getattr(self, "_dark_mode", False)
        act_css = (
            "QPushButton { background: #B91C1C; color: #FFFFFF; border: 1px solid #991B1B; "
            "border-radius: 3px; padding: 1px 9px; font-size: 8pt; font-weight: 700; min-height: 0; }"
        )
        if dark:
            idle_css = (
                "QPushButton { background: #262A34; color: #D1D5DB; border: 1px solid #3B404E; "
                "border-radius: 3px; padding: 1px 9px; font-size: 8pt; font-weight: 600; min-height: 0; }"
                "QPushButton:hover { background: #323744; color: #FFFFFF; }"
            )
        else:
            idle_css = (
                "QPushButton { background: #FFFFFF; color: #374151; border: 1px solid #CBD5E1; "
                "border-radius: 3px; padding: 1px 9px; font-size: 8pt; font-weight: 600; min-height: 0; }"
                "QPushButton:hover { background: #F3F4F6; }"
            )
        for mode_key, btn_f in (
            ("all", self.btn_lsp_flt_all),
            ("short", self.btn_lsp_flt_short),
            ("surp", self.btn_lsp_flt_surp),
            ("closed", self.btn_lsp_flt_closed),
        ):
            is_act = (mode_key == self._sverka_lsp_filter_mode)
            btn_f.setChecked(is_act)
            btn_f.setStyleSheet(act_css if is_act else idle_css)
        if hasattr(self, "btn_lsp_flt_closed"):
            muted = "#9CA3AF" if dark else "#4B5563"
            self.btn_lsp_flt_closed.setIcon(
                make_icon("swap", "#FFFFFF" if self._sverka_lsp_filter_mode == "closed" else muted, 13)
            )

    def _set_lsp_filter_mode(self, mode: str) -> None:
        self._sverka_lsp_filter_mode = mode
        self._apply_lsp_filter_btn_styles()
        self._render_lsp_breakdown_table()

    def _switch_sverka_sheet(self, idx: int) -> None:
        self._sverka_active_sheet = idx
        self.sverka_stack.setCurrentIndex(idx)
        self._apply_sheet_tab_styles()

    def _update_header_lsp_badge(self) -> None:
        """Обновляет кликабельную ссылку общей суммы ЛСП рядом со статистикой сверки."""
        diff_lsp = self._sverka_net_lsp
        baza_txt = _fmt_lsp_money(self._sverka_baza_lsp, signed=False)
        fact_txt = _fmt_lsp_money(self._sverka_fact_lsp, signed=False)
        diff_txt = _fmt_lsp_money(diff_lsp, signed=True)

        self.btn_sverka_lsp.setText(f"ЛСП: {diff_txt}")
        self.btn_sverka_lsp.setToolTip(
            f"База 1С: {baza_txt} сум\n"
            f"Подсчёт: {fact_txt} сум\n"
            f"Разница (Подсчёт - База): {diff_txt} сум\n\n"
            f"Нажмите, чтобы открыть Разбор ЛСП (без пересорта)"
        )
        dm = getattr(self, "_dark_mode", False)
        if diff_lsp < -0.5:
            fg, hov = ("#F87171", "#FCA5A5") if dm else ("#B91C1C", "#DC2626")
        elif diff_lsp > 0.5:
            fg, hov = ("#38BDF8", "#7DD3FC") if dm else ("#0284C7", "#0369A1")
        else:
            fg, hov = ("#4ADE80", "#86EFAC") if dm else ("#15803D", "#16A34A")

        self.btn_sverka_lsp.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {fg}; border: none; "
            f"padding: 0 2px; min-height: 0; font-size: 10.5pt; font-weight: 800; "
            f"text-decoration: underline; }}"
            f"QPushButton:hover {{ color: {hov}; background: transparent; border: none; }}"
            f"QPushButton:pressed {{ color: {fg}; background: transparent; border: none; }}"
            f"QPushButton:disabled {{ color: #94A3B8; background: transparent; border: none; }}"
        )
        self.lbl_sverka_lsp_sep.setVisible(True)
        self.btn_sverka_lsp.setVisible(True)

    # =========================================================================
    # Загрузка ostatka.xlsx для текущего филиала
    # =========================================================================
    def _load_saved_branch_ostatka(self, branch: str) -> None:
        def _ok(res) -> None:
            if self._current_branch != branch:
                return
            ost_map, meta = res
            self._ostatka_map = ost_map or {}
            self._ostatka_meta = meta
            if self._ostatka_map and meta:
                fname = meta.get("filename") or "ostatka.xlsx"
                dt = meta.get("loaded_at") or ""
                self.lbl_ost_status.setText(
                    f"Остатки 1C ({branch}): {len(self._ostatka_map):,} поз. • {fname} ({dt})".replace(",", " ")
                )
                self.btn_run_sverka.setEnabled(True)
            else:
                self.lbl_ost_status.setText(f"Остатки 1C для {branch} не загружены")
                self.btn_run_sverka.setEnabled(False)

        self._start_worker(control_engine.load_branch_ostatka, _ok, lambda _e: None, branch)

    def _on_load_ostatka(self) -> None:
        if not self._current_branch:
            return
        br = self._current_branch
        path_str, _ = QFileDialog.getOpenFileName(
            self, f"Выберите ostatka.xlsx для филиала {br}", "", "Excel (*.xlsx)"
        )
        if not path_str:
            return
        self.btn_load_ost.setEnabled(False)
        self.btn_run_sverka.setEnabled(False)
        self.lbl_ost_status.setText(f"Загрузка ostatka.xlsx для {br}...")

        def _ok(res) -> None:
            self.btn_load_ost.setEnabled(True)
            if self._current_branch != br:
                return
            ost_map, meta = res
            self._ostatka_map = ost_map
            self._ostatka_meta = meta
            fname = meta.get("filename") or Path(path_str).name
            dt = meta.get("loaded_at") or ""
            self.lbl_ost_status.setText(
                f"Остатки 1C ({br}): {len(ost_map):,} поз. • {fname} ({dt})".replace(",", " ")
            )
            self.btn_run_sverka.setEnabled(True)

        def _err(e: str) -> None:
            self.btn_load_ost.setEnabled(True)
            self.lbl_ost_status.setText(f"Ошибка файла: {e}")

        self._start_worker(control_engine.save_branch_ostatka, _ok, _err, br, Path(path_str))

    # =========================================================================
    # Шаг 1–3: Тихая выгрузка всех незавершённых ПК -> Автоматическая сверка в таблицу
    # =========================================================================
    def _on_run_full_sverka(self) -> None:
        if not self._current_branch or self._sverka_in_progress:
            return
        br = self._current_branch
        ost_bytes = control_engine.get_branch_ostatka_bytes(br)
        if not ost_bytes:
            QMessageBox.warning(self, "Нет остатков", f"Сначала загрузите ostatka.xlsx для филиала {br}.")
            return

        self._sverka_in_progress = True
        self.btn_run_sverka.setEnabled(False)
        self.btn_run_sverka.setText(" Сверка...")
        self.btn_run_sverka.setIcon(make_icon("clock", "#FFFFFF", 15))
        self.btn_export_sverka_xlsx.setEnabled(False)
        self.lbl_sverka_lsp_sep.setVisible(False)
        self.btn_sverka_lsp.setVisible(False)
        self.btn_sheet_lsp.setVisible(False)
        self._sverka_lsp_rows = []
        self._sverka_lsp_summary = {}
        self.sverka_banner.setVisible(False)

        sessions = getattr(self, "_last_sessions", []) or []
        need_silent_upload = any(not bool(s.get("is_uploaded")) for s in sessions)

        if need_silent_upload:
            self._sverka_overlay.show_message("Отправка данных терминалов в бот...")
            self._sverka_poll_started = time.time()

            def _force_ok(res: dict) -> None:
                if self._current_branch != br:
                    self._abort_sverka_ui()
                    return
                pending_online = int(res.get("pending_online") or 0)
                if pending_online <= 0:
                    self._show_sverka_sync_banner("Все файлы терминалов отправлены в бот")
                    self._execute_reconcile_table(br, ost_bytes)
                else:
                    self._sverka_sync_timer.start()

            def _force_err(_e: str) -> None:
                self._execute_reconcile_table(br, ost_bytes)

            self._start_worker(
                control_engine.send_session_action,
                _force_ok,
                _force_err,
                "force_upload_all",
                "",
                br,
            )
        else:
            self._execute_reconcile_table(br, ost_bytes)

    def _poll_silent_upload_before_sverka(self) -> None:
        if not self._sverka_in_progress or not self._current_branch:
            self._sverka_sync_timer.stop()
            return
        br = self._current_branch

        def _ok(data: dict) -> None:
            if not self._sverka_in_progress or self._current_branch != br:
                self._sverka_sync_timer.stop()
                return
            self._render_branch_status(data, skip_shelf_map=True)
            summary = data.get("summary") or {}
            tot = int(summary.get("total_sessions") or 0)
            up = int(summary.get("uploaded_count") or 0)
            elapsed = time.time() - self._sverka_poll_started
            if (tot > 0 and up >= tot) or elapsed >= 12.0:
                self._sverka_sync_timer.stop()
                self._show_sverka_sync_banner(
                    f"Все файлы терминалов отправлены в бот ({up} из {max(tot, up)})"
                )
                ost_bytes = control_engine.get_branch_ostatka_bytes(br)
                if ost_bytes:
                    self._execute_reconcile_table(br, ost_bytes)
                else:
                    self._abort_sverka_ui()

        self._start_worker(control_engine.fetch_branch_status, _ok, lambda _e: None, br)

    def _show_sverka_sync_banner(self, text: str) -> None:
        self.lbl_sverka_banner.setText(text)
        self.sverka_banner.setVisible(True)

    def _execute_reconcile_table(self, br: str, ost_bytes: bytes) -> None:
        self._sverka_overlay.show_message("Отчет формируется...")
        cat_snap = dict(getattr(self, "_catalog_by_bc", None) or {})
        ost_snap = dict(getattr(self, "_ostatka_map", None) or {})

        def _work():
            xlsx_bytes, fname, stats = control_engine.run_branch_reconcile(br, ost_bytes)
            rows_all, rows_diff = _parse_sverka_xlsx_rows(xlsx_bytes)
            baza_lsp, fact_lsp, net_lsp = compute_sverka_lsp_totals(rows_all, cat_snap, ost_snap)
            return xlsx_bytes, fname, stats, rows_all, rows_diff, baza_lsp, fact_lsp, net_lsp

        def _ok(res) -> None:
            self._sverka_in_progress = False
            self._sverka_overlay.hide_overlay()
            self.btn_run_sverka.setEnabled(True)
            self.btn_run_sverka.setText(" Сделать сверку")
            self.btn_run_sverka.setIcon(make_icon("bar_chart", "#FFFFFF", 15))
            if self._current_branch != br:
                return
            xlsx_bytes, fname, stats, rows_all, rows_diff, baza_lsp, fact_lsp, net_lsp = res
            self._sverka_xlsx_bytes = xlsx_bytes
            self._sverka_filename = fname
            self._sverka_stats = stats or {}
            self._sverka_rows_all = rows_all
            self._sverka_rows_diff = rows_diff
            self._sverka_baza_lsp = baza_lsp
            self._sverka_fact_lsp = fact_lsp
            self._sverka_net_lsp = net_lsp
            self.btn_export_sverka_xlsx.setEnabled(True)

            matched = stats.get("matched", stats.get("match_cnt", 0))
            short = stats.get("shortage_count", stats.get("short_cnt", 0))
            surp = stats.get("surplus_count", stats.get("surplus_cnt", 0))
            self.lbl_sverka_stats.setText(
                f"Всего: {len(rows_all):,}  •  Совпало: {matched}  •  "
                f"Недостач: {short}  •  Излишков: {surp}".replace(",", " ")
            )
            self._update_header_lsp_badge()
            self.btn_sheet_all.setText(f"Все позиции ({len(rows_all)})")
            self.btn_sheet_diff.setText(f"Только разницы ({len(rows_diff)})")
            self._render_sverka_tables()
            self._switch_sverka_sheet(0)

        def _err(e: str) -> None:
            self._abort_sverka_ui()
            QMessageBox.warning(self, "Ошибка сверки", str(e))

        self._start_worker(_work, _ok, _err)

    def _abort_sverka_ui(self) -> None:
        self._sverka_sync_timer.stop()
        self._sverka_in_progress = False
        self._sverka_lsp_in_progress = False
        self._sverka_overlay.hide_overlay()
        self.btn_run_sverka.setEnabled(bool(self._ostatka_map))
        self.btn_run_sverka.setText(" Сделать сверку")
        self.btn_run_sverka.setIcon(make_icon("bar_chart", "#FFFFFF", 15))

    # =========================================================================
    # Отрисовка таблиц (Все позиции + Только разницы + Разбор ЛСП)
    # =========================================================================
    def _render_sverka_tables(self) -> None:
        q = self.inp_sverka_filter.text().strip().lower()
        self._fill_sverka_table(self.tbl_sverka_all, self._sverka_rows_all, q)
        self._fill_sverka_table(self.tbl_sverka_diff, self._sverka_rows_diff, q)
        if self._sverka_lsp_rows:
            self._render_lsp_breakdown_table()

    def _fill_sverka_table(self, tbl: QTableWidget, src_rows: List[tuple], query: str) -> None:
        if query:
            rows = [r for r in src_rows if query in r[0].lower() or query in r[4].lower()]
        else:
            rows = src_rows

        tbl.setUpdatesEnabled(False)
        try:
            tbl.setRowCount(len(rows))
            dm = getattr(self, "_dark_mode", False)
            red_bg = QColor("#3B1519" if dm else "#FEE2E2")
            red_fg = QColor("#FCA5A5" if dm else "#B91C1C")
            grn_bg = QColor("#102B20" if dm else "#DCFCE7")
            grn_fg = QColor("#4ADE80" if dm else "#15803D")
            bold_font = QFont()
            bold_font.setBold(True)

            for r_i, (bc, b_qty, s_qty, diff, name) in enumerate(rows):
                c0 = QTableWidgetItem(bc)
                c1 = QTableWidgetItem(fmt_qty(b_qty))
                c2 = QTableWidgetItem(fmt_qty(s_qty))
                sign = "+" if diff > 0 else ""
                c3 = QTableWidgetItem(f"{sign}{fmt_qty(diff)}" if abs(diff) >= 1e-9 else "0")
                c4 = QTableWidgetItem(name)

                c1.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                c2.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                c3.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                if diff < -1e-9:
                    c3.setBackground(red_bg)
                    c3.setForeground(red_fg)
                    c3.setFont(bold_font)
                elif diff > 1e-9:
                    c3.setBackground(grn_bg)
                    c3.setForeground(grn_fg)
                    c3.setFont(bold_font)

                tbl.setItem(r_i, 0, c0)
                tbl.setItem(r_i, 1, c1)
                tbl.setItem(r_i, 2, c2)
                tbl.setItem(r_i, 3, c3)
                tbl.setItem(r_i, 4, c4)
        finally:
            tbl.setUpdatesEnabled(True)

    # =========================================================================
    # ФИШКА v1.1.0: Клик по сумме ЛСП -> Авто-Пересорт -> 4-я вкладка «Разбор ЛСП»
    # =========================================================================
    def _on_open_lsp_breakdown(self) -> None:
        if not self._current_branch or not self._sverka_rows_all or self._sverka_lsp_in_progress:
            return
        if self.btn_sheet_lsp.isVisible() and self._sverka_lsp_summary:
            self._switch_sverka_sheet(3)
            return

        br = self._current_branch
        self._sverka_lsp_in_progress = True
        self.btn_sverka_lsp.setEnabled(False)
        self._sverka_overlay.show_message("Отчет формируется...")

        rows_diff_snap = list(self._sverka_rows_diff)
        cat_snap = dict(getattr(self, "_catalog_by_bc", None) or {})
        ost_snap = dict(getattr(self, "_ostatka_map", None) or {})

        def _work():
            return compute_net_lsp_discrepancies(rows_diff_snap, cat_snap, ost_snap)

        def _ok(res: dict) -> None:
            self._sverka_lsp_in_progress = False
            self.btn_sverka_lsp.setEnabled(True)
            self._sverka_overlay.hide_overlay()
            if self._current_branch != br:
                return
            self._sverka_lsp_rows = res.get("rows") or []
            self._sverka_lsp_summary = res
            self._sverka_lsp_filter_mode = "all"
            self._apply_lsp_filter_btn_styles()

            closed_pairs = int(res.get("closed_pairs") or 0)
            zero_lsp_cnt = int(res.get("zero_lsp_cnt") or 0)
            short_lsp_txt = _fmt_lsp_money(res.get("short_lsp", 0.0), signed=True)
            surp_lsp_txt = _fmt_lsp_money(res.get("surp_lsp", 0.0), signed=True)
            net_lsp_txt = _fmt_lsp_money(res.get("net_lsp", 0.0), signed=True)
            zero_note = f"  •  без ЛСП: {zero_lsp_cnt}" if zero_lsp_cnt > 0 else ""

            self.lbl_lsp_summary.setText(
                f"Чистых: {len(self._sverka_lsp_rows)} (пересорт: {closed_pairs})  •  "
                f"Нед.: {short_lsp_txt}  •  Изл.: {surp_lsp_txt}  •  Итого: {net_lsp_txt}{zero_note}"
            )
            self.btn_lsp_flt_closed.setText(f" Закрыто ({closed_pairs})")
            self.btn_sheet_lsp.setText(f" Разбор ЛСП ({len(self._sverka_lsp_rows)})")
            self.btn_sheet_lsp.setVisible(True)
            self._render_lsp_breakdown_table()
            self._switch_sverka_sheet(3)

        def _err(e: str) -> None:
            self._sverka_lsp_in_progress = False
            self.btn_sverka_lsp.setEnabled(True)
            self._sverka_overlay.hide_overlay()
            QMessageBox.warning(self, "Ошибка расчёта ЛСП", str(e))

        self._start_worker(_work, _ok, _err)

    def _render_lsp_breakdown_table(self) -> None:
        q = self.inp_sverka_filter.text().strip().lower()
        mode = self._sverka_lsp_filter_mode
        tbl = self.tbl_sverka_lsp
        lh = tbl.horizontalHeader()

        if mode == "closed":
            pairs = list(self._sverka_lsp_summary.get("closed_pairs_list") or [])
            if q:
                pairs = [
                    p for p in pairs
                    if q in f"{p['short_bc']} {p['short_name']} {p['surp_bc']} {p['surp_name']}".lower()
                ]
            tbl.setUpdatesEnabled(False)
            try:
                tbl.setColumnCount(7)
                tbl.setHorizontalHeaderLabels([
                    "Совп.", "Недостача (−)", "ЛСП (−)", "Излишек (+)", "ЛСП (+)", "Закрыто шт", "Сумма ЛСП"
                ])
                lh.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
                lh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
                lh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
                lh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
                lh.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
                lh.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
                lh.setSectionResizeMode(6, QHeaderView.ResizeMode.Interactive)
                tbl.setColumnWidth(0, 62)
                tbl.setColumnWidth(2, 92)
                tbl.setColumnWidth(4, 92)
                tbl.setColumnWidth(5, 86)
                tbl.setColumnWidth(6, 118)

                tbl.setRowCount(len(pairs))
                dm = getattr(self, "_dark_mode", False)
                blu_fg = QColor("#38BDF8" if dm else "#0284C7")
                grn_fg = QColor("#4ADE80" if dm else "#15803D")
                bold_f = QFont()
                bold_f.setBold(True)
                for r_i, p in enumerate(pairs):
                    vals = (
                        f"{p['score_pct']}%",
                        f"{p['short_name']} [{p['short_bc']}]",
                        _fmt_lsp_money(p["short_lsp"]),
                        f"{p['surp_name']} [{p['surp_bc']}]",
                        _fmt_lsp_money(p["surp_lsp"]),
                        fmt_qty(p["comp_qty"]),
                        _fmt_lsp_money(p["comp_lsp"]),
                    )
                    for c_i, v in enumerate(vals):
                        it_c = QTableWidgetItem(v)
                        if c_i in (0, 5):
                            it_c.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        elif c_i in (2, 4, 6):
                            it_c.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                        if c_i == 0:
                            it_c.setForeground(blu_fg)
                            it_c.setFont(bold_f)
                        elif c_i == 6:
                            it_c.setForeground(grn_fg)
                            it_c.setFont(bold_f)
                        tbl.setItem(r_i, c_i, it_c)
            finally:
                tbl.setUpdatesEnabled(True)
            return

        rows = []
        for r in self._sverka_lsp_rows:
            if mode == "short" and r["net_diff"] >= 0:
                continue
            if mode == "surp" and r["net_diff"] <= 0:
                continue
            if q and (q not in r["barcode"].lower() and q not in r["name"].lower()):
                continue
            rows.append(r)

        tbl.setUpdatesEnabled(False)
        try:
            if tbl.columnCount() != 6:
                tbl.setColumnCount(6)
                tbl.setHorizontalHeaderLabels(
                    ["Штрихкод", "База", "Подсчёт", "Разница", "Сумма ЛСП", "Наименование"]
                )
                lh.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
                lh.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
                lh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
                lh.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
                lh.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
                lh.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
                tbl.setColumnWidth(0, 140)
                tbl.setColumnWidth(1, 76)
                tbl.setColumnWidth(2, 76)
                tbl.setColumnWidth(3, 82)
                tbl.setColumnWidth(4, 128)
            tbl.setRowCount(len(rows))
            dm = getattr(self, "_dark_mode", False)
            red_bg = QColor("#3B1519" if dm else "#FEE2E2")
            red_fg = QColor("#FCA5A5" if dm else "#B91C1C")
            blu_bg = QColor("#0F2438" if dm else "#E0F2FE")
            blu_fg = QColor("#38BDF8" if dm else "#0284C7")
            bold_font = QFont()
            bold_font.setBold(True)

            for r_i, it in enumerate(rows):
                net_diff = it["net_diff"]
                net_lsp = it["net_lsp"]
                sign_d = "+" if net_diff > 0 else ""

                c0 = QTableWidgetItem(it["barcode"])
                c1 = QTableWidgetItem(fmt_qty(it["b_qty"]))
                c2 = QTableWidgetItem(fmt_qty(it["s_qty"]))
                c3 = QTableWidgetItem(f"{sign_d}{fmt_qty(net_diff)}")
                c4 = QTableWidgetItem(_fmt_lsp_money(net_lsp, signed=True))
                c5 = QTableWidgetItem(it["name"])

                for col_item in (c1, c2, c3, c4):
                    col_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                if it.get("closed_qty", 0.0) > 1e-9:
                    tip = (
                        f"Исходная разница: {fmt_qty(it['orig_diff'])} шт.\n"
                        f"Закрыто пересортом: {fmt_qty(it['closed_qty'])} шт.\n"
                        f"Чистый остаток: {sign_d}{fmt_qty(net_diff)} шт."
                    )
                    c3.setToolTip(tip)
                    c4.setToolTip(tip)

                if net_diff < -1e-9:
                    c3.setBackground(red_bg)
                    c3.setForeground(red_fg)
                    c3.setFont(bold_font)
                    c4.setBackground(red_bg)
                    c4.setForeground(red_fg)
                    c4.setFont(bold_font)
                elif net_diff > 1e-9:
                    c3.setBackground(blu_bg)
                    c3.setForeground(blu_fg)
                    c3.setFont(bold_font)
                    c4.setBackground(blu_bg)
                    c4.setForeground(blu_fg)
                    c4.setFont(bold_font)

                tbl.setItem(r_i, 0, c0)
                tbl.setItem(r_i, 1, c1)
                tbl.setItem(r_i, 2, c2)
                tbl.setItem(r_i, 3, c3)
                tbl.setItem(r_i, 4, c4)
                tbl.setItem(r_i, 5, c5)
        finally:
            tbl.setUpdatesEnabled(True)

    def _on_lsp_row_double_clicked(self, row: int, _col: int) -> None:
        """Двойной клик в 4-й вкладке «Разбор ЛСП» открывает 3-ю вкладку локаций штрихкода."""
        if self._sverka_lsp_filter_mode == "closed":
            return
        tbl = self.tbl_sverka_lsp
        if not self._current_branch or row < 0 or row >= tbl.rowCount():
            return
        it_bc = tbl.item(row, 0)
        if not it_bc:
            return
        bc = it_bc.text().strip()
        if not bc:
            return
        baza_txt = tbl.item(row, 1).text() if tbl.item(row, 1) else "0"
        cnt_txt = tbl.item(row, 2).text() if tbl.item(row, 2) else "0"
        diff_txt = tbl.item(row, 3).text() if tbl.item(row, 3) else "0"
        lsp_txt = tbl.item(row, 4).text() if tbl.item(row, 4) else "0"
        name_txt = tbl.item(row, 5).text() if tbl.item(row, 5) else ""

        self._sverka_detail_bc = bc
        self._pending_lookup_query = bc
        self.btn_sheet_detail.setText(f" {bc}")
        self.btn_sheet_detail.setVisible(True)
        self._switch_sverka_sheet(2)

        title = f"{name_txt}  •  Штрихкод: {bc}" if name_txt else f"Штрихкод: {bc}"
        self.lbl_detail_title.setText(title)
        self.lbl_detail_metrics.setText(
            f"База 1С: {baza_txt}   |   Подсчёт: {cnt_txt}   |   Разница: {diff_txt}   |   ЛСП: {lsp_txt}"
        )
        self._load_barcode_locations(bc)

    # =========================================================================
    # Шаг 4: Кнопка «Экспорт в Excel»
    # =========================================================================
    def _on_export_sverka_excel(self) -> None:
        if not self._sverka_xlsx_bytes or not self._current_branch:
            return
        br = self._current_branch
        fname = self._sverka_filename or f"Sverka_{br}.xlsx"
        save_path, _ = QFileDialog.getSaveFileName(
            self, f"Сохранить сверку 1С ({br})", fname, "Excel (*.xlsx)"
        )
        if not save_path:
            return
        if not save_path.lower().endswith(".xlsx"):
            save_path += ".xlsx"

        base_bytes = self._sverka_xlsx_bytes
        existing_lsp = dict(self._sverka_lsp_summary) if self._sverka_lsp_summary else None
        rows_diff_snap = list(self._sverka_rows_diff)
        cat_snap = dict(getattr(self, "_catalog_by_bc", None) or {})
        ost_snap = dict(getattr(self, "_ostatka_map", None) or {})

        self.btn_export_sverka_xlsx.setEnabled(False)
        self._sverka_overlay.show_message("Экспорт в Excel (с Разбором ЛСП)...")

        def _work():
            lsp_res = existing_lsp
            if lsp_res is None:
                lsp_res = compute_net_lsp_discrepancies(rows_diff_snap, cat_snap, ost_snap)
            out_bytes = build_sverka_export_xlsx(base_bytes, lsp_res)
            Path(save_path).write_bytes(out_bytes)
            return lsp_res

        def _ok(lsp_res: dict) -> None:
            self.btn_export_sverka_xlsx.setEnabled(True)
            self._sverka_overlay.hide_overlay()
            if self._current_branch == br and not self._sverka_lsp_summary and lsp_res:
                self._sverka_lsp_rows = lsp_res.get("rows") or []
                self._sverka_lsp_summary = lsp_res
            QMessageBox.information(
                self,
                "Файл сохранён",
                f"Файл сверки 1С для филиала {br} сохранён (включая «Разбор_ЛСП» и «Пересорт_Закрыто»):\n{save_path}",
            )

        def _err(e: str) -> None:
            self.btn_export_sverka_xlsx.setEnabled(True)
            self._sverka_overlay.hide_overlay()
            QMessageBox.critical(self, "Ошибка сохранения", str(e))

        self._start_worker(_work, _ok, _err)

    # =========================================================================
    # Шаг 5: Двойной клик по штрихкоду -> 3-я вкладка «Детали: <штрихкод>»
    # =========================================================================
    def _on_sverka_row_double_clicked(self, tbl: QTableWidget, row: int) -> None:
        if not self._current_branch or row < 0 or row >= tbl.rowCount():
            return
        it_bc = tbl.item(row, 0)
        if not it_bc:
            return
        bc = it_bc.text().strip()
        if not bc:
            return
        baza_txt = tbl.item(row, 1).text() if tbl.item(row, 1) else "0"
        cnt_txt = tbl.item(row, 2).text() if tbl.item(row, 2) else "0"
        diff_txt = tbl.item(row, 3).text() if tbl.item(row, 3) else "0"
        name_txt = tbl.item(row, 4).text() if tbl.item(row, 4) else ""

        self._sverka_detail_bc = bc
        self._pending_lookup_query = bc
        self.btn_sheet_detail.setText(f" {bc}")
        self.btn_sheet_detail.setVisible(True)
        self._switch_sverka_sheet(2)

        title = f"{name_txt}  •  Штрихкод: {bc}" if name_txt else f"Штрихкод: {bc}"
        self.lbl_detail_title.setText(title)
        self.lbl_detail_metrics.setText(
            f"База 1С: {baza_txt}   |   Подсчёт: {cnt_txt}   |   Разница: {diff_txt}"
        )
        self._load_barcode_locations(bc)

    def _load_barcode_locations(self, bc: str) -> None:
        if not self._current_branch or not bc:
            return
        br = self._current_branch
        self.btn_detail_refresh.setEnabled(False)
        self._sverka_overlay.show_message("Поиск локаций по штрихкоду...")

        def _ok(res: dict) -> None:
            self.btn_detail_refresh.setEnabled(True)
            self._sverka_overlay.hide_overlay()
            if self._current_branch != br or self._sverka_detail_bc != bc:
                return
            rows = res.get("rows") or []
            self.tbl_detail_locs.setRowCount(len(rows))
            for r_i, it in enumerate(rows):
                qty_val = it.get("qty") if it.get("qty") is not None else it.get("quantity", 0)
                is_up = bool(it.get("is_uploaded"))
                st_txt = str(it.get("status") or "").strip()
                if not st_txt:
                    st_txt = "Выгружен" if is_up else "В эфире"
                vals = (
                    str(it.get("location") or "—"),
                    str(it.get("employee") or "—"),
                    str(it.get("department") or "—"),
                    fmt_qty(qty_val),
                    st_txt,
                )
                dm_loc = getattr(self, "_dark_mode", False)
                ic_st = make_icon("check_circle", "#4ADE80" if dm_loc else "#15803D", 13) if is_up else make_status_dot("#22C55E" if dm_loc else "#16A34A", 10, ring=True)
                for c_i, v in enumerate(vals):
                    cell = QTableWidgetItem(v)
                    if c_i in (0, 3, 4):
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if c_i == 4:
                        cell.setIcon(ic_st)
                    self.tbl_detail_locs.setItem(r_i, c_i, cell)
            if not rows:
                self.tbl_detail_locs.setRowCount(1)
                empty_it = QTableWidgetItem("Этот штрихкод ещё не сканировался в текущем филиале (0 шт.)")
                empty_it.setForeground(QColor("#64748B"))
                self.tbl_detail_locs.setItem(0, 1, empty_it)

        def _err(e: str) -> None:
            self.btn_detail_refresh.setEnabled(True)
            self._sverka_overlay.hide_overlay()
            QMessageBox.warning(self, "Ошибка поиска", str(e))

        self._start_worker(control_engine.fetch_live_lookup, _ok, _err, br, bc)

    def _refresh_active_lookup(self) -> None:
        """Обновляет 3-ю вкладку детализации, если она открыта."""
        if self._sverka_detail_bc and self._current_branch:
            self._load_barcode_locations(self._sverka_detail_bc)

    def _on_lookup_done(self, _checked: bool = False, focus_input: bool = False) -> None:
        """Сброс состояния вкладки при смене филиала (совместимость с main_window.py)."""
        if hasattr(self, "_sverka_sync_timer"):
            self._sverka_sync_timer.stop()
        if hasattr(self, "_sverka_overlay"):
            self._sverka_overlay.hide_overlay()
        self._sverka_in_progress = False
        self._sverka_lsp_in_progress = False
        self._pending_lookup_query = ""
        self._sverka_detail_bc = ""
        self._sverka_rows_all = []
        self._sverka_rows_diff = []
        self._sverka_lsp_rows = []
        self._sverka_lsp_summary = {}
        self._sverka_lsp_filter_mode = "all"
        self._sverka_baza_lsp = 0.0
        self._sverka_fact_lsp = 0.0
        self._sverka_net_lsp = 0.0
        self._sverka_xlsx_bytes = None
        self._sverka_filename = ""
        if hasattr(self, "sverka_banner"):
            self.sverka_banner.setVisible(False)
        if hasattr(self, "lbl_sverka_lsp_sep"):
            self.lbl_sverka_lsp_sep.setVisible(False)
        if hasattr(self, "btn_sverka_lsp"):
            self.btn_sverka_lsp.setVisible(False)
        if hasattr(self, "btn_export_sverka_xlsx"):
            self.btn_export_sverka_xlsx.setEnabled(False)
        if hasattr(self, "inp_sverka_filter"):
            self.inp_sverka_filter.clear()
        if hasattr(self, "tbl_sverka_all"):
            self.tbl_sverka_all.setRowCount(0)
        if hasattr(self, "tbl_sverka_diff"):
            self.tbl_sverka_diff.setRowCount(0)
        if hasattr(self, "tbl_detail_locs"):
            self.tbl_detail_locs.setRowCount(0)
        if hasattr(self, "tbl_sverka_lsp"):
            self.tbl_sverka_lsp.setRowCount(0)
        if hasattr(self, "btn_sheet_detail"):
            self.btn_sheet_detail.setVisible(False)
        if hasattr(self, "btn_sheet_lsp"):
            self.btn_sheet_lsp.setVisible(False)
        if hasattr(self, "btn_sheet_all"):
            self.btn_sheet_all.setText("Все позиции")
            self.btn_sheet_diff.setText("Только разницы")
            self._switch_sverka_sheet(0)
        if hasattr(self, "lbl_sverka_stats"):
            self.lbl_sverka_stats.setText("Нажмите «Сделать сверку», чтобы построить отчёт по филиалу")
