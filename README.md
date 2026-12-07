# Vibe Downloader

GUI-приложение для пакетного скачивания видео с YouTube и Twitch.

## Возможности

- **Пакетная загрузка** — вставьте несколько ссылок (каждая с новой строки)
- **Выбор качества** — `best`, `1080p`, `720p`, `480p`, `360p`
- **Только аудио** — извлечение MP3 через ffmpeg
- **Авто-прокси** — автоматическое обнаружение Hiddify, системных переменных окружения и настроек ОС
- **Cookies из Firefox** — `--cookies-from-browser firefox`
- **Retry-логика** — 3 попытки на URL с экспоненциальным бэкоффом
- **Отмена** — graceful cancel текущей загрузки

## Системные требования

- **Python 3.12+** (только для запуска из исходников)
- **yt-dlp** — `pip install yt-dlp` или `pip3 install yt-dlp`
- **ffmpeg** — [скачать с официального сайта](https://ffmpeg.org/download.html)
- **Firefox** — для подгрузки cookies (опционально)

## Установка

### Вариант 1: Готовая сборка (рекомендуется)

1. Скачайте последнюю версию из раздела [Releases](https://github.com/yume-ship-it-pixel/VideoDownloader/releases)
   - Windows: `downloader.exe`
   - Linux: `downloader`
2. Установите **yt-dlp**
3. Установите **ffmpeg**
4. Запустите приложение

### Вариант 2: Из исходников

```bash
git clone <repo-url>
cd VideoDownloader
python3 downloader.py
```

## Использование

1. Вставьте ссылки на видео (YouTube/Twitch), каждая с новой строки
2. Выберите папку сохранения
3. Выберите качество или "Только аудио (MP3)"
4. Нажмите "Скачать"

### Прокси

Приложение автоматически обнаруживает прокси из источников:
1. Ручной ввод в поле "Прокси"
2. Сохранённый прокси из настроек (`~/.vibe-downloader.json`)
3. Системные переменные окружения (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`)
4. Hiddify SOCKS5 на порту 12334
5. Системные настройки прокси Windows / Linux

## Сборка из исходников

### Linux

```bash
chmod +x build.sh
./build.sh
# Результат: dist/downloader
```

### Windows

```cmd
build.bat
# Результат: dist\downloader.exe
```

## Настройки

Сохраняются в `~/.vibe-downloader.json`:
```json
{
    "default_folder": "/path/to/downloads",
    "proxy": "socks5://127.0.0.1:12334"
}
```

## Структура проекта

| Файл | Описание |
|---|---|
| `downloader.py` | Основное приложение |
| `backup.py` | Старая версия (не используется) |
| `build.spec` | PyInstaller конфигурация |
| `build.sh` | Скрипт сборки Linux |
| `build.bat` | Скрипт сборки Windows |
| `requirements.txt` | Зависимости для сборки |

## Зависимости приложения

- **stdlib**: `tkinter`, `subprocess`, `threading`, `re`, `os`, `json`, `time`, `socket`, `glob`, `shutil`
- **yt-dlp**: внешний инструмент (не включён в сборку)
- **ffmpeg**: внешний инструмент (не включён в сборку)

## Лицензия

MIT
