# AGENTS.md — VideoDownloader (Vibe Downloader)

Однострочное Python/tkinter GUI-приложение для пакетного скачивания видео с YouTube и Twitch через `yt-dlp`.

## Команды

- Запуск из исходников: `python3 downloader.py`
- Проверка синтаксиса (тестов/линта/typecheck нет — не выдумывай команды):
  `python3 -c "import py_compile; py_compile.compile('downloader.py', doraise=True)"`
- Сборка Linux: `./build.sh` → `dist/downloader`
- Сборка Windows: `build.bat` → `dist\downloader.exe`

Подводный камень сборки: `build.sh` зависимости **не** ставит (шаг pip install убран).
`pyinstaller>=6.0.0` должен быть уже установлен (`pip install pyinstaller`);
`build.bat` по-прежнему делает `pip3 install -r requirements.txt`. В `requirements.txt`
лежит только `pyinstaller>=6.0.0` — это зависимость сборки, не рантайма.

## Структура

- `downloader.py` — единственный активный entry point. Класс `VideoDownloaderApp`,
  tkinter GUI, палитра Nord — словарь `NORD` в начале файла.
- `backup.py` — старая legacy-версия для справки. Не изменять.
- `build.spec` — конфиг PyInstaller для `downloader.py` (`console=False`, tkinter-модули
  в `hiddenimports`).
- `.gigacode/rules/*.md`, `.gigacode/skills/*.md` — существующие инструкции репозитория
  (общие правила, логика загрузки, тема Nord, скилл video-download). Держи изменения
  в согласии с ними; детали намеренно опущены здесь.

## Соглашения

- Python 3.12+, только stdlib (`tkinter`, `subprocess`, `threading`, `re`, `os`, `json`,
  `time`, `socket`, `glob`, `shutil`) плюс внешние `yt-dlp`/`ffmpeg`. Type hints в коде
  нет нигде — не добавляй. Не рефактори без явного запроса.
- UI-строки на русском — не переводи без запроса.
- Цвета — только из словаря `NORD` в `downloader.py`; не хардкодь hex в UI-коде.
- Комментарии по-английски только когда код неочевиден.
- Загрузки идут в daemon-потоках; обновления UI диспатчатся через `root.after()`.
  Не перестраивай эту модель потоков.
- Не добавляй pip-пакеты без разрешения. `yt-dlp` и `ffmpeg` — внешние системные
  инструменты, не устанавливай их программно; только проверяй наличие на PATH.

## Рантайм-факты

- Настройки сохраняются в `~/.vibe-downloader.json` (`default_folder`, `proxy`). Файл
  в .gitignore и может содержать прокси — никогда не коммить cookies и секреты.
- Паттерн вызова yt-dlp: `-f <качество>` + `--merge-output-format mp4` +
  `--no-overwrites` (`-w`); аудио-режим — `--extract-audio --audio-format mp3`;
  `--proxy <url>` добавляется ТОЛЬКО при proxy-маршруте; direct идёт без флага
  (системный DNS уже через byedns DNAT, если zapret поднят). `--no-check-certificates`
  и `--remote-components ejs:github` убраны (флаг валиден, но не нужен YouTube/Twitch и
  добавляет точку отказа на каждый запуск).
- Ретраи: 3 попытки на URL с экспоненциальным бэкоффом (2s, 4s, 8s) внутри ОДНОГО
  маршрута; после полного провала URL — stale-маршрут + следующий живой кандидат
  (direct — последний шанс, не stale'ится навсегда), в логе видно «маршрут x → y».
  Провал всех кандидатов: «все маршруты исчерпаны», UI не зависает.
- Маршруты (не «детект прокси», а зонд): кандидаты собираются — прокси из поля (scheme
  как ввёл) → сохранённый из `~/.vibe-downloader.json` → env `http_proxy`/`https_proxy`/
  `all_proxy` (case-insensitive) → Hiddify `socks5h://127.0.0.1:12334` (если порт открыт) →
  zapret tpws `socks5h://127.0.0.1:1080` (порт открыт; easyzapret — только read-only
  наличие `~/apps/easyzapret`) → системный → `direct` (всегда в конце). Дешёвая TCP-проба
  (443 до youtube.com/twitch.tv для direct, порт кандидата для proxy) → авторитетный
  yt-dlp dry-run (`--print title`, c `--proxy` для proxy, 25с) первого живого. Детектированные
  SOCKS → `socks5h://` (DNS через прокси); введённый/сохранённый прокси не переписывается.
  Зонд: daemon при старте («Проверяю маршрут…» → «Маршрут: <label>») + кнопка «Тест» =
  таблица всех кандидатов жив/мёртв в журнале + фон при смене маршрута. Результаты зонда
  (route_candidates/route_alive/route_stale) — только в памяти, не в файл настроек.
  Прямой маршрут — полноценный кандидат: при отвале VPN батч идёт напрямую, это и есть
  «zapret подхватился». Кнопка zapret перед правилами проверяет именно цель DNAT
  127.0.0.54:53 (byedns), а не 127.0.0.1:53 (системный stub): проверка не того адреса
  давала ложное «zapret не запущен» при живом byedns. Если 54:53 закрыт, но easyzapret
  найден или прямой маршрут жив — правила не ставятся (не ломаем рабочий DNS), с внятным
  сообщением вместо тихого sudo.
- Маппинг качества живёт в `_QUALITY_MAP` в `downloader.py` (например `1080p` →
  `bestvideo[height<=1080]+bestaudio`); держи его в sync с
  `.gigacode/rules/downloader-logic.md`.
