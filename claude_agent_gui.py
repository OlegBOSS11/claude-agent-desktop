"""
Claude Agent Desktop v8
• Стриминг ответов, кнопка остановки
• Сайдбар с поиском, toggle, Ctrl+N
• Браузерные инструменты (Selenium, опционально)
• Автообновление через GitHub Releases
• Temperature, DeepSeek think-фильтр
"""

import os, sys, json, shutil, threading, uuid, subprocess, platform, re, time
import urllib.request
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, List
from tkinter import filedialog
import tkinter as tk
import tkinter.font as tkfont

# Keyring — безопасное хранение API-ключей (опционально)
try:
    import keyring
    _KEYRING_SERVICE = "claude-agent-desktop"
    _KEYRING_USER = "api_key"
    KEYRING_AVAILABLE = True
except ImportError:
    KEYRING_AVAILABLE = False

import customtkinter as ctk

# Drag & Drop (опционально)
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_AVAILABLE = True
except ImportError:
    DND_AVAILABLE = False

# ============ CONSTANTS ============

APP_NAME = "Claude Agent"
APP_VERSION = "9.0"
GITHUB_REPO = "OlegBOSS11/claude-agent-desktop"
GITHUB_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
WINDOW_SIZE = "1040x760"
MIN_SIZE = (820, 580)

# ============ LOCALIZATION ============

LANGS = {
    "Русский": {
        "new_chat": "Новый чат", "search": "🔍 Поиск...", "files": "📂 Файлы",
        "settings": "Настройки", "save": "Сохранить", "cancel": "Отмена",
        "api_key": "API ключ", "api_hint": "Ключ от ProxyAPI, OpenAI или другого провайдера",
        "model": "Модель", "model_hint": "Выберите или введите название",
        "vision_model": "Vision-модель (картинки)",
        "vision_hint": "Модель с поддержкой изображений. Пусто — основная модель",
        "base_url": "Base URL", "url_hint": "Выберите или введите URL",
        "output_dir": "Папка для файлов", "temperature": "Temperature",
        "temp_hint": "0 = точный, 1 = креативный. Авто для reasoning-моделей",
        "appearance": "Оформление", "theme": "Тема", "font_size": "Размер шрифта",
        "bubble_color": "Цвет ваших сообщений", "language": "Язык интерфейса",
        "you": "Вы", "assistant": "Ассистент", "thinking": "✦ Думаю...",
        "connected": "Подключен", "disconnected": "Не подключен", "reconnecting": "Переподключение",
        "no_chats": "Нет чатов", "not_found": "Ничего не найдено",
        "show": "Показать", "hide": "Скрыть",
        "hint_bar": "Enter — отправить  •  Shift+Enter — перенос  •  📎 — файл  •  /help",
        "attach_tip": "📎 Загрузить файлы:\nExcel, CSV, PDF, Word,\nизображения, текст, код",
        "agent_ready": "✓ Агент готов", "no_api_key": "⚠️ Настройки → API-ключ",
        "welcome_sub": "AI-ассистент: поиск, Excel, PDF, Word, изображения, код",
        "update_available": "🔄 Доступна версия", "download": "Скачать",
        "copy": "📋", "retry": "🔄",
        "copy_selected": "Копировать выделенное", "copy_all": "Копировать всё",
        "paste": "Вставить", "cut": "Вырезать", "select_all": "Выделить всё",
        "theme_restart": "Тема изменена",
        "settings_updated": "Настройки обновлены",
        "excel": "Excel", "pdf_word": "PDF/Word", "images": "Картинки", "code": "Код",
    },
    "English": {
        "new_chat": "New chat", "search": "🔍 Search...", "files": "📂 Files",
        "settings": "Settings", "save": "Save", "cancel": "Cancel",
        "api_key": "API key", "api_hint": "Key from ProxyAPI, OpenAI or other provider",
        "model": "Model", "model_hint": "Select or type model name",
        "vision_model": "Vision model (images)",
        "vision_hint": "A model that accepts images. Empty — main model",
        "base_url": "Base URL", "url_hint": "Select or type URL",
        "output_dir": "Output folder", "temperature": "Temperature",
        "temp_hint": "0 = precise, 1 = creative. Auto for reasoning models",
        "appearance": "Appearance", "theme": "Theme", "font_size": "Font size",
        "bubble_color": "Your message color", "language": "Interface language",
        "you": "You", "assistant": "Assistant", "thinking": "✦ Thinking...",
        "connected": "Connected", "disconnected": "Disconnected", "reconnecting": "Reconnecting",
        "no_chats": "No chats", "not_found": "Nothing found",
        "show": "Show", "hide": "Hide",
        "hint_bar": "Enter — send  •  Shift+Enter — new line  •  📎 — file  •  /help",
        "attach_tip": "📎 Upload files:\nExcel, CSV, PDF, Word,\nimages, text, code",
        "agent_ready": "✓ Agent ready", "no_api_key": "⚠️ Settings → API key",
        "welcome_sub": "AI assistant: search, Excel, PDF, Word, images, code",
        "update_available": "🔄 Update available", "download": "Download",
        "copy": "📋", "retry": "🔄",
        "copy_selected": "Copy selected", "copy_all": "Copy all",
        "paste": "Paste", "cut": "Cut", "select_all": "Select all",
        "theme_restart": "Theme changed",
        "settings_updated": "Settings updated",
        "excel": "Excel", "pdf_word": "PDF/Word", "images": "Images", "code": "Code",
    },
}

def T(key):
    """Получить перевод по ключу."""
    lang = _current_lang
    return LANGS.get(lang, LANGS["Русский"]).get(key, key)

_current_lang = "Русский"

if getattr(sys, 'frozen', False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent



def _user_data_dir() -> Path:
    """Папка данных пользователя (настройки, история, файлы) по правилам ОС."""
    home = Path.home()
    if platform.system() == "Windows":
        return Path(os.environ.get("APPDATA", home / "AppData" / "Roaming")) / "ClaudeAgent"
    if platform.system() == "Darwin":
        return home / "Library" / "Application Support" / "ClaudeAgent"
    return Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share")) / "claude-agent"


def _pick_data_dir() -> Path:
    """Рядом с программой — если там уже есть данные или это запуск из исходников и
    папка доступна для записи; иначе (сборка в Program Files, .app) — папка пользователя."""
    writable = os.access(APP_DIR, os.W_OK)
    has_data = (APP_DIR / "settings.json").exists() or (APP_DIR / "chat_history").exists()
    if writable and (has_data or not getattr(sys, "frozen", False)):
        return APP_DIR
    d = _user_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


DATA_DIR = _pick_data_dir()
SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_DIR = DATA_DIR / "chat_history"

PRESET_MODELS = [
    "claude-opus-4-6", "claude-opus-4-5", "claude-sonnet-4-5",
    "claude-sonnet-4-20250514", "claude-3-7-sonnet-20250219",
    "claude-haiku-4-5", "claude-3-5-haiku-20241022",
]
PRESET_URLS = [
    "https://openai.api.proxyapi.ru/v1",
    "https://api.openai.com/v1",
    "https://api.anthropic.com/v1",
]

BUBBLE_COLORS = {
    "Синий": "#2563EB", "Фиолетовый": "#7C5CFC", "Зелёный": "#059669",
    "Красный": "#DC2626", "Оранжевый": "#EA580C", "Розовый": "#DB2777",
    "Бирюзовый": "#0891B2", "Серый": "#4B5563",
}

# ============ THEME ============

def _dark():
    return {
        "bg": "#0D0D0F", "bg2": "#16161A", "bg3": "#1E1E24",
        "bg_input": "#1A1A20", "border": "#2A2A32", "border_lt": "#35353F",
        "text": "#E8E8ED", "text2": "#9898A4", "text3": "#65656F",
        "bot_bg": "#1E1E24", "bot_text": "#E8E8ED",
        "accent": "#7C5CFC", "accent_h": "#6B4FE0",
        "ok": "#22C55E", "err": "#EF4444", "warn": "#F59E0B",
        "file_bg": "#1C2333", "file_bd": "#2D3A50", "link": "#60A5FA",
        "sidebar": "#111114", "sidebar_hover": "#1C1C22", "sidebar_active": "#252530",
        "user_bubble": "",  # пустой = использовать цвет из BUBBLE_COLORS
    }

def _light():
    return {
        "bg": "#FFFFFF", "bg2": "#F5F5F7", "bg3": "#EAEAEF",
        "bg_input": "#FFFFFF", "border": "#D4D4DC", "border_lt": "#C8C8D0",
        "text": "#1A1A1F", "text2": "#5A5A68", "text3": "#8A8A98",
        "bot_bg": "#F5F5F8", "bot_text": "#1A1A1F",
        "accent": "#7C5CFC", "accent_h": "#6B4FE0",
        "ok": "#16A34A", "err": "#DC2626", "warn": "#D97706",
        "file_bg": "#EFF6FF", "file_bd": "#BFDBFE", "link": "#2563EB",
        "sidebar": "#F0F0F3", "sidebar_hover": "#E5E5EA", "sidebar_active": "#D8D8E0",
        "user_bubble": "#E8E8ED",  # бледно-серый пузырь для светлой темы
    }

C = _dark()

def apply_theme(name):
    global C
    if name == "Light": C = _light(); ctk.set_appearance_mode("Light")
    elif name == "Dark": C = _dark(); ctk.set_appearance_mode("Dark")
    else:
        ctk.set_appearance_mode("System")
        C = _light() if ctk.get_appearance_mode() == "Light" else _dark()


# ============ SETTINGS ============

def _defaults():
    return {
        "api_key": "", "model": "claude-3-5-haiku-20241022",
        "base_url": PRESET_URLS[0], "output_dir": "",
        "custom_models": [], "custom_urls": [],
        "theme": "Dark", "bubble_color": "Синий",
        "font_size": 14, "sidebar_width": 210,
        "bg_image": "", "language": "Русский",
    }

def _atomic_write_json(path: Path, data, private: bool = False) -> None:
    """Запись JSON через временный файл: при сбое старый файл остаётся целым.
    private=True — файл сразу создаётся с правами только для владельца (Unix)."""
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        if private and platform.system() != "Windows":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise


def load_settings():
    d = _defaults()
    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                d.update(json.load(f))
    except Exception:
        pass
    # Ключ в файле есть только если запись в keyring не удалась/не подтвердилась
    # при последнем сохранении — тогда он актуальнее, чем запись в keyring.
    if not isinstance(d.get("api_key"), str):
        d["api_key"] = ""
    if KEYRING_AVAILABLE and not d["api_key"]:
        try:
            stored_key = keyring.get_password(_KEYRING_SERVICE, _KEYRING_USER)
            if stored_key:
                d["api_key"] = stored_key
        except Exception:
            pass
    return d

def save_settings(s):
    # Сохраняем API-ключ в системное хранилище, из файла убираем
    s_to_file = s.copy()
    key = s.get("api_key", "")
    if KEYRING_AVAILABLE:
        try:
            keyring.set_password(_KEYRING_SERVICE, _KEYRING_USER, key)
            # Некоторые backend'ы молча ничего не сохраняют — проверяем чтением
            if (keyring.get_password(_KEYRING_SERVICE, _KEYRING_USER) or "") == key:
                s_to_file["api_key"] = ""  # не хранить в plaintext
        except Exception:
            pass  # если keyring недоступен — fallback в файл
    try:
        # Права «только владелец» выставляются до записи (ключ может быть в файле)
        _atomic_write_json(SETTINGS_FILE, s_to_file, private=True)
    except Exception:
        pass

def all_models(s): return list(dict.fromkeys(PRESET_MODELS + s.get("custom_models", [])))
def all_urls(s): return list(dict.fromkeys(PRESET_URLS + s.get("custom_urls", [])))
def user_bubble(s): return BUBBLE_COLORS.get(s.get("bubble_color", "Синий"), "#2563EB")


# ============ CHAT HISTORY ============

class ChatHistory:
    def __init__(self):
        HISTORY_DIR.mkdir(exist_ok=True)
        # Кэш заголовков для сайдбара: id -> (mtime_ns, size, title, updated).
        # Без него каждое сохранение/нажатие в поиске перечитывало все файлы целиком.
        self._meta: Dict[str, tuple] = {}
    def save_chat(self, cid, title, msgs):
        p = HISTORY_DIR / f"{cid}.json"
        updated = datetime.now().isoformat()
        _atomic_write_json(p, {"id": cid, "title": title, "updated": updated, "messages": msgs})
        try:
            st = p.stat()
            self._meta[cid] = (st.st_mtime_ns, st.st_size, str(title or ""), updated)
        except OSError:
            self._meta.pop(cid, None)
    def load_chat(self, cid):
        p = HISTORY_DIR / f"{cid}.json"
        if not p.exists(): return None
        try:
            with open(p, "r", encoding="utf-8") as f: d = json.load(f)
        except (OSError, ValueError):
            return None
        if not isinstance(d, dict): return None
        msgs = d.get("messages")
        d["messages"] = [m for m in msgs if isinstance(m, dict)] if isinstance(msgs, list) else []
        d["title"] = str(d.get("title") or "")
        return d
    def list_chats(self):
        chats = []
        seen = set()
        for f in HISTORY_DIR.glob("*.json"):
            cid = f.stem  # id = имя файла: по нему чат загружается и удаляется
            seen.add(cid)
            try:
                st = f.stat()
                m = self._meta.get(cid)
                if m is None or m[0] != st.st_mtime_ns or m[1] != st.st_size:
                    with open(f, "r", encoding="utf-8") as fh: d = json.load(fh)
                    if not isinstance(d, dict): continue
                    m = (st.st_mtime_ns, st.st_size, str(d.get("title") or ""),
                         str(d.get("updated") or ""))
                    self._meta[cid] = m
                chats.append({"id": cid, "title": m[2], "updated": m[3]})
            except Exception: pass
        for cid in [c for c in self._meta if c not in seen]:
            del self._meta[cid]
        chats.sort(key=lambda x: x.get("updated", ""), reverse=True); return chats
    def delete_chat(self, cid):
        p = HISTORY_DIR / f"{cid}.json"
        if p.exists(): p.unlink()
        self._meta.pop(cid, None)
    def export_chat(self, cid, fmt="md"):
        data = self.load_chat(cid)
        if not data: return None
        lines = [f"# {data.get('title','Чат')}\n", f"*{data.get('updated','')}*\n\n---\n"]
        for m in data.get("messages", []):
            s, t = m.get("sender",""), m.get("text","")
            if s == "user": lines.append(f"**Вы:**\n{t}\n")
            elif s == "bot": lines.append(f"**Ассистент:**\n{t}\n")
            else: lines.append(f"*{t}*\n")
            lines.append("---\n")
        # Только буквы/цифры/«-»/«_»: перевод строки и т.п. в имени файла ломают запись на Windows
        safe = re.sub(r'[^\w-]+', '_', data.get('title', 'chat'))[:40].strip('_') or "chat"
        exp = DATA_DIR / "exports"; exp.mkdir(exist_ok=True)
        out = exp / f"{safe}_{cid[:8]}.{fmt}"
        with open(out, "w", encoding="utf-8") as f: f.write("\n".join(lines))
        return str(out)

hist = ChatHistory()

_URL_RE = r'https?://[^\s\)\]\},<>\"\'`]+'
# Блок кода: ```язык\n...``` (язык может содержать «+», «-», «#» и т.п.: c++, objective-c)
_CODE_RE = r'```([^\n`]*)\n(.*?)```'
# Максимальная высота одного текстового поля (без масштаба); дальше — своя прокрутка.
# Без ограничения очень длинный ответ (>32767 px) роняет приложение на X11 (BadAlloc).
MAX_TEXTBOX_H = 1000


class _MsgTextbox(ctk.CTkTextbox):
    """CTkTextbox для сообщений ленты. Стандартный CTkTextbox бесконечно опрашивает
    свои полосы прокрутки каждые 200 мс (лишняя нагрузка на CPU при сотнях сообщений,
    а отложенный вызов уничтоженного виджета мог попасть в чужую функцию-лямбду).
    Здесь проверка выполняется однократно — по вызову из _fit_textbox."""
    def _check_if_scrollbars_needed(self, event=None, continue_loop=False):
        try:
            if self.winfo_exists():
                super()._check_if_scrollbars_needed(event, False)
        except Exception:
            pass


def _strip_think(text: str) -> str:
    """Убрать блоки рассуждений <think>…</think>, в т.ч. незакрытый блок в конце
    (ответ прерван посреди рассуждений)."""
    text = str(text or "")
    # Блок рассуждений — только в начале ответа (или очередного сообщения модели
    # после вызова инструмента, т.е. с начала строки). Упоминание тега «<think>»
    # внутри предложения не должно стирать остальной текст ответа.
    text = re.sub(r'(?:\A|(?<=\n))[ \t]*<think>.*?</think>', '', text, flags=re.DOTALL)
    text = re.sub(r'(?:\A|(?<=\n))[ \t]*<think>(?:(?!</think>).)*\Z', '', text, flags=re.DOTALL)
    return text.strip()


def _clean_url(url: str) -> str:
    """Убрать хвостовую пунктуацию и markdown, захваченные вместе со ссылкой."""
    return url.rstrip(".,;:!?*_'\"»")


def _find_urls(text: str) -> list:
    """Уникальные ссылки в порядке появления."""
    return list(dict.fromkeys(_clean_url(u) for u in re.findall(_URL_RE, text)))


def open_file(fp):
    try:
        p = Path(fp)
        if not p.exists(): return
        if platform.system() == "Darwin": subprocess.Popen(["open", str(p)])
        elif platform.system() == "Windows": os.startfile(str(p))
        else: subprocess.Popen(["xdg-open", str(p)])
    except Exception: pass

def open_folder(fp):
    try:
        p = Path(fp)
        if not p.exists(): return
        if platform.system() == "Darwin": subprocess.Popen(["open", str(p)])
        elif platform.system() == "Windows": subprocess.Popen(["explorer", str(p)])
        else: subprocess.Popen(["xdg-open", str(p)])
    except Exception: pass


# ============ UPDATE SYSTEM ============

GITHUB_RELEASES = f"https://github.com/{GITHUB_REPO}/releases/latest"


def _version_tuple(v: str):
    """'v9.0.1' → (9, 0, 1); нечисловые части игнорируются."""
    nums = [int(x) for x in re.findall(r"\d+", v or "")]
    while nums and nums[-1] == 0:
        nums.pop()  # 9.0 == 9.0.0
    return tuple(nums)


def check_for_updates(callback=None):
    """Проверить наличие обновлений на GitHub Releases."""
    try:
        req = urllib.request.Request(GITHUB_API, headers={
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": f"ClaudeAgent/{APP_VERSION}"
        })
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        latest = data.get("tag_name", "").lstrip("v")
        current = APP_VERSION

        if latest and _version_tuple(latest) > _version_tuple(current):
            if callback:
                callback({
                    "available": True,
                    "latest": latest,
                    "current": current,
                    "notes": data.get("body", "")[:200]
                })
        else:
            if callback:
                callback({"available": False, "current": current, "latest": latest})

    except Exception:
        if callback:
            callback({"available": False, "current": APP_VERSION, "error": True})


# Автоматическая загрузка и запуск кода из репозитория удалена: она скачивала
# .py из ветки main без проверки подписи и выполняла их (риск подмены кода),
# и не работала в собранном .exe. Теперь баннер открывает страницу релиза.


# ============ SETTINGS WINDOW ============

class SettingsWindow(ctk.CTkToplevel):
    def __init__(self, parent, settings, on_save):
        super().__init__(parent)
        self.settings = settings.copy(); self.on_save = on_save
        self.title(T("settings")); self.geometry("540x660"); self.resizable(False, False)
        self.transient(parent); self.grab_set(); self.configure(fg_color=C["bg"])
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - 540) // 2
        y = parent.winfo_y() + (parent.winfo_height() - 620) // 2
        self.geometry(f"+{x}+{y}")
        # Scrollable content area
        scroll = ctk.CTkScrollableFrame(self, fg_color=C["bg"])
        scroll.pack(fill="both", expand=True, padx=0, pady=(0, 0))
        self._f = scroll
        # Fixed buttons at bottom (outside scroll)
        bf = ctk.CTkFrame(self, fg_color=C["bg"], height=60)
        bf.pack(fill="x", side="bottom"); bf.pack_propagate(False)
        ctk.CTkFrame(bf, height=1, fg_color=C["border"]).pack(fill="x")
        btn_inner = ctk.CTkFrame(bf, fg_color="transparent")
        btn_inner.pack(fill="x", padx=24, pady=10)
        ctk.CTkButton(btn_inner, text=T("cancel"), width=120, height=38, corner_radius=10,
            fg_color="transparent", border_width=1, border_color=C["border"],
            text_color=C["text2"], command=self.destroy).pack(side="left")
        ctk.CTkButton(btn_inner, text=T("save"), width=120, height=38, corner_radius=10,
            fg_color=C["accent"], hover_color=C["accent_h"], text_color="#FFF",
            font=ctk.CTkFont(weight="bold"), command=self._save).pack(side="right")
        self._build()

    def _build(self):
        f, P = self._f, 24
        ctk.CTkLabel(f, text=T("settings"), font=ctk.CTkFont(size=20, weight="bold"),
                      text_color=C["text"]).pack(pady=(20, 14), padx=P, anchor="w")

        # API
        self._lbl(T("api_key")); self._hint(T("api_hint"))
        self.api_entry = ctk.CTkEntry(f, placeholder_text="sk-...", show="•", height=38,
            corner_radius=10, fg_color=C["bg_input"], border_color=C["border"], text_color=C["text"])
        self.api_entry.pack(fill="x", padx=P, pady=(0, 2))
        if self.settings.get("api_key"): self.api_entry.insert(0, self.settings["api_key"])
        self._show_key = False
        self._tbtn = ctk.CTkButton(f, text=T("show"), width=80, height=22, corner_radius=6,
            fg_color="transparent", border_width=1, border_color=C["border"],
            text_color=C["text2"], font=ctk.CTkFont(size=10), command=self._toggle)
        self._tbtn.pack(anchor="e", padx=P, pady=(2, 6))

        # Model
        self._lbl(T("model")); self._hint(T("model_hint"))
        self.model_var = ctk.StringVar(value=self.settings.get("model", PRESET_MODELS[-1]))
        ctk.CTkComboBox(f, variable=self.model_var, values=all_models(self.settings),
            height=38, corner_radius=10, fg_color=C["bg_input"], border_color=C["border"],
            button_color=C["accent"], button_hover_color=C["accent_h"]).pack(fill="x", padx=P, pady=(0, 8))

        # Vision model (для анализа картинок; пусто = основная модель)
        self._lbl(T("vision_model")); self._hint(T("vision_hint"))
        self.vision_var = ctk.StringVar(value=self.settings.get("vision_model", ""))
        ctk.CTkComboBox(f, variable=self.vision_var, values=[""] + all_models(self.settings),
            height=38, corner_radius=10, fg_color=C["bg_input"], border_color=C["border"],
            button_color=C["accent"], button_hover_color=C["accent_h"]).pack(fill="x", padx=P, pady=(0, 8))

        # URL
        self._lbl(T("base_url")); self._hint(T("url_hint"))
        self.url_var = ctk.StringVar(value=self.settings.get("base_url", PRESET_URLS[0]))
        ctk.CTkComboBox(f, variable=self.url_var, values=all_urls(self.settings),
            height=38, corner_radius=10, fg_color=C["bg_input"], border_color=C["border"],
            button_color=C["accent"], button_hover_color=C["accent_h"]).pack(fill="x", padx=P, pady=(0, 8))

        # Output dir
        self._lbl(T("output_dir"))
        df = ctk.CTkFrame(f, fg_color="transparent"); df.pack(fill="x", padx=P, pady=(0, 4))
        cur = self.settings.get("output_dir", "") or "./outputs"
        self.dir_label = ctk.CTkLabel(df, text=cur, font=ctk.CTkFont(size=11),
            text_color=C["text2"], fg_color=C["bg_input"], corner_radius=8, height=34, anchor="w")
        self.dir_label.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(df, text="📁", width=38, height=34, corner_radius=8,
            fg_color=C["bg3"], hover_color=C["border"], command=self._pick_dir).pack(side="right")

        # Temperature
        self._lbl(T("temperature"))
        self._hint(T("temp_hint"))
        tf = ctk.CTkFrame(f, fg_color="transparent"); tf.pack(fill="x", padx=P, pady=(0, 8))
        self.temp_val = ctk.DoubleVar(value=self.settings.get("temperature", 0))
        self.temp_label = ctk.CTkLabel(tf, text=f"{self.temp_val.get():.1f}",
            font=ctk.CTkFont(size=12, weight="bold"), text_color=C["accent"], width=40)
        self.temp_label.pack(side="right")
        ctk.CTkSlider(tf, from_=0, to=1, number_of_steps=10,
            variable=self.temp_val, command=self._on_temp_slide,
            fg_color=C["bg3"], progress_color=C["accent"],
            button_color=C["accent"], button_hover_color=C["accent_h"]).pack(side="left", fill="x", expand=True, padx=(0, 8))

        # ---- Оформление ----
        ctk.CTkFrame(f, height=1, fg_color=C["border"]).pack(fill="x", padx=P, pady=(10, 8))
        ctk.CTkLabel(f, text=T("appearance"), font=ctk.CTkFont(size=16, weight="bold"),
                      text_color=C["text"]).pack(anchor="w", padx=P, pady=(0, 8))

        # Language
        self._lbl(T("language"))
        self.lang_var = ctk.StringVar(value=self.settings.get("language", "Русский"))
        ctk.CTkSegmentedButton(f, values=list(LANGS.keys()),
            variable=self.lang_var).pack(fill="x", padx=P, pady=(0, 10))

        # Theme
        self._lbl(T("theme"))
        self.theme_var = ctk.StringVar(value=self.settings.get("theme", "Dark"))
        ctk.CTkSegmentedButton(f, values=["Light", "System", "Dark"],
            variable=self.theme_var).pack(fill="x", padx=P, pady=(0, 10))

        # Font size
        self._lbl(T("font_size"))
        fs_frame = ctk.CTkFrame(f, fg_color="transparent"); fs_frame.pack(fill="x", padx=P, pady=(0, 8))
        self.font_val = ctk.IntVar(value=self.settings.get("font_size", 14))
        self.font_label = ctk.CTkLabel(fs_frame, text=f"{self.font_val.get()} px",
            font=ctk.CTkFont(size=12, weight="bold"), text_color=C["accent"], width=50)
        self.font_label.pack(side="right")
        ctk.CTkSlider(fs_frame, from_=12, to=22, number_of_steps=10,
            variable=self.font_val, command=self._on_font_slide,
            fg_color=C["bg3"], progress_color=C["accent"],
            button_color=C["accent"], button_hover_color=C["accent_h"]).pack(side="left", fill="x", expand=True, padx=(0, 8))

        # Bubble color
        self._lbl(T("bubble_color"))
        cf = ctk.CTkFrame(f, fg_color="transparent"); cf.pack(fill="x", padx=P, pady=(0, 4))
        self.bubble_var = ctk.StringVar(value=self.settings.get("bubble_color", "Синий"))
        self._color_btns = {}
        for name, hx in BUBBLE_COLORS.items():
            sel = name == self.bubble_var.get()
            b = ctk.CTkButton(cf, text="", width=34, height=34, corner_radius=17,
                fg_color=hx, hover_color=hx, border_width=3 if sel else 0,
                border_color="#FFFFFF", command=lambda n=name: self._pick_bubble(n))
            b.pack(side="left", padx=2); self._color_btns[name] = b
        self.bbl_lbl = ctk.CTkLabel(f, text=self.bubble_var.get(), font=ctk.CTkFont(size=10),
            text_color=C["text3"])
        self.bbl_lbl.pack(anchor="w", padx=P, pady=(0, 12))

        # Версия
        ctk.CTkFrame(f, height=1, fg_color=C["border"]).pack(fill="x", padx=P, pady=(4, 8))
        ctk.CTkLabel(f, text=f"{APP_NAME} v{APP_VERSION}  •  github.com/{GITHUB_REPO}",
            font=ctk.CTkFont(size=10), text_color=C["text3"]).pack(anchor="w", padx=P, pady=(0, 8))

    def _lbl(self, t):
        ctk.CTkLabel(self._f, text=t, font=ctk.CTkFont(size=12, weight="bold"),
                      text_color=C["text2"]).pack(anchor="w", padx=24, pady=(0, 2))
    def _hint(self, t):
        ctk.CTkLabel(self._f, text=t, font=ctk.CTkFont(size=10),
                      text_color=C["text3"]).pack(anchor="w", padx=24, pady=(0, 3))
    def _toggle(self):
        self._show_key = not self._show_key
        self.api_entry.configure(show="" if self._show_key else "•")
        self._tbtn.configure(text=T("hide") if self._show_key else T("show"))
    def _pick_dir(self):
        d = filedialog.askdirectory(title="Папка для файлов")
        if d: self.settings["output_dir"] = d; self.dir_label.configure(text=d)
    def _on_font_slide(self, val):
        self.font_label.configure(text=f"{int(float(val))} px")
    def _on_temp_slide(self, val):
        self.temp_label.configure(text=f"{float(val):.1f}")
    def _pick_bubble(self, name):
        self.bubble_var.set(name); self.bbl_lbl.configure(text=name)
        for n, b in self._color_btns.items(): b.configure(border_width=3 if n == name else 0)
    def _save(self):
        key = self.api_entry.get().strip()
        if not key:
            self.api_entry.configure(border_color=C["err"])
            return
        model, url = self.model_var.get().strip(), self.url_var.get().strip()
        # Валидация URL
        if url and not url.startswith(("http://", "https://")):
            url = "https://" + url
            self.url_var.set(url)
        if not url:
            url = PRESET_URLS[0]
            self.url_var.set(url)
        cm = list(self.settings.get("custom_models", []))
        if model and model not in PRESET_MODELS and model not in cm: cm.append(model)
        cu = list(self.settings.get("custom_urls", []))
        if url and url not in PRESET_URLS and url not in cu: cu.append(url)
        self.settings.update({
            "api_key": key, "model": model, "base_url": url,
            "vision_model": self.vision_var.get().strip(),
            "custom_models": cm, "custom_urls": cu,
            "theme": self.theme_var.get(), "bubble_color": self.bubble_var.get(),
            "font_size": int(self.font_val.get()),
            "temperature": round(float(self.temp_val.get()), 1),
            "language": self.lang_var.get(),
        })
        save_settings(self.settings); self.on_save(self.settings); self.destroy()


# ============ MAIN APP ============

# Base class: TkinterDnD if available for drag & drop support
if DND_AVAILABLE:
    class _DnDBase(ctk.CTk, TkinterDnD.DnDWrapper):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.TkdndVersion = TkinterDnD._require(self)
            except Exception as e:  # библиотека tkdnd не найдена (например, в сборке)
                print(f"Drag & Drop отключён: {e}", file=sys.stderr)
                self.TkdndVersion = None
else:
    _DnDBase = ctk.CTk


class ChatApp(_DnDBase):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        global _current_lang
        _current_lang = self.settings.get("language", "Русский")
        apply_theme(self.settings.get("theme", "Dark"))
        self.title(APP_NAME); self.geometry(WINDOW_SIZE); self.minsize(*MIN_SIZE)
        self.configure(fg_color=C["bg"])

        self.agent = None; self.session_config = None
        self.is_processing = False
        self._seed_history = False  # передать агенту краткую историю при следующем запросе
        self.attached_files: List[Path] = []
        self._thinking_frame = None
        self.chat_id = uuid.uuid4().hex[:12]
        self.chat_messages: List[Dict] = []
        self.chat_title = T("new_chat")
        self._bg_image = None; self._bg_label = None
        self._req_id = 0              # id текущего запроса: поздние ответы старых потоков игнорируются
        self._req_reply_to = None     # индекс сообщения пользователя, на которое идёт ответ
        self._sidebar_limit = 30

        self._build_ui()
        if self.settings.get("api_key"):
            self.model_pill.configure(text=f"  {self.settings.get('model','?')}  ")
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _rebuild_ui(self):
        """Пересобрать весь интерфейс (для смены темы/языка на лету)."""
        global _current_lang
        _current_lang = self.settings.get("language", "Русский")
        apply_theme(self.settings.get("theme", "Dark"))
        self.configure(fg_color=C["bg"])
        # Сохраняем сообщения
        saved_msgs = list(self.chat_messages)
        saved_id = self.chat_id
        saved_title = self.chat_title
        # Удаляем всё
        for w in self.winfo_children(): w.destroy()
        # Пересобираем
        self._build_ui()
        # Восстанавливаем чат
        self.chat_id = saved_id
        self.chat_title = saved_title
        self.chat_messages = saved_msgs
        if saved_msgs:
            self._render_history()
        if self.settings.get("api_key"):
            self.model_pill.configure(text=f"  {self.settings.get('model','?')}  ")
        if self.agent:
            self.status_dot.configure(text_color=C["ok"])
            self.status_text.configure(text=T("connected"), text_color=C["ok"])
        # Прикреплённые файлы остаются — показываем их в новой панели
        self._last_input_h = 0
        self._refresh_files_bar()

    def _fs(self): return self.settings.get("font_size", 14)
    def _f(self, delta=0): return ctk.CTkFont(size=max(self._fs() + delta, 8))
    def _fb(self, delta=0): return ctk.CTkFont(size=max(self._fs() + delta, 8), weight="bold")
    def _uc(self): return user_bubble(self.settings)
    def _get_output_dir(self):
        c = self.settings.get("output_dir", "")
        if c and Path(c).exists(): return Path(c)
        if c and not getattr(self, "_warned_output_dir", False):
            # Выбранная папка недоступна (например, отключён диск) — сообщаем один раз
            self._warned_output_dir = True
            self.after_idle(lambda: self._sys_msg(
                f"⚠️ Папка «{c}» недоступна — файлы сохраняются в {DATA_DIR / 'outputs'}"))
        d = DATA_DIR / "outputs"; d.mkdir(exist_ok=True); return d

    def _ui(self, fn, *args):
        """Выполнить fn в потоке интерфейса; безопасно, если окно уже закрыто."""
        try:
            self.after(0, fn, *args)
        except (RuntimeError, tk.TclError):
            pass

    # ==================== BUILD ====================

    def _build_ui(self):
        self._main = ctk.CTkFrame(self, fg_color=C["bg"])
        self._main.pack(fill="both", expand=True)
        self._sidebar_visible = True

        # Sidebar
        sw = 300
        self.sidebar = ctk.CTkFrame(self._main, width=sw, fg_color=C["sidebar"], corner_radius=0)
        self.sidebar.pack(side="left", fill="y"); self.sidebar.pack_propagate(False)

        # Sidebar header: + New chat with hotkey hint
        sh = ctk.CTkFrame(self.sidebar, fg_color="transparent", height=46)
        sh.pack(fill="x"); sh.pack_propagate(False)
        hotkey = "⌘N" if platform.system() == "Darwin" else "Ctrl+N"
        nc_frame = ctk.CTkFrame(sh, fg_color=C["sidebar_hover"], corner_radius=8,
            cursor="hand2")
        nc_frame.pack(fill="x", padx=8, pady=8)
        ctk.CTkLabel(nc_frame, text=f"＋  {T('new_chat')}", font=self._fb(-2),
            text_color=C["text"], cursor="hand2").pack(side="left", padx=(10, 0), pady=4)
        ctk.CTkLabel(nc_frame, text=hotkey, font=self._f(-5),
            text_color=C["text3"], cursor="hand2").pack(side="right", padx=(0, 10), pady=4)
        nc_frame.bind("<Button-1>", lambda e: self._new_chat())
        for child in nc_frame.winfo_children():
            child.bind("<Button-1>", lambda e: self._new_chat())

        # Поиск по чатам
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", self._on_search_change)
        self.search_entry = ctk.CTkEntry(self.sidebar, placeholder_text=T("search"),
            textvariable=self.search_var, height=30, corner_radius=8,
            fg_color=C["sidebar_hover"], border_color=C["border"], border_width=1,
            text_color=C["text"], font=self._f(-3))
        self.search_entry.pack(fill="x", padx=8, pady=(0, 6))

        ctk.CTkFrame(self.sidebar, height=1, fg_color=C["border"]).pack(fill="x")

        # Chats list
        self.chats_list = ctk.CTkScrollableFrame(self.sidebar, fg_color=C["sidebar"],
            scrollbar_button_color=C["border"], scrollbar_button_hover_color=C["border_lt"])
        self.chats_list.pack(fill="both", expand=True)

        # Sidebar bottom
        sb_bottom = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        sb_bottom.pack(fill="x", padx=8, pady=6)
        ctk.CTkButton(sb_bottom, text=T("files"), height=28, corner_radius=8,
            fg_color=C["sidebar_hover"], hover_color=C["sidebar_active"],
            text_color=C["text2"], font=self._f(-4),
            command=lambda: open_folder(str(self._get_output_dir()))).pack(fill="x")

        # Separator line
        ctk.CTkFrame(self._main, width=1, fg_color=C["border"], corner_radius=0).pack(side="left", fill="y")

        # Right panel
        self.right = ctk.CTkFrame(self._main, fg_color=C["bg"], corner_radius=0)
        self.right.pack(side="right", fill="both", expand=True)

        # Topbar
        top = ctk.CTkFrame(self.right, height=46, fg_color=C["bg2"], corner_radius=0)
        top.pack(fill="x"); top.pack_propagate(False)

        # Toggle sidebar button (☰)
        ctk.CTkButton(top, text="☰", width=34, height=30, corner_radius=8,
            fg_color="transparent", hover_color=C["bg3"], text_color=C["text2"],
            font=self._fb(2), command=self._toggle_sidebar).pack(side="left", padx=(8, 4))

        ctk.CTkLabel(top, text="Claude Agent", font=self._fb(0),
                      text_color=C["text"]).pack(side="left", padx=(4, 0))

        self.model_pill = ctk.CTkLabel(top, text="—", font=self._f(-4),
            text_color=C["text3"], fg_color=C["bg3"], corner_radius=10, width=160, height=22)
        self.model_pill.pack(side="left", padx=8)

        # Right side of topbar
        self.status_dot = ctk.CTkLabel(top, text="●", font=self._f(-5),
            text_color=C["err"], width=14)
        self.status_dot.pack(side="right", padx=(0, 10))
        self.status_text = ctk.CTkLabel(top, text=T("disconnected"),
            font=self._f(-4), text_color=C["text3"])
        self.status_text.pack(side="right", padx=(0, 3))

        for txt, cmd in [("⚙", self._open_settings), ("💾", self._export_chat)]:
            ctk.CTkButton(top, text=txt, width=30, height=26, corner_radius=8,
                fg_color="transparent", hover_color=C["bg3"], text_color=C["text2"],
                font=self._f(-1), command=cmd).pack(side="right", padx=1)

        ctk.CTkFrame(self.right, height=1, fg_color=C["border"]).pack(fill="x")

        # Chat scroll
        self.chat_scroll = ctk.CTkScrollableFrame(self.right, fg_color=C["bg"], corner_radius=0,
            scrollbar_button_color=C["border"], scrollbar_button_hover_color=C["border_lt"])
        self.chat_scroll.pack(fill="both", expand=True)
        # Изменение ширины ленты меняет переносы и высоту сообщений — перепроверить
        # предельную высоту ленты
        self.chat_scroll._parent_canvas.bind(
            "<Configure>", lambda e: self._schedule_prune(), add="+")
        self._pruned_label = None
        # «Следовать за концом ленты» меняет только сам пользователь (колесо, полоса
        # прокрутки); рост высоты сообщений после отрисовки его не сбрасывает
        self._follow_feed = True
        try:
            _canvas = self.chat_scroll._parent_canvas
            self.chat_scroll._scrollbar.configure(
                command=lambda *a: (_canvas.yview(*a), self._update_follow()))
        except Exception:
            pass
        if not getattr(self, "_wheel_follow_bound", False):
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.bind_all(seq, self._on_feed_wheel, add="+")
            self._wheel_follow_bound = True
        self._apply_bg_image()
        self._show_welcome()

        # Files bar
        self.files_bar = ctk.CTkFrame(self.right, fg_color=C["bg2"], corner_radius=0)
        self.files_inner = ctk.CTkFrame(self.files_bar, fg_color="transparent")
        self.files_inner.pack(fill="x", padx=12, pady=4)

        ctk.CTkFrame(self.right, height=1, fg_color=C["border"]).pack(fill="x")

        # Input bar
        self.ibar = ctk.CTkFrame(self.right, fg_color=C["bg2"], corner_radius=0)
        self.ibar.pack(fill="x")
        inner = ctk.CTkFrame(self.ibar, fg_color="transparent")
        inner.pack(fill="x", padx=10, pady=8)

        self.attach_btn = ctk.CTkButton(inner, text="📎", width=38, height=38, corner_radius=10,
            fg_color=C["accent"], hover_color=C["accent_h"], font=self._f(1),
            text_color="#FFF", command=self._attach)
        self.attach_btn.pack(side="left", padx=(0, 6))

        # Тултип при наведении на скрепку
        self._tooltip = None
        def _show_tip(event):
            if self._tooltip: return
            x = self.attach_btn.winfo_rootx()
            y = self.attach_btn.winfo_rooty() - 50
            self._tooltip = tk.Toplevel(self)
            self._tooltip.wm_overrideredirect(True)
            self._tooltip.wm_geometry(f"+{x}+{y}")
            tip_text = T("attach_tip")
            lbl = tk.Label(self._tooltip, text=tip_text, justify="left",
                bg="#333340", fg="#E8E8ED", font=("Segoe UI", 9),
                padx=8, pady=5, relief="solid", borderwidth=1)
            lbl.pack()
        def _hide_tip(event):
            if self._tooltip:
                self._tooltip.destroy()
                self._tooltip = None
        self.attach_btn.bind("<Enter>", _show_tip)
        self.attach_btn.bind("<Leave>", _hide_tip)

        self.input_box = _MsgTextbox(inner, height=44, corner_radius=12,
            fg_color=C["bg_input"], border_color=C["border"], border_width=1,
            text_color=C["text"], font=self._f(0), wrap="word",
            activate_scrollbars=False)
        self.input_box.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.input_box.bind("<Return>", self._on_enter)
        self.input_box.bind("<Shift-Return>", lambda e: None)
        self.input_box.bind("<KeyRelease>", self._auto_grow_input)

        # ПКМ для поля ввода — вставить, копировать, вырезать
        def _input_menu(event):
            menu = tk.Menu(self, tearoff=0)
            menu.add_command(label=T("paste"), command=lambda: self._paste_to_input())
            try:
                self.input_box._textbox.get("sel.first", "sel.last")
                menu.add_command(label=T("copy_selected"), command=lambda: self._copy_from_input())
                menu.add_command(label=T("cut"), command=lambda: self._cut_from_input())
            except Exception:
                pass
            menu.add_separator()
            menu.add_command(label=T("select_all"), command=lambda: self._select_all_input())
            menu.tk_popup(event.x_root, event.y_root)

        inner_input = self.input_box._textbox if hasattr(self.input_box, '_textbox') else self.input_box
        inner_input.bind("<Button-3>", _input_menu)

        # Горячие клавиши для поля ввода (Windows: Ctrl, macOS: Cmd)
        inner_input.bind("<Control-v>", lambda e: self._paste_to_input() or "break")
        inner_input.bind("<Control-V>", lambda e: self._paste_to_input() or "break")
        inner_input.bind("<Control-c>", lambda e: self._copy_from_input() or "break")
        inner_input.bind("<Control-C>", lambda e: self._copy_from_input() or "break")
        inner_input.bind("<Control-x>", lambda e: self._cut_from_input() or "break")
        inner_input.bind("<Control-X>", lambda e: self._cut_from_input() or "break")
        inner_input.bind("<Control-a>", lambda e: self._select_all_input() or "break")
        inner_input.bind("<Control-A>", lambda e: self._select_all_input() or "break")
        # macOS Cmd
        if platform.system() == "Darwin":
            inner_input.bind("<Meta-v>", lambda e: self._paste_to_input() or "break")
            inner_input.bind("<Meta-c>", lambda e: self._copy_from_input() or "break")
            inner_input.bind("<Meta-x>", lambda e: self._cut_from_input() or "break")
            inner_input.bind("<Meta-a>", lambda e: self._select_all_input() or "break")

        self.send_btn = ctk.CTkButton(inner, text="↑", width=38, height=38, corner_radius=19,
            fg_color=C["accent"], hover_color=C["accent_h"],
            font=self._fb(3), text_color="#FFF", command=self._send)
        self.send_btn.pack(side="right")

        ctk.CTkLabel(self.ibar,
            text=T("hint_bar"),
            font=self._f(-5), text_color=C["text3"]).pack(pady=(0, 5))

        self._refresh_sidebar()

        # Глобальные горячие клавиши
        self.bind("<Control-n>", lambda e: self._new_chat())
        self.bind("<Control-N>", lambda e: self._new_chat())
        if platform.system() == "Darwin":
            self.bind("<Meta-n>", lambda e: self._new_chat())

        # Drag & Drop
        if DND_AVAILABLE and getattr(self, "TkdndVersion", None):
            self.drop_target_register(DND_FILES)
            self.dnd_bind('<<Drop>>', self._on_drop)

        # Проверка обновлений при запуске (фоновый поток)
        threading.Thread(target=check_for_updates,
            args=(lambda info: self._ui(self._on_update_check, info),),
            daemon=True).start()

    def _on_update_check(self, info):
        """Показать уведомление об обновлении."""
        if not info.get("available"):
            return

        latest = info.get("latest", "?")

        # Баннер обновления
        self._update_banner = ctk.CTkFrame(self.right, fg_color=C["accent"], corner_radius=0, height=32)
        self._update_banner.pack(fill="x", after=list(self.right.winfo_children())[0])
        self._update_banner.pack_propagate(False)

        self._update_label = ctk.CTkLabel(self._update_banner, text=f"{T('update_available')} {latest}",
            font=self._fb(-3), text_color="#FFF")
        self._update_label.pack(side="left", padx=12)

        self._update_btn = ctk.CTkButton(self._update_banner, text="⬇ "+T("download"), width=100, height=24, corner_radius=6,
            fg_color="#FFFFFF", hover_color="#E0E0E0", text_color=C["accent"],
            font=self._fb(-4), command=lambda: self._do_update(latest))
        self._update_btn.pack(side="right", padx=(0, 6), pady=4)

        ctk.CTkButton(self._update_banner, text="✕", width=24, height=24, corner_radius=4,
            fg_color="transparent", hover_color=C["accent_h"], text_color="#FFF",
            font=self._f(-4), command=self._update_banner.destroy).pack(side="right", padx=2, pady=4)

    def _do_update(self, version):
        """Открыть страницу релиза — пользователь скачивает обновление сам."""
        import webbrowser
        webbrowser.open(GITHUB_RELEASES)

    def _auto_grow_input(self, event=None):
        """Автоувеличение поля ввода (до 8 строк), без скроллбара."""
        text = self.input_box.get("1.0", "end-1c")
        lines = text.count("\n") + 1
        for line in text.split("\n"):
            lines += len(line) // 65
        lines = min(max(lines, 1), 8)
        fs = self._fs()
        line_h = fs + 8
        # Минимум 44px совпадает с начальной высотой виджета
        new_h = max(44, 8 + lines * line_h)
        if not hasattr(self, '_last_input_h'):
            self._last_input_h = 0
        if new_h != self._last_input_h:
            self._last_input_h = new_h
            self.input_box.configure(height=new_h)

    def _paste_to_input(self):
        try:
            clip = self.clipboard_get()
            self.input_box.insert("insert", clip)
            self._auto_grow_input()
        except Exception: pass

    def _copy_from_input(self):
        try:
            sel = self.input_box._textbox.get("sel.first", "sel.last")
            if sel: self.clipboard_clear(); self.clipboard_append(sel)
        except Exception: pass

    def _cut_from_input(self):
        try:
            sel = self.input_box._textbox.get("sel.first", "sel.last")
            if sel:
                self.clipboard_clear(); self.clipboard_append(sel)
                self.input_box._textbox.delete("sel.first", "sel.last")
        except Exception: pass

    def _select_all_input(self):
        try:
            self.input_box._textbox.tag_add("sel", "1.0", "end-1c")
        except Exception: pass

    def _apply_bg_image(self):
        """Фон отключён — используется цвет темы."""
        pass

    def _toggle_sidebar(self):
        """Показать/скрыть сайдбар."""
        if self._sidebar_visible:
            self.sidebar.pack_forget()
            # Hide separator too
            for w in self._main.winfo_children():
                if isinstance(w, ctk.CTkFrame) and w.cget("width") == 1 and w != self.right:
                    w.pack_forget(); self._sep = w; break
        else:
            self.right.pack_forget()
            self.sidebar.pack(side="left", fill="y")
            if hasattr(self, '_sep'):
                self._sep.pack(side="left", fill="y")
            self.right.pack(side="right", fill="both", expand=True)
        self._sidebar_visible = not self._sidebar_visible

    # ==================== SIDEBAR ====================

    def _on_search_change(self, *args):
        """Поиск: новый запрос — снова первые 30 результатов; перерисовка с задержкой,
        чтобы не перестраивать список на каждое нажатие клавиши."""
        self._sidebar_limit = 30
        pending = getattr(self, "_search_after", None)
        if pending:
            try: self.after_cancel(pending)
            except Exception: pass
        self._search_after = self.after(150, self._refresh_sidebar)

    def _refresh_sidebar(self):
        self._search_after = None
        chats = hist.list_chats()

        # Фильтр поиска
        query = self.search_var.get().strip().lower() if hasattr(self, 'search_var') else ""
        if query:
            chats = [c for c in chats if query in str(c.get("title") or "").lower()]

        limit = getattr(self, "_sidebar_limit", 30)
        # Список не изменился (например, сохранён текущий чат, уже стоящий первым) —
        # не пересоздаём виджеты
        sig = (query, limit, self.chat_id, len(chats),
               tuple((c["id"], c.get("title")) for c in chats[:limit]))
        if getattr(self.chats_list, "_sig", None) == sig:
            return
        self.chats_list._sig = sig
        for w in self.chats_list.winfo_children(): w.destroy()

        if not chats:
            txt = T("not_found") if query else T("no_chats")
            ctk.CTkLabel(self.chats_list, text=txt, font=self._f(-3),
                          text_color=C["text3"]).pack(pady=20)
            return
        for ch in chats[:limit]:
            cid = ch["id"]; active = cid == self.chat_id
            bf = ctk.CTkFrame(self.chats_list,
                fg_color=C["sidebar_active"] if active else "transparent", corner_radius=6,
                cursor="hand2")
            bf.pack(fill="x", padx=6, pady=1)

            # Крестик удаления — pack FIRST (side=right) чтобы гарантированно был виден
            ctk.CTkButton(bf, text="✕", width=22, height=22, corner_radius=4,
                fg_color="transparent", hover_color=C["err"],
                text_color=C["text3"], font=self._f(-5),
                command=lambda c=cid: self._delete_chat(c)).pack(side="right", padx=(0, 4))

            # Обрезаем по пробелу чтобы не на полуслове
            raw = " ".join(str(ch.get("title") or "").split())  # без переводов строк
            max_len = 28
            if len(raw) > max_len:
                cut = raw[:max_len].rsplit(" ", 1)[0]
                if len(cut) < 12: cut = raw[:max_len]
                title = cut.rstrip() + "..."
            else:
                title = raw

            lbl = ctk.CTkLabel(bf, text=title, anchor="w", height=32,
                text_color=C["text"] if active else C["text2"],
                font=self._f(-2), cursor="hand2")
            lbl.pack(side="left", fill="x", expand=True, padx=(10, 0))

            lbl.bind("<Button-1>", lambda e, c=cid: self._load_chat(c))
            bf.bind("<Button-1>", lambda e, c=cid: self._load_chat(c))

        if len(chats) > limit:
            more = ctk.CTkButton(self.chats_list, text=f"… +{len(chats) - limit}", height=26,
                corner_radius=6, fg_color="transparent", hover_color=C["sidebar_hover"],
                text_color=C["text3"], font=self._f(-3), command=self._sidebar_more)
            more.pack(fill="x", padx=6, pady=(4, 6))

    def _sidebar_more(self):
        self._sidebar_limit = getattr(self, "_sidebar_limit", 30) + 50
        self._refresh_sidebar()

    def _load_chat(self, cid):
        if self._busy_notice(): return
        data = hist.load_chat(cid)
        if not data: return
        self.chat_id = cid; self.chat_title = data.get("title") or "Чат"
        self.chat_messages = data.get("messages", [])
        self._render_history()
        # Память агента не хранится на диске: начинаем новый поток и при первом
        # запросе передаём агенту краткую историю загруженного чата
        self._new_thread()
        self._refresh_sidebar()

    def _delete_chat(self, cid):
        if cid == self.chat_id and self._busy_notice(): return
        hist.delete_chat(cid)
        if cid == self.chat_id:
            # Иначе _new_chat() → _save_current() записал бы удалённый чат обратно
            self.chat_messages = []
            self._new_chat()
        else: self._refresh_sidebar()

    def _save_current(self):
        if not self.chat_messages: return
        if self.chat_title in ("Новый чат", "New chat") and self.chat_messages:
            first = self.chat_messages[0].get("text","")
            self.chat_title = first[:50] + ("..." if len(first) > 50 else "")
        try:
            hist.save_chat(self.chat_id, self.chat_title, self.chat_messages)
            self._save_failed = False
        except Exception as e:
            # Диск заполнен/нет прав: не прерываем отправку и ответ, но сообщаем (один раз)
            if not getattr(self, "_save_failed", False):
                self._save_failed = True
                try: self._sys_msg(f"⚠️ Не удалось сохранить историю чата: {e}")
                except Exception: pass
            return
        self._refresh_sidebar()

    def _export_chat(self):
        if not self.chat_messages: self._sys_msg("Чат пуст"); return
        self._save_current()
        try:
            p = hist.export_chat(self.chat_id, "md")
        except OSError as e:
            self._sys_msg(f"⚠️ Не удалось экспортировать: {e}"); return
        if p: self._sys_msg(f"✓ {Path(p).name}"); self._add_file_link(p)

    # ==================== WELCOME ====================

    def _show_welcome(self):
        w = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        w.pack(fill="x", pady=(36, 14))
        ctk.CTkLabel(w, text="✦", font=self._f(16), text_color=C["accent"]).pack(pady=(0, 4))
        ctk.CTkLabel(w, text="Claude Agent", font=self._fb(6),
                      text_color=C["text"]).pack(pady=(0, 3))
        ctk.CTkLabel(w, text=T("welcome_sub"),
                      font=self._f(-2), text_color=C["text3"]).pack(pady=(0, 18))
        cards = ctk.CTkFrame(w, fg_color="transparent"); cards.pack()
        for emoji, key in [("📊","excel"), ("📄","pdf_word"), ("🖼","images"), ("🐍","code")]:
            c = ctk.CTkFrame(cards, fg_color=C["bg3"], corner_radius=10, width=110, height=56,
                             border_width=1, border_color=C["border"])
            c.pack(side="left", padx=3); c.pack_propagate(False)
            ctk.CTkLabel(c, text=emoji, font=self._f(0)).pack(pady=(7, 1))
            ctk.CTkLabel(c, text=T(key), font=self._f(-5), text_color=C["text2"]).pack()

    # ==================== MESSAGES ====================

    def _add_msg(self, text, sender="user", files=None, reply_to=None, scroll=True, error=False):
        if sender == "bot":
            # Рассуждения <think> (в т.ч. незакрытые) не сохраняем: они не показываются,
            # но попадали бы в «Копировать» и в историю для агента
            text = _strip_think(text) or "Нет ответа"
        msg = {"sender": sender, "text": text}
        if files: msg["files"] = [str(f) for f in files]
        if reply_to is not None: msg["reply_to"] = reply_to
        if error: msg["error"] = True  # ошибка вместо ответа: не передаётся агенту как история
        self.chat_messages.append(msg)
        self._add_msg_w(text, sender, files, msg=msg, scroll=scroll)
        self._save_current()

    def _user_idx_for(self, msg):
        """Индекс сообщения пользователя, на которое отвечает сообщение бота msg."""
        msgs = self.chat_messages
        ok = lambda i: isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(msgs) and msgs[i].get("sender") == "user"
        if msg is not None:
            if ok(msg.get("reply_to")):
                return msg["reply_to"]
            pos = next((i for i, m in enumerate(msgs) if m is msg), None)
            if pos is not None:
                return next((i for i in range(pos - 1, -1, -1) if ok(i)), None)
        return next((i for i in range(len(msgs) - 1, -1, -1) if ok(i)), None)

    def _add_msg_w(self, text, sender="user", files=None, msg=None, scroll=True):
        is_user = sender == "user"
        fs = self._fs()

        # Цвет пузыря: на светлой теме — бледно-серый для пользователя
        if is_user:
            uc = C.get("user_bubble", "") or self._uc()
            txt_color = "#FFF" if not C.get("user_bubble") else C["text"]
        else:
            uc = C["bot_bg"]
            txt_color = C["bot_text"]

        outer = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        outer.pack(fill="x", padx=10, pady=2)

        bubble = ctk.CTkFrame(outer,
            fg_color=uc, corner_radius=14,
            border_width=0 if is_user else 1,
            border_color=C["border"] if not is_user else uc)
        bubble.pack(fill="x", padx=(40 if is_user else 0, 0 if is_user else 40))

        # Иконка + текст в одной строке (компактно как DeepSeek)
        header = ctk.CTkFrame(bubble, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(5, 0))
        icon = "👤" if is_user else "✦"
        icon_color = txt_color if is_user else C["accent"]
        ctk.CTkLabel(header, text=icon, font=self._f(-4),
            text_color=icon_color, width=16).pack(side="left")
        name = T("you") if is_user else T("assistant")
        ctk.CTkLabel(header, text=name, font=self._fb(-4),
            text_color=icon_color).pack(side="left", padx=(3, 0))

        if files:
            for fp in files: self._file_chip(bubble, fp)

        # URL cleanup for bot
        display_text = text
        num = {}
        if sender == "bot":
            # Убрать блоки рассуждений <think>...</think> (и незакрытый в конце)
            display_text = _strip_think(display_text)
            text = display_text  # «Копировать» — без рассуждений
            # Ссылки ищем только вне блоков кода: код показывается и копируется как есть
            urls_in_text = _find_urls(re.sub(_CODE_RE, " ", display_text, flags=re.DOTALL))[:10]
            num = {u: i for i, u in enumerate(urls_in_text, 1)}

        def linkify(s):
            if not num:
                return s
            # Одна замена по регулярке: «a.com» не портит «a.com/x», хвостовая
            # пунктуация и markdown (**, `) остаются в тексте
            s = re.sub(
                _URL_RE, lambda m: (f"[{num[_clean_url(m.group(0))]}]"
                                    + m.group(0)[len(_clean_url(m.group(0))):])
                if _clean_url(m.group(0)) in num else m.group(0), s)
            return re.sub(r'\[([^\]]+)\]\(\[(\d+)\]\)', r'\1 [\2]', s)

        # Разбиваем на текст и блоки кода
        parts = re.split(_CODE_RE, display_text, flags=re.DOTALL)
        if sender == "bot" and len(parts) == 1:
            display_text = linkify(display_text)

        lines = display_text.count("\n") + 1
        for line in display_text.split("\n"): lines += len(line) // 75
        height = min(max(lines * (fs + 5) + 6, 24), 600)

        if sender == "bot" and len(parts) > 1:
            # Есть блоки кода — рендерим по частям
            i = 0
            while i < len(parts):
                if i + 2 < len(parts) and (i % 3 == 1):
                    # parts[i] = язык, parts[i+1] = код
                    lang = parts[i].strip() or "code"
                    code = parts[i + 1].strip()

                    # Рамка для блока кода
                    code_frame = ctk.CTkFrame(bubble, fg_color=C.get("bg3", "#1E1E2E"),
                        corner_radius=8, border_width=1, border_color=C["border"])
                    code_frame.pack(fill="x", padx=8, pady=3)

                    # Заголовок с языком и кнопкой копирования
                    code_header = ctk.CTkFrame(code_frame, fg_color="transparent", height=24)
                    code_header.pack(fill="x", padx=6, pady=(4, 0))
                    code_header.pack_propagate(False)
                    ctk.CTkLabel(code_header, text=lang, font=self._f(-5),
                        text_color=C["text3"]).pack(side="left")
                    _code = code  # capture
                    ctk.CTkButton(code_header, text="📋 Copy", width=60, height=20,
                        corner_radius=4, fg_color="transparent", hover_color=C["border"],
                        text_color=C["text3"], font=self._f(-5),
                        command=lambda c=_code: [self.clipboard_clear(), self.clipboard_append(c)]
                    ).pack(side="right")

                    # Текст кода
                    c_lines = code.count("\n") + 1
                    c_h = min(max(c_lines * (fs + 3) + 8, 28), 400)
                    code_tb = _MsgTextbox(code_frame, height=c_h, corner_radius=0,
                        fg_color=C.get("bg3", "#1E1E2E"),
                        text_color=C.get("ok", "#48BB78"),
                        font=ctk.CTkFont(family="Courier", size=max(fs - 1, 10)),
                        border_width=0, wrap="none", activate_scrollbars=True)
                    code_tb.pack(fill="x", padx=6, pady=(0, 6))
                    code_tb.insert("1.0", code)
                    code_tb.configure(state="disabled")
                    self._fit_textbox(code_tb, extra=18)  # +место под горизонтальную прокрутку
                    i += 2
                else:
                    # Обычный текст
                    txt_part = linkify(parts[i]).strip()
                    if txt_part:
                        t_lines = txt_part.count("\n") + 1
                        for ln in txt_part.split("\n"): t_lines += len(ln) // 75
                        t_h = min(max(t_lines * (fs + 5) + 6, 24), 600)
                        tb_part = _MsgTextbox(bubble, height=t_h, corner_radius=4,
                            fg_color=uc, text_color=txt_color,
                            font=ctk.CTkFont(size=fs), border_width=0, wrap="word",
                            activate_scrollbars=False)
                        tb_part.pack(fill="x", padx=8, pady=(1, 1))
                        tb_part.insert("1.0", txt_part)
                        tb_part.configure(state="disabled")
                        self._fit_textbox(tb_part)
                    i += 1
            tb = None  # no single textbox
        else:
            # Обычное сообщение без блоков кода
            tb = _MsgTextbox(bubble, height=height, corner_radius=4,
                fg_color=uc, text_color=txt_color,
                font=ctk.CTkFont(size=fs), border_width=0, wrap="word",
                activate_scrollbars=False)
            tb.pack(fill="x", padx=8, pady=(1, 3))
            tb.insert("1.0", display_text); tb.configure(state="disabled")
            self._fit_textbox(tb)

        # Keyboard & mouse copy bindings
        def _copy_all():
            self.clipboard_clear(); self.clipboard_append(text)

        if tb:
            def _copy_sel(event=None):
                try:
                    tb.configure(state="normal")
                    sel = tb.get("sel.first", "sel.last")
                    tb.configure(state="disabled")
                    if sel: self.clipboard_clear(); self.clipboard_append(sel)
                except Exception: pass

            def _ctx_menu(event):
                menu = tk.Menu(self, tearoff=0)
                try:
                    tb.configure(state="normal")
                    sel = tb.get("sel.first", "sel.last")
                    tb.configure(state="disabled")
                    if sel: menu.add_command(label=T("copy_selected"), command=_copy_sel)
                except Exception: pass
                menu.add_command(label=T("copy_all"), command=_copy_all)
                menu.tk_popup(event.x_root, event.y_root)

            itb = tb._textbox if hasattr(tb, '_textbox') else tb
            itb.bind("<Control-c>", _copy_sel); itb.bind("<Control-C>", _copy_sel)
            def _sel_all(e=None):
                tb.configure(state="normal"); itb.tag_add("sel", "1.0", "end-1c")
                tb.configure(state="disabled"); return "break"
            itb.bind("<Control-a>", _sel_all); itb.bind("<Control-A>", _sel_all)
            if platform.system() == "Darwin":
                itb.bind("<Meta-c>", _copy_sel); itb.bind("<Meta-a>", _sel_all)
            itb.bind("<Button-3>", _ctx_menu)
            if platform.system() == "Darwin": itb.bind("<Button-2>", _ctx_menu)

        # --- Кнопки действий под пузырём (как DeepSeek) ---
        actions = ctk.CTkFrame(outer, fg_color="transparent")
        actions.pack(anchor="e" if is_user else "w", padx=(12 if not is_user else 0, 12 if is_user else 0), pady=(0, 2))

        def _make_action(parent, icon, tooltip, cmd):
            b = ctk.CTkButton(parent, text=icon, width=28, height=22, corner_radius=6,
                fg_color="transparent", hover_color=C["bg3"],
                text_color=C["text3"], font=self._f(-4), command=cmd)
            b.pack(side="left", padx=1)
            return b

        _make_action(actions, "📋", "Копировать", _copy_all)

        if sender == "bot":
            def _retry(bot_msg=msg):
                if self._busy_notice():
                    return
                # Вопрос, на который отвечает именно этот пузырь
                idx = self._user_idx_for(bot_msg)
                if idx is None:
                    return
                m = self.chat_messages[idx]
                # Новый поток с историей ДО этого вопроса — чтобы агент не видел
                # вопрос и прошлый ответ дважды
                self._new_thread()
                self._start_request(m.get("agent_text") or m.get("text", ""),
                                    self.chat_messages[:idx], reply_to=idx)

            _make_action(actions, "🔄", "Повторить", _retry)
            self._detect_files(bubble, text)
            self._detect_links(bubble, text)

        self._scroll_down(force=scroll)

    def _fit_textbox(self, tb, extra=0, force=False):
        """Высота CTkTextbox по фактическому числу строк после переноса (вместо оценки
        «символы / 75», из-за которой длинные ответы обрезались). Пересчитывается при
        изменении ширины окна; force=True — пересчитать сейчас (стриминг)."""
        inner = getattr(tb, "_textbox", None)
        if inner is None:
            return

        def refit(event=None, force=False):
            if getattr(self, "_in_refit", False):
                # Configure другого поля пришёл синхронно внутри пересчёта (геометрия,
                # отрисовка полосы прокрутки) — откладываем, иначе при сужении окна
                # с десятками сообщений вложенность доходит до RecursionError
                self.after(0, refit, None, True)
                return
            self._in_refit = True
            try:
                _refit(force)
            finally:
                self._in_refit = False

        def _refit(force):
            try:
                if not tb.winfo_exists():
                    return
                w = inner.winfo_width()
                if w <= 1 or (w == getattr(tb, "_fit_w", None) and not force):
                    return
                tb._fit_w = w
                # Высота содержимого в пикселях — с учётом строк, где эмодзи/арабский/
                # иврит берутся из запасного шрифта и выше обычной строки
                px = inner.count("1.0", "end", "update", "ypixels")
                px = (px[-1] if isinstance(px, tuple) else px) or 0
                if not px:
                    line_px = tkfont.Font(font=inner.cget("font")).metrics("linespace")
                    px = line_px
                # + рамка и внутренние отступы tk.Text (иначе последняя строка обрезается)
                try:
                    px += 2 * (int(inner.cget("borderwidth")) + int(inner.cget("pady")))
                except (tk.TclError, ValueError):
                    px += 4
                scale = tb._get_widget_scaling() if hasattr(tb, "_get_widget_scaling") else 1.0
                h = int((px + 8) / scale) + extra
                capped = h > MAX_TEXTBOX_H
                if capped:
                    # Очень длинный текст: ограниченная высота + собственная прокрутка
                    h = MAX_TEXTBOX_H
                    tb._scrollbars_activated = True
                if abs(h - int(tb.cget("height"))) > 1:
                    # Лента была прокручена до конца — после изменения высоты остаётся внизу
                    stick = self._near_bottom()
                    tb.configure(height=max(h, 20))
                    self._schedule_prune()
                    if stick:
                        self._schedule_bottom()
                if capped or tb._scrollbars_activated:
                    # Проверяем нужность полосы прокрутки ПОСЛЕ изменения высоты,
                    # иначе CustomTkinter считает, что весь текст и так виден
                    self.after(50, tb._check_if_scrollbars_needed)
            except Exception:
                pass

        if not getattr(tb, "_fit_bound", False):
            inner.bind("<Configure>", lambda e=None: refit(e), add="+")
            # Колесо мыши над текстом сообщения прокручивает ленту (CustomTkinter
            # игнорирует события от текстовых полей); поле с собственной прокруткой
            # прокручивается само, пока не упрётся в край
            wheel = lambda e: self._on_text_wheel(e, tb)
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                inner.bind(seq, wheel, add="+")
            tb._fit_bound = True
        if force:
            refit(force=True)
        else:
            self.after_idle(refit)

    def _detect_links(self, bubble, text):
        """Найти URL в тексте и показать как кликабельные номерки."""
        import webbrowser
        # Ссылки ищем в видимом тексте (без блока рассуждений <think>)
        # и вне блоков кода — та же нумерация, что в тексте пузыря
        visible = re.sub(_CODE_RE, " ", _strip_think(text), flags=re.DOTALL)
        urls = _find_urls(visible)
        if not urls: return

        links_frame = ctk.CTkFrame(bubble, fg_color="transparent")
        links_frame.pack(anchor="w", padx=12, pady=(2, 4))

        ctk.CTkLabel(links_frame, text="🔗", font=self._f(-3),
                      text_color=C["text3"]).pack(side="left", padx=(0, 4))

        for i, url in enumerate(urls[:10], 1):
            # Короткое имя для тултипа
            domain = url.split("//")[-1].split("/")[0].replace("www.", "")

            btn = ctk.CTkButton(links_frame, text=str(i), width=26, height=26,
                corner_radius=13, fg_color=C["accent"], hover_color=C["accent_h"],
                text_color="#FFF", font=self._fb(-3),
                command=lambda u=url: webbrowser.open(u))
            btn.pack(side="left", padx=2)

            # Тултип при наведении
            def _enter(e, b=btn, d=domain):
                b.configure(text=d[:12])
            def _leave(e, b=btn, n=str(i)):
                b.configure(text=n)
            btn.bind("<Enter>", _enter)
            btn.bind("<Leave>", _leave)

    def _file_chip(self, parent, fp):
        fc = ctk.CTkFrame(parent, fg_color=C["file_bg"], corner_radius=8,
                          border_width=1, border_color=C["file_bd"])
        fc.pack(anchor="w", padx=12, pady=(3, 0))
        ctk.CTkButton(fc, text=f"📄 {Path(fp).name}", height=24, corner_radius=6,
            fg_color="transparent", hover_color=C["border_lt"],
            text_color=C["link"], font=self._f(-3), anchor="w",
            command=lambda: open_file(str(fp))).pack(padx=5, pady=2)

    def _detect_files(self, bubble, text):
        out = self._get_output_dir()
        pats = [r'(?:outputs[/\\])(\S+\.\w{2,5})', r'(?:файл[:\s]+)(\S+\.\w{2,5})',
                r'(?:создан[:\s]+)(\S+\.\w{2,5})', r'(?:сохранён[:\s]+)(\S+\.\w{2,5})']
        found = set()
        for p in pats:
            for m in re.finditer(p, text, re.IGNORECASE):
                found.add(m.group(1).strip('",;:)`*_\'«»'))
        out_res = out.resolve()
        for fn in found:
            # Только файлы внутри папки outputs: имя из текста модели не может
            # указать на произвольный файл (абсолютный путь, ../)
            fp = (out / Path(fn.replace("\\", "/")).name).resolve()
            if fp.parent == out_res and fp.is_file():
                self._file_chip(bubble, fp)

    def _add_file_link(self, fp):
        outer = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        outer.pack(fill="x", padx=10, pady=2)
        ctk.CTkButton(outer, text=f"📄 {Path(fp).name}", height=26, corner_radius=8,
            fg_color=C["file_bg"], hover_color=C["border_lt"],
            text_color=C["link"], font=self._f(-3), anchor="w",
            border_width=1, border_color=C["file_bd"],
            command=lambda: open_file(str(fp))).pack(anchor="w")
        self._scroll_down()

    def _sys_msg(self, text):
        f = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        f.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(f, text=text, font=self._f(-4),
            text_color=C["text3"], wraplength=550, justify="center").pack()
        self._scroll_down()

    def _at_bottom_raw(self):
        try:
            return self.chat_scroll._parent_canvas.yview()[1] >= 0.98
        except Exception:
            return True

    def _near_bottom(self):
        """Пользователь следит за концом ленты — тогда новое содержимое прокручивает её.
        Признак меняется только действиями пользователя (_update_follow): позиция
        прокрутки сама по себе «уезжает», когда сообщения уточняют высоту после отрисовки."""
        return getattr(self, "_follow_feed", True)

    def _update_follow(self, event=None):
        self._follow_feed = self._at_bottom_raw()

    def _on_feed_wheel(self, e):
        """После прокрутки ленты колесом (обработчик CustomTkinter) — запомнить,
        у конца ли теперь пользователь."""
        try:
            canvas = str(self.chat_scroll._parent_canvas)
            if str(e.widget).startswith(canvas):
                self.after_idle(self._update_follow)
        except Exception:
            pass

    def _scroll_down(self, force=True):
        """Прокрутить ленту вниз; force=False — только если пользователь и так внизу
        (не мешать читать начало ответа во время стриминга)."""
        self._schedule_prune()
        if not force and not self._near_bottom():
            return
        self._bottom_now()
        # Высота новых сообщений уточняется позже (_fit_textbox по <Configure>) —
        # повторяем прокрутку после пересчёта геометрии
        self._schedule_bottom()

    def _sync_scrollregion(self):
        """scrollregion по фактическому содержимому ленты. CustomTkinter обновляет его
        только по <Configure> внутренней рамки, а холст не уменьшает рамку, пока её
        видимая часть вне окна просмотра (после удаления верхних сообщений) — лента
        оставалась высотой в старый размер с пустотой внизу."""
        c = self.chat_scroll._parent_canvas
        bb = c.bbox("all")
        if bb:
            c.configure(scrollregion=bb)
        return c

    def _bottom_now(self):
        self._follow_feed = True
        try:
            self._sync_scrollregion().yview_moveto(1.0)
        except Exception:
            pass

    def _schedule_bottom(self):
        if getattr(self, "_bottom_pending", False):
            return
        self._bottom_pending = True

        def run():
            self._bottom_pending = False
            if self._near_bottom():  # пользователь мог за это время прокрутить вверх
                self._bottom_now()
        self.after(30, run)

    def _wheel_units(self, e):
        if getattr(e, "num", None) == 4: return -1
        if getattr(e, "num", None) == 5: return 1
        d = getattr(e, "delta", 0) or 0
        if sys.platform.startswith("win"): return -int(d / 6) or (-1 if d > 0 else 1)
        if sys.platform == "darwin": return -d
        return -1 if d > 0 else 1

    def _on_text_wheel(self, e, tb):
        """Колесо над текстом сообщения: прокрутить само поле (если у него своя
        прокрутка и оно не упёрлось в край), иначе — ленту."""
        try:
            if e.state & 0x1:
                return None  # Shift+колесо — горизонтальная прокрутка кода
            units = self._wheel_units(e)
            if not units:
                return "break"
            inner = tb._textbox
            top, bottom = inner.yview()
            if (top, bottom) != (0.0, 1.0) and ((units < 0 and top > 0) or (units > 0 and bottom < 1)):
                inner.yview_scroll(3 if units > 0 else -3, "units")
                if tb is getattr(self, "_stream_tb", None):
                    self._stream_follow = inner.yview()[1] >= 0.999
                return "break"
            c = self.chat_scroll._parent_canvas
            if c.yview() != (0.0, 1.0):
                c.yview_scroll(units, "units")
                self._update_follow()
        except Exception:
            pass
        return "break"

    # Предельная высота ленты (px). Окно X11 выше 32767 px «заворачивается»:
    # нижние сообщения длинного чата становятся недоступны. Старые виджеты
    # убираются из ленты (в истории чата они остаются).
    MAX_FEED_PX = 30000
    # При загрузке чата и при обрезке лента заполняется до этой доли предела —
    # запас на увеличение высоты при сужении окна и на новые сообщения
    FEED_FILL = 0.6
    MAX_RENDER_MSGS = 80

    def _schedule_prune(self):
        if getattr(self, "_prune_pending", False):
            return
        self._prune_pending = True
        self.after(50, self._prune_feed)

    def _ensure_pruned_label(self):
        lbl = getattr(self, "_pruned_label", None)
        if lbl is not None and lbl.winfo_exists():
            return lbl
        feed = self.chat_scroll
        rest = [w for w in feed.winfo_children()]
        f = ctk.CTkFrame(feed, fg_color="transparent")
        f.pack(fill="x", padx=10, pady=2, before=rest[0]) if rest else f.pack(fill="x")
        ctk.CTkLabel(f, text="↑ Ранние сообщения скрыты из ленты (сохранены в истории; "
                     "полный чат — 💾 экспорт)", font=self._f(-4),
                     text_color=C["text3"], wraplength=550).pack()
        self._pruned_label = f
        return f

    def _prune_feed(self):
        self._prune_pending = False
        try:
            feed = self.chat_scroll
            if not feed.winfo_exists():
                return
            feed.update_idletasks()
            total = feed.winfo_reqheight()
            if total <= self.MAX_FEED_PX:
                return
            near = self._near_bottom()
            lbl = getattr(self, "_pruned_label", None)
            if lbl is not None and not lbl.winfo_exists():
                lbl = self._pruned_label = None
            stream = getattr(self, "_stream_outer", None)
            target = int(self.MAX_FEED_PX * 0.8)  # запас, чтобы не обрезать на каждом сообщении
            kids = [w for w in feed.winfo_children() if w is not lbl]
            removed = 0
            for w in kids[:-1]:  # последнее сообщение не трогаем
                if total <= target or w is stream:
                    break
                dh = w.winfo_reqheight() + 4  # + pady
                total -= dh; removed += dh
                w.destroy()
            self._ensure_pruned_label()
            feed.update_idletasks()
            c = self._sync_scrollregion()
            if near:
                self._bottom_now()
            elif removed:
                # Пользователь читает выше — сохраняем видимое место после удаления сверху
                bb = c.bbox("all")
                if bb and bb[3] > 0:
                    top_px = max(0, c.canvasy(0) - removed)
                    c.yview_moveto(top_px / bb[3])
        except Exception:
            pass

    def _estimate_msg_px(self, m, width):
        """Грубая (с запасом) оценка высоты сообщения в ленте — до создания виджетов."""
        fs = self._fs()
        line_px = fs + 8
        cpl = max(20, int((width - 140) / max(fs * 0.6, 1)))  # символов в строке
        lines = 0
        for ln in str(m.get("text") or "").split("\n"):
            lines += 1 + len(ln) // cpl
        files = m.get("files")
        return 90 + lines * line_px + (len(files) * 32 if isinstance(files, list) else 0)

    def _render_history(self):
        """Показать сообщения текущего чата: только последние, которые помещаются в
        предел высоты ленты (раньше создавались все и затем обрезались — секунды
        ожидания и пустая лента)."""
        for w in self.chat_scroll.winfo_children(): w.destroy()
        self._pruned_label = None
        msgs = self.chat_messages
        try:
            self.update_idletasks()
            width = self.chat_scroll._parent_canvas.winfo_width()
        except Exception:
            width = 0
        if width <= 1:
            width = 600
        budget = self.MAX_FEED_PX * self.FEED_FILL
        start, used = len(msgs), 0
        while start > 0 and len(msgs) - start < self.MAX_RENDER_MSGS:
            h = self._estimate_msg_px(msgs[start - 1], width)
            if used + h > budget and start < len(msgs):
                break
            used += h; start -= 1
        if start > 0:
            self._ensure_pruned_label()
        for m in msgs[start:]:
            s, t = m.get("sender", "user"), str(m.get("text") or "")
            files = m.get("files")
            fl = [Path(f) for f in files] if isinstance(files, list) and files else None
            if s in ("user", "bot"): self._add_msg_w(t, s, files=fl, msg=m)
            else: self._sys_msg(t)
        self._scroll_down()

    # ==================== FILES ====================

    def _attach(self):
        fps = filedialog.askopenfilenames(title="Прикрепить файлы", filetypes=[
            ("Все файлы", "*.*"), ("Excel", "*.xlsx *.xls *.csv"),
            ("PDF", "*.pdf"), ("Word", "*.docx"), ("Изображения", "*.png *.jpg *.jpeg *.webp"),
            ("Текст", "*.txt *.md *.json *.py")])
        if not fps: return
        for fp in fps:
            p = Path(fp)
            if p not in self.attached_files: self.attached_files.append(p)
        self._refresh_files_bar()

    def _on_drop(self, event):
        """Обработка drag & drop файлов."""
        # Список путей в формате Tcl: пути с пробелами — в {фигурных скобках}
        try:
            files = list(self.tk.splitlist(event.data))
        except Exception:
            files = event.data.split()
        added = 0
        for fp in files:
            p = Path(fp.strip())
            if p.exists() and p.is_file() and p not in self.attached_files:
                self.attached_files.append(p)
                added += 1
        if added:
            self._refresh_files_bar()
            self._sys_msg(f"📎 {added} файл(ов) добавлено")

    def _refresh_files_bar(self):
        for w in self.files_inner.winfo_children(): w.destroy()
        if not self.attached_files: self.files_bar.pack_forget(); return
        self.files_bar.pack(fill="x", before=self.input_box.master.master)
        for i, fp in enumerate(self.attached_files):
            ch = ctk.CTkFrame(self.files_inner, fg_color=C["file_bg"], corner_radius=8,
                              border_width=1, border_color=C["file_bd"])
            ch.pack(side="left", padx=(0, 4))
            ctk.CTkLabel(ch, text=f"📄 {fp.name}", font=self._f(-4),
                         text_color=C["text2"]).pack(side="left", padx=(5, 2), pady=3)
            ctk.CTkButton(ch, text="✕", width=18, height=18, corner_radius=4,
                fg_color="transparent", hover_color=C["border"], text_color=C["text3"],
                font=self._f(-4),
                command=lambda idx=i: self._rm_file(idx)).pack(side="right", padx=(0, 3), pady=3)

    def _rm_file(self, idx):
        if 0 <= idx < len(self.attached_files): self.attached_files.pop(idx)
        self._refresh_files_bar()

    def _copy_files(self):
        """Копирует прикреплённые файлы в output dir. Возвращает пути назначения."""
        dest_paths = []
        out = self._get_output_dir()
        out.mkdir(parents=True, exist_ok=True)
        for fp in self.attached_files:
            dest = out / fp.name
            try:
                # Файл уже в папке outputs — копировать не нужно
                if not (dest.exists() and fp.resolve() == dest.resolve()):
                    # Не перезаписываем другой файл с тем же именем
                    # (тот же самый файл, прикреплённый повторно, используем как есть)
                    import filecmp
                    n = 1
                    while (dest.exists() and not filecmp.cmp(fp, dest, shallow=False)) \
                            or dest in dest_paths:
                        dest = out / f"{fp.stem}_{n}{fp.suffix}"; n += 1
                    if not dest.exists():
                        shutil.copy2(fp, dest)
                dest_paths.append(dest)
            except Exception as e:
                self._sys_msg(f"⚠️ Не удалось прикрепить {fp.name}: {e}")
        return dest_paths

    # ==================== INPUT ====================

    def _on_enter(self, e):
        if not (e.state & 0x1): self._send(); return "break"

    def _send(self):
        text = self.input_box.get("1.0", "end-1c").strip()
        if not text or self.is_processing: return
        self.input_box.delete("1.0", "end")
        self._last_input_h = 0; self._auto_grow_input()
        if text.startswith("/") and self._cmd(text): return
        # Агент — до того, как сообщение и вложения уйдут в историю: если ключа нет,
        # текст возвращается в поле ввода, файлы остаются прикреплёнными
        if not self.agent and not self._init_agent():
            self.input_box.insert("1.0", text); self._auto_grow_input()
            return
        files_show = list(self.attached_files); copied = []
        if self.attached_files:
            copied = self._copy_files(); self.attached_files.clear(); self._refresh_files_bar()
        self._add_msg(text, "user", files=files_show or None)
        if copied:
            _ext_tool = {
                ".pdf": "pdf_read",
                ".xlsx": "excel_read", ".xls": "excel_read",
                ".csv": "excel_from_csv",
                ".docx": "docx_read",
                ".png": "image_analyze", ".jpg": "image_analyze",
                ".jpeg": "image_analyze", ".webp": "image_analyze",
                ".gif": "image_analyze", ".bmp": "image_analyze",
                ".txt": "view_file", ".md": "view_file",
                ".py": "view_file", ".json": "view_file",
            }
            # Синхронизируем OUTPUT_DIR агента с реальным путём GUI
            try:
                import claude_agent_v3
                claude_agent_v3.set_dirs(output_dir=self._get_output_dir())
            except Exception:
                pass
            lines = ["[Прикреплённые файлы скопированы. ОБЯЗАТЕЛЬНО прочитай каждый файл через указанный инструмент:]"]
            for dest in copied:
                tool = _ext_tool.get(dest.suffix.lower(), "view_file")
                # Передаём полный абсолютный путь — агент точно найдёт файл
                lines.append(f'  • {dest.name}')
                lines.append(f'    Полный путь: {dest}')
                lines.append(f'    Вызов: {tool}("{dest.name}")')
            text += "\n\n" + "\n".join(lines)
        # Полный текст для агента (с инструкциями по файлам) — нужен для «Повторить»
        self.chat_messages[-1]["agent_text"] = text
        self._start_request(text, self.chat_messages[:-1], reply_to=len(self.chat_messages) - 1)

    # ---------- Поток памяти агента ----------

    def _new_thread(self):
        """Новый поток памяти агента для текущего чата.
        При следующем запросе в него будет передана краткая история чата.
        Старый поток удаляется из памяти агента (иначе чекпоинты копятся всю сессию)."""
        old_cfg, old_agent = self.session_config, self.agent
        try:
            from claude_agent_v3 import make_session_config
            self.session_config = make_session_config(
                f"gui_{self.chat_id[:8]}_{uuid.uuid4().hex[:6]}")
        except ImportError:
            pass
        self._seed_history = True
        if old_cfg and old_agent is not None and old_cfg is not self.session_config:
            try:
                import claude_agent_v3
                delete_thread = getattr(claude_agent_v3, "delete_thread", None)
            except Exception:
                delete_thread = None
            if delete_thread:
                def _del():
                    try: delete_thread(old_agent, old_cfg)
                    except Exception: pass
                # В фоне: остановленный ход этого потока может ещё завершаться
                threading.Thread(target=_del, daemon=True).start()

    # Ответ прерывается, если от агента нет новых токенов столько секунд
    STREAM_IDLE_TIMEOUT = 300

    def _start_request(self, agent_text, history_before, reply_to=None):
        """Отправить запрос агенту. history_before — видимые сообщения чата до этого запроса;
        reply_to — индекс сообщения пользователя, на которое будет ответ."""
        if self.is_processing:
            return
        if not self.agent and not self._init_agent():
            return
        try:
            from claude_agent_v3 import thread_size_chars, build_history_preamble
            budget = int(self.settings.get("context_chars", 60000))
            if not self._seed_history and \
                    thread_size_chars(self.agent, self.session_config) > budget:
                # Память потока (вместе с выводами инструментов) переполнена —
                # начинаем новый поток с краткой историей, чтобы не превысить контекст модели
                self._new_thread()
                self._sys_msg("ℹ️ Память агента заполнена — продолжаю с краткой историей чата")
            if self._seed_history:
                # Без рассуждений <think> (старые чаты могли их сохранить)
                # и без сообщений об ошибках вместо ответа
                clean = [dict(m, text=_strip_think(m.get("text", "")))
                         if m.get("sender") == "bot" else m
                         for m in history_before if not m.get("error")]
                agent_text = build_history_preamble(clean) + agent_text
                self._seed_history = False
        except ImportError:
            pass
        self._req_id += 1
        rid = self._req_id
        self._req_reply_to = reply_to
        # Повтор НЕ последнего вопроса: поток памяти агента после ответа содержит
        # историю только до этого вопроса — следующий запрос начнёт новый поток
        # с полной краткой историей чата
        self._req_reseed = reply_to is not None and reply_to != self._user_idx_for(None)
        self.is_processing = True
        self._stop_event = stop_event = threading.Event()
        self._last_activity = time.monotonic()
        self.send_btn.configure(text="■", fg_color=C["err"], hover_color="#B91C1C",
            command=self._stop_gen)
        self._show_streaming_bubble()
        threading.Thread(target=self._process_stream,
                         args=(agent_text, rid, stop_event, self.agent, self.session_config),
                         daemon=True).start()
        self.after(1000, self._watchdog, rid)

    def _mark_activity(self, rid):
        """Агент работает (событие стрима, идёт вызов инструмента) — сбросить таймер."""
        if rid == self._req_id:
            self._last_activity = time.monotonic()

    def _watchdog(self, rid):
        """Таймаут бездействия: нет токенов STREAM_IDLE_TIMEOUT секунд — прервать ответ."""
        if rid != self._req_id or not self.is_processing:
            return
        if time.monotonic() - getattr(self, "_last_activity", time.monotonic()) > self.STREAM_IDLE_TIMEOUT:
            mins = max(1, round(self.STREAM_IDLE_TIMEOUT / 60))
            self._finish_stopped(f"⏱ Ответ прерван: нет активности {mins} мин.")
            return
        self.after(1000, self._watchdog, rid)

    def _busy_notice(self):
        """True (и сообщение), если идёт генерация — переключать чат/настройки нельзя."""
        if self.is_processing:
            self._sys_msg("⏳ Дождитесь окончания ответа или нажмите ■")
            return True
        return False

    def _stop_gen(self):
        """Остановить генерацию: интерфейс освобождается сразу, не дожидаясь, пока
        фоновый поток дойдёт до проверки флага (например, во время вызова инструмента)."""
        if self.is_processing:
            self._finish_stopped("■ Генерация остановлена.")
        elif hasattr(self, '_stop_event'):
            self._stop_event.set()

    def _finish_stopped(self, note):
        """Завершить текущий запрос с частичным ответом и пометкой note.
        Поздние токены/результат старого потока игнорируются (сменился _req_id)."""
        if not self.is_processing:
            return
        if hasattr(self, '_stop_event'):
            self._stop_event.set()
        # Полный текст (а не буфер отображения, который обрезается у длинных ответов)
        partial = _strip_think(getattr(self, "_stream_full", "")) or "Нет ответа"
        self._req_id += 1  # старый поток больше ничего не изменит
        self._finalize(f"{partial}\n\n{note}", stopped=True)

    def _show_streaming_bubble(self):
        """Создать пузырь для стриминга."""
        outer = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        outer.pack(fill="x", padx=10, pady=2)
        self._stream_outer = outer

        bubble = ctk.CTkFrame(outer,
            fg_color=C["bot_bg"], corner_radius=14,
            border_width=1, border_color=C["border"])
        bubble.pack(fill="x", padx=(0, 40))
        self._stream_bubble = bubble

        header = ctk.CTkFrame(bubble, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(5, 0))
        ctk.CTkLabel(header, text="✦", font=self._f(-4),
            text_color=C["accent"], width=16).pack(side="left")
        ctk.CTkLabel(header, text=T("assistant"), font=self._fb(-4),
            text_color=C["accent"]).pack(side="left", padx=(3, 0))

        fs = self._fs()
        self._stream_tb = _MsgTextbox(bubble, height=30, corner_radius=4,
            fg_color=C["bot_bg"], text_color=C["bot_text"],
            font=ctk.CTkFont(size=fs), border_width=0, wrap="word",
            activate_scrollbars=False)
        self._stream_tb.pack(fill="x", padx=8, pady=(1, 3))
        self._stream_tb.insert("1.0", T("thinking"))
        self._stream_tb.configure(state="disabled")
        self._stream_text = ""   # буфер отображения (обрезается у очень длинных ответов)
        self._stream_full = ""   # полный текст — для сохранения при остановке
        self._stream_shown = ""
        # Поле достигло предельной высоты: показываем хвост ответа, пока пользователь
        # сам не прокрутит поле вверх (не зависит от изменения размера окна)
        self._stream_follow = True
        inner = self._stream_tb._textbox

        def _sb_cmd(*a, inner=inner):
            inner.yview(*a)
            self._stream_follow = inner.yview()[1] >= 0.999
        try:
            self._stream_tb._y_scrollbar.configure(command=_sb_cmd)
        except Exception:
            pass
        self._stream_flush_pending = False
        self._scroll_down()

    def _append_stream(self, chunk, rid=None):
        """Накапливает текст стриминга. UI обновляется батчами через _flush_stream (~60fps)."""
        if rid is not None and rid != self._req_id:
            return  # токен от уже завершённого/остановленного запроса
        if not self.is_processing:
            return
        if not hasattr(self, '_stream_tb') or not self._stream_tb.winfo_exists():
            return
        self._last_activity = time.monotonic()
        self._stream_text += chunk
        self._stream_full += chunk
        # Защита от утечки памяти при очень длинных ответах
        if len(self._stream_text) > 200_000:
            self._stream_text = self._stream_text[-150_000:]
        # Планируем один flush на следующий кадр, если его ещё нет
        if not getattr(self, '_stream_flush_pending', False):
            self._stream_flush_pending = True
            self.after(16, self._flush_stream)

    def _flush_stream(self):
        """Обновляет стриминг-виджет — вызывается не чаще ~60fps."""
        self._stream_flush_pending = False
        if not hasattr(self, '_stream_tb') or not self._stream_tb.winfo_exists():
            return

        # Без блоков <think> (в т.ч. ещё незакрытого в начале) — как в итоговом ответе
        display = _strip_think(self._stream_text) or T("thinking")
        shown = getattr(self, "_stream_shown", "")
        near = self._near_bottom()  # до добавления текста
        inner = self._stream_tb._textbox
        self._stream_tb.configure(state="normal")
        if shown and display.startswith(shown):
            # Дописываем только новый фрагмент — без перерисовки всего ответа
            self._stream_tb.insert("end-1c", display[len(shown):])
        else:
            self._stream_tb.delete("1.0", "end")
            self._stream_tb.insert("1.0", display)
        self._stream_tb.configure(state="disabled")
        self._stream_shown = display
        self._fit_textbox(self._stream_tb, force=True)
        if getattr(self, "_stream_follow", True):
            inner.see("end")  # поле достигло предельной высоты — показываем хвост
        if near:
            self._scroll_down()

    def _process_stream(self, text, rid, stop_event, agent, session_config):
        try:
            from claude_agent_v3 import run_agent_stream
            kw = {}
            try:
                import inspect
                if "on_activity" in inspect.signature(run_agent_stream).parameters:
                    last = [0.0]

                    def on_activity():
                        # Не чаще раза в секунду — достаточно для таймера бездействия
                        now = time.monotonic()
                        if now - last[0] >= 1.0:
                            last[0] = now
                            self._ui(self._mark_activity, rid)
                    kw["on_activity"] = on_activity
            except (TypeError, ValueError):
                pass
            r = run_agent_stream(
                agent, text,
                session_config=session_config,
                on_token=lambda chunk: self._ui(self._append_stream, chunk, rid),
                stop_event=stop_event,
                **kw,
            )
            answer = r.get("output") or "Нет ответа"
            if r.get("stopped"):
                note = (f"⚠️ Ответ прерван ошибкой: {r['error']}" if r.get("error")
                        else "■ Генерация остановлена.")
                answer = f"{_strip_think(answer) or 'Нет ответа'}\n\n{note}"
            self._ui(self._on_stream_done, answer, bool(r.get("stopped")), rid)
        except Exception as e:
            self._ui(self._on_err, str(e), rid)

    def _on_stream_done(self, answer, stopped=False, rid=None):
        """Стриминг завершён — заменить стриминг-пузырь на нормальный."""
        if rid is not None and rid != self._req_id:
            return  # запрос уже завершён (остановлен/таймаут) — результат устарел
        if not self.is_processing:
            return
        self._finalize(answer, stopped)

    def _finalize(self, answer, stopped):
        """Заменить стриминг-пузырь обычным сообщением и освободить интерфейс."""
        if stopped:
            # Прерванный ход может оставить в checkpoint вызов инструмента без
            # ответа — следующий запрос на том же thread_id API отклонит.
            # Начинаем новый поток памяти агента с краткой историей чата.
            self._new_thread()
        near = self._near_bottom()
        # Удаляем стриминг-пузырь
        if hasattr(self, '_stream_outer') and self._stream_outer.winfo_exists():
            self._stream_outer.destroy()
        # Добавляем нормальное сообщение
        self.is_processing = False
        try:
            self.send_btn.configure(text="↑", fg_color=C["accent"],
                hover_color=C["accent_h"], command=self._send)
        except Exception:
            pass
        self._add_msg(answer, "bot", reply_to=self._req_reply_to, scroll=near)
        if getattr(self, "_req_reseed", False):
            self._req_reseed = False
            self._new_thread()

    # ==================== COMMANDS ====================

    def _cmd(self, text):
        c = text.lower().strip()
        cmds = {
            "/help": lambda: self._sys_msg("/help • /files • /clear • /settings • /model • /dir • /export"),
            "/clear": self._new_chat,  # очищает и экран, и историю, и память агента
            "/settings": self._open_settings,
            "/model": lambda: self._sys_msg(f"Модель: {self.settings.get('model','?')}"),
            "/dir": lambda: self._sys_msg(f"📂 {self._get_output_dir()}"),
            "/export": self._export_chat,
        }
        if c in cmds: cmds[c](); return True
        if c == "/files":
            try:
                out = self._get_output_dir()
                items = [f for f in sorted(out.iterdir()) if not f.name.startswith(".")]
                if not items: self._sys_msg("📂 Пусто")
                else:
                    for f in items[:20]: self._add_file_link(str(f))
            except Exception as e: self._sys_msg(f"Ошибка: {e}")
            return True
        return False

    # ==================== AGENT ====================

    def _init_agent(self):
        key = self.settings.get("api_key", "")
        if not key: self._sys_msg(T("no_api_key")); return False
        model_id = self.settings.get("model", "claude-3-5-haiku-20241022")
        url = self.settings.get("base_url", PRESET_URLS[0])
        # Всегда синхронизируем OUTPUT_DIR агента с реальным путём GUI
        try:
            import claude_agent_v3
            out_dir = self._get_output_dir()
            out_dir.mkdir(parents=True, exist_ok=True)
            claude_agent_v3.set_dirs(output_dir=out_dir)
        except Exception:
            pass
        try:
            from claude_agent_v3 import create_claude_agent
            temp = self.settings.get("temperature", 0)
            self.agent = create_claude_agent(api_key=key, base_url=url, model=model_id,
                use_memory=True, temperature=float(temp),
                vision_model=self.settings.get("vision_model") or None,
                max_output_tokens=int(self.settings.get("max_output_tokens", 8192)))
            # Новый агент — пустая память: передадим краткую историю текущего чата
            self._new_thread()
            self.status_dot.configure(text_color=C["ok"])
            self.status_text.configure(text=T("connected"), text_color=C["ok"])
            self.model_pill.configure(text=f"  {model_id}  ")
            self._sys_msg(f"{T('agent_ready')}  •  {model_id}"); return True
        except ImportError: self._sys_msg("⚠️ Не найден claude_agent_v3.py"); return False
        except Exception as e:
            self._sys_msg(f"⚠️ {e}"); self.status_dot.configure(text_color=C["err"])
            self.status_text.configure(text=T("disconnected"), text_color=C["text3"])
            return False

    def _on_err(self, err, rid=None):
        if rid is not None and rid != self._req_id:
            return  # ошибка уже остановленного запроса
        if not self.is_processing:
            return
        # Удаляем стриминг-пузырь если есть
        if hasattr(self, '_stream_outer') and self._stream_outer.winfo_exists():
            self._stream_outer.destroy()
        self.is_processing = False
        self._req_reseed = False
        self.send_btn.configure(text="↑", fg_color=C["accent"],
            hover_color=C["accent_h"], command=self._send)
        # Ошибка посреди хода может оставить поток памяти в некорректном состоянии
        if self.agent:
            self._new_thread()
        # Ошибка — сообщением ассистента с кнопкой 🔄, привязанным к вопросу: иначе
        # вопрос оставался без ответа и без возможности повтора, а повтор другого
        # ответа добавлялся после него и выглядел ответом на него
        self._add_msg(f"⚠️ Ошибка: {err}", "bot", reply_to=self._req_reply_to, error=True)

    # ==================== NAV ====================

    def _open_settings(self):
        if self._busy_notice(): return
        SettingsWindow(self, self.settings, self._on_saved)

    def _on_saved(self, s):
        old = self.settings; self.settings = s
        need_rebuild = False
        agent_reset = False

        if (s.get("model") != old.get("model") or s.get("base_url") != old.get("base_url") or
            s.get("api_key") != old.get("api_key") or s.get("output_dir") != old.get("output_dir") or
            s.get("temperature") != old.get("temperature") or
            s.get("vision_model") != old.get("vision_model")):
            self.agent = None
            agent_reset = True
            if s.get("output_dir") != old.get("output_dir"):
                self._warned_output_dir = False

        if (s.get("theme") != old.get("theme") or s.get("language") != old.get("language") or
            s.get("font_size") != old.get("font_size") or s.get("bubble_color") != old.get("bubble_color")):
            need_rebuild = True

        if need_rebuild:
            self._rebuild_ui()
        if agent_reset:
            # Агент будет пересоздан при следующем запросе — не показываем «Подключен»
            self.model_pill.configure(text=f"  {s.get('model', '?')}  ")
            self.status_dot.configure(text_color=C["warn"])
            self.status_text.configure(text=T("reconnecting"), text_color=C["text3"])

    def _on_close(self):
        """Закрытие окна: идущий ответ останавливается, частичный текст сохраняется."""
        try:
            if self.is_processing:
                self._finish_stopped("■ Генерация остановлена (окно закрыто).")
            else:
                self._save_current()
        except Exception:
            pass
        self.destroy()

    def _new_chat(self):
        if self._busy_notice(): return
        self._save_current()
        self.chat_id = uuid.uuid4().hex[:12]
        self.chat_title = T("new_chat"); self.chat_messages = []
        for w in self.chat_scroll.winfo_children(): w.destroy()
        self._pruned_label = None
        self._show_welcome()
        self._sync_scrollregion()
        self._new_thread()
        self._sidebar_limit = 30
        self._refresh_sidebar()


if __name__ == "__main__":
    ChatApp().mainloop()
