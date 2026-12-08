#!/usr/bin/env python3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import subprocess
import threading
import re
import os
import json
import time
import socket
import glob
import shutil

# ── Nord theme palette ─────────────────────────────────────────────
NORD = {
    "bg":            "#2E3440",
    "surface":       "#3B4252",
    "surfaceLight":  "#434C5E",
    "overlay":       "#4C566A",
    "text":          "#ECEFF4",
    "textMuted":     "#D8DEE9",
    "blue":          "#88C0D0",
    "green":         "#A3BE8C",
    "orange":        "#D08770",
    "red":           "#BF616A",
    "yellow":        "#EBCB8B",
    "cyan":          "#8FBCBB",
    # Log tags (hardcoded to avoid circular reference)
    "logSuccess":    "#A3BE8C",
    "logError":      "#BF616A",
    "logWarning":    "#EBCB8B",
    "logInfo":       "#8FBCBB",
}

class VideoDownloaderApp:
    # yt-dlp quality mapping per .gigacode/rules/downloader-logic.md
    _QUALITY_MAP = {
        "best":    "bestvideo+bestaudio",
        "1080p":   "bestvideo[height<=1080]+bestaudio",
        "720p":    "bestvideo[height<=720]+bestaudio",
        "480p":    "bestvideo[height<=480]+bestaudio",
        "360p":    "bestvideo[height<=360]+bestaudio",
    }

    def __init__(self, root):
        self.root = root
        self.root.title("Vibe Downloader")
        self.root.geometry("720x580")
        self.root.resizable(True, True)
        self.root.configure(bg=NORD["bg"])

        # --- Переменные ---
        self.folder_path = tk.StringVar()
        self.quality_var = tk.StringVar(value="best")
        self.audio_only_var = tk.BooleanVar(value=False)
        self.proxy_var = tk.StringVar(value="")  # прокси для обхода блокировки
        self.is_downloading = False
        self.download_thread = None
        self.cancel_event = threading.Event()
        self.progress_value = tk.DoubleVar(value=0)
        self.status_text = tk.StringVar(value="Готов к загрузке")
        self.current_process = None  # текущий subprocess

        self._load_settings()
        self._setup_styles()
        self.setup_ui()
        self._check_dependencies()

    def _settings_path(self):
        return os.path.join(os.path.expanduser("~"), ".vibe-downloader.json")

    def _load_settings(self):
        sp = self._settings_path()
        if os.path.exists(sp):
            try:
                with open(sp) as f:
                    s = json.load(f)
                if s.get("default_folder"):
                    self.folder_path.set(s["default_folder"])
                if s.get("proxy"):
                    self.proxy_var.set(s["proxy"])
            except Exception:
                pass

        # Если прокси не сохранён — пробуем системные переменные окружения
        if not self.proxy_var.get():
            for var in ("https_proxy", "http_proxy", "all_proxy"):
                val = os.environ.get(var) or os.environ.get(var.upper())
                if val:
                    self.proxy_var.set(val)
                    break

        # Если всё ещё пусто — пробуем Hiddify (127.0.0.1:12334)
        if not self.proxy_var.get():
            for port in (12334,):
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(1)
                    s.connect(("127.0.0.1", port))
                    s.close()
                    self.proxy_var.set(f"socks5://127.0.0.1:{port}")
                    break
                except Exception:
                    pass

        # Если всё ещё пусто — пробуем системные настройки ОС
        if not self.proxy_var.get():
            self.proxy_var.set(self._detect_windows_proxy())

        if not self.proxy_var.get():
            self.proxy_var.set(self._detect_linux_proxy())

    def _detect_windows_proxy(self):
        """Пытается прочитать прокси из системных настроек Windows (Internet Settings)."""
        if os.name != "nt":
            return ""
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
            )
            proxy_enable, _ = winreg.QueryValueEx(key, "ProxyEnable")
            if proxy_enable:
                proxy_server, _ = winreg.QueryValueEx(key, "ProxyServer")
                if proxy_server:
                    winreg.CloseKey(key)
                    return proxy_server
            winreg.CloseKey(key)
        except Exception:
            pass
        return ""

    def _detect_linux_proxy(self):
        """Пытается прочитать прокси из системных настроек Linux (GSettings / NetworkManager)."""
        if os.name == "nt":
            return ""
        # GSettings (GNOME)
        try:
            result = subprocess.run(
                ["gsettings", "get", "org.gnome.system.proxy", "mode"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode != 0 or "disabled" in result.stdout.strip():
                return ""
            # HTTP proxy
            result = subprocess.run(
                ["gsettings", "get", "org.gnome.system.proxy.http", "host"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0 and result.stdout.strip() != "''":
                host = result.stdout.strip().strip("'\"")
                port_result = subprocess.run(
                    ["gsettings", "get", "org.gnome.system.proxy.http", "port"],
                    capture_output=True, text=True, timeout=5
                )
                port = port_result.stdout.strip() if port_result.returncode == 0 else "8080"
                return f"http://{host}:{port}"
        except Exception:
            pass
        # NetworkManager
        try:
            result = subprocess.run(
                ["nmcli", "dev", "show"],
                capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.splitlines():
                if "HTTP_PROXY" in line:
                    parts = line.split()
                    for i, p in enumerate(parts):
                        if p == "HTTP_PROXY" and i + 1 < len(parts):
                            return parts[i + 1]
        except Exception:
            pass
        return ""

    def _save_settings(self):
        sp = self._settings_path()
        try:
            with open(sp, "w") as f:
                json.dump({
                    "default_folder": self.folder_path.get(),
                    "proxy": self.proxy_var.get(),
                }, f)
        except Exception:
            pass

    def _check_dependencies(self):
        """Проверка доступности yt-dlp и ffmpeg при старте."""
        missing = []
        for dep in ("yt-dlp", "ffmpeg"):
            if not shutil.which(dep):
                missing.append(dep)
        if missing:
            self.root.after(0, lambda: self._log_raw(
                f"  ⚠️  Не найдены: {', '.join(missing)}. "
                f"Установите их, иначе загрузка не будет работать."
            ))

    def _firefox_cookies_exist(self):
        """Проверяет наличие cookies.sqlite в профиле Firefox."""
        import sqlite3
        home = os.path.expanduser("~")
        patterns = [
            os.path.join(home, ".config", "mozilla", "firefox", "*", "cookies.sqlite"),
            os.path.join(home, ".mozilla", "firefox", "*", "cookies.sqlite"),
        ]
        for pat in patterns:
            for path in glob.glob(pat):
                if os.path.exists(path):
                    try:
                        conn = sqlite3.connect(path)
                        conn.execute("SELECT name FROM sqlite_master WHERE name='moz_cookies'")
                        conn.close()
                        return True
                    except Exception:
                        continue
        return False

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TProgressbar", background=NORD["blue"],
                        troughcolor=NORD["surfaceLight"], thickness=8)
        style.configure("TCombobox", fieldbackground=NORD["surface"],
                        foreground=NORD["text"], background=NORD["surface"],
                        arrowcolor=NORD["textMuted"])
        style.map("TCombobox", fieldbackground=[("readonly", NORD["surface"])],
                  foreground=[("readonly", NORD["text"])])

    # ── helpers ──────────────────────────────────────────────────────
    def _nord_label(self, parent, text, font=("Segoe UI", 10, "bold"), fg=None, bg=None):
        fg = fg or NORD["text"]
        bg = bg or NORD["bg"]
        return tk.Label(parent, text=text, font=font, fg=fg, bg=bg, anchor="w")

    def _nord_entry(self, parent, textvariable=None, width=40):
        e = tk.Entry(parent, textvariable=textvariable, width=width,
                     font=("Segoe UI", 10), bg=NORD["surface"], fg=NORD["text"],
                     insertbackground=NORD["text"], relief="flat",
                     highlightthickness=1, highlightbackground=NORD["overlay"])
        return e

    def _nord_button(self, parent, text, command, bg_color=NORD["blue"], hover=NORD["cyan"], font=("Segoe UI", 11, "bold")):
        btn = tk.Button(parent, text=text, font=font, fg="white", bg=bg_color,
                        activebackground=hover, activeforeground="white",
                        relief="flat", cursor="hand2", padx=18, pady=8,
                        command=command)
        # hover effect
        btn.bind("<Enter>", lambda e: btn.config(bg=hover))
        btn.bind("<Leave>", lambda e: btn.config(bg=bg_color))
        return btn

    def _set_progress(self, value):
        if self.progress_value.get() == value:
            return
        self.root.after(0, lambda v=value: self.progress_value.set(v))

    def _set_status(self, message):
        self.root.after(0, lambda m=message: self.status_text.set(m))

    # ── UI builder ───────────────────────────────────────────────────
    def setup_ui(self):
        padding = 16

        # ── Header ──
        header = tk.Frame(self.root, bg=NORD["surface"], height=56)
        header.pack(fill="x")
        header.pack_propagate(False)
        self._nord_label(header, "⬇  Vibe Downloader", font=("Segoe UI", 16, "bold"), bg=NORD["surface"]).pack(side=tk.LEFT, padx=padding, pady=12)

        # ── Main container ──
        main = tk.Frame(self.root, bg=NORD["bg"])
        main.pack(fill="both", expand=True, padx=padding, pady=padding)

        # ── 1. URLs ──
        urls_frame = tk.Frame(main, bg=NORD["bg"])
        urls_frame.pack(fill="x", pady=(0, 10))
        self._nord_label(urls_frame, "Ссылки на видео (каждая с новой строки):").pack(anchor="w")
        self.urls_text = tk.Text(urls_frame, height=5, font=("Consolas", 10),
                                 bg=NORD["surface"], fg=NORD["text"], insertbackground=NORD["text"],
                                 relief="flat", wrap="word")
        self.urls_text.pack(fill="x", pady=(4, 0))

        # ── 2. Folder ──
        folder_frame = tk.Frame(main, bg=NORD["bg"])
        folder_frame.pack(fill="x", pady=(0, 10))
        self._nord_label(folder_frame, "Папка сохранения:").pack(anchor="w")
        folder_row = tk.Frame(folder_frame, bg=NORD["bg"])
        folder_row.pack(fill="x", pady=(4, 0))
        self._nord_entry(folder_row, self.folder_path, width=40).pack(side=tk.LEFT, fill="x", expand=True, padx=(0, 6))
        self._nord_button(folder_row, "Обзор …", self.choose_folder, bg_color=NORD["overlay"], font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(0, 4))
        self.btn_default_folder = self._nord_button(folder_row, "★ Дефолт", self.set_default_folder, bg_color=NORD["yellow"], font=("Segoe UI", 10))
        self.btn_default_folder.pack(side=tk.LEFT, padx=(0, 0))

        # ── 3. Settings row ──
        settings_frame = tk.Frame(main, bg=NORD["bg"])
        settings_frame.pack(fill="x", pady=(0, 10))
        self._nord_label(settings_frame, "Качество:").pack(side=tk.LEFT)
        quality_menu = ttk.Combobox(settings_frame, textvariable=self.quality_var, state="readonly",
                                    width=14, font=("Segoe UI", 10),
                                    values=("best", "1080p", "720p", "480p", "360p"))
        quality_menu.pack(side=tk.LEFT, padx=(8, 20))
        self._nord_checkbutton(settings_frame, "Только аудио (MP3)", self.audio_only_var).pack(side=tk.LEFT)

        # ── 3b. Proxy ──
        proxy_frame = tk.Frame(main, bg=NORD["bg"])
        proxy_frame.pack(fill="x", pady=(0, 10))
        self._nord_label(proxy_frame, "Прокси (обход блокировки):").pack(anchor="w")
        proxy_row = tk.Frame(proxy_frame, bg=NORD["bg"])
        proxy_row.pack(fill="x", pady=(4, 0))
        self._nord_entry(proxy_row, self.proxy_var, width=55).pack(side=tk.LEFT, fill="x", expand=True, padx=(0, 6))
        self.btn_test_proxy = self._nord_button(proxy_row, "Тест", self.test_proxy, bg_color=NORD["cyan"], font=("Segoe UI", 10))
        self.btn_test_proxy.pack(side=tk.LEFT)
        self.btn_setup_zapret = self._nord_button(proxy_frame, "Настроить zapret", self.setup_zapret_dns,
                                                   bg_color=NORD["cyan"], font=("Segoe UI", 10))
        self.btn_setup_zapret.pack(anchor="w", pady=(6, 0))

        # ── 4. Progress ──
        progress_frame = tk.Frame(main, bg=NORD["bg"])
        progress_frame.pack(fill="x", pady=(0, 10))
        self.status_label = self._nord_label(progress_frame, "Готов к загрузке  0%", font=("Segoe UI", 10))
        self.status_label.pack(anchor="w")
        self.progress_bar = ttk.Progressbar(progress_frame, variable=self.progress_value,
                                            maximum=100, mode="determinate")
        self.progress_bar.pack(fill="x", pady=(4, 0))
        # привязка: при изменении прогресса обновляем статус
        self.progress_value.trace_add("write", self._on_progress_change)

        # ── 5. Buttons row ──
        btn_row = tk.Frame(main, bg=NORD["bg"])
        btn_row.pack(pady=(0, 10))
        self.btn_download = self._nord_button(btn_row, "▶  Скачать", self.start_download, bg_color=NORD["green"])
        self.btn_download.pack(side=tk.LEFT, padx=(0, 8))
        self.btn_cancel = self._nord_button(btn_row, "✕  Отменить", self.cancel_download, bg_color=NORD["red"], hover=NORD["orange"])
        self.btn_cancel.pack(side=tk.LEFT)
        self.btn_cancel.config(state=tk.DISABLED)

        # ── 6. Log ──
        log_frame = tk.Frame(main, bg=NORD["surface"])
        log_frame.pack(fill="both", expand=True)
        self._nord_label(log_frame, "Журнал процесса:", bg=NORD["surface"]).pack(anchor="w", padx=8, pady=(8, 0))
        self.log_text = tk.Text(log_frame, height=8, font=("Consolas", 9),
                                state="disabled", bg=NORD["surface"], fg=NORD["textMuted"],
                                relief="flat", padx=8, pady=4)
        scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.pack(side=tk.LEFT, fill="both", expand=True, padx=(0, 0))
        scrollbar.pack(side=tk.RIGHT, fill="y")

    def _nord_checkbutton(self, parent, text, variable):
        cb = tk.Checkbutton(parent, text=text, variable=variable,
                            bg=NORD["bg"], fg=NORD["text"], selectcolor=NORD["surface"],
                            font=("Segoe UI", 10), cursor="hand2")
        return cb

    def choose_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.folder_path.set(folder)
            self._save_settings()

    def set_default_folder(self):
        folder = self.folder_path.get()
        if not folder:
            messagebox.showwarning("Внимание", "Сначала выберите папку!")
            return
        self._save_settings()
        messagebox.showinfo("Готово", f"Папка сохранена как дефолтная:\n{folder}")

    def cancel_download(self):
        if not self.is_downloading:
            return
        self.cancel_event.set()
        # Graceful cancel: только флаг, без terminate()
        # yt-dlp завершит текущий URL и остановится на следующем цикле;
        # сброс кнопок/статуса происходит в finally метода download_process
        self._log_raw("  ⛔ Загрузка отменена пользователем...")
        self.btn_cancel.config(state=tk.DISABLED)

    def test_proxy(self):
        proxy = self.proxy_var.get().strip()
        if not proxy:
            messagebox.showwarning("Внимание", "Сначала введите адрес прокси!")
            return
        self._log_raw(f"\n🔍 Тест прокси: {proxy}")
        import socket
        try:
            # Проверяем TCP-соединение
            host_port = proxy.split("://")[-1]
            host, port = host_port.rsplit(":", 1) if ":" in host_port else (host_port, "1080")
            port = int(port)
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(5)
            s.connect((host, port))
            s.close()
            self._log_raw("  ✅ Прокси доступен (TCP соединение установлено)")
            # Проверяем выход в интернет
            if not shutil.which("curl"):
                self._log_raw("  ❌ curl не найден — установите curl для проверки прокси")
                return
            import subprocess
            result = subprocess.run(
                ["curl", "-x", proxy, "--connect-timeout", "5", "-o", "/dev/null", "-s", "-w", "%{http_code}", "https://www.youtube.com"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0 and result.stdout.strip():
                self._log_raw(f"  ✅ YouTube доступен (HTTP {result.stdout.strip()})")
            else:
                self._log_raw(f"  ⚠️  curl вернул: {result.stdout.strip() or 'нет ответа'}")
                if result.stderr.strip():
                    self._log_raw(f"  ⚠️  Ошибка: {result.stderr.strip()[:200]}")
        except subprocess.TimeoutExpired:
            self._log_raw("  ❌ Таймаут подключения к прокси")
        except Exception as e:
            self._log_raw(f"  ❌ Ошибка: {e}")

    def setup_zapret_dns(self):
        """Устанавливает iptables правила для перенаправления DNS на zapret (только Linux)."""
        if os.name == "nt":
            self._log_raw("  ⚠️  zapret DNS доступен только на Linux")
            messagebox.showwarning("Внимание", "zapret DNS работает только на Linux")
            return
        import subprocess
        udp_rule = ["sudo", "iptables", "-t", "nat", "-A", "OUTPUT", "-p", "udp", "--dport", "53",
                     "!", "-d", "127.0.0.54", "-j", "DNAT", "--to-destination", "127.0.0.54:53"]
        tcp_rule = ["sudo", "iptables", "-t", "nat", "-A", "OUTPUT", "-p", "tcp", "--dport", "53",
                     "!", "-d", "127.0.0.54", "-j", "DNAT", "--to-destination", "127.0.0.54:53"]
        try:
            for rule in (udp_rule, tcp_rule):
                result = subprocess.run(rule, capture_output=True, text=True, timeout=10)
                if result.returncode != 0:
                    self._log_raw(f"  ❌ Ошибка iptables: {result.stderr.strip()}")
                    messagebox.showerror("Ошибка", f"Не удалось установить правила:\n{result.stderr.strip()}")
                    return
            self._log_raw("  ✅ iptables правила для zapret установлены")
            messagebox.showinfo("Готово", "DNS-трафик перенаправлен на zapret.\n"
                                "yt-dlp будет использовать системный DNS.\n\n"
                                "Правила будут удалены при закрытии приложения.")
        except subprocess.TimeoutExpired:
            self._log_raw("  ❌ Таймаут iptables")
            messagebox.showerror("Ошибка", "Таймаут команды iptables")
        except Exception as e:
            self._log_raw(f"  ❌ Ошибка: {e}")
            messagebox.showerror("Ошибка", str(e))

    def cleanup_zapret_dns(self):
        """Удаляет iptables правила zapret."""
        import subprocess
        udp_rule = ["sudo", "iptables", "-t", "nat", "-D", "OUTPUT", "-p", "udp", "--dport", "53",
                     "!", "-d", "127.0.0.54", "-j", "DNAT", "--to-destination", "127.0.0.54:53"]
        tcp_rule = ["sudo", "iptables", "-t", "nat", "-D", "OUTPUT", "-p", "tcp", "--dport", "53",
                     "!", "-d", "127.0.0.54", "-j", "DNAT", "--to-destination", "127.0.0.54:53"]
        for rule in (udp_rule, tcp_rule):
            try:
                subprocess.run(rule, capture_output=True, text=True, timeout=10)
            except Exception:
                pass  # ignore errors on cleanup

    def log(self, message, tag=None):
        """Запись в лог с опциональным тегом для цвета."""
        self.log_text.config(state="normal")
        start = self.log_text.index(tk.END)
        self.log_text.insert(tk.END, message + "\n")
        if tag:
            self.log_text.tag_config(tag, foreground=NORD[tag])
            end = self.log_text.index(tk.END + "-2c")
            self.log_text.tag_add(tag, start, end)
        self.log_text.see(tk.END) # Автоскролл вниз
        self.log_text.config(state="disabled")

    def log_success(self, message):
        self.log(message, "logSuccess")

    def log_error(self, message):
        self.log(message, "logError")

    def log_warning(self, message):
        self.log(message, "logWarning")

    def log_info(self, message):
        self.log(message, "logInfo")

    def start_download(self):
        if self.is_downloading or (self.download_thread and self.download_thread.is_alive()):
            return

        urls = self.urls_text.get("1.0", tk.END).strip().split('\n')
        urls = [url.strip() for url in urls if url.strip()] # Убираем пустые строки

        if not urls:
            messagebox.showerror("Ошибка", "Вставьте хотя бы одну ссылку!")
            return

        # Валидация URL — проверяем что это YouTube или Twitch
        valid_urls = []
        invalid_urls = []
        for url in urls:
            if re.match(r'^(https?://)?(www\.|m\.|music\.)?(youtube\.com|youtu\.be|twitch\.tv)(/.*)?$', url):
                valid_urls.append(url)
            else:
                invalid_urls.append(url)

        if invalid_urls:
            bad = "\n".join(f"  ❌ {u}" for u in invalid_urls)
            messagebox.showwarning(
                "Невалидные URL",
                f"Не распознаны как YouTube/Twitch:\n\n{bad}\n\nПродолжаю с валидными URL."
            )

        urls = valid_urls
        if not urls:
            messagebox.showerror("Ошибка", "Нет валидных YouTube/Twitch ссылок!")
            return

        if not self.folder_path.get():
            messagebox.showerror("Ошибка", "Выберите папку для сохранения!")
            return

        self.is_downloading = True
        self.cancel_event.clear()
        self.btn_download.config(state=tk.DISABLED, text="Скачивание...")
        self.btn_cancel.config(state=tk.NORMAL)
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", tk.END)
        self.log_text.config(state="disabled")
        self.log_info("--- Начало загрузки ---")

        # Запускаем в отдельном потоке, чтобы окно не зависало
        self.download_thread = threading.Thread(target=self.download_process, args=(urls,), daemon=True)
        self.download_thread.start()

    def download_process(self, urls):
        try:
            folder = self.folder_path.get()
            total = len(urls)

            for idx, url in enumerate(urls):
                if self.cancel_event.is_set():
                    break

                self._log_raw(f"\n▶ [{idx+1}/{total}] {url}")
                self._set_status(f"Обработка: {url[:60]}…")
                self._set_progress(0)

                # Формируем команду yt-dlp
                command = ["yt-dlp", "--newline", "--no-warnings",
                           "--socket-timeout", "120",
                           "--retries", "5",
                           "--fragment-retries", "5",
                           "--concurrent-fragments", "4",
                           "-w"]

                # Прокси (если задан)
                proxy = self.proxy_var.get().strip()
                if proxy:
                    command.extend(["--proxy", proxy])

                # Cookies из Firefox — yt-dlp сам прочитает (только если Firefox установлен и cookies есть)
                if shutil.which("firefox") or self._firefox_cookies_exist():
                    command.extend(["--cookies-from-browser", "firefox"])

                # Настройки качества
                if self.audio_only_var.get():
                    command.extend(["-x", "--audio-format", "mp3"])
                else:
                    quality = self.quality_var.get()
                    fmt = self._QUALITY_MAP.get(quality, "bestvideo+bestaudio")
                    command.extend(["-f", fmt, "--merge-output-format", "mp4"])

                # Путь сохранения
                command.extend(["-o", f"{folder}/%(title)s.%(ext)s", url])

                # Retry loop — если прокси оборвал соединение, перезапускаем
                max_retries = 3
                for attempt in range(max_retries):
                    if self.cancel_event.is_set():
                        break

                    try:
                        process = subprocess.Popen(
                            command,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT,
                            bufsize=1,
                            text=False
                        )
                        self.current_process = process

                        for raw_line in iter(process.stdout.readline, b""):
                            if self.cancel_event.is_set():
                                process.terminate()
                                break
                            try:
                                line = raw_line.decode("utf-8", errors="replace").strip()
                            except Exception:
                                continue

                            m = re.search(r'\[download\]\s+([\d.]+)%', line)
                            if m:
                                pct = float(m.group(1))
                                self.root.after(0, lambda p=pct: self._set_progress(p))
                                self.root.after(0, lambda s=f"  ⬇ {pct:.1f}%": self._log_raw(s))
                                continue

                            if "[ffmpeg]" in line or "[Merger]" in line:
                                self.root.after(0, lambda l=line: self._log_raw(f"  🔄 {l}"))
                                continue

                            if "has already been downloaded" in line:
                                self.root.after(0, lambda: self.progress_value.set(100.0))
                                self.root.after(0, lambda: self.log_success("  ✅ Уже скачано."))
                                continue

                            if line and not line.startswith(" "):
                                self.root.after(0, lambda l=line: self._log_raw(f"  {l}"))

                        process.wait()
                        self.current_process = None

                        if process.returncode == 0:
                            break  # Успех
                        elif attempt < max_retries - 1:
                            wait_time = 2 ** (attempt + 1)  # экспоненциальный: 2, 4, 8
                            self.root.after(0, lambda w=wait_time: self._log_raw(f"  ⏳ Перезапуск через {w}с (попытка {attempt+2}/{max_retries})..."))
                            time.sleep(wait_time)
                        else:
                            self.root.after(0, lambda rc=process.returncode: self._log_raw(f"  ❌ Ошибка yt-dlp (код {rc})."))

                    except Exception as e:
                        self.current_process = None
                        if attempt < max_retries - 1:
                            wait_time = 2 ** (attempt + 1)  # экспоненциальный: 2, 4, 8
                            self.root.after(0, lambda err=e, w=wait_time: self._log_raw(f"  ⏳ Перезапуск через {w}с (попытка {attempt+2}/{max_retries}): {err}"))
                            time.sleep(wait_time)
                        else:
                            self.root.after(0, lambda err=e: self._log_raw(f"  ❌ Системная ошибка: {err}"))

                # Прогресс по задачам
                task_percent = ((idx + 1) / total) * 100
                self._set_progress(task_percent)

            if not self.cancel_event.is_set():
                self._set_progress(100.0)
        finally:
            # Сброс состояния UI в любом случае — успех, ошибка или исключение в потоке
            self.current_process = None
            self.is_downloading = False
            self.download_thread = None
            all_done = not self.cancel_event.is_set()
            self._set_status("Готов к загрузке")
            self.root.after(0, lambda: self.log_success("\n--- Все задачи выполнены ---") if all_done else self.log_warning("\n--- Отменено ---"))
            self.root.after(0, lambda: self.btn_download.config(state=tk.NORMAL, text="▶  Скачать"))
            self.root.after(0, lambda: self.btn_cancel.config(state=tk.DISABLED))

    def _log_raw(self, message):
        """Безопасная запись в лог из любого потока (через root.after)."""
        self.log(message)

    def _on_progress_change(self, *_args):
        """Обновление статусного лейбла при изменении прогресс-бара."""
        if threading.current_thread() is not threading.main_thread():
            self.root.after(0, self._on_progress_change)
            return
        v = int(self.progress_value.get())
        current = self.status_text.get()
        # Если статус не "Готов" — значит идёт загрузка
        if current.startswith("Готов"):
            self.status_text.set(f"Готов к загрузке  {v}%")
        else:
            self.status_text.set(f"{current.split('  ')[0]}  {v}%")
        self.status_label.config(text=self.status_text.get())

if __name__ == "__main__":
    root = tk.Tk()
    app = VideoDownloaderApp(root)

    # Сохраняем настройки при закрытии
    root.protocol("WM_DELETE_WINDOW", lambda: (app.cleanup_zapret_dns(), app._save_settings(), root.destroy()))
    root.mainloop()
