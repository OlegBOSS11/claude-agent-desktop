# Claude Agent Desktop

Десктопное приложение для Mac и Windows — AI-ассистент на базе Claude с поддержкой Excel, поиска и выполнения кода.

## Скриншоты

```
┌──────────────────────────────────────────────────────┐
│  Claude Agent v9.0          Claude 3.5 Haiku  ● Подключен │
│                              [Новый чат] [Настройки] │
├──────────────────────────────────────────────────────┤
│                                                       │
│  ℹ️ Добро пожаловать в Claude Agent!                  │
│                                                       │
│                    ┌─────────────────────────────┐    │
│                    │ 🧑 Вы                        │    │
│                    │ Создай Excel с продажами     │    │
│                    └─────────────────────────────┘    │
│  ┌───────────────────────────────────────┐            │
│  │ 🤖 Ассистент                          │            │
│  │ ✓ Excel создан: outputs/sales.xlsx    │            │
│  │ 15 строк, 4 колонки                  │            │
│  └───────────────────────────────────────┘            │
│                                                       │
├──────────────────────────────────────────────────────┤
│  [  Введите сообщение...                   ] [Отправить] │
└──────────────────────────────────────────────────────┘
```

## Структура проекта

```
claude-agent-desktop/
├── claude_agent_gui.py      # GUI приложение (главный файл)
├── claude_agent_v3.py       # Движок агента (LangChain, веб/bash/python, память)
├── office_tools.py          # Офисные инструменты (Excel/PDF/Word/картинки), без LangChain
├── office_mcp_server.py     # Офисные инструменты как MCP-сервер
├── requirements.txt         # Зависимости десктоп-приложения
├── requirements-mcp.txt     # Зависимости MCP-сервера (без LangChain)
├── build.py                 # Скрипт сборки .exe / .app
├── settings.json            # Настройки (создаётся автоматически)
├── outputs/                 # Выходные файлы агента
└── work/                    # Рабочая директория
```

## Быстрый старт

### 1. Установка зависимостей

```bash
pip install -r requirements.txt
```

### 2. Запуск

```bash
python claude_agent_gui.py
```

### 3. Настройка

1. Нажмите **«Настройки»** в правом верхнем углу
2. Введите **API-ключ** (от ProxyAPI, OpenAI или Anthropic-совместимого прокси)
3. Выберите **модель Claude** из списка
4. Укажите **Base URL** вашего API-прокси
5. Нажмите **«Сохранить»**

## Сборка приложения

### Windows (.exe)

```bash
pip install pyinstaller
python build.py windows
```

Результат: `dist/Claude Agent.exe`

### macOS (.app)

```bash
pip install pyinstaller
python build.py macos
```

Результат: `dist/Claude Agent.app`

### Авто-определение ОС

```bash
python build.py
```

## Модели

Подходит любая модель, доступная через OpenAI-совместимый API (ProxyAPI, OpenAI,
OpenRouter, DeepSeek и др.). Название вводится в Настройках так, как его ждёт
провайдер, например:

| Модель | ID (пример для ProxyAPI) |
|--------|--------------------------|
| Claude Sonnet 4.5 | `claude-sonnet-4-5` |
| Claude Haiku 4.5 | `claude-haiku-4-5` |
| DeepSeek V3 | `deepseek-chat` |

Для анализа картинок укажите в Настройках **Vision-модель** с поддержкой изображений
(у `deepseek-chat` её нет). Для reasoning-моделей (o1/o3/o4, gpt-5, deepseek-reasoner)
temperature не передаётся автоматически.

## Быстрые команды

| Команда | Описание |
|---------|----------|
| `/help` | Справка |
| `/files` | Список файлов в outputs/ |
| `/clear` | Начать новый чат (старый остаётся в истории) |
| `/settings` | Открыть настройки |
| `/model` | Показать текущую модель |
| `/dir` | Показать папку для файлов |
| `/export` | Сохранить чат в Markdown |

## Возможности агента

- **Поиск в интернете** — DuckDuckGo
- **Excel** — создание, чтение, редактирование, формулы, стили, сводные таблицы
- **Python** — выполнение кода (с sandbox-ограничениями)
- **Bash** — выполнение команд (с защитой от деструктивных операций)
- **Файлы** — создание, чтение, конвертация CSV → Excel
- **Память** — контекст сохраняется в рамках сессии

## MCP-сервер: офисные инструменты в любом агенте

`office_mcp_server.py` отдаёт инструменты для Excel, CSV, PDF, Word и изображений
по протоколу [MCP](https://modelcontextprotocol.io). Их можно подключить к
Hermes Agent, Claude Desktop, Claude Code, Cursor и другим MCP-клиентам —
цикл агента, память и разрешения берёт на себя клиент.

```bash
pip install -r requirements-mcp.txt
python office_mcp_server.py --output-dir ~/Documents/office-mcp   # проверка запуска (stdio)
```

**Инструменты (25):**
- Excel: `excel_read`, `excel_read_structured` (объединённые ячейки, многоуровневые заголовки),
  `excel_create`, `excel_edit_cell`, `excel_add_formulas`, `excel_style`,
  `excel_from_csv` (кодировка и разделитель `;` определяются сами),
  `excel_create_pivot`, `excel_pivot_analyze`
- PDF / Word: `pdf_read`, `pdf_info`, `pdf_extract_pages`, `docx_read`, `docx_create`, `docx_to_pdf`
- Длинные документы: `document_read_part` — чтение по частям без обрезки
- Изображения: `image_view` (показать картинку модели), `image_info`, `image_resize`,
  `image_convert`, `image_crop`, `image_adjust`
- Файлы: `list_files`, `view_file`, `create_file`

Чтение принимает полный путь к файлу. Новые файлы создаются только в `--output-dir`.
`excel_edit_cell`, `excel_add_formulas`, `excel_style` меняют файл на месте, только если он
лежит в папке вывода; файл в другом месте не трогается — правки сохраняются в его копию
в папке вывода (путь возвращается в ответе). Инструменты чтения помечены `readOnlyHint`.

Excel: значения формул берутся из сохранённых Excel результатов. Если файл сохранён не
в Excel (например, после правки формул этими инструментами), вместо пустых ячеек
показывается текст формулы с предупреждением — пересчитать можно, открыв и сохранив
файл в Excel или LibreOffice. Коды с ведущими нулями («007») и длинные номера остаются
текстом.
Bash, Python, веб-поиск и браузер в MCP-сервер не входят — у клиентов есть свои.

### Hermes Agent

`~/.hermes/config.yaml`:

```yaml
mcp_servers:
  office:
    command: "python"
    args: ["/путь/к/claude-agent-desktop/office_mcp_server.py",
           "--output-dir", "/home/user/Documents/office-mcp"]
    trust: untrusted   # подтверждение для инструментов, изменяющих файлы
```

После изменения конфига: `/reload mcp` в чате Hermes.

### Claude Desktop / Claude Code / Cursor

```json
{
  "mcpServers": {
    "office": {
      "command": "python",
      "args": ["/путь/к/claude-agent-desktop/office_mcp_server.py",
               "--output-dir", "/Users/me/Documents/office-mcp"]
    }
  }
}
```

Claude Code: `claude mcp add office -- python /путь/к/office_mcp_server.py --output-dir ~/office-mcp`

### По HTTP

```bash
python office_mcp_server.py --http 8765   # http://127.0.0.1:8765/mcp (только localhost)
```

## Безопасность

- Bash и Python: мягкий фильтр опасных команд (`rm -rf /`, `sudo`, `exec`, `os.system`…) —
  это **не песочница**, код выполняется с правами пользователя
- Веб: запросы к локальным и внутренним адресам блокируются (в т.ч. после редиректов)
- Файлы: новые файлы создаются только в `outputs/`
- API-ключ хранится в системном хранилище (Keychain / Credential Manager / Secret Service)
  через `keyring`; без него — в `settings.json` с правами только для владельца

## Требования

- Python 3.9+ (MCP-сервер — Python 3.10+)
- macOS 10.15+ или Windows 10+
- API-ключ от Claude-совместимого прокси

## Лицензия

MIT
