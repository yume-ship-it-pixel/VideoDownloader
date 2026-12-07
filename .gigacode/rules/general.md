# General Project Rules

Базовые правила проекта VideoDownloader.

## Язык
- Комментарии по-англиийски только когда код неочевиден
- UI строки на русском — не трогать без явной команды
- Ответы на языке запроса

## Код
- Python 3.12+, без type hints в текущем кодебейсе
- Не добавляй type hints если их нет в файле
- Не рефактори без запроса
- Сохраняй существующую структуру с daemon-threads и `root.after()`

## Зависимости
- Только `yt-dlp` + stdlib (tkinter, subprocess, threading, re, os, json, time, socket, glob, shutil)
- Не добавляй новые pip-пакеты без разрешения
- ffmpeg должен быть на системе — не устанавливай программно

## Файлы
- Точка входа: `downloader.py`
- `backup.py` — legacy, не модифицировать
- Настройки: `~/.vibe-downloader.json`
- Не коммить секреты/cookies
