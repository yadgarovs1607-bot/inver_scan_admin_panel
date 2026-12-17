"""Справочное окно «О программе» для InverScan Control (v1.1.0)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from control_ui.constants import APP_VERSION


def _detect_dark(parent: Optional[QWidget], dark_arg: Optional[bool]) -> bool:
    if dark_arg is not None:
        return bool(dark_arg)
    if parent is not None:
        for attr in ("_dark_mode", "dark_mode", "is_dark"):
            val = getattr(parent, attr, None)
            if isinstance(val, bool):
                return val
        try:
            return parent.palette().color(QPalette.ColorRole.Window).lightness() < 128
        except Exception:
            pass
    return False


class AboutDialog(QDialog):
    """Справочник по окнам InverScan Control, данные о версии и заметки релиза."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        dark: Optional[bool] = None,
        **kwargs,
    ) -> None:
        super().__init__(parent)
        if dark is None and "is_dark" in kwargs:
            dark = bool(kwargs["is_dark"])
        is_dark = _detect_dark(parent, dark)

        self.setWindowTitle(f"О программе InverScan Control v{APP_VERSION}")
        self.setMinimumSize(640, 560)
        self.resize(670, 610)
        self.setModal(True)

        bg = "#1E1E1E" if is_dark else "#F5F5F5"
        card_bg = "#252526" if is_dark else "#FFFFFF"
        border = "#3E3E42" if is_dark else "#D0D7DE"
        text_main = "#E5E7EB" if is_dark else "#1F2937"
        text_muted = "#9CA3AF" if is_dark else "#6B7280"
        accent = "#60A5FA" if is_dark else "#005A9E"
        rel_bg = "#1C2F4A" if is_dark else "#F0F7FF"
        rel_border = "#0E639C" if is_dark else "#BFDBFE"

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Заголовок
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(10)
        badge = QLabel("IC")
        badge.setFixedSize(36, 36)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            "background: #B91C1C; color: #FFFFFF; border: 1px solid #991B1B; "
            "border-radius: 2px; font-size: 11pt; font-weight: 800;"
        )
        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        lbl_t = QLabel(f"InverScan Control v{APP_VERSION}")
        lbl_t.setStyleSheet(f"font-size: 12pt; font-weight: 800; color: {text_main};")
        lbl_sub = QLabel("Панель управления ревизией и сверки остатков 1С (справочник по разделам)")
        lbl_sub.setStyleSheet(f"font-size: 8.5pt; color: {text_muted};")
        title_box.addWidget(lbl_t)
        title_box.addWidget(lbl_sub)
        hdr_row.addWidget(badge)
        hdr_row.addLayout(title_box, 1)
        root.addLayout(hdr_row)

        # Форматированный справочник
        browser = QTextBrowser(self)
        browser.setOpenExternalLinks(False)
        browser.setFrameShape(QFrame.Shape.Box)
        browser.setStyleSheet(
            f"QTextBrowser {{ background: {card_bg}; color: {text_main}; "
            f"border: 1px solid {border}; border-radius: 2px; padding: 10px 14px; "
            f"font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 9pt; }}"
        )

        html = f"""
        <style>
          body {{ color: {text_main}; font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 9pt; line-height: 1.45; }}
          h3 {{ color: {accent}; font-size: 9.8pt; margin: 10px 0 3px 0; }}
          p {{ margin: 0 0 8px 0; }}
          .sep {{ border-top: 1px solid {border}; margin: 10px 0; }}
          .rel {{ background: {rel_bg}; border: 1px solid {rel_border}; padding: 8px 11px; margin-top: 8px; }}
          .rel-title {{ color: {accent}; font-weight: 700; font-size: 9.2pt; margin-bottom: 4px; }}
          ul {{ margin: 3px 0 2px 16px; padding: 0; }}
          li {{ margin-bottom: 3px; }}
        </style>

        <h3 style="margin-top: 2px;">1. Выбор филиала и доступ</h3>
        <p>
          Отображает полный список торговых точек сети с индикацией открытых смен и актуальностью мастер-каталога.
          Вход в рабочую сессию филиала защищен персональным PIN-кодом старшего аудитора, который предотвращает случайное удаление данных и досрочное закрытие смены.
          В этом же разделе выполняется обновление локального кэша каталога товаров и цен ЛСП с облачного сервера.
        </p>

        <h3>2. Живой контроль</h3>
        <p>
          Центральный экран мониторинга всех подключенных терминалов филиала с автоматическим обновлением каждые 10 секунд.
          Показывает итоговые показатели подсчета, скорость сканирования, статус выгрузки файлов и предупреждения о длительных паузах сотрудников.
          Двойной клик по строке открывает детализацию сканов выбранного ПК, а инструмент рассылки позволяет отправить объявление сразу на все терминалы филиала.
        </p>

        <h3>3. Сверка с 1С и Разбор ЛСП</h3>
        <p>
          Предназначена для загрузки остатков 1С (ostatka.xlsx) и построения встроенной таблицы сверки прямо внутри программы.
          Перед расчетом система автоматически выполняет тихую довыгрузку всех незавершенных терминалов в бот и рассчитывает общую сумму расхождения по ЛСП.
          Клик по ссылке ЛСП запускает строгий алгоритм авто-пересорта (отдел, вид товара, бренд, цена до 2%) и открывает вкладку «Разбор ЛСП» с чистыми расхождениями.
          Двойной клик по любому штрихкоду показывает локации и сотрудников, а экспорт в Excel сохраняет 4 готовых листа, включая «Разбор_ЛСП» и «Пересорт_Закрыто».
        </p>

        <h3>4. Карта стеллажей</h3>
        <p>
          Визуальная матрица всех пронумерованных локаций зала и склада для мгновенного выявления пропущенных участков.
          Посчитанные стеллажи отображаются в структурированной сетке, а пропуски в нумерации между соседними полками подсвечиваются красным контуром.
          Клик по любой ячейке карты открывает полный список отсканированных товаров и ответственных сотрудников по выбранной локации.
        </p>

        <div class="rel">
          <div class="rel-title">Что нового в релизе v{APP_VERSION}</div>
          <ul>
            <li>Встроенная таблица сверки с 1С прямо в программе, 1С-индикатор формирования отчета и компактные нижние вкладки листов.</li>
            <li>Автоматическая тихая выгрузка незавершенных терминалов перед сверкой и детализация любого штрихкода по локациям двойным кликом.</li>
            <li>Кликабельная итоговая сумма ЛСП в шапке и вкладка «Разбор ЛСП» со строгим алгоритмом авто-пересорта и просмотром закрытых пар.</li>
            <li>Расширенный экспорт в Excel: в одном файле сразу 4 листа (общая сверка, только разницы, «Разбор_ЛСП» и «Пересорт_Закрыто»).</li>
          </ul>
        </div>
        """
        browser.setHtml(html)
        root.addWidget(browser, 1)

        # Нижняя строка: мелкий шрифт с автором и версией + кнопка Закрыть
        ftr = QHBoxLayout()
        ftr.setSpacing(8)
        lbl_meta = QLabel(
            f"Версия: {APP_VERSION}  •  Автор: Джураев Сардор (Старший аудитор)  •  © 2026 InverScan Platform"
        )
        lbl_meta.setStyleSheet(f"color: {text_muted}; font-size: 8pt;")
        btn_close = QPushButton("Закрыть")
        btn_close.setFixedWidth(96)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        ftr.addWidget(lbl_meta, 1)
        ftr.addWidget(btn_close)
        root.addLayout(ftr)
