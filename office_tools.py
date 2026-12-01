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
from pathlib import Path
from typing import Any, Optional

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
    from PIL import Image, ImageFilter, ImageEnhance, ImageDraw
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
    1. Абсолютный путь напрямую (если filename — абсолютный)
    2. OUTPUT_DIR / basename
    3. WORK_DIR / basename
    4. Путь относительно текущей директории (если содержит разделители)

    Возвращает Path или None если файл не найден.
    """
    p = Path(filename)
    candidates: list = []

    # Приоритет 1: абсолютный путь
    if p.is_absolute():
        candidates.append(p)

    # Приоритет 2 и 3: по имени файла в рабочих директориях
    basename = p.name
    candidates.append(OUTPUT_DIR / basename)
    candidates.append(WORK_DIR / basename)

    # Приоритет 4: относительный путь с подпапками
    if not p.is_absolute() and p.parent != Path("."):
        candidates.append(p)

    for candidate in candidates:
        if candidate.exists():
            return candidate

    if not must_exist:
        # Для создания — путь в OUTPUT_DIR
        return OUTPUT_DIR / Path(filename).name

    return None


def _out_path(filename: str) -> Path:
    """Путь для СОЗДАВАЕМОГО файла: всегда внутри OUTPUT_DIR (без абсолютных путей и ../)."""
    name = Path(str(filename).replace("\\", "/")).name
    if not name or name in (".", ".."):
        raise ValueError(f"Некорректное имя файла: {filename!r}")
    return OUTPUT_DIR / name


def _extract_full_text(filename: str) -> str:
    """Извлечь весь текст из файла без ограничений по длине.
    Поддерживает PDF, DOCX, TXT, Excel/CSV и другие текстовые форматы.
    """
    filepath = _resolve_file(filename)
    if not filepath:
        return f"⚠️ Файл не найден: {filename}"

    ext = filepath.suffix.lower()
    try:
        if ext == ".pdf":
            if not PDF_AVAILABLE:
                return "⚠️ PyMuPDF не установлен (pip install pymupdf)"
            doc = pymupdf.open(str(filepath))
            parts = []
            for i, page in enumerate(doc):
                t = page.get_text().strip()
                if t:
                    parts.append(f"[Стр. {i + 1}]\n{t}")
            doc.close()
            if not parts:
                return "⚠️ PDF не содержит извлекаемого текста (возможно, скан)"
            return "\n\n".join(parts)

        elif ext == ".docx":
            if not DOCX_AVAILABLE:
                return "⚠️ python-docx не установлен (pip install python-docx)"
            doc = DocxDocument(str(filepath))
            lines = []
            for para in doc.paragraphs:
                if para.text.strip():
                    lines.append(para.text)
            return "\n".join(lines)

        elif ext in (".xlsx", ".xls"):
            if not EXCEL_AVAILABLE:
                return "⚠️ pandas/openpyxl не установлены"
            df = pd.read_excel(filepath, dtype=str)
            return df.fillna("").to_string(index=False)

        elif ext == ".csv":
            if not EXCEL_AVAILABLE:
                return "⚠️ pandas не установлен"
            # Авто-определение кодировки и разделителя
            for enc in ("utf-8", "cp1251", "latin-1"):
                try:
                    df = pd.read_csv(filepath, dtype=str, encoding=enc)
                    return df.fillna("").to_string(index=False)
                except UnicodeDecodeError:
                    continue
            return "⚠️ Не удалось определить кодировку CSV"

        else:
            # Универсальный текстовый fallback
            return filepath.read_text(encoding="utf-8", errors="replace")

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
    try:
        wb_val = openpyxl.load_workbook(filepath, data_only=True)
        wb_f = openpyxl.load_workbook(filepath, data_only=False)
    except Exception as e:
        logger.warning(f"Не удалось подготовить Excel к чтению: {e}")
        return filepath, 0

    changed = False
    missing = 0
    try:
        for ws in wb_val.worksheets:
            ws_f = wb_f[ws.title]
            # Формулы без сохранённого значения → текст формулы
            for row in ws_f.iter_rows():
                for c in row:
                    if c.data_type != "f":
                        continue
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
    """Файлы вне OUTPUT_DIR/WORK_DIR не изменяются на месте: правки идут в копию
    в OUTPUT_DIR (с уникальным именем). Возвращает (путь для правки, пояснение)."""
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


def _coerce_cell_value(value):
    """Строка → число/формула/текст для записи в ячейку.
    Коды и номера (с ведущими нулями, длиннее 15 цифр) остаются текстом;
    десятичная запятая («1,5») понимается как число."""
    if not isinstance(value, str):
        return value
    v = value.strip()
    if v.startswith("="):
        return value  # формула
    if re.fullmatch(r"[+-]?0\d+", v) or len(re.sub(r"\D", "", v)) > 15:
        return value  # «007», номер счёта — текст, иначе Excel потеряет цифры
    num = v.replace("\u00a0", "").replace(" ", "")
    if re.fullmatch(r"[+-]?\d+", num):
        return int(num)
    if re.fullmatch(r"[+-]?\d*[.,]\d+", num):
        return float(num.replace(",", "."))
    return value


def _cleanup_normalized(tmp_path: Path, original_path: Path) -> None:
    """Удаляет временный нормализованный файл, если он отличается от оригинала."""
    if tmp_path != original_path and tmp_path.exists():
        try:
            tmp_path.unlink()
        except Exception:
            pass


def excel_create(filename: str, data: str, sheet_name: str = "Sheet1") -> str:
    """Создать Excel файл с данными.

    Args:
        filename: Имя файла (будет создан в outputs/)
        data: JSON-массив строк, например: [["Имя", "Возраст"], ["Анна", 25]]
        sheet_name: Имя листа (по умолчанию Sheet1)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl не установлен"

    try:
        rows = json.loads(data)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = sheet_name

        for row_idx, row_data in enumerate(rows, 1):
            for col_idx, value in enumerate(row_data, 1):
                ws.cell(row=row_idx, column=col_idx, value=value)

        # Автоширина колонок
        for column in ws.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)
            for cell in column:
                if cell.value:
                    max_length = max(max_length, len(str(cell.value)))
            ws.column_dimensions[column_letter].width = min(max_length + 2, 50)

        filepath = _out_path(filename)
        wb.save(filepath)
        return f"✓ Excel создан: {filepath} ({len(rows)} строк)"
    except json.JSONDecodeError as e:
        return f"Ошибка парсинга JSON data: {e}"
    except Exception as e:
        return f"Ошибка: {e}"


def excel_add_formulas(filename: str, formulas: str) -> str:
    """Добавить формулы в Excel.

    Файл вне папки вывода не меняется: правки сохраняются в его копию (путь — в ответе).

    Args:
        filename: Имя файла
        formulas: JSON-массив, например: [{"cell": "C2", "formula": "=A2+B2"}]
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"
        filepath, copy_note = _editable_copy(filepath)

        wb = _load_for_edit(filepath)
        ws = wb.active

        formula_list = json.loads(formulas)
        for item in formula_list:
            ws[item["cell"]] = item["formula"]

        wb.save(filepath)
        return f"✓ Добавлено {len(formula_list)} формул в {filepath}{copy_note}"
    except json.JSONDecodeError as e:
        return f"Ошибка парсинга JSON formulas: {e}"
    except Exception as e:
        return f"Ошибка: {e}"


def excel_style(filename: str, styles: str) -> str:
    """Применить стили к Excel.

    Файл вне папки вывода не меняется: правки сохраняются в его копию (путь — в ответе).

    Args:
        filename: Имя файла
        styles: JSON со стилями. Поддерживаемые ключи:
            header_row (int), header_color (hex), header_font_color (hex),
            freeze_panes (str, напр. "A2"), borders (bool)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"
        filepath, copy_note = _editable_copy(filepath)

        wb = _load_for_edit(filepath)
        ws = wb.active

        style_dict = json.loads(styles)

        if "header_row" in style_dict:
            header_row = style_dict["header_row"]
            bg_color = style_dict.get("header_color", "4472C4")
            font_color = style_dict.get("header_font_color", "FFFFFF")

            for cell in ws[header_row]:
                cell.font = Font(bold=True, color=font_color)
                cell.fill = PatternFill(start_color=bg_color, end_color=bg_color, fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")

        if "freeze_panes" in style_dict:
            ws.freeze_panes = style_dict["freeze_panes"]

        if style_dict.get("borders", False):
            thin_border = Border(
                left=Side(style='thin'), right=Side(style='thin'),
                top=Side(style='thin'), bottom=Side(style='thin')
            )
            for row in ws.iter_rows():
                for cell in row:
                    cell.border = thin_border

        wb.save(filepath)
        return f"✓ Стили применены к {filepath}{copy_note}"
    except Exception as e:
        return f"Ошибка: {e}"


def excel_read(filename: str, sheet_name: str = None) -> str:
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

            preview = df.head(20).to_string(index=False)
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


def excel_edit_cell(filename: str, cell: str, value: str) -> str:
    """Изменить ячейку в Excel.

    Файл вне папки вывода не меняется: правки сохраняются в его копию (путь — в ответе).

    Автоматически определяет тип: число, формула или строка.

    Args:
        filename: Имя файла
        cell: Адрес ячейки (напр. "A1", "B5")
        value: Значение (строка, число или формула начинающаяся с =)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"
        filepath, copy_note = _editable_copy(filepath)

        wb = _load_for_edit(filepath)
        ws = wb.active

        # Авто-приведение типов (коды с ведущими нулями остаются текстом)
        parsed_value: Any = _coerce_cell_value(value)

        ws[cell] = parsed_value
        wb.save(filepath)

        type_label = "формула" if str(value).startswith("=") else type(parsed_value).__name__
        return f"✓ Ячейка {cell} = {parsed_value!r} ({type_label}) в {filepath}{copy_note}"
    except Exception as e:
        return f"Ошибка: {e}"


def excel_from_csv(csv_filename: str, excel_filename: str) -> str:
    """Конвертировать CSV в Excel.

    Автоматически определяет кодировку (utf-8, cp1251, latin-1)
    и разделитель (запятая, точка с запятой, табуляция).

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

        # Определяем кодировку
        df = None
        fallback = None  # однoколоночный результат — если ничего лучше не найдётся
        encodings = ["utf-8-sig", "cp1251", "latin-1"]
        separators = [";", ",", "\t"]

        for enc in encodings:
            for sep in separators:
                try:
                    candidate = pd.read_csv(csv_path, encoding=enc, sep=sep)
                except (UnicodeDecodeError, pd.errors.ParserError):
                    continue
                # Разделитель угадан, только если получилось больше одной колонки
                if len(candidate.columns) > 1:
                    df = candidate
                    break
                if fallback is None:
                    fallback = candidate
            if df is not None:
                break
        if df is None:
            df = fallback

        if df is None:
            return "Не удалось прочитать CSV — неизвестная кодировка или формат"

        excel_path = _out_path(excel_filename)

        with pd.ExcelWriter(excel_path, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Data')
            ws = writer.sheets['Data']
            for cell in ws[1]:
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="4472C4", fill_type="solid")

        return (
            f"✓ Создан {excel_filename}\n"
            f"  Строк: {len(df)}, Колонок: {len(df.columns)}\n"
            f"  Кодировка: {enc}, Разделитель: {repr(sep)}"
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


def excel_read_structured(filename: str, header_rows: int = 2) -> str:
    """Чтение Excel с многоуровневыми заголовками.

    Args:
        filename: Имя файла
        header_rows: Количество строк заголовков (по умолчанию 2)
    """
    if not EXCEL_AVAILABLE:
        return "Ошибка: openpyxl / pandas не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        normalized, missing = _prepare_excel_for_read(filepath)

        try:
            wb = openpyxl.load_workbook(normalized)
            ws = wb.active

            headers = extract_multilevel_headers(ws, max_header_rows=header_rows)
            wb.close()

            df = pd.read_excel(normalized, skiprows=header_rows, header=None, dtype=str)
            df.columns = headers[:len(df.columns)]
            df = df.dropna(how="all")

            preview = df.head(20).to_string(index=False)

            return (
                f"Файл: {filepath.name}\n"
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
    """Создать текстовый файл в outputs/.

    Args:
        path: Имя файла (будет создан в outputs/)
        content: Содержимое файла
    """
    try:
        # Безопасность: только имя файла, без path traversal
        safe_name = Path(path).name
        if not safe_name:
            return "Ошибка: некорректное имя файла"

        file_path = OUTPUT_DIR / safe_name
        file_path.write_text(content, encoding="utf-8")
        return f"✓ Файл создан: {file_path}"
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
        content = filepath.read_text(encoding="utf-8")
        # Ограничиваем вывод
        if len(content) > 10_000:
            content = content[:10_000] + f"\n\n... (обрезано, всего {len(content)} символов)"
        return f"[{filepath}]\n\n{content}"
    except UnicodeDecodeError:
        return f"Файл {filepath} — бинарный, невозможно прочитать как текст"
    except Exception as e:
        return f"Ошибка чтения: {e}"


def list_files(directory: str = "outputs") -> str:
    """Список файлов в директории.

    Args:
        directory: "outputs" или "work"
    """
    target = OUTPUT_DIR if directory == "outputs" else WORK_DIR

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


def excel_create_pivot(
    source_file: str,
    output_file: str,
    row_fields: str,
    column_fields: str = None,
    value_field: str = None,
    agg_func: str = "sum",
    show_totals: bool = True
) -> str:
    """
    Создать сводную таблицу (pivot table) из данных Excel.

    Args:
        source_file: Имя исходного файла
        output_file: Имя файла для сохранения сводной
        row_fields: JSON список полей для строк: ["Категория", "Продукт"]
        column_fields: JSON список полей для столбцов: ["Месяц"] (опционально)
        value_field: Поле для агрегации ("Сумма", "Количество")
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

        # Парсим поля
        rows = json.loads(row_fields) if isinstance(row_fields, str) else row_fields
        cols = json.loads(column_fields) if column_fields and isinstance(column_fields, str) else column_fields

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

        # Создаём сводную
        pivot_params = {
            'values': value_field,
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
        output_path = _out_path(output_file)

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
            for column in ws.columns:
                max_length = 0
                column_letter = column[0].column_letter
                for cell in column:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                ws.column_dimensions[column_letter].width = min(max_length + 2, 40)

        total_rows = len(pivot)
        total_cols = len(pivot.columns) if hasattr(pivot, 'columns') else 1

        return (
            f"✓ Сводная таблица: {output_file}\n\n"
            f"Строки: {', '.join(rows)}\n"
            f"Столбцы: {', '.join(cols) if cols else 'нет'}\n"
            f"Агрегация: {agg_func}({value_field})\n"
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

        analysis = []
        analysis.append(f"Файл: {source_path.name}")
        analysis.append(f"Строк: {len(df)}, Колонок: {len(df.columns)}\n")

        analysis.append("Поля:")
        for col in df.columns:
            dtype = df[col].dtype
            unique = df[col].nunique()
            nulls = df[col].isnull().sum()

            if unique < 50 and dtype == 'object':
                tip = "→ для группировки (строки/столбцы)"
            elif dtype in ['int64', 'float64']:
                tip = "→ для агрегации (значения)"
            else:
                tip = ""

            analysis.append(
                f"  • {col}: тип={dtype}, уникальных={unique}, пустых={nulls} {tip}"
            )

        # Рекомендации
        categorical = [c for c in df.columns if df[c].dtype == 'object' and df[c].nunique() < 50]
        numeric = [c for c in df.columns if df[c].dtype in ['int64', 'float64']]

        analysis.append("\nРекомендации:")
        if categorical and numeric:
            analysis.append(f"  • Группировка: {', '.join(categorical[:3])}")
            analysis.append(f"  • Агрегация: {', '.join(numeric[:3])}")

            # Пример команды
            analysis.append(f"\n  Пример вызова:")
            analysis.append(
                f'  excel_create_pivot("{source_path.name}", "pivot.xlsx", '
                f"'{json.dumps(categorical[:1])}', None, \"{numeric[0]}\", \"sum\")"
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

        doc = pymupdf.open(str(filepath))
        total = len(doc)
        pages_to_read = min(total, max_pages)

        text_parts = []
        for i in range(pages_to_read):
            page = doc[i]
            text = page.get_text()
            if text.strip():
                text_parts.append(f"--- Страница {i + 1} ---\n{text.strip()}")

        doc.close()

        if not text_parts:
            return f"PDF {filepath.name}: {total} страниц, но текст не извлечён (возможно, скан)"

        content = "\n\n".join(text_parts)
        # Ограничиваем вывод
        if len(content) > 15000:
            content = content[:15000] + f"\n\n... (обрезано, прочитано {pages_to_read}/{total} стр.)"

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

        doc = pymupdf.open(str(filepath))
        meta = doc.metadata

        size_mb = filepath.stat().st_size / (1024 * 1024)

        info = [
            f"Файл: {filepath.name}",
            f"Размер: {size_mb:.2f} MB",
            f"Страниц: {len(doc)}",
        ]

        if meta:
            for key in ["title", "author", "subject", "creator"]:
                val = meta.get(key, "")
                if val:
                    info.append(f"{key.capitalize()}: {val}")

        doc.close()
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

        # Парсим номера страниц
        page_nums = []
        for part in pages.split(","):
            part = part.strip()
            if "-" in part:
                start, end = part.split("-", 1)
                page_nums.extend(range(int(start) - 1, int(end)))
            else:
                page_nums.append(int(part) - 1)

        doc = pymupdf.open(str(filepath))
        new_doc = pymupdf.open()

        for pn in page_nums:
            if 0 <= pn < len(doc):
                new_doc.insert_pdf(doc, from_page=pn, to_page=pn)

        output_path = _out_path(output_filename)
        new_doc.save(str(output_path))
        new_doc.close()
        doc.close()

        return f"✓ Извлечено {len(page_nums)} страниц → {output_filename}"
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

        parts = []

        # Параграфы
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                style = para.style.name if para.style else ""
                if "Heading" in style:
                    level = style.replace("Heading ", "").replace("Heading", "1")
                    parts.append(f"{'#' * int(level)} {text}")
                else:
                    parts.append(text)

        # Таблицы
        for i, table in enumerate(doc.tables):
            parts.append(f"\n--- Таблица {i + 1} ---")
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                parts.append(" | ".join(cells))

        content = "\n\n".join(parts)
        if len(content) > 15000:
            content = content[:15000] + "\n\n... (обрезано)"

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

        output_path = _out_path(filename)
        doc.save(str(output_path))

        return f"✓ Word создан: {filename} ({len(doc.paragraphs)} параграфов)"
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

        img = Image.open(filepath)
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
        output_filename: Имя выходного файла (пустое = перезаписать)
    """
    if not IMAGE_AVAILABLE:
        return "Ошибка: Pillow не установлен"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        img = Image.open(filepath)

        if height == 0:
            ratio = width / img.width
            height = int(img.height * ratio)

        resized = img.resize((width, height), Image.LANCZOS)

        out_name = output_filename or filepath.name
        out_path = _out_path(out_name)
        resized.save(out_path)

        img.close()
        resized.close()

        return f"✓ {out_name}: {width}×{height} px"
    except Exception as e:
        return f"Ошибка: {e}"


def image_convert(filename: str, output_format: str, output_filename: str = "") -> str:
    """Конвертировать изображение в другой формат.

    Args:
        filename: Исходный файл
        output_format: Целевой формат: png, jpg, jpeg, webp, bmp, tiff
        output_filename: Имя выходного файла (опционально)
    """
    if not IMAGE_AVAILABLE:
        return "Ошибка: Pillow не установлен"

    allowed = {"png", "jpg", "jpeg", "webp", "bmp", "tiff", "gif"}
    fmt = output_format.lower().strip(".")
    if fmt not in allowed:
        return f"Неподдерживаемый формат. Доступные: {', '.join(allowed)}"

    try:
        filepath = _resolve_file(filename)
        if not filepath:
            return f"Файл не найден: {filename}"

        img = Image.open(filepath)

        # RGBA → RGB для jpg
        if fmt in ("jpg", "jpeg") and img.mode == "RGBA":
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[3])
            img = bg

        if not output_filename:
            output_filename = filepath.stem + "." + fmt

        out_path = _out_path(output_filename)
        img.save(out_path)
        img.close()

        size_kb = out_path.stat().st_size / 1024
        return f"✓ {output_filename} ({size_kb:.1f} KB)"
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

        img = Image.open(filepath)
        cropped = img.crop((left, top, right, bottom))

        out_name = output_filename or f"cropped_{filepath.name}"
        out_path = _out_path(out_name)
        cropped.save(out_path)

        img.close()
        cropped.close()

        return f"✓ {out_name}: {right - left}×{bottom - top} px"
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

        img = Image.open(filepath)

        if brightness != 1.0:
            img = ImageEnhance.Brightness(img).enhance(brightness)
        if contrast != 1.0:
            img = ImageEnhance.Contrast(img).enhance(contrast)
        if sharpness != 1.0:
            img = ImageEnhance.Sharpness(img).enhance(sharpness)
        if rotate:
            img = img.rotate(rotate, expand=True)

        out_name = output_filename or f"adjusted_{filepath.name}"
        out_path = _out_path(out_name)
        img.save(out_path)
        img.close()

        changes = []
        if brightness != 1.0: changes.append(f"яркость={brightness}")
        if contrast != 1.0: changes.append(f"контраст={contrast}")
        if sharpness != 1.0: changes.append(f"резкость={sharpness}")
        if rotate: changes.append(f"поворот={rotate}°")

        return f"✓ {out_name}: {', '.join(changes)}"
    except Exception as e:
        return f"Ошибка: {e}"


def document_read_part(filename: str, part: int = 1, part_size: int = 6000) -> str:
    """Прочитать длинный документ ПО ЧАСТЯМ, без обрезки (PDF, DOCX, TXT, XLSX, CSV).

    Возвращает часть номер `part` и общее число частей. Читай части по порядку
    (1, 2, 3…), пока не дойдёшь до последней, делая заметки по каждой.

    Args:
        filename: Имя файла или полный путь
        part: Номер части, начиная с 1
        part_size: Размер части в символах (по умолчанию 6000 ≈ 1500–2000 токенов)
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
    tail = "" if part == n else f"\n\n[Дальше: document_read_part(\"{filename}\", part={part + 1})]"
    return (f"📄 {Path(filename).name} — часть {part} из {n} "
            f"(всего {len(text):,} символов)\n{'─' * 40}\n{chunks[part - 1]}{tail}")
