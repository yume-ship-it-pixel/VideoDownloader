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

        # Прозондированные маршруты: direct — полноценный кандидат, а не «пусто».
        # Прокси-кандидаты детектируются (socks5:// детекта → socks5h://, DNS через прокси).
        self.route_candidates = []   # list[dict]: kind ∈ {"direct","proxy"}, url (для --proxy), label
        self.route_alive = {}        # route_key -> bool (только в памяти, не персистится)
        self.route_stale = set()     # route_key, помеченные мёртвыми после провала URL
        self.route_probe_done = False
        self.last_error_line = ""    # последняя строка yt-dlp — для диагностики
        self.zapret_dnat_target = "127.0.0.54:53"  # куда DNAT: byedns (определяется при установке)
        self.zapret_dnat_attempted = False

        self._load_settings()
        self._setup_styles()
        self.setup_ui()
        self._check_dependencies()
        self.startup_route_probe()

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

    # ── route probing: «zapret подхватился» = живой прямой маршрут без --proxy ──
    def _route_key(self, route):
        return f"{route['kind']}:{route['url'] or 'direct'}"

    def _normalize_detected_socks(self, url):
        """Для детектированных (не введённых вручную) SOCKS-кандидатов DNS резолвим через прокси."""
        if url and url.startswith("socks5://") and ("127.0.0.1" in url or "localhost" in url):
            return "socks5h://" + url[len("socks5://"):]
        return url

    def _easyzapret_dir(self):
        p = os.path.join(os.path.expanduser("~"), "apps", "easyzapret")
        return p if os.path.isdir(p) else None

    def _tcp_probe(self, host, port, timeout=3):
        try:
            s = socket.create_connection((host, port), timeout=timeout)
            s.close()
            return True
        except Exception:
            return False

    def _proxy_probe_curl(self, url):
        """Быстрая проверка прокси через curl (если curl есть). None — curl отсутствует."""
        if not shutil.which("curl"):
            return None
        try:
            r = subprocess.run(
                ["curl", "-x", url, "--connect-timeout", "3", "-o", "/dev/null", "-s", "-w", "%{http_code}", "https://www.youtube.com"],
                capture_output=True, text=True, timeout=10,
            )
            return bool(r.returncode == 0 and r.stdout.strip())
        except Exception:
            return False

    def _clean_env(self):
        """Окружение yt-dlp/curl без унаследованных прокси-переменных:
        маршрут управляется явно (--proxy или его отсутствие), env не должен перетягивать мёртвый VPN."""
        env = dict(os.environ)
        for var in ("http_proxy", "https_proxy", "all_proxy",
                    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
            env.pop(var, None)
        return env

    def _yt_dlp_probe(self, route):
        """Авторитетная проба маршрута сухим прогоном yt-dlp (ловит DPI-RST, чего connect() не видит)."""
        test_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        cmd = ["yt-dlp", "--no-warnings", "--socket-timeout", "15", "--print", "title"]
        if route["kind"] == "proxy" and route["url"]:
            cmd += ["--proxy", route["url"]]
        else:
            cmd += ["--proxy", ""]  # direct: не наследовать env-прокси
        cmd += [test_url]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=25, env=self._clean_env())
            return r.returncode == 0 and r.stdout.strip()
        except Exception:
            return False

    def _build_route_candidates(self):
        candidates = []
        seen = set()

        def add(kind, url, label):
            key = f"{kind}:{url or 'direct'}"
            if key in seen:
                return
            seen.add(key)
            candidates.append({"kind": kind, "url": url, "label": label})

        # 1. поле пользователя — как ввёл, так и уходит (не переписываем scheme)
        user_proxy = self.proxy_var.get().strip()
        if user_proxy:
            add("proxy", user_proxy, f"прокси из поля: {user_proxy}")

        # 2. сохранённый прокси из ~/.vibe-downloader.json (секрет-adjacent, только в память)
        try:
            sp = self._settings_path()
            if os.path.exists(sp):
                with open(sp) as f:
                    saved = json.load(f).get("proxy", "").strip()
                if saved and saved != user_proxy:
                    add("proxy", saved, f"сохранённый прокси: {saved}")
        except Exception:
            pass

        # 3. env-переменные (без учёта регистра)
        for var in ("https_proxy", "http_proxy", "all_proxy"):
            val = os.environ.get(var) or os.environ.get(var.upper())
            if val and val.strip():
                add("proxy", val.strip(), f"env {var}: {val.strip()}")
                break

        # 4. Hiddify SOCKS5 127.0.0.1:12334 (если порт открыт)
        if self._tcp_probe("127.0.0.1", 12334):
            add("proxy", self._normalize_detected_socks("socks5://127.0.0.1:12334"), "hiddify socks5 127.0.0.1:12334")

        # 5. zapret tpws 127.0.0.1:1080 (если порт открыт); easyzapret — только read-only признак схемы
        easy = self._easyzapret_dir()
        if self._tcp_probe("127.0.0.1", 1080):
            label = "zapret tpws 127.0.0.1:1080" if easy else "локальный прокси 127.0.0.1:1080"
            add("proxy", self._normalize_detected_socks("socks5://127.0.0.1:1080"), label)
        elif easy:
            self._log_raw(f"  ℹ️  easyzapret найден ({easy}), но порт 1080 не слушает")

        # 6. системный прокси (Windows/Linux — существующие детекты)
        sys_proxy = self._detect_windows_proxy() or self._detect_linux_proxy()
        if sys_proxy and sys_proxy.strip():
            add("proxy", sys_proxy.strip(), f"системный: {sys_proxy.strip()}")

        # 7. прямое соединение — всегда кандидат в конце (это и есть «zapret подхватился»)
        add("direct", None, "прямое соединение")
        return candidates

    def _ensure_candidates(self):
        if not self.route_candidates:
            self.route_candidates = self._build_route_candidates()

    def _active_route(self):
        self._ensure_candidates()
        for route in self.route_candidates:
            if self._route_key(route) in self.route_stale:
                continue
            if self.route_alive.get(self._route_key(route), True):
                return route
        # все прокси мертвы — последний шанс: прямое соединение всегда выбираемо
        for route in self.route_candidates:
            if route["kind"] == "direct":
                self.route_stale.discard(self._route_key(route))
                return route
        return {"kind": "direct", "url": None, "label": "прямое соединение"}

    def _parse_proxy_host_port(self, url):
        """host, port из proxy-url (scheme://host:port). None при разборе."""
        if not url:
            return None, None
        host_port = url.split("://", 1)[1] if "://" in url else url
        if ":" in host_port:
            host, port_s = host_port.rsplit(":", 1)
            try:
                port = int(port_s)
            except Exception:
                port = None
            return host or None, port
        return host_port or None, None

    def _dns_build_query(self, name):
        import struct
        tid = b"\x12\x34"
        flags = b"\x01\x00"  # RD
        qd = b"\x00\x01"; an = ns = ar = b"\x00\x00"
        qname = b"".join(len(l).to_bytes(1, "big") + l.encode() for l in name.split(".")) + b"\x00"
        return tid + flags + qd + an + ns + ar + qname + b"\x00\x01" + b"\x00\x01"  # A / IN

    def _dns_parse_ips(self, data):
        import struct
        ips = []
        try:
            if len(data) < 12:
                return ips
            ancount = struct.unpack(">H", data[6:8])[0]
            p = 12
            while p < len(data):
                b = data[p]
                if b == 0:
                    p += 1
                    break
                if b & 0xC0 == 0xC0:
                    p += 2
                    break
                p += 1 + b
            p += 4  # type + class вопроса
            for _ in range(ancount):
                if p + 10 > len(data):
                    break
                atype = struct.unpack(">H", data[p:p+2])[0]
                p += 8   # type, class, ttl
                rdlen = struct.unpack(">H", data[p:p+2])[0]
                p += 2
                if atype == 1 and rdlen == 4 and p + rdlen <= len(data):
                    ips.append(".".join(str(b) for b in data[p:p+rdlen]))
                p += rdlen
        except Exception:
            pass
        return ips

    def _dns_query(self, server, port, name="youtube.com", timeout=2):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(timeout)
            s.sendto(self._dns_build_query(name), (server, port))
            data, _ = s.recvfrom(512)
            return self._dns_parse_ips(data)
        except Exception:
            return []

    def _system_dns_ok(self):
        try:
            socket.getaddrinfo("www.youtube.com", 443, socket.AF_INET)
            return True
        except Exception:
            return False

    def _find_working_dns(self):
        """Первый DNS-сервер, реально отвечающий A-записью: byedns 54:53/53:53 → публичные."""
        for host, port in (("127.0.0.54", 53), ("127.0.0.53", 53),
                           ("8.8.8.8", 53), ("1.1.1.1", 53),
                           ("77.88.8.8", 53), ("94.140.14.14", 53)):
            try:
                if self._dns_query(host, port):
                    return host, port
            except Exception:
                continue
        return None

    def _detect_byedns_target(self):
        """Адрес:порт, где реально слушает byedns (zapret DNS). 127.0.0.54:53 → 127.0.0.53:53."""
        for host, port in (("127.0.0.54", 53), ("127.0.0.53", 53)):
            try:
                s = socket.create_connection((host, port), timeout=2)
                s.close()
                return host, port
            except Exception:
                pass
        return None

    def _sudo_no_password(self):
        try:
            return subprocess.run(["sudo", "-n", "true"], capture_output=True, text=True, timeout=5).returncode == 0
        except Exception:
            return False

    def _install_dns_dnat(self, target):
        """Ставит DNAT DNS на target (host:port). Возвращает True при успехе."""
        host, port_s = (target if isinstance(target, tuple) else (target.split(":")))
        port = int(port_s) if port_s else 53
        if f"{host}:{port}" != getattr(self, "zapret_dnat_target", "127.0.0.54:53"):
            self.zapret_dnat_target = f"{host}:{port}"
        import subprocess
        rule_udp = ["sudo", "iptables", "-t", "nat", "-A", "OUTPUT", "-p", "udp", "--dport", "53",
                    "!", "-d", host, "-j", "DNAT", "--to-destination", f"{host}:{port}"]
        rule_tcp = ["sudo", "iptables", "-t", "nat", "-A", "OUTPUT", "-p", "tcp", "--dport", "53",
                    "!", "-d", host, "-j", "DNAT", "--to-destination", f"{host}:{port}"]
        try:
            ok = True
            for rule in (rule_udp, rule_tcp):
                r = subprocess.run(rule, capture_output=True, text=True, timeout=10)
                if r.returncode != 0:
                    ok = False
                    self._log_raw(f"  ❌ Ошибка iptables: {r.stderr.strip()}")
            if ok:
                self._log_raw(f"  ✅ DNS перенаправлен на byedns {host}:{port}")
            return ok
        except Exception:
            return False

    def _maybe_auto_dns_dnat(self):
        """Если системный DNS мёртв, byedns жив и sudo без пароля — чинит DNS сам (не ждём кнопку)."""
        self.zapret_dnat_attempted = True
        if self._system_dns_ok():
            return True
        target = self._detect_byedns_target()
        if not target:
            return False
        if not self._sudo_no_password():
            return False
        return self._install_dns_dnat(target)

    def _direct_route_ok(self):
        """Прямой маршрут жив: системный DNS отвечает ИЛИ найден рабочий DNS (byedns) —
        и TCP 443 до youtube/twitch по разрешаемым адресам. Пытается починить DNS DNAT'ом,
        если byedns жив и sudo без пароля."""
        ips = []
        if self._system_dns_ok() and not getattr(self, "zapret_dnat_attempted", False):
            try:
                ips = [info[4][0] for info in socket.getaddrinfo("www.youtube.com", 443, socket.AF_INET)]
            except Exception:
                ips = []
        else:
            self._maybe_auto_dns_dnat()
            try:
                working = self._find_working_dns()
                if working:
                    for name in ("www.youtube.com", "youtube.com", "twitch.tv"):
                        ips += self._dns_query(working[0], working[1], name)[:2]
            except Exception:
                pass
        ips = ips[:4]
        if not ips:
            return False
        for ip in ips:
            if self._tcp_probe(ip, 443, 3):
                return True
        return self._tcp_probe("www.youtube.com", 443, 3) or self._tcp_probe("twitch.tv", 443, 3)

    def _cheap_probe_routes(self):
        """Быстрая TCP-проба всех кандидатов + HTTP-проверка curl, когда порт открыт.
        Порт закрыт → кандидат мёртв до первого URL (окно «кликнули сразу после старта»).
        Порт открыт, но прокси не проводит трафик (curl -x отказался/таймаут) → тоже мёртв,
        если curl есть; без curl TCP-ок считается живым, решает dry-run."""
        self._ensure_candidates()
        for route in self.route_candidates:
            key = self._route_key(route)
            if route["kind"] == "direct":
                self.route_alive[key] = self._direct_route_ok()
            else:
                host, port = self._parse_proxy_host_port(route["url"])
                if not (host and port):
                    self.route_alive[key] = False
                    continue
                if not self._tcp_probe(host, port, 2):
                    self.route_alive[key] = False
                    continue
                curl_ok = self._proxy_probe_curl(route["url"])
                self.route_alive[key] = curl_ok is not False  # None (curl нет) → TCP-ок жив до dry-run
        return self.route_alive

    def _probe_all_routes(self, log_table=False):
        """Дешёвая TCP-проба всех кандидатов + авторитетный yt-dlp dry-run первого живого."""
        self._cheap_probe_routes()
        if log_table:
            self._log_raw("\n🔍 Проверка маршрутов:")
        alive = {}
        for route in self.route_candidates:
            key = self._route_key(route)
            if route["kind"] == "direct":
                ok = self._direct_route_ok()
            else:
                host, port = "127.0.0.1", 1080
                url = route["url"] or ""
                host_port = url.split("://", 1)[1] if "://" in url else url
                if ":" in host_port:
                    host, port_s = host_port.rsplit(":", 1)
                    try:
                        port = int(port_s)
                    except Exception:
                        port = 1080
                else:
                    host = host_port
                ok = self._tcp_probe(host or "127.0.0.1", port, 3)
                if ok:
                    curl_ok = self._proxy_probe_curl(route["url"])
                    if curl_ok is False:
                        ok = False
            alive[key] = bool(ok)
            if log_table:
                self._log_raw(f"  {'✅' if ok else '❌'} {route['label']}", "logSuccess" if ok else "logWarning")
        self.route_alive = alive

        winner = self._active_route()
        if winner:
            if not self._yt_dlp_probe(winner):
                self.route_alive[self._route_key(winner)] = False
                if log_table:
                    self._log_raw(f"  ⚠️  маршрут {winner['label']}: TCP ок, yt-dlp fail", "logWarning")
            elif log_table:
                self._log_raw(f"  🏆 рабочий маршрут: {winner['label']}", "logSuccess")
        self.route_probe_done = True

    def startup_route_probe(self):
        """Зонд маршрутов при старте (daemon-поток, UI не блокирует). cancel_event не ждёт."""
        def run():
            self._probe_all_routes(log_table=False)
            winner = self._active_route()
            label = winner["label"] if winner else "нет рабочего маршрута"
            hint = ""
            dw = winner["kind"] == "direct" and not self.route_alive.get("direct:direct", True)
            if dw and self._detect_byedns_target():
                hint = " — DNS не отвечает, нажмите «Настроить zapret»"
            elif dw:
                hint = " — нет интернета/DNS"
            self._set_status(f"Маршрут: {label}{hint}")

        threading.Thread(target=run, daemon=True).start()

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
        self._probe_all_routes(log_table=True)
        winner = self._active_route()
        label = winner["label"] if winner else "нет рабочего маршрута"
        messagebox.showinfo("Маршруты", f"Рабочий маршрут: {label}\n\nПолная таблица — в журнале процесса.")

    def setup_zapret_dns(self):
        """Ставит DNAT DNS на byedns (только Linux). Сам находит живой byedns (54:53/53:53),
        при живом byedns и sudo без пароля ставит правила автоматически; иначе внятно пишет,
        что делать. Если системный DNS жив — редирект не нужен, не ломаем рабочий DNS."""
        if os.name == "nt":
            self._log_raw("  ⚠️  zapret DNS доступен только на Linux")
            messagebox.showwarning("Внимание", "zapret DNS работает только на Linux")
            return
        import subprocess
        target = self._detect_byedns_target()
        if not target and self._system_dns_ok():
            self._log_raw("  ℹ️  системный DNS отвечает — zapret DNS-редирект не нужен")
            messagebox.showinfo("zapret", "Системный DNS сейчас отвечает.\n"
                                "Редирект DNS не нужен — обход уже работает напрямую.")
            return
        if not target:
            self._log_raw("  ❌ byedns не найден (127.0.0.54:53 / 127.0.0.53:53 не слушают)")
            messagebox.showwarning("Внимание", "byedns (zapret DNS) не найден: 127.0.0.54:53 и "
                                    "127.0.0.53:53 не слушают.\nЗапустите zapret/easyzapret "
                                    "(с byedns) и нажмите «Тест» ещё раз.")
            return
        host, port = target
        if self._sudo_no_password():
            if self._install_dns_dnat(target):
                self._log_raw("  ✅ DNS перенаправлен на byedns автоматически (sudo без пароля)")
                self._set_status("Маршрут: прямое соединение (DNS через zapret)")
                threading.Thread(target=self._probe_all_routes, kwargs={"log_table": False}, daemon=True).start()
                return
        self._log_raw(f"  ⚠️  byedns найден на {host}:{port}, но нужен sudo для iptables")
        messagebox.showwarning("Внимание", f"byedns найден на {host}:{port}, но для iptables нужен пароль sudo.\n"
                                "Нажмите ОК — спросит sudo (в терминале).")
        if not self._install_dns_dnat(target):
            messagebox.showerror("Ошибка", f"Не удалось поставить DNAT DNS на {host}:{port}:\n"
                                  "sudo не выполнен или iptables недоступен.")
            return
        self._set_status("Маршрут: прямое соединение (DNS через zapret)")
        threading.Thread(target=self._probe_all_routes, kwargs={"log_table": False}, daemon=True).start()

    def cleanup_zapret_dns(self):
        """Удаляет iptables правила zapret (цель — из последнего установленного DNAT)."""
        import subprocess
        target = getattr(self, "zapret_dnat_target", "127.0.0.54:53")
        host, port_s = target.split(":") if ":" in target else (target, "53")
        udp_rule = ["sudo", "iptables", "-t", "nat", "-D", "OUTPUT", "-p", "udp", "--dport", "53",
                     "!", "-d", host, "-j", "DNAT", "--to-destination", f"{host}:{port_s}"]
        tcp_rule = ["sudo", "iptables", "-t", "nat", "-D", "OUTPUT", "-p", "tcp", "--dport", "53",
                     "!", "-d", host, "-j", "DNAT", "--to-destination", f"{host}:{port_s}"]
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
            # Актуальная TCP-проба до первого URL (быстро): закрывает окно
            # «кликнули сразу после старта» — мёртвый прокси из поля не уйдёт в yt-dlp
            self._cheap_probe_routes()

            folder = self.folder_path.get()
            total = len(urls)

            for idx, url in enumerate(urls):
                if self.cancel_event.is_set():
                    break

                self._log_raw(f"\n▶ [{idx+1}/{total}] {url}")
                self._set_status(f"Обработка: {url[:60]}…")
                self._set_progress(0)

                # Кандидаты маршрутов для этого URL (stale пропускаются; direct — последний шанс)
                self._ensure_candidates()
                route_list = [r for r in self.route_candidates if self._route_key(r) not in self.route_stale]
                if not route_list:
                    direct = next((r for r in self.route_candidates if r["kind"] == "direct"), None)
                    route_list = [direct] if direct else []

                url_ok = False
                for route_idx, route in enumerate(route_list):
                    if self.cancel_event.is_set() or url_ok:
                        break

                    self._log_raw(f"  🧭 [{route_idx+1}/{len(route_list)}] маршрут: {route['label']}")
                    self._set_status(f"Маршрут: {route['label']}")

                    # LAST line of defense: don't Popen yt-dlp into a port that refuses right now
                    if route["kind"] == "proxy" and route["url"]:
                        ph, pp = self._parse_proxy_host_port(route["url"])
                        if not (ph and pp and self._tcp_probe(ph, pp, 2)):
                            self.route_alive[self._route_key(route)] = False
                            self._log_raw(f"  ⏭ маршрут {route['label']} мёртв (порт не отвечает) — пропускаю", "logWarning")
                            threading.Thread(target=self._probe_all_routes, kwargs={"log_table": False}, daemon=True).start()
                            continue

                    # Формируем команду yt-dlp для этого маршрута
                    command = ["yt-dlp", "--newline", "--no-warnings",
                               "--socket-timeout", "120",
                               "--retries", "5",
                               "--fragment-retries", "5",
                               "--concurrent-fragments", "4",
                               "-w"]
                    # --proxy только при proxy-маршруте; direct идёт с явным "--proxy ''" —
                    # yt-dlp иначе наследует env-переменные (http_proxy/https_proxy/all_proxy)
                    # от умершего VPN-клиента и льёт в мёртвый прокси мимо живого zapret
                    if route["kind"] == "proxy" and route["url"]:
                        command.extend(["--proxy", route["url"]])
                    else:
                        command.extend(["--proxy", ""])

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

                    # Retry loop — 3 попытки внутри одного маршрута, потом смена маршрута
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
                                text=False,
                                env=self._clean_env(),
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

                                if line:
                                    self.last_error_line = line  # последняя строка — для диагностики отката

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
                                url_ok = True  # Успех
                                break
                            elif attempt < max_retries - 1:
                                wait_time = 2 ** (attempt + 1)  # экспоненциальный: 2, 4, 8
                                self.root.after(0, lambda w=wait_time: self._log_raw(f"  ⏳ Перезапуск через {w}с (попытка {attempt+2}/{max_retries})..."))
                                time.sleep(wait_time)
                            else:
                                self.root.after(0, lambda rc=process.returncode, lbl=route["label"]: self._log_raw(f"  ❌ Ошибка yt-dlp (код {rc}) на маршруте {lbl}."))

                        except Exception as e:
                            self.current_process = None
                            if attempt < max_retries - 1:
                                wait_time = 2 ** (attempt + 1)  # экспоненциальный: 2, 4, 8
                                self.root.after(0, lambda err=e, w=wait_time: self._log_raw(f"  ⏳ Перезапуск через {w}с (попытка {attempt+2}/{max_retries}): {err}"))
                                time.sleep(wait_time)
                            else:
                                self.root.after(0, lambda err=e, lbl=route["label"]: self._log_raw(f"  ❌ Системная ошибка на маршруте {lbl}: {err}"))

                    if not url_ok and not self.cancel_event.is_set() and route_idx + 1 < len(route_list):
                        self.route_stale.add(self._route_key(route))
                        self._log_raw(f"  🔄 маршрут {route['label']} мёртв → {route_list[route_idx+1]['label']} (перепроверяю в фоне)", "logWarning")
                        threading.Thread(target=self._probe_all_routes, kwargs={"log_table": False}, daemon=True).start()

                if not url_ok and not self.cancel_event.is_set():
                    if route_list:
                        self.route_stale.add(self._route_key(route_list[-1]))
                    detail = f": {self.last_error_line.strip()[:200]}" if self.last_error_line else ""
                    self._log_raw(f"  ⛔ все маршруты исчерпаны, URL пропущен{detail}", "logError")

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

    def _log_raw(self, message, tag=None):
        """Безопасная запись в лог из любого потока (через root.after)."""
        if threading.current_thread() is not threading.main_thread():
            self.root.after(0, lambda m=message, t=tag: self._log_raw(m, t))
            return
        self.log(message, tag)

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
