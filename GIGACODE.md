# GIGACODE.md — VideoDownloader

## Project Overview

**Vibe Downloader** — a Python GUI desktop application for batch downloading videos from YouTube and Twitch. The app wraps [`yt-dlp`](https://github.com/yt-dlp/yt-dlp) and provides a polished Nord-themed interface built with `tkinter`.

### Key features
- **Batch downloads** — paste multiple URLs (one per line) and download them sequentially
- **Quality selection** — choose from `best`, `1080p`, `720p`, `480p`, `360p`
- **Audio-only mode** — extract audio to MP3 via `ffmpeg`
- **Proxy support** — configurable proxy for bypassing regional blocks; auto-detects local SOCKS5 proxies (e.g. Hiddify on port 12334)
- **Firefox cookies** — loads auth cookies via `--cookies-from-browser firefox`
- **Retry logic** — per-URL retries (3 attempts) with exponential backoff
- **Cancel** — graceful cancellation of in-progress downloads
- **Settings persistence** — default folder and proxy saved to `~/.vibe-downloader.json`

### Architecture
- **`downloader.py`** — the active, full-featured application (main entry point)
- **`backup.py`** — an older/simpler version kept for reference; not used in production
- **`.gigacode/settings.json`** — GigaCode tool permissions for this project

### Dependencies
| Dependency | Role |
|---|---|
| `yt-dlp` | Core download engine |
| `ffmpeg` | Audio extraction / format merging |
| `tkinter` | GUI framework (bundled with CPython) |

No `requirements.txt` — only stdlib (`tkinter`, `subprocess`, `threading`, `re`, `os`, `json`, `time`, `socket`, `glob`, `shutil`) + `yt-dlp`.

## Building and Running

```bash
# Run the application
python3 downloader.py

# Syntax check
python3 -c "import py_compile; py_compile.compile('downloader.py', doraise=True)"
```

### Prerequisites
- Python 3.12+ (project uses `cpython-312` cache)
- `yt-dlp` installed and on PATH
- `ffmpeg` installed (for audio extraction and format merging)
- Firefox with cookies if using `--cookies-from-browser firefox`

## Development Conventions

- **Language**: Python 3, no type hints in current codebase
- **GUI**: `tkinter` with custom Nord color palette (`NORD` dict)
- **Threading**: Downloads run in daemon threads; UI updates dispatched via `root.after()`
- **Logging**: Console-style log widget with auto-scroll
- **Naming**: Mixed English/Russian UI strings (labels, buttons, messages)
- **Error handling**: Per-URL try/with retry loop; exceptions caught and logged

## File Reference

| File | Description |
|---|---|
| `downloader.py` | Main application — full-featured video downloader |
| `backup.py` | Legacy version — simpler UI, no proxy/cancel/retry |
| `.gigacode/settings.json` | GigaCode allowed bash commands |
| `__pycache__/` | Compiled bytecode |

## Notes for GigaCode Interactions

- The GigaCode tool permissions in `.gigacode/settings.json` allow running `python3 downloader.py`, `yt-dlp`, `pip3 install`, and several diagnostic commands
- Settings are stored in `~/.vibe-downloader.json` (default folder + proxy URL)
- UI strings are in Russian — do not translate them unless explicitly requested
- The Nord theme palette is defined at the top of `downloader.py` in the `NORD` dictionary
