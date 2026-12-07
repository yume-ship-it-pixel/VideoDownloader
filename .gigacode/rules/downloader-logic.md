# Downloader Logic Rules

Правила для работы с логикой загрузки в `downloader.py`.

## Retry policy
- 3 попытки на URL
- Экспоненциальный бэкофф: 2s, 4s, 8s
- Ошибка логируется, следующий URL продолжается

## Cancel
- Флаг `self.cancel_download` через UI кнопку
- Проверяется между URL в батче
- Не прерывает текущий процесс yt-dlp (graceful)

## Proxy
- URL прокси из `~/.vibe-downloader.json`
- Авто-детект локальных SOCKS5 прокси (port 12334 — Hiddify)
- Передаётся как `--proxy` в yt-dlp

## Cookies
- `--cookies-from-browser firefox`
- Проверяй доступность cookies через sqlite3
- Firefox profile: `~/.config/mozilla/firefox/*/cookies.sqlite`

## Quality mapping
```
best       -> bestvideo+bestaudio
1080p      -> bestvideo[height<=1080]+bestaudio
720p       -> bestvideo[height<=720]+bestaudio
480p       -> bestvideo[height<=480]+bestaudio
360p       -> bestvideo[height<=360]+bestaudio
```
