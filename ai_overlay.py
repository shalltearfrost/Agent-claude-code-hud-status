"""
AI Overlay — a translucent overlay widget for tracking the status of
AI assistants in open VS Code windows (Cline / Claude Dev / Roo Code).

What it does:
  * finds open VS Code windows (and compatible editors) and extracts
    the project name from the window title;
  * reads the extension's task state from its globalStorage in real
    time (watchdog + periodic polling) and determines the current status:
    Thinking / Done! / Waiting for your choose / ... ;
  * draws a minimalist "Project: Status" list in the corner of the screen:
    on top of all windows (always-on-top), translucent and clicking
    through itself (click-through).

Run:   python ai_overlay.py
Exit:  Ctrl+C in the terminal (or right-click the widget in --interactive mode).

Windows only (uses WinAPI for click-through).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import signal
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path

import tkinter as tk

# ============================================================================
#  Default settings (can be overridden via command-line arguments)
# ============================================================================

# IDs of the "Claude Dev" family of extensions. Their storage layout is the same
# (Roo Code is a fork of Cline), so they are read by the same code.
EXTENSION_IDS = [
    "saoudrizwan.claude-dev",       # Cline (formerly Claude Dev)
    "rooveterinaryinc.roo-cline",   # Roo Code
]

# Editor data folders inside %APPDATA%.
VSCODE_APP_DIRS = [
    "Code",              # VS Code (stable)
    "Code - Insiders",   # VS Code Insiders
    "VSCodium",          # VSCodium
    "Cursor",            # Cursor
    "Windsurf",          # Windsurf
]

# Editor window title suffixes (longest first).
APP_SUFFIXES = [
    "Visual Studio Code - Insiders",
    "Visual Studio Code",
    "VSCodium",
    "Cursor",
    "Windsurf",
    "Trae",
]

# Editor titles that are not projects (when no folder is open).
IGNORE_PROJECTS = {"welcome", "get started", "walkthrough", "settings"}

# Tasks not changed for longer than this are considered inactive.
MAX_TASK_AGE_SECONDS = 15 * 60
# If the trailing message is plain text but the file changed recently — "Working".
ACTIVE_SECONDS = 10

# --- Statuses: language-independent KEYS (stable; drive color and text) --------
ST_THINKING = "thinking"
ST_WORKING = "working"
ST_DONE = "done"
ST_WAIT_INPUT = "wait_input"
ST_WAIT_APPROVE = "wait_approve"
ST_ERROR = "error"
ST_PAUSED = "paused"
ST_IDLE = "idle"

STATUS_ORDER = [ST_THINKING, ST_WORKING, ST_DONE, ST_WAIT_INPUT,
                ST_WAIT_APPROVE, ST_ERROR, ST_PAUSED, ST_IDLE]

# Status labels in three languages (key -> text).
STATUS_LABELS = {
    "en": {ST_THINKING: "Thinking", ST_WORKING: "Working", ST_DONE: "Done!",
           ST_WAIT_INPUT: "Waiting for your choose", ST_WAIT_APPROVE: "Waiting for approval",
           ST_ERROR: "Error", ST_PAUSED: "Paused", ST_IDLE: "Idle"},
    "ru": {ST_THINKING: "Думает", ST_WORKING: "Работает", ST_DONE: "Готово!",
           ST_WAIT_INPUT: "Ждёт вашего выбора", ST_WAIT_APPROVE: "Ждёт подтверждения",
           ST_ERROR: "Ошибка", ST_PAUSED: "Пауза", ST_IDLE: "Простой"},
    "uk": {ST_THINKING: "Думає", ST_WORKING: "Працює", ST_DONE: "Готово!",
           ST_WAIT_INPUT: "Чекає вашого вибору", ST_WAIT_APPROVE: "Чекає підтвердження",
           ST_ERROR: "Помилка", ST_PAUSED: "Пауза", ST_IDLE: "Очікує"},
}

# Default colors for statuses (key -> color). Configurable by the user.
DEFAULT_STATUS_COLORS = {
    ST_THINKING: "#f2c744", ST_WORKING: "#58a6ff", ST_DONE: "#3fb950",
    ST_WAIT_INPUT: "#ff9d3c", ST_WAIT_APPROVE: "#ff9d3c", ST_ERROR: "#f85149",
    ST_PAUSED: "#a5a5a5", ST_IDLE: "#8b949e",
}

# Interface languages: code -> button label.
LANGUAGES = [("en", "ENG"), ("ru", "RU"), ("uk", "UA")]

# Interface texts for the settings window and hints.
UI_TEXT = {
    "en": {"title": "AI Overlay — Settings", "language": "Language", "colors": "COLORS",
           "project": "Project name", "opacity": "OPACITY", "font_size": "FONT SIZE",
           "background": "BACKGROUND", "panel": "Panel", "text_only": "Text only",
           "layout": "LAYOUT", "column": "Column", "row": "Row",
           "drag": "Move (drag)", "reset": "Reset", "close": "Close",
           "tab_general": "General", "tab_notify": "Notifications",
           "notify_enable": "Enable notifications", "triggers": "PLAY ON",
           "notify_done": "Done", "notify_action": "Action needed",
           "sound": "SOUND", "sound_default": "Default", "sound_custom": "Custom file",
           "choose": "Choose file…", "test": "Test", "none": "— not selected —",
           "volume": "VOLUME", "sound_error": "Could not play this file. Use .wav or .mp3."},
    "ru": {"title": "AI Overlay — Настройки", "language": "Язык", "colors": "ЦВЕТА",
           "project": "Имя проекта", "opacity": "ПРОЗРАЧНОСТЬ", "font_size": "РАЗМЕР ШРИФТА",
           "background": "ФОН", "panel": "Подложка", "text_only": "Только текст",
           "layout": "РАСПОЛОЖЕНИЕ", "column": "Столбик", "row": "Ряд",
           "drag": "Переместить", "reset": "Сброс", "close": "Закрыть",
           "tab_general": "Общие", "tab_notify": "Уведомления",
           "notify_enable": "Включить уведомления", "triggers": "ЗВУК ПРИ",
           "notify_done": "Завершении (Done)", "notify_action": "Нужно действие",
           "sound": "ЗВУК", "sound_default": "Стандартный", "sound_custom": "Свой файл",
           "choose": "Выбрать файл…", "test": "Проверить", "none": "— не выбран —",
           "volume": "ГРОМКОСТЬ", "sound_error": "Не удалось воспроизвести файл. Используйте .wav или .mp3."},
    "uk": {"title": "AI Overlay — Налаштування", "language": "Мова", "colors": "КОЛЬОРИ",
           "project": "Назва проєкту", "opacity": "ПРОЗОРІСТЬ", "font_size": "РОЗМІР ШРИФТУ",
           "background": "ФОН", "panel": "Підкладка", "text_only": "Лише текст",
           "layout": "РОЗТАШУВАННЯ", "column": "Стовпчик", "row": "Рядок",
           "drag": "Перемістити", "reset": "Скинути", "close": "Закрити",
           "tab_general": "Загальні", "tab_notify": "Сповіщення",
           "notify_enable": "Увімкнути сповіщення", "triggers": "ЗВУК ПРИ",
           "notify_done": "Завершенні (Done)", "notify_action": "Потрібна дія",
           "sound": "ЗВУК", "sound_default": "Стандартний", "sound_custom": "Свій файл",
           "choose": "Обрати файл…", "test": "Перевірити", "none": "— не обрано —",
           "volume": "ГУЧНІСТЬ", "sound_error": "Не вдалося відтворити файл. Використайте .wav або .mp3."},
}
EMPTY_TEXT = {"en": "No active VS Code AI sessions",
              "ru": "Нет активных ИИ-сессий VS Code",
              "uk": "Немає активних ІІ-сесій VS Code"}
HINT_TEXT = {"en": "↔ drag to move • Ctrl+Alt+E — done",
             "ru": "↔ перетащите • Ctrl+Alt+E — готово",
             "uk": "↔ перетягніть • Ctrl+Alt+E — готово"}

# Color that becomes fully transparent in "text" mode.
TRANSPARENT_KEY = "#010101"

# Scale bounds (font size) and palette for quickly cycling the text color.
MIN_FONT_SIZE = 7
MAX_FONT_SIZE = 48
TEXT_COLOR_PALETTE = [
    "#e6edf3",  # light gray (default)
    "#ffffff",  # white
    "#7ee787",  # green
    "#58a6ff",  # blue
    "#f2c744",  # yellow
    "#ff7b72",  # red
    "#d2a8ff",  # purple
    "#000000",  # black
]


@dataclass
class Config:
    corner: str = "tr"            # tl | tr | bl | br (initial corner; removed from UI)
    opacity: float = 0.85         # 0.0 .. 1.0
    mode: str = "panel"           # panel (dark backing) | text (text only)
    interactive: bool = False     # start in edit mode (no click-through)
    lang: str = "en"              # interface language: en | ru | uk
    layout: str = "column"        # column | row
    margin: int = 22
    font_family: str = "Consolas"
    font_size: int = 11
    bg_color: str = "#0b0f14"
    fg_color: str = "#e6edf3"     # project name color (base text)
    muted_color: str = "#6e7681"
    status_colors: dict = field(default_factory=lambda: dict(DEFAULT_STATUS_COLORS))
    pos: tuple | None = None      # saved position (x, y); None => corner by corner
    notify_enabled: bool = False  # sound notifications
    notify_done: bool = True      # sound on completion (Done)
    notify_action: bool = True    # sound when action needed (waiting for choice/approval)
    sound_path: str | None = None # custom .wav/.mp3; None => default system sound
    volume: int = 70              # notification volume, 0..100
    poll_interval: float = 0.8    # base polling period, sec
    tick_ms: int = 200            # Tk loop tick period, ms
    max_age: int = MAX_TASK_AGE_SECONDS


# ============================================================================
#  Persisting settings between runs (%APPDATA%\ai-overlay\settings.json)
# ============================================================================

SETTINGS_KEYS = ("opacity", "mode", "lang", "layout", "font_size",
                 "fg_color", "status_colors", "pos")


def settings_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "ai-overlay" / "settings.json"


def load_settings() -> dict:
    try:
        return json.loads(settings_path().read_text(encoding="utf-8"))
    except Exception:                       # noqa: BLE001 — no file / broken json
        return {}


def save_settings(data: dict) -> None:
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:                       # noqa: BLE001 — not critical
        pass


@dataclass
class Task:
    project: str | None
    status: str | None            # None => file could not be read (use previous)
    mtime: float
    task_dir: str


# ============================================================================
#  WinAPI: window enumeration and click-through mode
# ============================================================================

_user32 = ctypes.windll.user32

_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_NOACTIVATE = 0x08000000

_EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

# Virtual key codes for global hotkeys (Ctrl+Alt+...).
_VK_CONTROL = 0x11
_VK_MENU = 0x12   # Alt
_user32.GetAsyncKeyState.restype = ctypes.c_short
_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]


def _key_down(vk: int) -> bool:
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


# action -> list of combos (any one fires); each combo is a set of VK codes.
HOTKEYS = {
    "quit":     [(_VK_CONTROL, _VK_MENU, 0x51)],               # Ctrl+Alt+Q
    "edit":     [(_VK_CONTROL, _VK_MENU, 0x45)],               # Ctrl+Alt+E
    "color":    [(_VK_CONTROL, _VK_MENU, 0x43)],               # Ctrl+Alt+C
    "zoom_in":  [(_VK_CONTROL, _VK_MENU, 0xBB),                # Ctrl+Alt+'='
                 (_VK_CONTROL, _VK_MENU, 0x6B)],               # Ctrl+Alt+Num'+'
    "zoom_out": [(_VK_CONTROL, _VK_MENU, 0xBD),                # Ctrl+Alt+'-'
                 (_VK_CONTROL, _VK_MENU, 0x6D)],               # Ctrl+Alt+Num'-'
}


def hotkey_active(action: str) -> bool:
    """Whether at least one combo for the given action is currently pressed."""
    return any(all(_key_down(vk) for vk in combo) for combo in HOTKEYS[action])


def set_clickthrough(root: tk.Tk, enabled: bool) -> None:
    """Enable/disable window transparency to the mouse (click-through)."""
    try:
        root.update_idletasks()
        hwnd = root.winfo_id()
        parent = _user32.GetParent(hwnd)
        if parent:
            hwnd = parent
        _user32.GetWindowLongW.restype = ctypes.c_long
        _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        _user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]

        ex = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        ex |= _WS_EX_LAYERED | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE
        if enabled:
            ex |= _WS_EX_TRANSPARENT
        else:
            ex &= ~_WS_EX_TRANSPARENT           # clear — window catches the mouse again
        _user32.SetWindowLongW(hwnd, _GWL_EXSTYLE, ex)
    except Exception as exc:                    # noqa: BLE001
        print(f"[warn] failed to toggle click-through: {exc}")


def enum_window_titles() -> list[str]:
    """Titles of all visible top-level windows (pure ctypes, no dependencies)."""
    titles: list[str] = []

    def _callback(hwnd, _lparam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        length = _user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buff = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buff, length + 1)
            if buff.value:
                titles.append(buff.value)
        return True

    _user32.EnumWindows(_EnumWindowsProc(_callback), 0)
    return titles


# ============================================================================
#  Parsing VS Code window titles -> project name
# ============================================================================

def is_vscode_title(title: str) -> bool:
    t = title.strip()
    return any(t.endswith(suffix) for suffix in APP_SUFFIXES)


def parse_project(title: str) -> str | None:
    """
    Extract the project folder name from a window title.
    Typical format: "file - FOLDER - Visual Studio Code"
    (account for markers [WSL: ...], [Administrator], (Workspace), '●', etc.)
    """
    cleaned = title.strip()
    for suffix in APP_SUFFIXES:
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
            break
    else:
        return None

    cleaned = cleaned.rstrip("-").strip()
    if not cleaned:
        return None  # window with no open folder (editor name only)

    parts = [p.strip() for p in cleaned.split(" - ") if p.strip()]
    folder = parts[-1] if parts else cleaned
    folder = re.sub(r"\[[^\]]*\]", "", folder).strip()      # [WSL: Ubuntu], [Administrator]
    folder = re.sub(r"\(Workspace\)\s*$", "", folder).strip()
    folder = folder.lstrip("●•*·").strip()                  # unsaved-changes marker

    if not folder or folder.lower() in IGNORE_PROJECTS:
        return None
    return folder


def get_vscode_projects() -> list[str]:
    """List of project names for open VS Code windows (no dupes, in order of appearance)."""
    projects: list[str] = []
    seen: set[str] = set()
    for title in enum_window_titles():
        if not is_vscode_title(title):
            continue
        proj = parse_project(title)
        if not proj:
            continue
        key = proj.lower()
        if key not in seen:
            seen.add(key)
            projects.append(proj)
    return projects


# ============================================================================
#  Reading the extension status from its state files
# ============================================================================

# Cline messages look like {"type": "say"|"ask", "say"/"ask": <subtype>, "text", "partial"}.
_ASK_MAP = {
    "followup": ST_WAIT_INPUT,
    "plan_mode_respond": ST_WAIT_INPUT,
    "completion_result": ST_DONE,
    "resume_completed_task": ST_DONE,
    "command": ST_WAIT_APPROVE,
    "command_output": ST_WAIT_APPROVE,
    "tool": ST_WAIT_APPROVE,
    "browser_action_launch": ST_WAIT_APPROVE,
    "use_mcp_server": ST_WAIT_APPROVE,
    "auto_approval_max_req_reached": ST_WAIT_APPROVE,
    "api_req_failed": ST_ERROR,
    "mistake_limit_reached": ST_ERROR,
    "resume_task": ST_PAUSED,
}

# "# Current Working Directory (...)" or "# Current Workspace Directory (...)".
_CWD_RE = re.compile(r"# Current (?:Working|Workspace) Directory \(([^)]+)\)")

_workspace_cache: dict[str, str] = {}   # task_dir -> project name (cache of positive hits)


def _load_json(path: Path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _iter_task_dirs():
    """Paths to all existing .../globalStorage/<ext>/tasks folders."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return
    for app in VSCODE_APP_DIRS:
        for ext in EXTENSION_IDS:
            base = Path(appdata) / app / "User" / "globalStorage" / ext / "tasks"
            if base.is_dir():
                yield base


def _derive_status(messages, mtime: float, now: float) -> str:
    """Determine the status (key) from the last message of a Cline task."""
    if not isinstance(messages, list) or not messages:
        return ST_IDLE
    last = messages[-1]
    if not isinstance(last, dict):
        return ST_IDLE

    if last.get("type") == "ask":
        return _ASK_MAP.get(last.get("ask"), ST_WAIT_INPUT)

    if last.get("type") == "say":
        sub = last.get("say")
        if sub == "completion_result":
            return ST_DONE
        if sub == "plan_mode_respond":
            return ST_WAIT_INPUT
        if sub == "error":
            return ST_ERROR
        if sub == "api_req_started":      # request to the model in flight
            return ST_THINKING
        if last.get("partial"):           # response is streaming
            return ST_THINKING
        # plain finished text: changed recently — still working, otherwise idle
        return ST_WORKING if (now - mtime) <= ACTIVE_SECONDS else ST_IDLE

    return ST_IDLE


def _collect_strings(obj, out: list[str], cap: int = 4000) -> None:
    """Collect all strings from the JSON tree (to locate the working directory)."""
    if len(out) >= cap:
        return
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            _collect_strings(value, out, cap)
    elif isinstance(obj, list):
        for value in obj:
            _collect_strings(value, out, cap)


def _detect_workspace(task_dir: Path) -> str | None:
    """Task's project name from the API history (environment_details)."""
    history = task_dir / "api_conversation_history.json"
    if not history.is_file():
        return None
    try:
        data = _load_json(history)
    except (OSError, ValueError):
        return None
    strings: list[str] = []
    _collect_strings(data, strings)
    matches = _CWD_RE.findall("\n".join(strings))
    if not matches:
        return None
    raw = matches[-1].strip().strip('"')
    return Path(raw).name or raw


def _fallback_name(messages) -> str:
    """Fallback name — the first line of the task text."""
    if isinstance(messages, list):
        for msg in messages:
            if isinstance(msg, dict) and msg.get("say") == "text" and msg.get("text"):
                return msg["text"].strip().splitlines()[0][:24]
    return "VS Code task"


def _workspace_for(task_dir: Path, messages) -> str:
    key = str(task_dir)
    if key in _workspace_cache:
        return _workspace_cache[key]
    detected = _detect_workspace(task_dir)
    if detected:
        _workspace_cache[key] = detected       # cache only a successful match
        return detected
    return _fallback_name(messages)


def read_recent_tasks(max_age: int) -> list[Task]:
    """Recently active tasks across all extensions, newest to oldest."""
    now = time.time()
    tasks: list[Task] = []
    for base in _iter_task_dirs():
        try:
            entries = list(base.iterdir())
        except OSError:
            continue
        for task_dir in entries:
            ui_path = task_dir / "ui_messages.json"
            if not ui_path.is_file():
                continue
            try:
                mtime = ui_path.stat().st_mtime
            except OSError:
                continue
            if now - mtime > max_age:
                continue
            try:
                messages = _load_json(ui_path)
                status = _derive_status(messages, mtime, now)
            except (OSError, ValueError):
                messages, status = None, None   # file is being written right now
            project = _workspace_for(task_dir, messages)
            tasks.append(Task(project=project, status=status, mtime=mtime, task_dir=str(task_dir)))
    tasks.sort(key=lambda t: t.mtime, reverse=True)
    return tasks


# ---------------------------------------------------------------------------
#  Source: Claude Code (official extension) — transcripts in ~/.claude
# ---------------------------------------------------------------------------

CLAUDE_ACTIVE_SECONDS = 8        # "just finished" window -> Done!
CLAUDE_THINK_TIMEOUT = 180       # longer -> assume the turn is stuck -> Idle
# Tools that mean waiting for the user's response, not working.
CLAUDE_ASK_TOOLS = {"AskUserQuestion", "ExitPlanMode"}


def _claude_projects_dir() -> Path:
    return Path.home() / ".claude" / "projects"


# Only these event types are real dialog messages. Everything else (queue-operation,
# file-history-snapshot, last-prompt, ai-title, summary…) is service data — skip it.
_CLAUDE_MSG_TYPES = {"assistant", "user"}


def _last_message_event(path: Path) -> dict | None:
    """
    The last REAL dialog event (assistant/user) from the tail of the JSONL.
    Service lines are skipped — otherwise the status would falsely drop to Idle.
    """
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            chunk = min(size, 131072)         # 128 KB of tail covers plenty of events
            fh.seek(size - chunk)
            data = fh.read().decode("utf-8", "ignore")
    except OSError:
        return None
    for line in reversed([ln for ln in data.splitlines() if ln.strip()]):
        try:
            event = json.loads(line)
        except ValueError:
            continue        # truncated (being written now) line — use the previous one
        if isinstance(event, dict) and event.get("type") in _CLAUDE_MSG_TYPES \
                and isinstance(event.get("message"), dict):
            return event
    return None


def _claude_status(event: dict, mtime: float, now: float) -> str:
    """Determine the status (key) from the last message of a Claude Code transcript."""
    message = event.get("message") or {}
    role = event.get("type") or message.get("role")
    content = message.get("content")
    stop = message.get("stop_reason")

    tool_names: list[str] = []
    has_tool_use = False
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                has_tool_use = True
                tool_names.append(block.get("name"))

    def _busy() -> str:
        if any(name in CLAUDE_ASK_TOOLS for name in tool_names):
            return ST_WAIT_INPUT
        return ST_WORKING

    if role == "user":
        # user sent a message / a tool_result arrived -> assistant is responding
        return ST_THINKING if (now - mtime) < CLAUDE_THINK_TIMEOUT else ST_IDLE

    if role == "assistant":
        # stop_reason is the precise signal: tool_use => turn continues, end_turn => end.
        if stop == "tool_use":
            return _busy()
        if stop in ("end_turn", "stop_sequence", "max_tokens"):
            return ST_DONE if (now - mtime) <= CLAUDE_ACTIVE_SECONDS else ST_IDLE
        # stop_reason not set yet (streaming/cutoff): look at the content
        if has_tool_use:
            return _busy()
        return ST_THINKING if (now - mtime) < CLAUDE_THINK_TIMEOUT else ST_IDLE

    return ST_IDLE


def read_claude_sessions(max_age: int) -> list[Task]:
    """Recently active Claude Code sessions, newest to oldest."""
    now = time.time()
    base = _claude_projects_dir()
    tasks: list[Task] = []
    if not base.is_dir():
        return tasks
    try:
        proj_dirs = [p for p in base.iterdir() if p.is_dir()]
    except OSError:
        return tasks

    for proj_dir in proj_dirs:
        newest, newest_m = None, 0.0
        try:
            for jsonl in proj_dir.glob("*.jsonl"):
                try:
                    m = jsonl.stat().st_mtime
                except OSError:
                    continue
                if m > newest_m:
                    newest, newest_m = jsonl, m
        except OSError:
            continue
        if newest is None or now - newest_m > max_age:
            continue
        event = _last_message_event(newest)
        if not event:
            continue
        cwd = event.get("cwd") or ""
        project = Path(cwd).name if cwd else proj_dir.name
        status = _claude_status(event, newest_m, now)
        tasks.append(Task(project=project, status=status, mtime=newest_m, task_dir=str(newest)))
    tasks.sort(key=lambda t: t.mtime, reverse=True)
    return tasks


def compute_items(last_known: dict[str, str], max_age: int) -> list[tuple[str, str]]:
    """
    Match open VS Code windows to active tasks/sessions.
    Sources: Claude Code (~/.claude) and Cline/Roo (globalStorage).
    Returns a list of (project, status_key) for rendering.
    """
    projects = get_vscode_projects()
    tasks = read_claude_sessions(max_age) + read_recent_tasks(max_age)
    tasks.sort(key=lambda t: t.mtime, reverse=True)

    by_project: dict[str, Task] = {}
    for task in tasks:                          # tasks are sorted — take the newest
        if task.project:
            by_project.setdefault(task.project.lower(), task)

    items: list[tuple[str, str]] = []
    seen: set[str] = set()

    for proj in projects:
        key = proj.lower()
        seen.add(key)
        task = by_project.get(key)
        if task and task.status is not None:
            last_known[key] = task.status
            status = task.status
        else:
            status = last_known.get(key, ST_IDLE)
        items.append((proj, status))

    # active sessions with no matching window (e.g. the title was not recognized)
    for key, task in by_project.items():
        if key in seen or not task.status or task.status == ST_IDLE:
            continue
        last_known[key] = task.status
        items.append((task.project, task.status))

    # stable order (alphabetical), otherwise rows jump around on alt-tab —
    # EnumWindows returns windows in Z-order, which changes when switching.
    items.sort(key=lambda it: it[0].lower())
    return items


# ============================================================================
#  Change notification via watchdog (optional)
# ============================================================================

class ChangeNotifier:
    """Sets the `dirty` flag when task files change — for instant updates."""

    def __init__(self, dirty: threading.Event) -> None:
        self.dirty = dirty
        self.observer = None

    def start(self, paths) -> bool:
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer
        except ImportError:
            return False

        handler = FileSystemEventHandler()
        handler.on_any_event = lambda _event: self.dirty.set()
        observer = Observer()
        watched = 0
        for path in paths:
            try:
                observer.schedule(handler, str(path), recursive=True)
                watched += 1
            except OSError:
                pass
        if not watched:
            return False
        observer.daemon = True
        observer.start()
        self.observer = observer
        return True

    def stop(self) -> None:
        if self.observer is not None:
            self.observer.stop()


# ============================================================================
#  Overlay (Tkinter)
# ============================================================================

ACCENT_COLOR = "#58a6ff"                     # border/hint in edit mode


class Overlay:
    def __init__(self, cfg: Config, dirty: threading.Event) -> None:
        self.cfg = cfg
        self.dirty = dirty
        self._last_known: dict[str, str] = {}
        self._last_refresh = 0.0
        self._tray = None
        self._closing = False

        # Mutable state (edited on the fly and persisted).
        self.font_size = cfg.font_size
        self.fg_color = cfg.fg_color
        self.lang = cfg.lang if cfg.lang in STATUS_LABELS else "en"
        self.layout = cfg.layout if cfg.layout in ("column", "row") else "column"
        self.status_colors = dict(DEFAULT_STATUS_COLORS)
        self.status_colors.update(cfg.status_colors or {})
        self.pos = cfg.pos                    # (x, y) or None => corner by corner
        self.locked = not cfg.interactive     # locked = click-through enabled
        # Notifications.
        self.notify_enabled = cfg.notify_enabled
        self.notify_done = cfg.notify_done
        self.notify_action = cfg.notify_action
        self.sound_path = cfg.sound_path
        self.volume = max(0, min(100, cfg.volume))
        self._notify_state: dict[str, str] = {}   # project -> previous status (for edge detection)
        self._items: list[tuple[str, str]] = []
        self._drag = (0, 0)
        self._was_corner = self.pos is None
        self._dragged_in_edit = False
        self._last_geom = None
        self._hk_prev: dict[str, bool] = {}
        self._zoom_next = 0.0
        self._palette_idx = (TEXT_COLOR_PALETTE.index(self.fg_color)
                             if self.fg_color in TEXT_COLOR_PALETTE else 0)

        self.root = tk.Tk()
        self.root.title("AI Overlay")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", cfg.opacity)

        if cfg.mode == "text":
            self.bg = TRANSPARENT_KEY
            self.root.configure(bg=self.bg)
            self.root.attributes("-transparentcolor", TRANSPARENT_KEY)
        else:
            self.bg = cfg.bg_color
            self.root.configure(bg=self.bg)

        self.text = tk.Text(
            self.root, bg=self.bg, fg=self.fg_color,
            font=(cfg.font_family, self.font_size),
            bd=0, highlightthickness=0, padx=14, pady=10,
            wrap="none", cursor="arrow",
            selectbackground=self.bg, inactiveselectbackground=self.bg,
        )
        self.text.pack()
        self.text.tag_configure("sep", foreground=cfg.muted_color)
        self.text.tag_configure("hint", foreground=ACCENT_COLOR)
        self.text.tag_configure("empty", foreground=cfg.muted_color)
        self._apply_colors()
        self.text.configure(state="disabled")

        # Mouse: only dragging (in edit mode). Size is changed via the font.
        self.text.bind("<Button-1>", self._on_press)
        self.text.bind("<B1-Motion>", self._on_drag)
        self.text.bind("<ButtonRelease-1>", self._on_release)
        self.text.bind("<Button-3>", self._on_rclick)

        self.root.after(60, self._init_window_state)
        self._start_tray()
        self.root.after(120, self._tick)
        self.root.after(40, self._hotkey_loop)   # separate fast key polling

    def _init_window_state(self) -> None:
        set_clickthrough(self.root, self.locked)
        self._apply_edit_visuals()

    # --- system tray icon (optional, if pystray is installed) ---
    def _start_tray(self) -> None:
        try:
            import pystray
            from PIL import Image, ImageDraw
        except Exception:                    # noqa: BLE001 — tray is optional
            return

        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((6, 6, 58, 58), fill=(88, 166, 255, 255))
        draw.ellipse((22, 22, 42, 42), fill=(11, 15, 20, 255))

        def _menu_settings(_icon, _item):
            self.root.after(0, self.open_settings)

        def _menu_close(icon, _item):
            icon.stop()
            self.root.after(0, self.stop)

        self._tray = pystray.Icon(
            "ai_overlay", image, "AI Overlay",
            menu=pystray.Menu(
                pystray.MenuItem("Settings", _menu_settings, default=True),
                pystray.MenuItem("Close", _menu_close),
            ),
        )
        threading.Thread(target=self._tray.run, daemon=True).start()

    def open_settings(self) -> None:
        win = getattr(self, "_settings", None)
        if win is not None and win.alive():
            win.focus()
        else:
            self._settings = SettingsWindow(self)

    # --- colors ---
    def _apply_colors(self) -> None:
        self.text.configure(fg=self.fg_color)
        self.text.tag_configure("project", foreground=self.fg_color)
        for key in STATUS_ORDER:
            self.text.tag_configure(key, foreground=self.status_colors.get(
                key, DEFAULT_STATUS_COLORS[key]))

    def _cycle_color(self) -> None:
        self._palette_idx = (self._palette_idx + 1) % len(TEXT_COLOR_PALETTE)
        self.set_color(TEXT_COLOR_PALETTE[self._palette_idx])

    def set_color(self, hex_color: str) -> None:
        """Base text color (project name)."""
        self.fg_color = hex_color
        if hex_color in TEXT_COLOR_PALETTE:
            self._palette_idx = TEXT_COLOR_PALETTE.index(hex_color)
        self._apply_colors()
        self._render(self._items)
        self._reposition()
        self._save()

    def set_status_color(self, key: str, hex_color: str) -> None:
        """Color of a specific status (e.g. idle — gray, thinking — green)."""
        if key in DEFAULT_STATUS_COLORS:
            self.status_colors[key] = hex_color
            self._apply_colors()
            self._render(self._items)
            self._reposition()
            self._save()

    def set_lang(self, lang: str) -> None:
        if lang in STATUS_LABELS:
            self.lang = lang
            self._render(self._items)
            self._reposition()
            self._save()

    def set_layout(self, layout: str) -> None:
        if layout in ("column", "row"):
            self.layout = layout
            self._render(self._items)
            self._reposition()
            self._save()

    def set_opacity(self, value: float) -> None:
        self.cfg.opacity = max(0.15, min(1.0, float(value)))
        self.root.attributes("-alpha", self.cfg.opacity)
        self._save()

    def set_font_size(self, size: int) -> None:
        self.font_size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, int(size)))
        self.text.configure(font=(self.cfg.font_family, self.font_size))
        self._render(self._items)
        self._reposition()
        self._save()

    def set_mode(self, mode: str) -> None:
        if mode not in ("panel", "text"):
            return
        self.cfg.mode = mode
        if mode == "text":
            self.bg = TRANSPARENT_KEY
            self.root.configure(bg=self.bg)
            self.root.attributes("-transparentcolor", TRANSPARENT_KEY)
        else:
            self.bg = self.cfg.bg_color
            try:
                self.root.attributes("-transparentcolor", "")   # disable the transparent key
            except tk.TclError:
                pass
            self.root.configure(bg=self.bg)
        self.text.configure(bg=self.bg, selectbackground=self.bg, inactiveselectbackground=self.bg)
        self._render(self._items)
        self._reposition()
        self._save()

    def set_corner(self, corner: str) -> None:
        if corner in ("tl", "tr", "bl", "br"):
            self.cfg.corner = corner
            self.pos = None                  # snap to the chosen corner
            self._reposition()
            self._save()

    def reset_position(self) -> None:
        self.pos = None
        self._reposition()
        self._save()

    # --- notifications ---
    def set_notify_enabled(self, value: bool) -> None:
        self.notify_enabled = bool(value)
        self._save()

    def set_notify_done(self, value: bool) -> None:
        self.notify_done = bool(value)
        self._save()

    def set_notify_action(self, value: bool) -> None:
        self.notify_action = bool(value)
        self._save()

    def set_sound_path(self, path: str | None) -> None:
        self.sound_path = path or None
        self._save()

    def set_volume(self, value: int) -> None:
        self.volume = max(0, min(100, int(value)))
        self._save()

    @staticmethod
    def _mci(command: str) -> int:
        """Send an MCI command (winmm). 0 means success."""
        try:
            return ctypes.windll.winmm.mciSendStringW(command, None, 0, 0)
        except Exception:                    # noqa: BLE001
            return -1

    @staticmethod
    def _default_sound_file() -> str | None:
        """Path to a system notification sound (so volume works via MCI)."""
        media = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Media"
        for name in ("Windows Notify System Generic.wav", "Windows Notify.wav",
                     "notify.wav", "Ding.wav", "chimes.wav"):
            f = media / name
            if f.is_file():
                return str(f)
        return None

    def play_sound(self) -> bool:
        """
        Play a notification (asynchronously) respecting the volume. True on success.
        Everything is played via MCI (winmm), which allows setting the volume.
        """
        path = self.sound_path or self._default_sound_file()
        if not path or not os.path.isfile(path):
            # fallback without volume control
            try:
                import winsound
                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
                return True
            except Exception:                            # noqa: BLE001
                return False

        # Normalize the path to backslashes (MCI dislikes "/"). A custom file may be mp3.
        # IMPORTANT: open as MPEGVideo (DirectShow) — only it supports
        # setaudio volume (waveaudio ignores volume). Plain open is the fallback.
        p = os.path.normpath(path)
        self._mci("close aioverlaySnd")
        if self._mci(f'open "{p}" type mpegvideo alias aioverlaySnd') != 0 \
                and self._mci(f'open "{p}" alias aioverlaySnd') != 0:
            return False
        self._mci(f"setaudio aioverlaySnd volume to {self.volume * 10}")  # 0..1000
        self._mci("play aioverlaySnd from 0")
        return True

    def _check_notifications(self, items: list[tuple[str, str]]) -> None:
        """Play a sound when a project transitions to Done / "action needed"."""
        triggers: set[str] = set()
        if self.notify_done:
            triggers.add(ST_DONE)
        if self.notify_action:
            triggers.update((ST_WAIT_INPUT, ST_WAIT_APPROVE))

        fire = False
        for project, status in items:
            key = project.lower()
            prev = self._notify_state.get(key)
            # fire only on the EDGE (status change) of an already-known project
            if self.notify_enabled and key in self._notify_state \
                    and status != prev and status in triggers:
                fire = True
            self._notify_state[key] = status
        if fire:
            self.play_sound()

    def reset_settings(self) -> None:
        try:
            settings_path().unlink()
        except OSError:
            pass
        self.pos = None
        self.status_colors = dict(DEFAULT_STATUS_COLORS)
        self.notify_enabled = False
        self.notify_done = True
        self.notify_action = True
        self.sound_path = None
        self.volume = 70
        self.set_color("#e6edf3")
        self.set_opacity(0.85)
        self.set_font_size(11)
        self.set_layout("column")
        self.set_mode("panel")

    # --- scale ---
    def _zoom(self, step: int) -> None:
        new = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, self.font_size + step))
        if new == self.font_size:
            return
        self.font_size = new
        self.text.configure(font=(self.cfg.font_family, self.font_size))
        self._render(self._items)
        self._reposition()
        self._save()

    # --- edit mode (dragging) ---
    def _toggle_edit(self) -> None:
        self.locked = not self.locked
        set_clickthrough(self.root, self.locked)
        self._apply_edit_visuals()

        if not self.locked:
            # entering edit: pin the current position so the window doesn't "jump"
            # when the hint appears and the width changes.
            self._was_corner = (self.pos is None)
            self._dragged_in_edit = False
            self.root.update_idletasks()
            self.pos = (self.root.winfo_x(), self.root.winfo_y())
        else:
            # exiting: if not moved and started from a corner — return to the corner.
            if getattr(self, "_was_corner", False) and not getattr(self, "_dragged_in_edit", False):
                self.pos = None

        self._render(self._items)            # show/hide the hint
        self._reposition()
        if self.locked:                      # left edit mode — save
            self._save()

    def _apply_edit_visuals(self) -> None:
        if self.locked:
            self.text.configure(highlightthickness=0, cursor="arrow")
        else:
            self.text.configure(highlightthickness=1, highlightbackground=ACCENT_COLOR,
                                highlightcolor=ACCENT_COLOR, cursor="fleur")

    # --- mouse handlers (active only when not locked) ---
    def _on_press(self, event) -> None:
        if self.locked:
            return
        self._drag = (event.x_root - self.root.winfo_x(),
                      event.y_root - self.root.winfo_y())

    def _on_drag(self, event) -> None:
        if self.locked:
            return
        self._dragged_in_edit = True
        x = event.x_root - self._drag[0]
        y = event.y_root - self._drag[1]
        self.pos = (x, y)
        self._last_geom = (x, y)
        self.root.geometry(f"+{x}+{y}")

    def _on_release(self, _event) -> None:
        if not self.locked:
            self._save()

    def _on_rclick(self, _event) -> None:
        if not self.locked:                  # right-click in edit mode — exit
            self.stop()

    # --- global hotkeys (fast polling — 40 ms, so combos aren't missed) ---
    def _hotkey_loop(self) -> None:
        self._poll_hotkeys()
        if self._closing:
            return
        self.root.after(40, self._hotkey_loop)

    def _poll_hotkeys(self) -> None:
        now = time.monotonic()
        for action in ("quit", "edit", "color", "zoom_in", "zoom_out"):
            active = hotkey_active(action)
            was = self._hk_prev.get(action, False)
            self._hk_prev[action] = active
            if action in ("zoom_in", "zoom_out"):
                # first step immediately on the edge, then no more than once per 110 ms
                if active and (not was or now >= self._zoom_next):
                    self._zoom_next = now + 0.11
                    self._zoom(+1 if action == "zoom_in" else -1)
                continue
            if active and not was:               # the rest — once per press
                if action == "quit":
                    self.stop()
                elif action == "edit":
                    self._toggle_edit()
                elif action == "color":
                    self._cycle_color()
            if self._closing:
                return

    # --- main status update loop ---
    def _tick(self) -> None:
        if self._closing:
            return
        now = time.monotonic()
        if self.dirty.is_set() or (now - self._last_refresh) >= self.cfg.poll_interval:
            self.dirty.clear()
            self._refresh()
            self._last_refresh = now
        self.root.after(self.cfg.tick_ms, self._tick)

    def _refresh(self) -> None:
        try:
            items = compute_items(self._last_known, self.cfg.max_age)
        except Exception as exc:            # noqa: BLE001 — don't crash the overlay
            items = [(f"error: {exc}", "")]
        self._check_notifications(items)
        self._render(items)
        self._reposition()
        self.root.attributes("-topmost", True)  # reassert always-on-top

    def _render(self, items: list[tuple[str, str]]) -> None:
        self._items = items
        labels = STATUS_LABELS.get(self.lang, STATUS_LABELS["en"])
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")

        widths: list[int] = []
        lines = 0

        if not items:                                   # no active sessions
            text = EMPTY_TEXT.get(self.lang, EMPTY_TEXT["en"])
            self.text.insert("end", text, "empty")
            widths.append(len(text))
            lines = 1
        elif self.layout == "row":                      # everything in one row
            for index, (project, status) in enumerate(items):
                if index:
                    self.text.insert("end", "   ", "sep")
                self.text.insert("end", project, "project")
                if status:
                    self.text.insert("end", ": ", "sep")
                    self.text.insert("end", labels.get(status, status), status)
            row = "   ".join(f"{p}: {labels.get(s, s)}" if s else p for p, s in items)
            widths.append(len(row))
            lines = 1
        else:                                           # column (one line per project)
            for index, (project, status) in enumerate(items):
                self.text.insert("end", project, "project")
                if status:
                    self.text.insert("end", ": ", "sep")
                    self.text.insert("end", labels.get(status, status), status)
                if index < len(items) - 1:
                    self.text.insert("end", "\n")
                widths.append(len(project) + (2 + len(labels.get(status, status)) if status else 0))
            lines = len(items)

        if not self.locked:                             # hint in edit mode
            hint = HINT_TEXT.get(self.lang, HINT_TEXT["en"])
            self.text.insert("end", "\n" + hint, "hint")
            widths.append(len(hint))
            lines += 1

        self.text.configure(
            width=(max(widths) if widths else 20) + 1,
            height=max(lines, 1),
            state="disabled",
        )

    def _reposition(self) -> None:
        self.root.update_idletasks()
        w = self.root.winfo_reqwidth()
        h = self.root.winfo_reqheight()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()

        if self.pos is not None:
            # keep the whole window on screen (otherwise the edit hint runs off to the right)
            x = max(4, min(int(self.pos[0]), sw - w - 4))
            y = max(4, min(int(self.pos[1]), sh - h - 4))
        else:
            m = self.cfg.margin
            x = sw - w - m if self.cfg.corner in ("tr", "br") else m
            y = sh - h - m if self.cfg.corner in ("bl", "br") else m
        # move the window only if the position actually changed — otherwise a redundant
        # geometry() on every poll causes micro-jitter.
        if getattr(self, "_last_geom", None) != (x, y):
            self._last_geom = (x, y)
            self.root.geometry(f"+{x}+{y}")

    # --- saving settings ---
    def _save(self) -> None:
        save_settings({
            "corner": self.cfg.corner,
            "opacity": self.cfg.opacity,
            "mode": self.cfg.mode,
            "lang": self.lang,
            "layout": self.layout,
            "font_size": self.font_size,
            "fg_color": self.fg_color,
            "status_colors": self.status_colors,
            "notify_enabled": self.notify_enabled,
            "notify_done": self.notify_done,
            "notify_action": self.notify_action,
            "sound_path": self.sound_path,
            "volume": self.volume,
            "pos": list(self.pos) if self.pos else None,
        })

    def stop(self) -> None:
        if self._closing:
            return
        self._closing = True
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:               # noqa: BLE001
                pass
        try:
            self.root.destroy()
        except Exception:                   # noqa: BLE001
            pass


# ============================================================================
#  Settings window (opened from the tray: right-click -> Settings)
# ============================================================================

class SettingsWindow:
    """Settings window: language, per-status colors, opacity, size, background, layout."""

    _BG = "#0b0f14"
    _FG = "#e6edf3"
    _MUTED = "#8b949e"
    _CARD = "#161b22"

    def __init__(self, overlay: "Overlay") -> None:
        self.ov = overlay
        self._tab = "general"                 # active tab: general | notify
        self.win = tk.Toplevel(overlay.root)
        self.win.configure(bg=self._BG, padx=16, pady=12)
        self.win.attributes("-topmost", True)
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._center()
        self.win.after(50, self.focus)

    def _t(self, key: str) -> str:
        return UI_TEXT.get(self.ov.lang, UI_TEXT["en"]).get(key, key)

    # --- layout utilities ---
    def _section(self, text: str):
        tk.Label(self.win, text=text, bg=self._BG, fg=self._MUTED,
                 font=("Segoe UI", 9, "bold"), anchor="w").pack(fill="x", pady=(10, 2))

    def _swatch(self, parent, color: str, command):
        return tk.Button(parent, bg=color, activebackground=color, width=3, height=1,
                         bd=1, relief="ridge", cursor="hand2", command=command)

    def _rebuild(self):
        for child in self.win.winfo_children():
            child.destroy()
        self._build()
        self._center()

    def _build(self) -> None:
        self.win.title(self._t("title"))

        # --- Top row: tabs on the left, language buttons on the right ---
        top = tk.Frame(self.win, bg=self._BG)
        top.pack(fill="x")

        tabs = tk.Frame(top, bg=self._BG)
        tabs.pack(side="left")
        for name, key in (("general", "tab_general"), ("notify", "tab_notify")):
            active = (self._tab == name)
            tk.Button(tabs, text=self._t(key), cursor="hand2",
                      bg=(self._CARD if active else self._BG),
                      fg=(self._FG if active else self._MUTED),
                      activebackground=self._CARD, relief="flat", bd=0, padx=10, pady=4,
                      font=("Segoe UI", 10, "bold" if active else "normal"),
                      command=lambda n=name: self._switch_tab(n)).pack(side="left", padx=(0, 2))

        langbar = tk.Frame(top, bg=self._BG)
        langbar.pack(side="right")
        for code, title in LANGUAGES:
            active = (code == self.ov.lang)
            tk.Button(langbar, text=title, cursor="hand2", width=4,
                      bg=(ACCENT_COLOR if active else self._CARD),
                      fg=("#0b0f14" if active else self._FG),
                      activebackground=ACCENT_COLOR, relief="flat", bd=0,
                      font=("Segoe UI", 9, "bold"),
                      command=lambda c=code: self._on_lang(c)).pack(side="left", padx=2)

        tk.Frame(self.win, bg=self._CARD, height=1).pack(fill="x", pady=(6, 0))

        if self._tab == "general":
            self._build_general()
        else:
            self._build_notifications()
        self._build_buttons()

    def _build_general(self) -> None:
        # --- Colors: base text + per status ---
        self._section(self._t("colors"))
        grid = tk.Frame(self.win, bg=self._BG)
        grid.pack(fill="x")
        rows = [("__project__", self._t("project"), self.ov.fg_color)]
        labels = STATUS_LABELS.get(self.ov.lang, STATUS_LABELS["en"])
        for key in STATUS_ORDER:
            rows.append((key, labels[key], self.ov.status_colors.get(key, DEFAULT_STATUS_COLORS[key])))
        for i, (key, title, color) in enumerate(rows):
            r, c = divmod(i, 2)                     # two columns
            cell = tk.Frame(grid, bg=self._BG)
            cell.grid(row=r, column=c, sticky="w", padx=(0, 16), pady=2)
            self._swatch(cell, color, lambda k=key: self._on_pick(k)).pack(side="left")
            tk.Label(cell, text=title, bg=self._BG, fg=self._FG,
                     font=("Segoe UI", 10), anchor="w").pack(side="left", padx=6)

        # --- Opacity ---
        self._section(self._t("opacity"))
        self.opacity_var = tk.IntVar(value=int(self.ov.cfg.opacity * 100))
        tk.Scale(self.win, from_=20, to=100, orient="horizontal", variable=self.opacity_var,
                 command=self._on_opacity, bg=self._BG, fg=self._FG, troughcolor=self._CARD,
                 highlightthickness=0, bd=0).pack(fill="x")

        # --- Font size ---
        self._section(self._t("font_size"))
        self.font_var = tk.IntVar(value=self.ov.font_size)
        tk.Scale(self.win, from_=MIN_FONT_SIZE, to=MAX_FONT_SIZE, orient="horizontal",
                 variable=self.font_var, command=self._on_font, bg=self._BG, fg=self._FG,
                 troughcolor=self._CARD, highlightthickness=0, bd=0).pack(fill="x")

        # --- Background ---
        self._section(self._t("background"))
        self.mode_var = tk.StringVar(value=self.ov.cfg.mode)
        modes = tk.Frame(self.win, bg=self._BG)
        modes.pack(fill="x")
        for value, title in (("panel", self._t("panel")), ("text", self._t("text_only"))):
            tk.Radiobutton(modes, text=title, value=value, variable=self.mode_var,
                           command=self._on_mode, bg=self._BG, fg=self._FG,
                           selectcolor=self._CARD, activebackground=self._BG,
                           activeforeground=self._FG, font=("Segoe UI", 10)).pack(side="left", padx=(0, 12))

        # --- Layout: column / row ---
        self._section(self._t("layout"))
        self.layout_var = tk.StringVar(value=self.ov.layout)
        layouts = tk.Frame(self.win, bg=self._BG)
        layouts.pack(fill="x")
        for value, title in (("column", self._t("column")), ("row", self._t("row"))):
            tk.Radiobutton(layouts, text=title, value=value, variable=self.layout_var,
                           command=self._on_layout, bg=self._BG, fg=self._FG,
                           selectcolor=self._CARD, activebackground=self._BG,
                           activeforeground=self._FG, font=("Segoe UI", 10)).pack(side="left", padx=(0, 12))

    def _build_notifications(self) -> None:
        # --- Enable notifications ---
        self.notify_var = tk.BooleanVar(value=self.ov.notify_enabled)
        tk.Checkbutton(self.win, text=self._t("notify_enable"), variable=self.notify_var,
                       command=self._on_notify_enable, bg=self._BG, fg=self._FG,
                       selectcolor=self._CARD, activebackground=self._BG,
                       activeforeground=self._FG, font=("Segoe UI", 11, "bold"),
                       anchor="w").pack(fill="x", pady=(10, 2))

        # --- When to play the sound ---
        self._section(self._t("triggers"))
        self.done_var = tk.BooleanVar(value=self.ov.notify_done)
        tk.Checkbutton(self.win, text=self._t("notify_done"), variable=self.done_var,
                       command=self._on_notify_done, bg=self._BG, fg=self._FG,
                       selectcolor=self._CARD, activebackground=self._BG,
                       activeforeground=self._FG, font=("Segoe UI", 10),
                       anchor="w").pack(fill="x")
        self.action_var = tk.BooleanVar(value=self.ov.notify_action)
        tk.Checkbutton(self.win, text=self._t("notify_action"), variable=self.action_var,
                       command=self._on_notify_action, bg=self._BG, fg=self._FG,
                       selectcolor=self._CARD, activebackground=self._BG,
                       activeforeground=self._FG, font=("Segoe UI", 10),
                       anchor="w").pack(fill="x")

        # --- Sound: default / custom ---
        self._section(self._t("sound"))
        self.sound_var = tk.StringVar(value="custom" if self.ov.sound_path else "default")
        srow = tk.Frame(self.win, bg=self._BG)
        srow.pack(fill="x")
        for value, key in (("default", "sound_default"), ("custom", "sound_custom")):
            tk.Radiobutton(srow, text=self._t(key), value=value, variable=self.sound_var,
                           command=self._on_sound_mode, bg=self._BG, fg=self._FG,
                           selectcolor=self._CARD, activebackground=self._BG,
                           activeforeground=self._FG, font=("Segoe UI", 10)).pack(side="left", padx=(0, 12))

        frow = tk.Frame(self.win, bg=self._BG)
        frow.pack(fill="x", pady=(4, 0))
        tk.Button(frow, text=self._t("choose"), command=self._choose_sound, cursor="hand2",
                  bg=self._CARD, fg=self._FG, relief="flat", activebackground=self._CARD,
                  padx=8, pady=3, font=("Segoe UI", 9)).pack(side="left")
        tk.Button(frow, text="▶ " + self._t("test"), command=self._test_sound, cursor="hand2",
                  bg=self._CARD, fg=self._FG, relief="flat", activebackground=self._CARD,
                  padx=8, pady=3, font=("Segoe UI", 9)).pack(side="left", padx=6)

        name = Path(self.ov.sound_path).name if self.ov.sound_path else self._t("none")
        tk.Label(self.win, text=name, bg=self._BG, fg=self._MUTED,
                 font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=(4, 0))

        # --- Volume ---
        self._section(self._t("volume"))
        self.volume_var = tk.IntVar(value=self.ov.volume)
        tk.Scale(self.win, from_=0, to=100, orient="horizontal", variable=self.volume_var,
                 command=self._on_volume, bg=self._BG, fg=self._FG, troughcolor=self._CARD,
                 highlightthickness=0, bd=0).pack(fill="x")

    def _build_buttons(self) -> None:
        self._section("")
        buttons = tk.Frame(self.win, bg=self._BG)
        buttons.pack(fill="x", pady=(4, 0))

        def mk(text, cmd, accent=False):
            return tk.Button(buttons, text=text, command=cmd, cursor="hand2",
                             bg=(ACCENT_COLOR if accent else self._CARD),
                             fg=("#0b0f14" if accent else self._FG), relief="flat",
                             activebackground=self._CARD, padx=10, pady=4,
                             font=("Segoe UI", 10))

        mk(self._t("drag"), self._on_edit).pack(side="left")
        mk(self._t("reset"), self._on_reset).pack(side="left", padx=6)
        mk(self._t("close"), self.close, accent=True).pack(side="right")

    # --- handlers ---
    def _switch_tab(self, name: str):
        self._tab = name
        self._rebuild()

    def _on_lang(self, code: str):
        self.ov.set_lang(code)
        self._rebuild()

    def _on_notify_enable(self):
        on = self.notify_var.get()
        self.ov.set_notify_enabled(on)
        if on:
            self.ov.play_sound()          # confirmation that notifications are really on

    def _on_notify_done(self):
        self.ov.set_notify_done(self.done_var.get())

    def _on_notify_action(self):
        self.ov.set_notify_action(self.action_var.get())

    def _on_volume(self, _v):
        self.ov.set_volume(self.volume_var.get())

    def _on_sound_mode(self):
        if self.sound_var.get() == "default":
            self.ov.set_sound_path(None)
            self._rebuild()
        elif not self.ov.sound_path:
            self._choose_sound()

    def _choose_sound(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            parent=self.win, title=self._t("choose"),
            filetypes=[("Audio", ("*.wav", "*.mp3", "*.wma")), ("All files", "*.*")])
        if path:
            self.ov.set_sound_path(path)
            self.sound_var.set("custom")
            self.ov.set_notify_enabled(True)   # choosing a custom sound turns notifications on
            self._rebuild()
            self._test_sound()               # play immediately + warn if unreadable

    def _test_sound(self):
        if not self.ov.play_sound() and self.ov.sound_path:
            from tkinter import messagebox
            messagebox.showwarning("AI Overlay", self._t("sound_error"), parent=self.win)

    def _on_pick(self, key: str):
        from tkinter import colorchooser
        if key == "__project__":
            initial = self.ov.fg_color
        else:
            initial = self.ov.status_colors.get(key, DEFAULT_STATUS_COLORS[key])
        _rgb, hexv = colorchooser.askcolor(initialcolor=initial, parent=self.win)
        if not hexv:
            return
        if key == "__project__":
            self.ov.set_color(hexv)
        else:
            self.ov.set_status_color(key, hexv)
        self._rebuild()                            # refresh the swatch color

    def _on_opacity(self, _v):
        self.ov.set_opacity(self.opacity_var.get() / 100.0)

    def _on_font(self, _v):
        self.ov.set_font_size(self.font_var.get())

    def _on_mode(self):
        self.ov.set_mode(self.mode_var.get())

    def _on_layout(self):
        self.ov.set_layout(self.layout_var.get())

    def _on_edit(self):
        self.ov._toggle_edit()

    def _on_reset(self):
        self.ov.reset_settings()
        self._rebuild()

    # --- utilities ---
    def _center(self):
        self.win.update_idletasks()
        w = self.win.winfo_reqwidth()
        h = self.win.winfo_reqheight()
        sw = self.win.winfo_screenwidth()
        sh = self.win.winfo_screenheight()
        self.win.geometry(f"+{(sw - w) // 2}+{(sh - h) // 3}")

    def focus(self):
        try:
            self.win.deiconify()
            self.win.lift()
            self.win.focus_force()
        except tk.TclError:
            pass

    def alive(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


# ============================================================================
#  Entry point
# ============================================================================

def parse_args() -> Config:
    # Defaults come from the saved settings (they can be overridden by flags).
    saved = load_settings()
    parser = argparse.ArgumentParser(description="Semi-transparent AI status overlay for VS Code.")
    parser.add_argument("--corner", choices=["tl", "tr", "bl", "br"],
                        default=saved.get("corner", "tr"),
                        help="screen corner (default tr — top-right)")
    parser.add_argument("--opacity", type=float, default=saved.get("opacity", 0.85),
                        help="opacity 0.0..1.0")
    parser.add_argument("--mode", choices=["panel", "text"], default=saved.get("mode", "panel"),
                        help="panel — dark backdrop; text — text only (transparent background)")
    parser.add_argument("--text-color", "--fg", dest="fg_color",
                        default=saved.get("fg_color", "#e6edf3"),
                        help="project name color, e.g. '#7ee787' or 'white'")
    parser.add_argument("--lang", choices=["en", "ru", "uk"], default=saved.get("lang", "en"),
                        help="interface language")
    parser.add_argument("--layout", choices=["column", "row"], default=saved.get("layout", "column"),
                        help="column — stacked; row — inline")
    parser.add_argument("--font-size", type=int, default=saved.get("font_size", 11))
    parser.add_argument("--interactive", action="store_true",
                        help="start directly in edit mode (drag)")
    parser.add_argument("--reset", action="store_true",
                        help="reset saved settings")
    parser.add_argument("--max-age", type=int, default=MAX_TASK_AGE_SECONDS,
                        help="how many seconds a task is considered recent")
    parser.add_argument("--ext", action="append", default=[],
                        help="extra extension ID (can be given multiple times)")
    args = parser.parse_args()

    if args.reset:
        try:
            settings_path().unlink()
        except OSError:
            pass
        saved = {}

    pos = saved.get("pos")
    pos = tuple(pos) if isinstance(pos, (list, tuple)) and len(pos) == 2 else None
    status_colors = dict(DEFAULT_STATUS_COLORS)
    if isinstance(saved.get("status_colors"), dict):
        status_colors.update({k: v for k, v in saved["status_colors"].items()
                              if k in DEFAULT_STATUS_COLORS})

    EXTENSION_IDS.extend(e for e in args.ext if e not in EXTENSION_IDS)
    return Config(
        corner=args.corner,
        opacity=max(0.15, min(1.0, args.opacity)),
        mode=args.mode,
        interactive=args.interactive,
        lang=args.lang,
        layout=args.layout,
        font_size=max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, args.font_size)),
        fg_color=args.fg_color,
        status_colors=status_colors,
        pos=pos,
        notify_enabled=bool(saved.get("notify_enabled", False)),
        notify_done=bool(saved.get("notify_done", True)),
        notify_action=bool(saved.get("notify_action", True)),
        sound_path=saved.get("sound_path") or None,
        volume=int(saved.get("volume", 70)),
        max_age=args.max_age,
    )


def main() -> None:
    # Make output safe:
    #  * pythonw.exe (shortcut) -> stdout/stderr == None -> send it to "nowhere";
    #  * console with cp1252/cp866 encoding -> convert to UTF-8 with replacement,
    #    otherwise Cyrillic prints would fail with UnicodeEncodeError.
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
        else:
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:                                # noqa: BLE001
                pass

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)   # correct coordinates on HiDPI
    except Exception:                                    # noqa: BLE001
        pass

    cfg = parse_args()

    # Paths to watch: Claude Code (~/.claude/projects) + Cline/Roo (globalStorage).
    watch_paths = list(_iter_task_dirs())
    claude_dir = _claude_projects_dir()
    if claude_dir.is_dir():
        watch_paths.append(claude_dir)

    cline_dirs = list(_iter_task_dirs())
    print("AI Overlay started. Status sources:")
    print(f"  • Claude Code: {claude_dir}" + ("" if claude_dir.is_dir() else "  (not found)"))
    for path in cline_dirs:
        print(f"  • Cline/Roo:   {path}")
    if not watch_paths:
        print("[!] No source found. Make sure an AI extension is installed.")

    dirty = threading.Event()
    notifier = ChangeNotifier(dirty)
    if notifier.start(watch_paths):
        print("watchdog active — status updates are nearly instant.")
    else:
        print("watchdog unavailable — polling (~1 s). Optional: pip install watchdog")
    print("Controls (global): Ctrl+Alt+E — drag; Ctrl+Alt+± — size; "
          "Ctrl+Alt+C — color; Ctrl+Alt+Q — quit. Tray: right-click → Settings / Close.")

    overlay = Overlay(cfg, dirty)
    try:
        signal.signal(signal.SIGINT, lambda *_a: overlay.stop())
    except Exception:                                    # noqa: BLE001
        pass

    try:
        overlay.root.mainloop()
    except KeyboardInterrupt:
        overlay.stop()
    finally:
        notifier.stop()


if __name__ == "__main__":
    main()
