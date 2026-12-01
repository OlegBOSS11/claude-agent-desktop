"""
Office MCP Server — офисные инструменты Claude Agent Desktop как MCP-сервер.

Даёт любому MCP-клиенту (Hermes Agent, Claude Desktop, Claude Code, Cursor,
DeepSeek Harness через MCP-плагин и т.д.) инструменты для Excel, PDF, Word и
изображений: чтение таблиц с многоуровневыми заголовками и объединёнными
ячейками, сводные таблицы, CSV в русской локали, чтение длинных документов
по частям.

Запуск (stdio — так его запускают MCP-клиенты):
    python office_mcp_server.py --output-dir ~/Documents/office-mcp

Запуск по HTTP (Streamable HTTP, только localhost):
    python office_mcp_server.py --http 8765

Зависимости: pip install -r requirements-mcp.txt  (LangChain не нужен)

Чтение файлов: принимается полный путь или имя файла в папке вывода.
Запись: новые файлы создаются ТОЛЬКО в папке вывода (--output-dir);
инструменты правки Excel меняют файл на месте, только если он в папке вывода;
файл в другом месте не трогается — правки сохраняются в его копию.

Агентские инструменты (bash, python, веб-поиск, браузер) намеренно НЕ
экспортируются — у MCP-клиентов есть свои, с их собственной системой разрешений.
"""

import argparse
import contextlib
import functools
import io
import logging
import os
import sys
from pathlib import Path


def _parse_args():
    p = argparse.ArgumentParser(description="Office MCP Server (Excel / PDF / Word / изображения)")
    p.add_argument("--output-dir", default=os.getenv("OFFICE_MCP_OUTPUT_DIR"),
                   help="Папка для создаваемых файлов (по умолчанию ./outputs рядом со скриптом)")
    p.add_argument("--work-dir", default=os.getenv("OFFICE_MCP_WORK_DIR"),
                   help="Дополнительная папка, где ищутся файлы по имени")
    p.add_argument("--http", type=int, metavar="PORT",
                   help="Запустить по Streamable HTTP на 127.0.0.1:PORT вместо stdio")
    return p.parse_args()


ARGS = _parse_args()

# В режиме stdio stdout — это канал протокола: всё логирование только в stderr
logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                    format="%(asctime)s [%(levelname)s] %(message)s")

with contextlib.redirect_stdout(sys.stderr):
    import office_tools as core

core.set_dirs(output_dir=ARGS.output_dir, work_dir=ARGS.work_dir)

# MCP Python SDK 2.x (MCPServer) или 1.x (FastMCP) — API регистрации одинаковый
try:
    from mcp.server.mcpserver import MCPServer as _Server, Image
    from mcp.server.mcpserver.exceptions import ToolError
    _SDK_V2 = True
except ImportError:
    from mcp.server.fastmcp import FastMCP as _Server, Image
    from mcp.server.fastmcp.exceptions import ToolError
    _SDK_V2 = False
from mcp.types import ToolAnnotations


def _annotations(read_only: bool, destructive: bool = False) -> ToolAnnotations:
    try:  # SDK 2.x
        return ToolAnnotations(read_only_hint=read_only, destructive_hint=destructive,
                               open_world_hint=False)
    except Exception:  # SDK 1.x
        return ToolAnnotations(readOnlyHint=read_only, destructiveHint=destructive,
                               openWorldHint=False)


INSTRUCTIONS = f"""Инструменты для офисных файлов: Excel, CSV, PDF, Word (DOCX), изображения.
- Файлы можно передавать полным путём. Новые файлы создаются в папке: {core.OUTPUT_DIR}
- Excel с объединёнными ячейками или многоуровневыми заголовками: excel_read_structured.
- Длинные PDF/DOCX/TXT: document_read_part — читай части по порядку до последней.
- Чтобы посмотреть изображение самому: image_view."""

server = _Server(name="office-tools", instructions=INSTRUCTIONS)


def _register(tool_obj, read_only: bool, destructive: bool = False):
    """Регистрирует функцию из office_tools как MCP-инструмент."""
    fn = tool_obj

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        # Защищаем канал stdio от случайных print() внутри инструментов
        with contextlib.redirect_stdout(sys.stderr):
            return fn(*args, **kwargs)

    server.add_tool(wrapper, name=fn.__name__, description=(fn.__doc__ or "").strip(),
                    annotations=_annotations(read_only, destructive))


# --- Только чтение ---
for t in (core.excel_read, core.excel_read_structured, core.excel_pivot_analyze,
          core.pdf_read, core.pdf_info, core.docx_read, core.image_info,
          core.document_read_part, core.list_files, core.view_file):
    _register(t, read_only=True)

# --- Создают новые файлы в папке вывода ---
for t in (core.excel_create, core.excel_from_csv, core.excel_create_pivot,
          core.pdf_extract_pages, core.docx_create, core.docx_to_pdf,
          core.image_resize, core.image_convert, core.image_crop, core.image_adjust,
          core.create_file):
    _register(t, read_only=False)

# --- Изменяют Excel-файл (вне папки вывода — правят копию) ---
for t in (core.excel_add_formulas, core.excel_style, core.excel_edit_cell):
    _register(t, read_only=False, destructive=True)


@server.tool(annotations=_annotations(read_only=True))
def image_view(filename: str, max_size: int = 1568) -> Image:
    """Показать изображение модели (PNG/JPG/WEBP/BMP/TIFF…), уменьшив до max_size пикселей.

    Используй, чтобы самому посмотреть, что на картинке (вместо отдельной vision-модели).

    Args:
        filename: Имя файла или полный путь
        max_size: Максимальная сторона в пикселях (по умолчанию 1568)
    """
    # ToolError — текст ошибки доходит до клиента (прочие исключения SDK 2.x скрывает)
    path = core._resolve_file(filename)
    if not path:
        raise ToolError(f"Файл не найден: {filename}")
    if not core.IMAGE_AVAILABLE:
        raise ToolError("Нужен Pillow: pip install Pillow")
    side = min(max(int(max_size), 64), 4096)
    try:
        img = core._open_image(path)  # с поворотом по EXIF
    except Exception as e:
        raise ToolError(f"Не удалось открыть изображение {path.name}: {e}") from e
    with img:
        img.thumbnail((side, side))
        buf = io.BytesIO()
        if img.mode in ("RGBA", "LA", "P"):
            img.convert("RGBA").save(buf, format="PNG")
            return Image(data=buf.getvalue(), format="png")
        img.convert("RGB").save(buf, format="JPEG", quality=90)
        return Image(data=buf.getvalue(), format="jpeg")


def main():
    if ARGS.http:
        if _SDK_V2:  # SDK 2.x: параметры передаются в run()
            server.run("streamable-http", host="127.0.0.1", port=ARGS.http)
        else:  # SDK 1.x: параметры в settings
            server.settings.host, server.settings.port = "127.0.0.1", ARGS.http
            server.run("streamable-http")
    else:
        server.run()


if __name__ == "__main__":
    main()
