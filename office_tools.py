"""
Офисные инструменты: Excel, CSV, PDF, Word (DOCX), изображения, длинные документы.

Обычные Python-функции без зависимости от LangChain. Используются:
  • десктоп-агентом (claude_agent_v3.py) — оборачиваются в LangChain-инструменты;
  • MCP-сервером (office_mcp_server.py) — регистрируются как MCP-инструменты.

Папки задаются через set_dirs(): новые файлы создаются только в OUTPUT_DIR,
файлы по имени ищутся в OUTPUT_DIR и WORK_DIR (полный путь тоже принимается).
"""

import os
import re
import json
import shutil
import logging
import tempfile
import functools
import threading
from pathlib import Path
from typing import Any, List, Optional, Union

# Excel библиотеки
try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    import pandas as pd
    EXCEL_AVAILABLE = True
except ImportError:
    EXCEL_AVAILABLE = False

# PDF библиотеки
try:
    import pymupdf  # PyMuPDF (fitz)
    PDF_AVAILABLE = True
except ImportError:
    try:
        import fitz  # старое имя PyMuPDF
        pymupdf = fitz
        PDF_AVAILABLE = True
    except ImportError:
        PDF_AVAILABLE = False

# Word библиотеки
try:
    from docx import Document as DocxDocument
    from docx.shared import Inches, Pt, Cm
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

# Изображения
try:
    from PIL import Image, ImageFilter, ImageEnhance, ImageDraw, ImageOps, ImageSequence
    IMAGE_AVAILABLE = True
except ImportError:
    IMAGE_AVAILABLE = False

logger = logging.getLogger("office_tools")

# ============ ПАПКИ ============
BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "outputs"
WORK_DIR = BASE_DIR / "work"


def set_dirs(output_dir=None, work_dir=None) -> None:
    """Задать папку для создаваемых файлов и рабочую папку (создаются при необходимости)."""
    global OUTPUT_DIR, WORK_DIR
    if output_dir:
        OUTPUT_DIR = Path(output_dir).expanduser().resolve()
    if work_dir:
        WORK_DIR = Path(work_dir).expanduser().resolve()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)


set_dirs()


def _resolve_file(filename: str, must_exist: bool = True) -> Optional[Path]:
    """
    Ищет файл по приоритету:
    • путь с папками (абсолютный или относительный) — только этот путь
      (относительный: от текущей папки, затем от OUTPUT_DIR и WORK_DIR);
    • просто имя файла — OUTPUT_DIR / имя, затем WORK_DIR / имя.

    Возвращает Path или None если файл не найден.
    """
    # Кавычки — из «Копировать как путь» в Проводнике Windows; «~» — домашняя папка
    raw = str(filename or "").strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        raw = raw[1:-1].strip()
    p = Path(os.path.expanduser(raw)) if raw else Path("")
    candidates: list = []

    if not p.name:
        candidates = []  # пустое имя / «.» — не подменяем папкой
    elif p.is_absolute() or p.parent != Path("."):
        # Путь с папками (абсолютный или относительный) — ТОЛЬКО он сам:
        # не подменяем одноимённым файлом из outputs/ или work/
        candidates.append(p)
        if not p.is_absolute():
            candidates.append(OUTPUT_DIR / p)
            candidates.append(WORK_DIR / p)
    else:
        # Просто имя файла — ищем в папке вывода, затем в рабочей
        candidates.append(OUTPUT_DIR / p.name)
        candidates.append(WORK_DIR / p.name)

    for candidate in candidates:
        if candidate.is_file():
            return candidate

    if not must_exist:
        # Для создания — путь в OUTPUT_DIR
        return OUTPUT_DIR / Path(filename).name

    return None


def _out_path(filename: str, unique: bool = False) -> Path:
    """Путь для СОЗДАВАЕМОГО файла: всегда внутри OUTPUT_DIR (без абсолютных путей и ../).
    unique=True — если файл уже есть, берётся свободное имя (name_1.ext, …)."""
    name = Path(str(filename).replace("\\", "/")).name
    if not name or name in (".", ".."):
        raise ValueError(f"Некорректное имя файла: {filename!r}")
    path = OUTPUT_DIR / name
    return _unique_path(path) if unique else path


def _unique_path(path: Path) -> Path:
    """Свободное имя: report.xlsx → report_1.xlsx, report_2.xlsx… (существующее не перезаписывается)."""
    n, candidate = 1, path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")
        n += 1
    return candidate


def _renamed_note(wanted: str, actual: Path) -> str:
    """Пояснение, если файл сохранён под другим именем, т.к. запрошенное уже занято."""
    wanted_name = Path(str(wanted).replace("\\", "/")).name
    if not wanted_name or actual.name == wanted_name:
        return ""
    return (f"\nℹ️ Файл {wanted_name} уже существует и не перезаписан — "
            f"сохранено как {actual.name}")


def _docx_to_text(doc) -> str:
    """Текст DOCX в порядке документа: заголовки → «#», таблицы → строки «a | b»."""
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    def _blocks(parent):
        # Абзацы и таблицы, включая вложенные в элементы управления содержимым (w:sdt)
        for el in parent.iterchildren():
            t = el.tag.rsplit("}", 1)[-1]
            if t in ("p", "tbl"):
                yield el
            elif t == "sdt":
                for content in el.iterchildren():
                    if content.tag.rsplit("}", 1)[-1] == "sdtContent":
                        yield from _blocks(content)

    parts, n_table = [], 0
    for child in _blocks(doc.element.body):
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            m = re.match(r"(?:Heading|Заголовок)\s*(\d)", style, re.IGNORECASE)
            if m:
                parts.append(f"{'#' * min(int(m.group(1)), 6)} {text}")
            elif style.lower() == "title":
                parts.append(f"# {text}")
            else:
                parts.append(text)
        elif tag == "tbl":
            n_table += 1
            rows = [f"--- Таблица {n_table} ---"]
            for row in Table(child, doc).rows:
                cells, seen = [], set()
                for cell in row.cells:  # объединённые ячейки повторяются — берём один раз
                    if id(cell._tc) in seen:
                        continue
                    seen.add(id(cell._tc))
                    cells.append(cell.text.strip().replace("\n", " "))
                rows.append(" | ".join(cells))
            parts.append("\n".join(rows))
    return "\n\n".join(parts)


_CSV_SEPARATORS = (";", ",", "\t", "|")


def _detect_csv_sep(text: str) -> Optional[str]:
    """Разделитель, дающий одинаковое (>1) число полей во всех строках образца
    (с учётом кавычек). При равенстве — больше колонок, затем порядок _CSV_SEPARATORS."""
    import csv
    import io
    import itertools
    sample = text[:65536]
    if len(text) > 65536 and "\n" in sample:
        sample = sample[:sample.rindex("\n")]  # последняя строка образца обрезана
    best, best_cols = None, 1
    for sep in _CSV_SEPARATORS:
        try:
            rows = itertools.islice(csv.reader(io.StringIO(sample), delimiter=sep), 50)
            counts = {len(r) for r in rows if any(f.strip() for f in r)}
        except csv.Error:
            continue
        if len(counts) == 1:
            cols = counts.pop()
            if cols > best_cols:
                best, best_cols = sep, cols
    return best


def _read_csv_auto(filepath: Path):
    """CSV с автоопределением кодировки и разделителя (в т.ч. «;» из русского Excel).
    Все значения читаются как текст (коды «007» не теряют нули).
    Возвращает (DataFrame, кодировка, разделитель) или (None, None, None)."""
    raw = Path(filepath).read_bytes()
    # UTF-16 с BOM — «Текст Юникод» из Excel и выгрузки некоторых систем
    encodings = (("utf-16",) if raw.startswith((b"\xff\xfe", b"\xfe\xff"))
                 else ("utf-8-sig", "cp1251", "latin-1"))
    for enc in encodings:
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        sep = _detect_csv_sep(text)
        order = ([sep] if sep else []) + [s for s in _CSV_SEPARATORS if s != sep]
        fallback = None
        for s in order:
            try:
                df = pd.read_csv(filepath, encoding=enc, sep=s, dtype=str)
            except (UnicodeDecodeError, pd.errors.ParserError):
                continue
            except pd.errors.EmptyDataError:
                return pd.DataFrame(), enc, s
            if len(df.columns) > 1:
                return df, enc, s
            if fallback is None:
                fallback = (df, enc, s)
        if fallback is not None:
            return fallback  # одна колонка
    return None, None, None


def _csv_column_to_numbers(series, decimal_comma: bool):
    """Колонка из текста → числа, если ВСЕ непустые значения — числа.
    Коды с ведущими нулями и длинные номера оставляют колонку текстовой."""
    values = series.dropna()
    if values.empty:
        return series
    converted = {}
    for idx, v in values.items():
        s = str(v).strip()
        if not s:
            continue
        if re.fullmatch(r"[+-]?0\d+([.,]\d+)?", s) or len(re.sub(r"\D", "", s)) > 15:
            return series
        num = s.replace(" ", "").replace(" ", "")
        if decimal_comma:
            num = num.replace(",", ".")
        if re.fullmatch(r"[+-]?\d+", num):
            converted[idx] = int(num)
        elif re.fullmatch(r"[+-]?\d*\.\d+", num):
            converted[idx] = float(num)
        else:
            return series
    out = series.astype(object).copy()
    for idx, val in converted.items():
        out[idx] = val
    return out


_BINARY_EXTS = {
    ".doc", ".ppt", ".pptx", ".xlsb", ".zip", ".rar", ".7z", ".gz", ".exe", ".dll",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico",
    ".mp3", ".mp4", ".avi", ".mov", ".wav", ".odt", ".ods", ".odp", ".rtf",
}


def _read_text_file(filepath: Path) -> Optional[str]:
    """Текстовый файл: UTF-8 (с BOM или без), затем cp1251. None — если файл бинарный."""
    raw = filepath.read_bytes()
    if b"\x00" in raw[:8192] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return None
    for enc in ("utf-8-sig", "utf-16", "cp1251"):
        if enc == "utf-16" and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            continue
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _df_to_text(df) -> str:
    """Таблица → компактный текст «a | b | c» по строкам (без выравнивания пробелами:
    to_string() дополняет каждую строку до ширины самой длинной ячейки)."""
    df = df.fillna("")
    header = ["" if str(c).startswith("Unnamed:") else str(c) for c in df.columns]
    lines = [" | ".join(header)]
    lines.extend(" | ".join(str(v) for v in row)
                 for row in df.itertuples(index=False, name=None))
    return "\n".join(lines)


# Кэш извлечённого текста: document_read_part вызывается по разу на каждую часть
_TEXT_CACHE: dict = {}
_TEXT_CACHE_MAX_ITEMS = 8
_TEXT_CACHE_MAX_CHARS = 50_000_000
_TEXT_CACHE_LOCK = threading.Lock()


def _extract_full_text(filename: str) -> str:
    """Извлечь весь текст из файла без ограничений по длине.
    Поддерживает PDF, DOCX, TXT, Excel/CSV и другие текстовые форматы.
    Результат кэшируется по (путь, время изменения, размер).
    """
    filepath = _resolve_file(filename)
    if not filepath:
        return f"⚠️ Файл не найден: {filename}"

    try:
        st = filepath.stat()
        key = (str(filepath.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    if key is not None:
        with _TEXT_CACHE_LOCK:
            if key in _TEXT_CACHE:
                _TEXT_CACHE[key] = _TEXT_CACHE.pop(key)  # свежий — в конец
                return _TEXT_CACHE[key]

    text = _extract_text_uncached(filepath)

    if key is not None and not text.startswith("⚠️") and len(text) <= _TEXT_CACHE_MAX_CHARS:
        with _TEXT_CACHE_LOCK:
            _TEXT_CACHE[key] = text
            while (len(_TEXT_CACHE) > _TEXT_CACHE_MAX_ITEMS
                   or sum(map(len, _TEXT_CACHE.values())) > _TEXT_CACHE_MAX_CHARS):
                _TEXT_CACHE.pop(next(iter(_TEXT_CACHE)))  # самый давний
    return text


def _extract_text_uncached(filepath: Path) -> str:
    ext = filepath.suffix.lower()
    try:
        if ext == ".pdf":
            if not PDF_AVAILABLE:
                return "⚠️ PyMuPDF не установлен (pip install pymupdf)"
            parts = []
            with pymupdf.open(str(filepath)) as doc:
                for i, page in enumerate(doc):
                    t = page.get_text().strip()
                    if t:
                        parts.append(f"[Стр. {i + 1}]\n{t}")
            if not parts:
                return "⚠️ PDF не содержит извлекаемого текста (возможно, скан)"
            return "\n\n".join(parts)

        elif ext == ".docx":
            if not DOCX_AVAILABLE:
                return "⚠️ python-docx не установлен (pip install python-docx)"
            return _docx_to_text(DocxDocument(str(filepath)))

        elif ext in (".xlsx", ".xlsm", ".xls"):
            if not EXCEL_AVAILABLE:
                return "⚠️ pandas/openpyxl не установлены"
            # Все листы; формулы и объединённые ячейки — как в excel_read
            prepared, missing = _prepare_excel_for_read(filepath)
            try:
                sheets = pd.read_excel(prepared, sheet_name=None, dtype=str)
            finally:
                _cleanup_normalized(prepared, filepath)
            out = []
            for name, df in sheets.items():
                df = df.dropna(how="all").dropna(axis=1, how="all")
                out.append(f"=== Лист: {name} ===\n" + _df_to_text(df))
            return "\n\n".join(out) + _formula_note(missing)

        elif ext == ".csv":
            if not EXCEL_AVAILABLE:
                return "⚠️ pandas не установлен"
            df, _enc, _sep = _read_csv_auto(filepath)
            if df is None:
                return "⚠️ Не удалось определить кодировку CSV"
            return _df_to_text(df)

        else:
            # Универсальный текстовый fallback (UTF-8 / cp1251)
            text = None if ext in _BINARY_EXTS else _read_text_file(filepath)
            if text is None:
                return f"⚠️ Формат {ext or '(без расширения)'} не поддерживается: файл бинарный"
            return text

    except Exception as e:
        return f"⚠️ Ошибка извлечения текста: {e}"


def _chunk_text(text: str, chunk_size: int = 3000, overlap: int = 300) -> list:
    """Разбить текст на перекрывающиеся чанки по границам абзацев/предложений."""
    chunk_size = max(int(chunk_size), 500)
    # Перекрытие не больше четверти чанка — иначе цикл может не продвигаться
    overlap = max(0, min(int(overlap), chunk_size // 4))
    if len(text) <= chunk_size:
        return [text]

    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size

        # Разрезаем по ближайшей «мягкой» границе, если не конец текста
        if end < len(text):
            for sep in ("\n\n", "\n", ". ", "! ", "? ", " "):
                idx = text.rfind(sep, start + chunk_size // 2, end)
                if idx != -1:
                    end = idx + len(sep)
                    break

        chunks.append(text[start:min(end, len(text))])
        if end >= len(text):
            break  # последний чанк уже дошёл до конца — хвост не дублируем
        start = max(end - overlap, start + 1)

    return chunks


def _formula_cells_with_cached_value(filepath: Path):
    """{имя листа: {адреса формул с сохранённым значением}} — по сырому XML.
    openpyxl (data_only) не отличает пустую строку-результат (<v></v>) от
    отсутствующего значения. None — если разобрать файл не удалось."""
    import zipfile
    import posixpath
    import xml.etree.ElementTree as ET
    ns_main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    ns_rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    ns_pkg = "{http://schemas.openxmlformats.org/package/2006/relationships}"
    try:
        with zipfile.ZipFile(filepath) as z:
            wb_xml = ET.fromstring(z.read("xl/workbook.xml"))
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            targets = {r.get("Id"): r.get("Target") for r in rels.iter(f"{ns_pkg}Relationship")}
            result = {}
            for sh in wb_xml.iter(f"{ns_main}sheet"):
                target = targets.get(sh.get(f"{ns_rel}id"))
                if not target:
                    continue
                part = (target.lstrip("/") if target.startswith("/")
                        else posixpath.normpath(posixpath.join("xl", target)))
                if part not in z.namelist():
                    continue
                cells = set()
                with z.open(part) as f:
                    for _ev, el in ET.iterparse(f):
                        if el.tag == f"{ns_main}c":
                            v = el.find(f"{ns_main}v")
                            # openpyxl пишет у невычисленных формул пустой <v></v> без t;
                            # Excel/LibreOffice у строкового результата "" — t="str"
                            if (el.find(f"{ns_main}f") is not None and v is not None
                                    and (v.text or el.get("t") == "str")):
                                cells.add(el.get("r"))
                            el.clear()
                result[sh.get("name")] = cells
            return result
    except Exception as e:
        logger.debug(f"Не удалось разобрать XML формул: {e}")
        return None


_XLSX_PREP_RE = re.compile(rb"<(?:[A-Za-z_][\w.-]*:)?(?:f|mergeCell)[\s/>]")


def _xlsx_has_formulas_or_merges(filepath: Path) -> Optional[bool]:
    """Есть ли на листах формулы или объединённые ячейки (быстрый поиск по XML).
    None — если разобрать файл не удалось."""
    import zipfile
    try:
        with zipfile.ZipFile(filepath) as z:
            for name in z.namelist():
                if not (name.startswith("xl/worksheets/") and name.endswith(".xml")):
                    continue
                tail = b""
                with z.open(name) as f:
                    while True:
                        block = f.read(1 << 20)
                        if not block:
                            break
                        if _XLSX_PREP_RE.search(tail + block):
                            return True
                        tail = block[-64:]
        return False
    except Exception as e:
        logger.debug(f"Не удалось просмотреть XML листов: {e}")
        return None


def _prepare_excel_for_read(filepath: Path):
    """
    Готовит КОПИЮ книги для чтения через pandas (оригинал не меняется):
      • объединённые ячейки разъединяются и заполняются значением;
      • формулы заменяются вычисленными значениями, сохранёнными Excel;
      • если значения нет (файл сохранён не в Excel, а, например, openpyxl —
        после excel_add_formulas/excel_edit_cell), вместо пустоты подставляется
        текст формулы.
    Возвращает (путь, число формул без вычисленного значения). Если менять нечего —
    возвращает исходный путь.
    """
    if filepath.suffix.lower() not in (".xlsx", ".xlsm"):
        return filepath, 0  # .xls и др. читает pandas напрямую
    if _xlsx_has_formulas_or_merges(filepath) is False:
        return filepath, 0  # быстрый путь: без двух полных загрузок книги
    try:
        wb_val = openpyxl.load_workbook(filepath, data_only=True)
        wb_f = openpyxl.load_workbook(filepath, data_only=False)
    except Exception as e:
        logger.warning(f"Не удалось подготовить Excel к чтению: {e}")
        return filepath, 0

    cached = _formula_cells_with_cached_value(filepath)
    changed = False
    missing = 0
    try:
        for ws in wb_val.worksheets:
            ws_f = wb_f[ws.title]
            sheet_cached = cached.get(ws.title, set()) if cached is not None else set()
            # Формулы без сохранённого значения → текст формулы
            for row in ws_f.iter_rows():
                for c in row:
                    if c.data_type != "f":
                        continue
                    if c.coordinate in sheet_cached:
                        continue  # значение сохранено (например, пустая строка от ЕСЛИ(…;"";…))
                    v = ws.cell(row=c.row, column=c.column)
                    if v.value is None and not isinstance(v, openpyxl.cell.cell.MergedCell):
                        text = getattr(c.value, "text", c.value)  # ArrayFormula → .text
                        v.value = f"[не вычислено] {text}"
                        missing += 1
                        changed = True
            # Объединённые ячейки → заполненные значением
            merged = list(ws.merged_cells.ranges)
            for rng in merged:
                min_col, min_row, max_col, max_row = rng.bounds
                value = ws.cell(row=min_row, column=min_col).value
                ws.unmerge_cells(str(rng))
                for r in range(min_row, max_row + 1):
                    for col in range(min_col, max_col + 1):
                        ws.cell(row=r, column=col, value=value)
                changed = True

        if not changed:
            return filepath, 0
        fd, tmp = tempfile.mkstemp(suffix=".xlsx", prefix="office_read_")
        os.close(fd)
        wb_val.save(tmp)
        return Path(tmp), missing
    except Exception as e:
        logger.warning(f"Предупреждение при подготовке Excel: {e}")
        return filepath, 0
    finally:
        wb_val.close()
        wb_f.close()


def _formula_note(missing: int) -> str:
    if not missing:
        return ""
    return (f"\n\n⚠️ {missing} формул без вычисленного значения (файл сохранён не в Excel) — "
            f"вместо значения показан текст формулы. Чтобы получить значения, откройте и "
            f"сохраните файл в Excel или LibreOffice.")


def _editable_copy(filepath: Path):
    """Файлы в OUTPUT_DIR и WORK_DIR правятся на месте; файлы вне этих папок не
    изменяются — правки идут в копию в OUTPUT_DIR (с уникальным именем).
    Возвращает (путь для правки, пояснение; пустое — если правка на месте)."""
    rp = filepath.resolve()
    for root in (OUTPUT_DIR.resolve(), WORK_DIR.resolve()):
        if rp == root or root in rp.parents:
            return filepath, ""
    dest = OUTPUT_DIR / filepath.name
    n = 1
    while dest.exists():
        dest = OUTPUT_DIR / f"{filepath.stem}_{n}{filepath.suffix}"
        n += 1
    shutil.copy2(filepath, dest)
    return dest, (f"\nℹ️ Исходный файл {filepath} не изменён — правки сохранены в копию: {dest}"
                  f"\nДля следующих правок используй этот путь.")


def _load_for_edit(filepath: Path):
    """Открыть книгу для изменения (макросы .xlsm сохраняются)."""
    return openpyxl.load_workbook(filepath, keep_vba=filepath.suffix.lower() == ".xlsm")


def _edit_sheet(wb, sheet_name: Optional[str] = None):
    """Лист для правки: по имени или первый (тот же, что читают excel_read и др.)."""
    if sheet_name:
        if sheet_name not in wb.sheetnames:
            raise ValueError(f"лист {sheet_name!r} не найден. Листы: {', '.join(wb.sheetnames)}")
        return wb[sheet_name]
    return wb.worksheets[0]


def _apply_excel_edit(filepath: Path, sheet_name: Optional[str], apply) -> tuple:
    """Правка книги: копия (если файл вне рабочих папок) → apply(ws) → сохранение.
    При ошибке созданная копия удаляется. Возвращает (путь, пояснение о копии)."""
    target, copy_note = _editable_copy(filepath)
    try:
        wb = _load_for_edit(target)
        apply(_edit_sheet(wb, sheet_name))
        wb.save(target)
    except Exception:
        if copy_note:
            try:
                target.unlink()
            except OSError:
                pass
        raise
    return target, copy_note


def _check_color(value, key: str) -> str:
    """Цвет «4472C4» / «#4472C4» / «FF4472C4» → aRGB-строка для openpyxl."""
    s = str(value).strip().lstrip("#")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8}", s):
        raise ValueError(f"{key}: нужен hex-цвет, напр. \"4472C4\" (получено {value!r})")
    return s.upper()


def _check_cell(cell: str) -> str:
    """Адрес одной ячейки («B5»); иначе ValueError."""
    from openpyxl.utils.cell import coordinate_from_string
    c = str(cell).strip().upper().replace("$", "")
    try:
        coordinate_from_string(c)
    except Exception:
        raise ValueError(f"некорректный адрес ячейки {cell!r} — нужен вида \"B5\"") from None
    return c


# Управляющие символы, недопустимые в XML ячейки (openpyxl отказывается сохранять книгу)
_ILLEGAL_XML_RE = re.compile(r"[\000-\010\013\014\016-\037]")


def _clean_cell_text(value):
    """Текст для ячейки: без недопустимых символов; иначе значение как есть."""
    return _ILLEGAL_XML_RE.sub("", value) if isinstance(value, str) else value


def _coerce_cell_value(value):
    """Строка → число/формула/текст для записи в ячейку.
    Коды и номера (с ведущими нулями, длиннее 15 цифр) остаются текстом;
    десятичная запятая («1,5») понимается как число; неоднозначное «1,234» — текст."""
    if not isinstance(value, str):
        return value
    v = value.strip()
    if v.startswith("="):
        return v  # формула (без ведущих пробелов — иначе Excel сочтёт её текстом)
    if re.fullmatch(r"[+-]?0\d+", v) or len(re.sub(r"\D", "", v)) > 15:
        return value  # «007», номер счёта — текст, иначе Excel потеряет цифры
    if re.fullmatch(r"[+-]?\d{1,3},\d{3}", v):
        return value  # «1,234» — 1.234 или 1234? Неоднозначно — оставляем текстом
    num = v.replace("\u00a0", "").replace(" ", "")
    if re.fullmatch(r"[+-]?\d+", num):
        return int(num)
    if re.fullmatch(r"[+-]?\d*[.,]\d+", num):
        return float(num.replace(",", "."))
    return value


# Правки Excel выполняются по одной: параллельные вызовы инструментов иначе
# перезаписывают изменения друг друга (load → change → save)
_EXCEL_WRITE_LOCK = threading.RLock()


def _excel_write_locked(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with _EXCEL_WRITE_LOCK:
            return fn(*args, **kwargs)
    return wrapper


_MAX_PREVIEW_CHARS = 10000


def _cap(text: str, hint: str = "") -> str:
    """Ограничить вывод, чтобы не переполнить контекст небольших моделей."""
    if len(text) <= _MAX_PREVIEW_CHARS:
        return text
    return text[:_MAX_PREVIEW_CHARS] + f"\n\n... (обрезано{', ' + hint if hint else ''})"


def _cleanup_normalized(tmp_path: Path, original_path: Path) -> None:
    """Удаляет временный нормализованный файл, если он отличается от оригинала."""
    if tmp_path != original_path and tmp_path.exists():
        try:
            tmp_path.unlink()
        except Exception:
            pass


@_excel_write_locked
def excel_create(filename: str, data: Union[str, list], sheet_name: str = "Sheet1") -> str:
    """Создать Excel файл с данными.

    Args:
        filename: Имя файла (будет создан в outputs/)
        data: Массив строк (JSON-строка или список), например: [["Имя", "Возраст"], ["Анна", 25]]
        sheet_name: Имя листа (по умолчанию Sheet1)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl не установлен"

    try:
        rows = json.loads(data) if isinstance(data, str) else data
        if not isinstance(rows, (list, tuple)):
            return ("Ошибка: data должен быть массивом строк, например "
                    '[["Имя", "Возраст"], ["Анна", 25]]')
        # Строка таблицы — список; одиночное значение — строка из одной ячейки
        rows = [list(r) if isinstance(r, (list, tuple)) else [r] for r in rows]

        sheet_name = str(sheet_name or "Sheet1")
        sheet_name = re.sub(r"[\\/*?:\[\]]", "_", sheet_name)[:31] or "Sheet1"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = sheet_name

        for row_idx, row_data in enumerate(rows, 1):
            for col_idx, value in enumerate(row_data, 1):
                if isinstance(value, (dict, list, tuple)):
                    value = json.dumps(value, ensure_ascii=False)  # вложенное — как текст
                ws.cell(row=row_idx, column=col_idx, value=_clean_cell_text(value))

        # Автоширина колонок
        for column in ws.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)
            for cell in column:
                if cell.value:
                    max_length = max(max_length, len(str(cell.value)))
            ws.column_dimensions[column_letter].width = min(max_length + 2, 50)

        filepath = _out_path(filename, unique=True)
        wb.save(filepath)
        return f"✓ Excel создан: {filepath} ({len(rows)} строк){_renamed_note(filename, filepath)}"
    except json.JSONDecodeError as e:
        return f"Ошибка парсинга JSON data: {e}"
    except Exception as e:
        return f"Ошибка: {e}"


@_excel_write_locked
def excel_add_formulas(filename: str, formulas: str, sheet_name: Optional[str] = None) -> str:
    """Добавить формулы в Excel.

    Файл в папке вывода или рабочей папке меняется на месте; файл в другом месте
    не меняется — правки сохраняются в его копию (путь — в ответе).

    Args:
        filename: Имя файла
        formulas: JSON-массив, например: [{"cell": "C2", "formula": "=A2+B2"}]
        sheet_name: Имя листа (опционально, по умолчанию — первый)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        # Аргументы проверяются ДО копирования/правки файла
        formula_list = json.loads(formulas) if isinstance(formulas, str) else formulas
        if isinstance(formula_list, dict):
            formula_list = [formula_list]
        if not isinstance(formula_list, list) or not all(
                isinstance(i, dict) and "cell" in i and "formula" in i for i in formula_list):
            return ('Ошибка: formulas должен быть JSON-массивом вида '
                    '[{"cell": "C2", "formula": "=A2+B2"}]')
        items = [(_check_cell(i["cell"]), i["formula"]) for i in formula_list]

        def apply(ws):
            for cell, formula in items:
                ws[cell] = formula

        filepath, copy_note = _apply_excel_edit(filepath, sheet_name, apply)
        return f"✓ Добавлено {len(items)} формул в {filepath}{copy_note}"
    except json.JSONDecodeError as e:
        return f"Ошибка парсинга JSON formulas: {e}"
    except Exception as e:
        return f"Ошибка: {e}"


@_excel_write_locked
def excel_style(filename: str, styles: str, sheet_name: Optional[str] = None) -> str:
    """Применить стили к Excel.

    Файл в папке вывода или рабочей папке меняется на месте; файл в другом месте
    не меняется — правки сохраняются в его копию (путь — в ответе).

    Args:
        filename: Имя файла
        styles: JSON со стилями. Поддерживаемые ключи:
            header_row (int), header_color (hex), header_font_color (hex),
            freeze_panes (str, напр. "A2"), borders (bool)
        sheet_name: Имя листа (опционально, по умолчанию — первый)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        # Аргументы проверяются ДО копирования/правки файла
        style_dict = json.loads(styles) if isinstance(styles, str) else styles
        if not isinstance(style_dict, dict):
            return 'Ошибка: styles должен быть JSON-объектом, напр. {"header_row": 1, "borders": true}'
        header_row = None
        if "header_row" in style_dict:
            header_row = int(style_dict["header_row"])
            if header_row < 1:
                return "Ошибка: header_row должен быть ≥ 1"
            bg_color = _check_color(style_dict.get("header_color", "4472C4"), "header_color")
            font_color = _check_color(style_dict.get("header_font_color", "FFFFFF"),
                                      "header_font_color")
        freeze = style_dict.get("freeze_panes")
        if freeze:
            freeze = _check_cell(freeze)

        def apply(ws):
            if header_row is not None:
                for cell in ws[header_row]:
                    cell.font = Font(bold=True, color=font_color)
                    cell.fill = PatternFill(start_color=bg_color, end_color=bg_color,
                                            fill_type="solid")
                    cell.alignment = Alignment(horizontal="center", vertical="center")

            if "freeze_panes" in style_dict:
                ws.freeze_panes = freeze or None

            if style_dict.get("borders", False):
                thin_border = Border(
                    left=Side(style='thin'), right=Side(style='thin'),
                    top=Side(style='thin'), bottom=Side(style='thin')
                )
                for row in ws.iter_rows():
                    for cell in row:
                        cell.border = thin_border

        filepath, copy_note = _apply_excel_edit(filepath, sheet_name, apply)
        return f"✓ Стили применены к {filepath}{copy_note}"
    except json.JSONDecodeError as e:
        return f"Ошибка парсинга JSON styles: {e}"
    except Exception as e:
        return f"Ошибка: {e}"


def excel_read(filename: str, sheet_name: Optional[str] = None) -> str:
    """Чтение Excel с автоматической обработкой merged cells.

    Args:
        filename: Имя файла (ищет в outputs/, work/ и по абсолютному пути)
        sheet_name: Имя листа (опционально, по умолчанию — первый)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl / pandas не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename} (проверены: outputs/, work/)"

        # Объединённые ячейки и формулы обрабатываются на КОПИИ
        normalized, missing = _prepare_excel_for_read(filepath)

        try:
            df = pd.read_excel(normalized, sheet_name=sheet_name or 0, dtype=str)
            df = df.dropna(how="all").dropna(axis=1, how="all")

            preview = _cap(df.head(20).to_string(index=False), "слишком широкая таблица")
            return (
                f"Файл: {filepath.name}\n"
                f"Строк: {len(df)}\n"
                f"Колонок: {len(df.columns)}\n\n"
                f"Первые строки:\n{preview}"
                + _formula_note(missing)
            )
        finally:
            _cleanup_normalized(normalized, filepath)

    except Exception as e:
        return f"Ошибка чтения: {e}"


@_excel_write_locked
def excel_edit_cell(filename: str, cell: str, value: Union[str, int, float],
                    sheet_name: Optional[str] = None) -> str:
    """Изменить ячейку в Excel.

    Файл в папке вывода или рабочей папке меняется на месте; файл в другом месте
    не меняется — правки сохраняются в его копию (путь — в ответе).

    Автоматически определяет тип: число, формула или строка.

    Args:
        filename: Имя файла
        cell: Адрес ячейки (напр. "A1", "B5")
        value: Значение (строка, число или формула начинающаяся с =)
        sheet_name: Имя листа (опционально, по умолчанию — первый)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"
        cell = _check_cell(cell)  # до копирования/правки файла

        # Авто-приведение типов (коды с ведущими нулями остаются текстом)
        parsed_value: Any = _coerce_cell_value(value)
        if isinstance(parsed_value, str) and not parsed_value.startswith("="):
            parsed_value = _ILLEGAL_XML_RE.sub("", parsed_value)

        def apply(ws):
            ws[cell] = parsed_value

        filepath, copy_note = _apply_excel_edit(filepath, sheet_name, apply)

        type_label = ("формула" if isinstance(parsed_value, str) and parsed_value.startswith("=")
                      else type(parsed_value).__name__)
        return f"✓ Ячейка {cell} = {parsed_value!r} ({type_label}) в {filepath}{copy_note}"
    except Exception as e:
        return f"Ошибка: {e}"


def excel_from_csv(csv_filename: str, excel_filename: str) -> str:
    """Конвертировать CSV в Excel.

    Автоматически определяет кодировку (utf-8, cp1251, latin-1)
    и разделитель (запятая, точка с запятой, табуляция, «|»).
    Коды с ведущими нулями (007) сохраняются как текст.

    Args:
        csv_filename: Имя CSV-файла
        excel_filename: Имя выходного Excel-файла
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: pandas не установлен"

    try:
        csv_path = _resolve_file(csv_filename)
        if not csv_path:
            return f"CSV не найден: {csv_filename}"

        # Кодировка и разделитель определяются автоматически; всё читается как текст
        df, enc, sep = _read_csv_auto(csv_path)
        if df is None:
            return "Не удалось прочитать CSV — неизвестная кодировка или формат"

        # Числовые колонки → числа («;» — экспорт русского Excel, там десятичная запятая);
        # коды с ведущими нулями («007») остаются текстом
        decimal_comma = sep == ";"
        for col in df.columns:
            df[col] = _csv_column_to_numbers(df[col], decimal_comma).map(_clean_cell_text)
        df.columns = [_clean_cell_text(str(c)) for c in df.columns]

        # Текст, начинающийся с «=» («=== Итог ===»), openpyxl записал бы как формулу
        formula_like = []
        for j, col in enumerate(df.columns):
            s = df.iloc[:, j]
            mask = s.map(lambda v: isinstance(v, str) and v.startswith("="))
            formula_like.extend((i + 2, j + 1) for i in mask.to_numpy().nonzero()[0])
            if col.startswith("="):
                formula_like.append((1, j + 1))

        excel_path = _out_path(excel_filename, unique=True)

        with pd.ExcelWriter(excel_path, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Data')
            ws = writer.sheets['Data']
            for r, c in formula_like:
                ws.cell(row=r, column=c).data_type = "s"  # как текст, не формула
            for cell in ws[1]:
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="4472C4", fill_type="solid")

        return (
            f"✓ Создан {excel_path}\n"
            f"  Строк: {len(df)}, Колонок: {len(df.columns)}\n"
            f"  Кодировка: {enc}, Разделитель: "
            + (repr(sep) if len(df.columns) > 1 else "нет (одна колонка)")
            + _renamed_note(excel_filename, excel_path)
        )
    except Exception as e:
        return f"Ошибка: {e}"


def extract_multilevel_headers(ws, max_header_rows: int = 3) -> list:
    """Извлекает многоуровневые заголовки.

    Защита от «рваных» заголовков (разное количество колонок в строках).
    """
    header_matrix = []

    for row in ws.iter_rows(min_row=1, max_row=max_header_rows, values_only=True):
        header_matrix.append([str(c).strip() if c else "" for c in row])

    if not header_matrix:
        return []

    # Определяем максимальную ширину по всем строкам
    max_cols = max(len(row) for row in header_matrix)

    # Выравниваем строки до одинаковой длины
    for i, row in enumerate(header_matrix):
        if len(row) < max_cols:
            header_matrix[i] = row + [""] * (max_cols - len(row))

    headers = []
    for col_idx in range(max_cols):
        parts = []
        for row_idx in range(len(header_matrix)):
            val = header_matrix[row_idx][col_idx]
            if val and (not parts or val != parts[-1]):
                parts.append(val)
        headers.append(" | ".join(parts) if parts else f"Column_{col_idx + 1}")

    return headers


def excel_read_structured(filename: str, header_rows: int = 2,
                          sheet_name: Optional[str] = None) -> str:
    """Чтение Excel с многоуровневыми заголовками.

    Args:
        filename: Имя файла
        header_rows: Количество строк заголовков (по умолчанию 2)
        sheet_name: Имя листа (опционально, по умолчанию — первый)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl / pandas не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"
        header_rows = max(int(header_rows), 0)

        normalized, missing = _prepare_excel_for_read(filepath)

        try:
            # read_only: нужны только строки заголовков — без полной загрузки книги
            wb = openpyxl.load_workbook(normalized, read_only=True)
            try:
                # Тот же лист, что читает pandas ниже (а не wb.active — он может быть другим)
                ws = wb[sheet_name] if sheet_name else wb.worksheets[0]
                title = ws.title

                headers = (extract_multilevel_headers(ws, max_header_rows=header_rows)
                           if header_rows else [])
            finally:
                wb.close()

            df = pd.read_excel(normalized, sheet_name=title, skiprows=header_rows,
                               header=None, dtype=str)
            headers = headers[:len(df.columns)]
            headers += [f"Column_{i + 1}" for i in range(len(headers), len(df.columns))]
            df.columns = headers
            df = df.dropna(how="all")

            preview = _cap(df.head(20).to_string(index=False), "слишком широкая таблица")

            return (
                f"Файл: {filepath.name}\n"
                f"Лист: {title}\n"
                f"Заголовков уровней: {header_rows}\n"
                f"Колонок: {len(df.columns)}\n\n"
                f"Имена колонок:\n" + "\n".join(f"- {c}" for c in df.columns)
                + "\n\nПервые строки:\n" + preview
                + _formula_note(missing)
            )
        finally:
            _cleanup_normalized(normalized, filepath)

    except Exception as e:
        return f"Ошибка: {e}"


def create_file(path: str, content: str) -> str:
    """Создать текстовый файл в outputs/ (существующий файл не перезаписывается —
    новый получает свободное имя, оно указано в ответе).

    Args:
        path: Имя файла (будет создан в outputs/)
        content: Содержимое файла
    """
    try:
        # Безопасность: только имя файла, без path traversal (в т.ч. «..\\» из Windows)
        file_path = _out_path(path, unique=True)
        file_path.write_text(content, encoding="utf-8")
        return f"✓ Файл создан: {file_path}{_renamed_note(path, file_path)}"
    except Exception as e:
        return f"Ошибка: {e}"


def view_file(path: str) -> str:
    """Прочитать текстовый файл.

    Ищет в outputs/, work/ и по абсолютному пути.

    Args:
        path: Путь или имя файла
    """
    filepath = _resolve_file(path)
    if not filepath:
        return f"Файл не найден: {path} (проверены: outputs/, work/)"

    try:
        content = _read_text_file(filepath)
        if content is None:
            return f"Файл {filepath} — бинарный, невозможно прочитать как текст"
        # Ограничиваем вывод
        if len(content) > 10_000:
            content = content[:10_000] + f"\n\n... (обрезано, всего {len(content)} символов)"
        return f"[{filepath}]\n\n{content}"
    except Exception as e:
        return f"Ошибка чтения: {e}"


def list_files(directory: str = "outputs") -> str:
    """Список файлов в директории.

    Args:
        directory: "outputs" или "work"
    """
    key = str(directory or "outputs").strip().lower()
    if key in ("outputs", "output"):
        target = OUTPUT_DIR
    elif key == "work":
        target = WORK_DIR
    else:
        return (f"Ошибка: directory должен быть \"outputs\" или \"work\" (получено {directory!r}). "
                f"Папка вывода: {OUTPUT_DIR}; рабочая папка: {WORK_DIR}")

    if not target.exists():
        return f"Директория не существует: {target}"

    try:
        items = sorted(target.iterdir())
    except PermissionError:
        return f"Нет доступа к: {target}"

    if not items:
        return f"[{target}]\nПусто"

    lines = []
    for item in items:
        if item.name.startswith("."):
            continue  # Скрываем dotfiles
        if item.is_file():
            size = item.stat().st_size
            # Человекочитаемый размер
            if size < 1024:
                size_str = f"{size} B"
            elif size < 1024 * 1024:
                size_str = f"{size / 1024:.1f} KB"
            else:
                size_str = f"{size / (1024 * 1024):.1f} MB"
            lines.append(f"FILE  {size_str:>10}  {item.name}")
        else:
            lines.append(f"DIR   {'':>10}  {item.name}/")

    return f"[{target}]\n" + "\n".join(lines)


def _as_field_list(value) -> list:
    """Поля сводной: JSON-список, JSON-строка, «Поле» или «Поле1, Поле2» → список строк."""
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    text = str(value).strip()
    try:
        parsed = json.loads(text)
        return [str(v) for v in parsed] if isinstance(parsed, list) else [str(parsed)]
    except (json.JSONDecodeError, ValueError):
        return [p.strip() for p in text.split(",") if p.strip()]


@_excel_write_locked
def excel_create_pivot(
    source_file: str,
    output_file: str,
    row_fields: Union[str, List[str]],
    column_fields: Optional[Union[str, List[str]]] = None,
    value_field: Optional[str] = None,
    agg_func: str = "sum",
    show_totals: bool = True
) -> str:
    """
    Создать сводную таблицу (pivot table) из данных Excel.

    Args:
        source_file: Имя исходного файла
        output_file: Имя файла для сохранения сводной
        row_fields: Список полей для строк (JSON или список): ["Категория", "Продукт"]
        column_fields: Список полей для столбцов: ["Месяц"] (опционально)
        value_field: Поле для агрегации ("Сумма", "Количество"); если не задано —
            все числовые колонки
        agg_func: Функция: "sum", "mean", "count", "min", "max"
        show_totals: Показывать итоги
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: pandas не установлен"

    # Валидация agg_func
    allowed_funcs = {"sum", "mean", "count", "min", "max", "median", "std"}
    if agg_func not in allowed_funcs:
        return f"Ошибка: agg_func должна быть одной из: {', '.join(allowed_funcs)}"

    try:
        source_path = _resolve_file(source_file)
        if not source_path:
            return f"Файл не найден: {source_file}"

        prepared, _missing = _prepare_excel_for_read(source_path)
        try:
            df = pd.read_excel(prepared)
        finally:
            _cleanup_normalized(prepared, source_path)
        if _missing:
            # Без значений формул агрегаты были бы неверными — не считаем молча
            return ("⚠️ В исходном файле есть формулы без вычисленных значений "
                    f"({_missing} шт.): сводная была бы неверной." + _formula_note(_missing))
        # Заголовки-числа и даты («2024») → строки: поля передаются строками
        df.columns = [str(c) for c in df.columns]

        # Парсим поля
        rows = _as_field_list(row_fields)
        cols = _as_field_list(column_fields) if column_fields else None

        # Валидация полей
        missing_fields = [f for f in rows if f not in df.columns]
        if value_field and value_field not in df.columns:
            missing_fields.append(value_field)
        if cols:
            missing_fields.extend(f for f in cols if f not in df.columns)
        if missing_fields:
            return (
                f"Поля не найдены в данных: {', '.join(missing_fields)}\n"
                f"Доступные колонки: {', '.join(df.columns)}"
            )

        # Без value_field — только числовые колонки (иначе текст «суммируется» склейкой)
        values = value_field
        if not values:
            used = set(rows) | set(cols or [])
            values = [c for c in df.columns
                      if c not in used and pd.api.types.is_numeric_dtype(df[c])]
            if not values:
                return ("Ошибка: нет числовых колонок для агрегации — укажите value_field.\n"
                        f"Доступные колонки: {', '.join(map(str, df.columns))}")
        elif agg_func != "count" and not pd.api.types.is_numeric_dtype(df[values]):
            # Числа, сохранённые текстом («1 200,50»), → числа; иначе sum склеил бы строки
            converted = _csv_column_to_numbers(df[values], decimal_comma=True)
            numeric = pd.to_numeric(converted, errors="coerce")
            if numeric.notna().sum() != df[values].notna().sum():
                return (f"Ошибка: колонка «{values}» содержит не только числа — "
                        f"агрегация {agg_func} невозможна (подойдёт agg_func=\"count\")")
            df[values] = numeric

        # Создаём сводную
        pivot_params = {
            'values': values,
            'index': rows,
            'aggfunc': agg_func,
        }

        if cols:
            pivot_params['columns'] = cols

        if show_totals:
            pivot_params['margins'] = True
            pivot_params['margins_name'] = 'Итого'

        pivot = df.pivot_table(**pivot_params)

        # Сохраняем с форматированием
        output_path = _out_path(output_file, unique=True)

        with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
            pivot.to_excel(writer, sheet_name='Сводная')
            ws = writer.sheets['Сводная']

            # Форматирование заголовков
            header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF")

            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center")

            for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=1):
                for cell in row:
                    cell.font = Font(bold=True)

            # Форматирование итогов
            if show_totals:
                last_row = ws.max_row
                total_fill = PatternFill(start_color="FFD966", end_color="FFD966", fill_type="solid")
                for cell in ws[last_row]:
                    cell.fill = total_fill
                    cell.font = Font(bold=True)

            # Границы
            thin_border = Border(
                left=Side(style='thin'), right=Side(style='thin'),
                top=Side(style='thin'), bottom=Side(style='thin')
            )

            for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
                for cell in row:
                    cell.border = thin_border

            # Автоширина
            for idx, column in enumerate(ws.columns, 1):
                max_length = 0
                # get_column_letter: у объединённых ячеек заголовка нет column_letter
                column_letter = get_column_letter(idx)
                for cell in column:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                ws.column_dimensions[column_letter].width = min(max_length + 2, 40)

        total_rows = len(pivot)
        total_cols = len(pivot.columns) if hasattr(pivot, 'columns') else 1

        return (
            f"✓ Сводная таблица: {output_path}{_renamed_note(output_file, output_path)}\n\n"
            f"Строки: {', '.join(rows)}\n"
            f"Столбцы: {', '.join(cols) if cols else 'нет'}\n"
            f"Агрегация: {agg_func}({value_field or ', '.join(map(str, values))})\n"
            f"Размер: {total_rows} × {total_cols}\n"
            f"Итоги: {'да' if show_totals else 'нет'}"
        )

    except json.JSONDecodeError as e:
        return f"Ошибка парсинга JSON полей: {e}"
    except Exception as e:
        return f"Ошибка: {e}"


def excel_pivot_analyze(source_file: str) -> str:
    """
    Проанализировать данные и предложить варианты сводных таблиц.

    Args:
        source_file: Имя файла с данными
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: pandas не установлен"

    try:
        source_path = _resolve_file(source_file)
        if not source_path:
            return f"Файл не найден: {source_file}"

        prepared, _missing = _prepare_excel_for_read(source_path)
        try:
            df = pd.read_excel(prepared)
        finally:
            _cleanup_normalized(prepared, source_path)
        if _missing:
            # Без значений формул агрегаты были бы неверными — не считаем молча
            return ("⚠️ В исходном файле есть формулы без вычисленных значений "
                    f"({_missing} шт.): сводная была бы неверной." + _formula_note(_missing))
        df.columns = [str(c) for c in df.columns]  # как в excel_create_pivot

        analysis = []
        analysis.append(f"Файл: {source_path.name}")
        analysis.append(f"Строк: {len(df)}, Колонок: {len(df.columns)}\n")

        # pandas 3: текст — dtype «str», а не «object»; числа — любые int/float
        def _is_text(s):
            return pd.api.types.is_string_dtype(s) or pd.api.types.is_object_dtype(s)

        def _is_number(s):
            return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)

        analysis.append("Поля:")
        for col in df.columns:
            dtype = df[col].dtype
            unique = df[col].nunique()
            nulls = df[col].isnull().sum()

            if unique < 50 and _is_text(df[col]):
                tip = "→ для группировки (строки/столбцы)"
            elif _is_number(df[col]):
                tip = "→ для агрегации (значения)"
            else:
                tip = ""

            analysis.append(
                f"  • {col}: тип={dtype}, уникальных={unique}, пустых={nulls} {tip}"
            )

        # Рекомендации
        categorical = [c for c in df.columns if _is_text(df[c]) and df[c].nunique() < 50]
        numeric = [c for c in df.columns if _is_number(df[c])]

        analysis.append("\nРекомендации:")
        if categorical and numeric:
            analysis.append(f"  • Группировка: {', '.join(map(str, categorical[:3]))}")
            analysis.append(f"  • Агрегация: {', '.join(map(str, numeric[:3]))}")

            # Пример команды
            analysis.append(f"\n  Пример вызова:")
            analysis.append(
                f'  excel_create_pivot("{source_path.name}", "pivot.xlsx", '
                f"'{json.dumps([str(c) for c in categorical[:1]], ensure_ascii=False)}', "
                f"None, \"{numeric[0]}\", \"sum\")"
            )
        else:
            analysis.append("  • Недостаточно данных для сводной таблицы")

        return "\n".join(analysis)

    except Exception as e:
        return f"Ошибка: {e}"


def pdf_read(filename: str, max_pages: int = 50) -> str:
    """Прочитать текст из PDF-файла.

    Args:
        filename: Имя PDF-файла
        max_pages: Максимум страниц для чтения (по умолчанию 50)
    """
    if not PDF_AVAILABLE:
        return "Ошибка: PyMuPDF не установлен. pip install pymupdf"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        text_parts = []
        with pymupdf.open(str(filepath)) as doc:
            total = len(doc)
            pages_to_read = min(total, max(int(max_pages), 1))
            for i in range(pages_to_read):
                text = doc[i].get_text()
                if text.strip():
                    text_parts.append(f"--- Страница {i + 1} ---\n{text.strip()}")

        if not text_parts:
            return f"PDF {filepath.name}: {total} страниц, но текст не извлечён (возможно, скан)"

        content = "\n\n".join(text_parts)
        # Ограничиваем вывод
        if len(content) > 15000:
            content = (content[:15000] + f"\n\n... (обрезано, прочитано {pages_to_read}/{total} стр.; "
                       f"весь текст: document_read_part(\"{filepath.name}\", part=1))")

        return (
            f"PDF: {filepath.name}\n"
            f"Страниц: {total} (прочитано: {pages_to_read})\n\n"
            f"{content}"
        )
    except Exception as e:
        return f"Ошибка чтения PDF: {e}"


def pdf_info(filename: str) -> str:
    """Получить информацию о PDF: кол-во страниц, метаданные, размер.

    Args:
        filename: Имя PDF-файла
    """
    if not PDF_AVAILABLE:
        return "Ошибка: PyMuPDF не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        with pymupdf.open(str(filepath)) as doc:
            meta = doc.metadata
            n_pages = len(doc)

        size_mb = filepath.stat().st_size / (1024 * 1024)

        info = [
            f"Файл: {filepath.name}",
            f"Размер: {size_mb:.2f} MB",
            f"Страниц: {n_pages}",
        ]

        if meta:
            for key in ["title", "author", "subject", "creator"]:
                val = meta.get(key, "")
                if val:
                    info.append(f"{key.capitalize()}: {val}")

        return "\n".join(info)
    except Exception as e:
        return f"Ошибка: {e}"


def pdf_extract_pages(filename: str, pages: str, output_filename: str) -> str:
    """Извлечь определённые страницы из PDF в новый файл.

    Args:
        filename: Исходный PDF
        pages: Номера страниц, напр. "1,3,5-10"
        output_filename: Имя выходного PDF
    """
    if not PDF_AVAILABLE:
        return "Ошибка: PyMuPDF не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        output_path = _out_path(output_filename, unique=True)
        with pymupdf.open(str(filepath)) as doc, pymupdf.open() as new_doc:
            # Парсим номера страниц: «1,3,5-10», «10-5» (обратный порядок), «7-» (до конца)
            n_pages = len(doc)
            page_nums = []
            for part in str(pages).replace(";", ",").split(","):
                part = part.strip()
                if not part:
                    continue
                m = re.fullmatch(r"(\d*)\s*[-–]\s*(\d*)", part)
                if m and (m.group(1) or m.group(2)):
                    start = int(m.group(1) or 1)
                    end = int(m.group(2) or n_pages)
                    if max(start, end) < 1 or min(start, end) > n_pages:
                        continue  # диапазон целиком вне документа
                    step = 1 if end >= start else -1
                    # Обрезаем до документа: «1-999999999» не строит огромный список
                    start = min(max(start, 1), n_pages)
                    end = min(max(end, 1), n_pages)
                    page_nums.extend(range(start - 1, end - 1 + step, step))
                elif part.isdigit():
                    page_nums.append(int(part) - 1)
                else:
                    return (f"Ошибка: не понял номера страниц {part!r} — "
                            f"используйте формат \"1,3,5-10\"")
            for pn in page_nums:
                if 0 <= pn < len(doc):
                    new_doc.insert_pdf(doc, from_page=pn, to_page=pn)
            extracted = len(new_doc)
            if not extracted:
                return f"⚠️ Нет таких страниц: в документе {len(doc)} стр."
            new_doc.save(str(output_path))

        return (f"✓ Извлечено {extracted} страниц → {output_path}"
                f"{_renamed_note(output_filename, output_path)}")
    except Exception as e:
        return f"Ошибка: {e}"


def docx_read(filename: str) -> str:
    """Прочитать текст из Word-документа (.docx).

    Args:
        filename: Имя .docx файла
    """
    if not DOCX_AVAILABLE:
        return "Ошибка: python-docx не установлен. pip install python-docx"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        doc = DocxDocument(str(filepath))
        content = _docx_to_text(doc)
        if len(content) > 15000:
            content = (content[:15000] + "\n\n... (обрезано — весь текст: "
                       f"document_read_part(\"{filepath.name}\", part=1))")

        return (
            f"Word: {filepath.name}\n"
            f"Параграфов: {len(doc.paragraphs)}\n"
            f"Таблиц: {len(doc.tables)}\n\n"
            f"{content}"
        )
    except Exception as e:
        return f"Ошибка чтения DOCX: {e}"


def docx_create(filename: str, content: str, title: str = "") -> str:
    """Создать Word-документ (.docx).

    Args:
        filename: Имя файла (напр. "report.docx")
        content: Текст документа. Форматирование:
            # Заголовок 1
            ## Заголовок 2
            ### Заголовок 3
            Обычный текст — параграф
            --- — разделитель страниц
        title: Заголовок документа (опционально)
    """
    if not DOCX_AVAILABLE:
        return "Ошибка: python-docx не установлен"

    try:
        doc = DocxDocument()

        if title:
            doc.add_heading(title, level=0)

        for line in content.split("\n"):
            line_stripped = line.strip()

            if not line_stripped:
                continue
            elif line_stripped == "---":
                doc.add_page_break()
            elif line_stripped.startswith("### "):
                doc.add_heading(line_stripped[4:], level=3)
            elif line_stripped.startswith("## "):
                doc.add_heading(line_stripped[3:], level=2)
            elif line_stripped.startswith("# "):
                doc.add_heading(line_stripped[2:], level=1)
            else:
                doc.add_paragraph(line_stripped)

        output_path = _out_path(filename, unique=True)
        doc.save(str(output_path))

        return (f"✓ Word создан: {output_path} ({len(doc.paragraphs)} параграфов)"
                f"{_renamed_note(filename, output_path)}")
    except Exception as e:
        return f"Ошибка: {e}"


def docx_to_pdf(filename: str, output_filename: str = "") -> str:
    """Информация о конвертации DOCX в PDF.

    Args:
        filename: Имя .docx файла
        output_filename: Имя выходного PDF (опционально)
    """
    return (
        "Прямая конвертация DOCX→PDF требует LibreOffice.\n"
        "Если LibreOffice установлен, используйте bash_execute:\n"
        f'  bash_execute("libreoffice --headless --convert-to pdf {filename}")\n\n'
        "Или создайте PDF через python_execute с библиотекой reportlab/fpdf."
    )


def _open_image(path: Path):
    """Открыть изображение и сразу закрыть файл (на Windows файл не остаётся заблокированным).
    Поворот по EXIF (фото с телефона) применяется сразу."""
    with Image.open(path) as im:
        im.load()
        fmt = im.format
        img = ImageOps.exif_transpose(im)
        if img is im:
            img = im.copy()
        img.format = fmt
    return img


# Имя формата (как пишет пользователь) → (формат Pillow, расширение)
_IMAGE_FORMATS = {
    "png": ("PNG", ".png"), "jpg": ("JPEG", ".jpg"), "jpeg": ("JPEG", ".jpg"),
    "webp": ("WEBP", ".webp"), "bmp": ("BMP", ".bmp"), "gif": ("GIF", ".gif"),
    "tif": ("TIFF", ".tif"), "tiff": ("TIFF", ".tiff"),
}


def _image_out_path(out_name: str, fmt: Optional[str], src: Path):
    """Путь и формат Pillow для сохранения. Нет расширения → берётся из fmt или исходника;
    fmt задан, а расширение другое → расширение заменяется на правильное.
    Существующий файл не перезаписывается: (свободный путь, формат, пояснение)."""
    path = _out_path(out_name)
    ext_fmt = _IMAGE_FORMATS.get(path.suffix.lower().lstrip("."))
    if fmt:
        pil_fmt, ext = _IMAGE_FORMATS[fmt]
        if not ext_fmt or ext_fmt[0] != pil_fmt:
            path = path.with_name(path.name + ext) if not path.suffix else path.with_suffix(ext)
    elif ext_fmt:
        pil_fmt = ext_fmt[0]
    else:
        src_fmt = _IMAGE_FORMATS.get(src.suffix.lower().lstrip("."), ("PNG", ".png"))
        path, pil_fmt = path.with_name(path.name + src_fmt[1]), src_fmt[0]
    unique = _unique_path(path)
    return unique, pil_fmt, _renamed_note(path.name, unique)


_HIGH_BIT_MODES = ("I;16", "I;16L", "I;16B", "I;16N", "I", "F")


def _to_8bit(img):
    """16/32-битное изображение (I;16, I, F) → 8-битное «L» с сохранением яркостей
    (простой convert("L"/"RGB") обрезает всё выше 255 — картинка становится белой)."""
    if img.mode not in _HIGH_BIT_MODES:
        return img
    im = img.convert("I") if img.mode.startswith("I;16") else img
    lo, hi = im.getextrema()
    if lo >= 0 and hi <= 255:
        scale, offset = 1.0, 0.0  # 8-битные данные в широком режиме
    elif img.mode.startswith("I;16") and lo >= 0:
        scale, offset = 255 / 65535, 0.0
    else:
        scale = 255 / (hi - lo) if hi > lo else 1.0
        offset = -lo * scale
    out = im.point(lambda v: v * scale + offset).convert("L")
    out.info = dict(img.info)
    return out


def _image_for_format(img, pil_fmt: str):
    """Привести режим изображения к поддерживаемому форматом (RGBA→JPEG, CMYK→PNG и т.п.)."""
    if img.mode in _HIGH_BIT_MODES and not (
            pil_fmt == "TIFF" or (pil_fmt == "PNG" and img.mode.startswith("I;16"))):
        img = _to_8bit(img)
    mode = img.mode
    if pil_fmt == "JPEG":
        if mode in ("RGB", "L", "CMYK"):
            return img
        if mode in ("RGBA", "LA", "PA", "P") or "transparency" in img.info:
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])  # прозрачное — на белый фон
            return bg
        return img.convert("RGB")
    if pil_fmt == "TIFF":
        return img
    if mode in ("CMYK", "YCbCr", "LAB", "HSV"):
        return img.convert("RGB")
    if pil_fmt == "BMP" and mode not in ("1", "L", "P", "RGB", "RGBA"):
        return img.convert("RGBA" if "A" in mode or "transparency" in img.info else "RGB")
    return img


def _color_family(mode: str) -> str:
    if mode in ("RGB", "RGBA", "RGBX", "RGBa", "P", "PA"):
        return "rgb"
    if mode in ("1", "L", "LA", "La") or mode in _HIGH_BIT_MODES:
        return "gray"
    return mode


def _save_image(img, out_path: Path, pil_fmt: str) -> None:
    """Сохранить с ICC-профилем (цвета фото с телефона не «выцветают») и без
    лишней потери качества JPEG/WEBP."""
    out = _image_for_format(img, pil_fmt)
    params = {}
    icc = img.info.get("icc_profile")
    # Профиль подходит, только если цветовая модель не изменилась (CMYK-профиль ≠ RGB)
    if _color_family(out.mode) != _color_family(img.mode):
        if out is not img:
            out.info.pop("icc_profile", None)  # PNG иначе возьмёт его из info
    elif icc and pil_fmt in ("JPEG", "PNG", "WEBP", "TIFF"):
        params["icc_profile"] = icc
    if pil_fmt == "JPEG":
        params["quality"] = 95
    elif pil_fmt == "WEBP":
        params["quality"] = 90
    out.save(out_path, format=pil_fmt, **params)


def image_info(filename: str) -> str:
    """Получить информацию об изображении: размер, формат, режим.

    Args:
        filename: Имя файла изображения
    """
    if not IMAGE_AVAILABLE:
        return "Ошибка: Pillow не установлен. pip install Pillow"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        img = _open_image(filepath)
        size_kb = filepath.stat().st_size / 1024

        info = [
            f"Файл: {filepath.name}",
            f"Формат: {img.format or filepath.suffix}",
            f"Размер: {img.width} × {img.height} px",
            f"Режим: {img.mode}",
            f"Вес: {size_kb:.1f} KB",
        ]

        if hasattr(img, 'info'):
            if 'dpi' in img.info:
                info.append(f"DPI: {img.info['dpi']}")

        img.close()
        return "\n".join(info)
    except Exception as e:
        return f"Ошибка: {e}"


def image_resize(filename: str, width: int, height: int = 0, output_filename: str = "") -> str:
    """Изменить размер изображения.

    Args:
        filename: Исходный файл
        width: Новая ширина в пикселях
        height: Новая высота (0 = пропорционально)
        output_filename: Имя выходного файла (пустое = resized_<имя>)
    """
    if not IMAGE_AVAILABLE:
        return "Ошибка: Pillow не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        width, height = int(width), int(height or 0)
        if width <= 0 or height < 0:
            return "Ошибка: ширина должна быть > 0, высота ≥ 0 (0 = пропорционально)"

        img = _open_image(filepath)

        if height == 0:
            ratio = width / img.width
            height = max(1, round(img.height * ratio))

        # Без output_filename — новый файл, исходник не перезаписывается
        out_path, pil_fmt, name_note = _image_out_path(output_filename or f"resized_{filepath.name}",
                                            None, filepath)

        n_frames = 1
        with Image.open(filepath) as src:
            animated = getattr(src, "is_animated", False) and pil_fmt in ("GIF", "WEBP", "PNG")
            if animated:
                # Анимация: масштабируем все кадры, сохраняем тайминги
                frames = [f.convert("RGBA").resize((width, height), Image.LANCZOS)
                          for f in ImageSequence.Iterator(src)]
                n_frames = len(frames)
                params = {"save_all": True, "append_images": frames[1:],
                          "duration": src.info.get("duration", 100),
                          "loop": src.info.get("loop", 0)}
                if pil_fmt == "GIF":
                    params["disposal"] = 2
                frames[0].save(out_path, format=pil_fmt, **params)

        if not animated:
            resized = img.resize((width, height), Image.LANCZOS)
            _save_image(resized, out_path, pil_fmt)
            resized.close()
        img.close()

        frames_note = f", кадров: {n_frames}" if n_frames > 1 else ""
        return f"✓ {out_path.name}: {width}×{height} px{frames_note}{name_note}"
    except Exception as e:
        return f"Ошибка: {e}"


def image_convert(filename: str, output_format: str, output_filename: str = "") -> str:
    """Конвертировать изображение в другой формат.

    Args:
        filename: Исходный файл
        output_format: Целевой формат: png, jpg, jpeg, webp, bmp, tiff (tif), gif
        output_filename: Имя выходного файла (опционально; расширение приводится к формату)
    """
    if not IMAGE_AVAILABLE:
        return "Ошибка: Pillow не установлен"

    fmt = str(output_format).lower().strip().strip(".")
    if fmt not in _IMAGE_FORMATS:
        return f"Неподдерживаемый формат. Доступные: {', '.join(_IMAGE_FORMATS)}"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        img = _open_image(filepath)

        out_path, pil_fmt, name_note = _image_out_path(output_filename or filepath.stem, fmt, filepath)
        # Режим приводится к формату (JPEG: прозрачное — на белый фон; CMYK → RGB для PNG…)
        _save_image(img, out_path, pil_fmt)
        img.close()

        size_kb = out_path.stat().st_size / 1024
        return f"✓ {out_path.name} ({size_kb:.1f} KB){name_note}"
    except Exception as e:
        return f"Ошибка: {e}"


def image_crop(filename: str, left: int, top: int, right: int, bottom: int,
               output_filename: str = "") -> str:
    """Обрезать изображение.

    Args:
        filename: Исходный файл
        left: Левая граница (px)
        top: Верхняя граница (px)
        right: Правая граница (px)
        bottom: Нижняя граница (px)
        output_filename: Имя выходного файла
    """
    if not IMAGE_AVAILABLE:
        return "Ошибка: Pillow не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        img = _open_image(filepath)
        left, top, right, bottom = int(left), int(top), int(right), int(bottom)
        # Рамку ограничиваем размером изображения (иначе Pillow дорисует чёрные поля)
        box = (max(left, 0), max(top, 0), min(right, img.width), min(bottom, img.height))
        if box[2] <= box[0] or box[3] <= box[1]:
            img.close()
            return (f"Ошибка: пустая область обрезки ({left}, {top}, {right}, {bottom}) — "
                    f"нужно left < right, top < bottom; изображение {img.width}×{img.height} px")
        cropped = img.crop(box)

        out_path, pil_fmt, name_note = _image_out_path(output_filename or f"cropped_{filepath.name}",
                                            None, filepath)
        _save_image(cropped, out_path, pil_fmt)

        img.close()
        cropped.close()

        return f"✓ {out_path.name}: {box[2] - box[0]}×{box[3] - box[1]} px{name_note}"
    except Exception as e:
        return f"Ошибка: {e}"


def image_adjust(filename: str, brightness: float = 1.0, contrast: float = 1.0,
                 sharpness: float = 1.0, rotate: int = 0,
                 output_filename: str = "") -> str:
    """Настроить яркость, контраст, резкость или повернуть изображение.

    Args:
        filename: Исходный файл
        brightness: Яркость (1.0 = без изменений, 1.5 = ярче, 0.5 = темнее)
        contrast: Контраст (1.0 = без изменений)
        sharpness: Резкость (1.0 = без изменений, 2.0 = резче)
        rotate: Угол поворота в градусах (90, 180, 270 или произвольный)
        output_filename: Имя выходного файла
    """
    if not IMAGE_AVAILABLE:
        return "Ошибка: Pillow не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        img = _to_8bit(_open_image(filepath))  # 16 бит → 8 бит без «засветки»
        # ImageEnhance не работает с палитрой (P) и некоторыми режимами
        if img.mode not in ("RGB", "RGBA", "L"):
            img = img.convert("RGBA" if "A" in img.mode or "transparency" in img.info else "RGB")

        if brightness != 1.0:
            img = ImageEnhance.Brightness(img).enhance(brightness)
        if contrast != 1.0:
            img = ImageEnhance.Contrast(img).enhance(contrast)
        if sharpness != 1.0:
            img = ImageEnhance.Sharpness(img).enhance(sharpness)
        if rotate:
            img = img.rotate(rotate, expand=True)

        out_path, pil_fmt, name_note = _image_out_path(output_filename or f"adjusted_{filepath.name}",
                                            None, filepath)
        out_name = out_path.name
        _save_image(img, out_path, pil_fmt)
        img.close()

        changes = []
        if brightness != 1.0: changes.append(f"яркость={brightness}")
        if contrast != 1.0: changes.append(f"контраст={contrast}")
        if sharpness != 1.0: changes.append(f"резкость={sharpness}")
        if rotate: changes.append(f"поворот={rotate}°")

        return f"✓ {out_name}: {', '.join(changes)}{name_note}"
    except Exception as e:
        return f"Ошибка: {e}"


def document_read_part(filename: str, part: int = 1, part_size: int = 6000) -> str:
    """Прочитать длинный документ ПО ЧАСТЯМ, без обрезки (PDF, DOCX, TXT, XLSX, CSV).

    Возвращает часть номер `part` и общее число частей. Читай части по порядку
    (1, 2, 3…), пока не дойдёшь до последней, делая заметки по каждой.

    Args:
        filename: Имя файла или полный путь
        part: Номер части, начиная с 1
        part_size: Размер части в символах (по умолчанию 6000 ≈ 1500–2000 токенов);
            для всех частей одного документа передавай одинаковый
    """
    text = _extract_full_text(filename)
    if text.startswith("⚠️"):
        return text
    part_size = min(max(int(part_size), 1000), 50000)
    chunks = _chunk_text(text, chunk_size=part_size, overlap=min(300, part_size // 10))
    n = len(chunks)
    part = int(part)
    if part < 1 or part > n:
        return f"⚠️ Нет части {part}: в документе {n} частей (1…{n})"
    # part_size в подсказке обязателен: с другим размером части нумеруются иначе
    size_arg = "" if part_size == 6000 else f", part_size={part_size}"
    tail = ("" if part == n else
            f"\n\n[Дальше: document_read_part({json.dumps(str(filename), ensure_ascii=False)}, "
            f"part={part + 1}{size_arg})]")
    return (f"📄 {Path(filename).name} — часть {part} из {n} "
            f"(всего {len(text):,} символов)\n{'─' * 40}\n{chunks[part - 1]}{tail}")
