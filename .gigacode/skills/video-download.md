# Video Download Skill

Профиль для работы с загрузкой видео через yt-dlp.

## Когда применять
- При изменении `downloader.py` — логики загрузки, качества, прокси
- При работе с `yt-dlp` аргументами или форматированием
- При отладке проблем с загрузкой видео

## Правила
- Всегда проверяй доступность `yt-dlp` и `ffmpeg` перед операциями
- Прокси конфигурируется через `--proxy` в yt-dlp args
- Качество задаётся через `-f` и `--merge-output-format`
- Аудио-режим: `--extract-audio --audio-format mp3`
- Ретраи: 3 попытки с экспоненциальной задержкой

## Типичные паттерны
```python
# Базовый yt-dlp вызов
yt_args = [
    "yt-dlp",
    "-f", "bestvideo+bestaudio/best",
    "--merge-output-format", "mp4",
    "--no-overwrites",
    url
]
```
