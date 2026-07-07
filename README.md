# AI Overlay

A translucent overlay widget for Windows that shows the status of
AI assistants (**Claude Code**, as well as Cline / Roo Code) in your open VS Code windows.

```
Fishing game: Thinking
Cat game: Done!
Squid project: Waiting for your choose
```

Always on top, translucent, click-through. Comes with a
tray icon, a settings window, drag-to-move, and fully customizable colors.

<p align="center">
  <a href="https://github.com/shalltearfrost/Agent-claude-code-hud-status/releases/latest/download/AI-Overlay.exe">
    <img src="https://img.shields.io/badge/⬇%20Download-AI--Overlay.exe-2ea44f?style=for-the-badge" alt="Download AI-Overlay.exe">
  </a>
</p>

<p align="center">
  <a href="https://github.com/shalltearfrost/Agent-claude-code-hud-status/releases/latest"><img src="https://img.shields.io/github/v/release/shalltearfrost/Agent-claude-code-hud-status?label=release" alt="Latest release"></a>
  <a href="https://github.com/shalltearfrost/Agent-claude-code-hud-status/releases"><img src="https://img.shields.io/github/downloads/shalltearfrost/Agent-claude-code-hud-status/total?label=downloads" alt="Downloads"></a>
  <img src="https://img.shields.io/badge/platform-Windows-blue" alt="Windows">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/shalltearfrost/Agent-claude-code-hud-status" alt="License"></a>
</p>

> **Quick start:** click the **Download** button above → `AI-Overlay.exe` downloads →
> double-click it, no Python needed. (SmartScreen: "More info" → "Run anyway".)

---

## Features

- 🔎 Finds VS Code windows and extracts the project name from the title.
- 🟢 Reads the assistant's **status** in real time:
  `Thinking` · `Working` · `Done!` · `Waiting for your choose` · `Waiting for approval` · `Error` · …
- 🌐 **Three interface languages**: ENG / RU / UA (switchable in the settings).
- 🎨 **A custom color for each status** (idle — gray, thinking — green, etc.).
- 📐 **Layout**: stacked in a column or in a single row.
- 🔔 **Sound notifications** (a dedicated tab): on completion (Done) and/or when
  action is needed — either the standard system sound or your own `.wav`.
- 🖱 **Tray** (bottom right): right-click → **Settings** / **Close**.
- ✋ **Drag** with the mouse; size is set via the font size in the settings.
  Position, size, colors, language, and notifications are saved between runs.

---

## Installation

### Option A. Download the prebuilt binary (no Python)

1. Download **[AI-Overlay.exe](https://github.com/shalltearfrost/Agent-claude-code-hud-status/releases/latest/download/AI-Overlay.exe)**
   (or from the **[Releases](../../releases/latest)** page).
2. Double-click it, and that's it. No need to install Python.

> Windows SmartScreen may warn about an unknown publisher (the exe is unsigned) —
> "More info" → "Run anyway".

### Option B. From source

Requires Python 3.10+ (`tkinter` ships with Python on Windows).

```powershell
git clone https://github.com/shalltearfrost/Agent-claude-code-hud-status.git
cd Agent-claude-code-hud-status
python -m pip install -r requirements.txt   # optional, but recommended
python ai_overlay.py
```

---

## Controls

| Action | How |
|---|---|
| Menu (Settings / Close) | right-click the tray icon |
| Open settings | left-click the tray icon |
| Language / colors / size / layout | settings window |
| Drag mode | `Ctrl+Alt+E`, then drag with the mouse |
| Size | font size in the settings (or `Ctrl+Alt+±`) |
| Exit | `Ctrl+Alt+Q`, tray → Close, or right-click in edit mode |

All changes (language, status colors, size, opacity, layout, position)
are saved to `%APPDATA%\ai-overlay\settings.json` and restored on startup.

---

## Shortcut and autostart

Create a Desktop shortcut (it will find the exe or Python on its own):

```powershell
powershell -ExecutionPolicy Bypass -File create_shortcut.ps1
```

Add it to autostart too (launch together with Windows):

```powershell
powershell -ExecutionPolicy Bypass -File create_shortcut.ps1 -Startup
```

You can also launch it silently via `Launch AI Overlay.vbs` (no console window).

---

## Build the exe yourself

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
# result: dist\AI Overlay.exe
```

## Publish a release on GitHub

The repository is set up with GitHub Actions ([`.github/workflows/build.yml`](.github/workflows/build.yml)).
Just push a version tag — the build will run and `AI Overlay.exe` is automatically
attached to the Release:

```powershell
git tag v1.0.0
git push origin v1.0.0
```

The finished exe shows up in the **Releases** tab. You can also run the build
manually (Actions → Build Windows EXE → Run workflow) and download the artifact.

---

## Command-line options

```powershell
python ai_overlay.py --lang ru              # language: en | ru | uk
python ai_overlay.py --layout row           # column | row
python ai_overlay.py --opacity 0.7          # opacity 0.0..1.0
python ai_overlay.py --mode text            # text only, no background
python ai_overlay.py --text-color "#7ee787" # project name color
python ai_overlay.py --font-size 14
python ai_overlay.py --interactive          # start in edit mode
python ai_overlay.py --reset                # reset saved settings
python ai_overlay.py --ext some.extension-id
```

---

## How it works

1. **Windows.** Visible windows are enumerated via WinAPI (`EnumWindows`); the project
   name is extracted from VS Code window titles.
2. **Status.** Two sources:
   - **Claude Code** — session transcripts:
     ```
     %USERPROFILE%\.claude\projects\<project>\<session>.jsonl
     ```
     The last event is read (in real time): `user`/`tool_result` → *Thinking*,
     `assistant`+`tool_use` → *Working*, final text → *Done/Idle*. The project path comes
     from the event's `cwd` field.
   - **Cline / Roo Code** — `…\globalStorage\saoudrizwan.claude-dev\tasks\<id>\ui_messages.json`
     (status from the last message).
3. **Reactivity.** `watchdog` watches the folders (instant); without it, polling ~1 sec.

> Why not VS Code output logs: ordinary extension output channels aren't written to
> disk, so the state files / transcripts are the only reliable source.

---

## Support

- **Editors:** VS Code, VS Code Insiders, VSCodium, Cursor, Windsurf.
- **Assistants:** Claude Code (`~/.claude`), Cline (`saoudrizwan.claude-dev`),
  Roo Code (`rooveterinaryinc.roo-cline`). Other Cline-like ones — via `--ext`.

## If nothing shows up

- Make sure the assistant is installed and has run a task at least once.
- For portable VS Code installs, the data isn't in `%APPDATA%` — add the path to
  `VSCODE_APP_DIRS` in [ai_overlay.py](ai_overlay.py).
- If a window has a custom `window.title` and the name doesn't match the session
  folder, the active session will still show up as a separate line.

## License

[MIT](LICENSE)
