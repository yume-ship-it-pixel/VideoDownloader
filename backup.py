import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import subprocess
import threading
import os
import json

class VideoDownloaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Vibe Downloader (YouTube & Twitch)")
        self.root.geometry("600x500")
        self.root.resizable(False, False)

        # --- Переменные ---
        self.folder_path = tk.StringVar()
        self.quality_var = tk.StringVar(value="best")
        self.audio_only_var = tk.BooleanVar(value=False)
        self.is_downloading = False

        self.setup_ui()

    def setup_ui(self):
        # 1. Поле для ссылок
        tk.Label(self.root, text="Ссылки на видео (каждая с новой строки):", font=("Arial", 10, "bold")).pack(anchor="w", padx=10, pady=(10, 2))
        self.urls_text = tk.Text(self.root, height=6, width=80)
        self.urls_text.pack(padx=10, pady=5)

        # 2. Выбор папки
        folder_frame = tk.Frame(self.root)
        folder_frame.pack(fill="x", padx=10, pady=5)
        tk.Entry(folder_frame, textvariable=self.folder_path, width=60).pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(folder_frame, text="Выбрать папку", command=self.choose_folder).pack(side=tk.LEFT)

        # 3. Настройки (Качество и Аудио)
        settings_frame = tk.Frame(self.root)
        settings_frame.pack(fill="x", padx=10, pady=10)

        tk.Label(settings_frame, text="Качество:").pack(side=tk.LEFT)
        quality_menu = ttk.Combobox(settings_frame, textvariable=self.quality_var, state="readonly", width=15)
        quality_menu['values'] = ("best", "1080p", "720p", "480p", "360p")
        quality_menu.pack(side=tk.LEFT, padx=(5, 20))

        tk.Checkbutton(settings_frame, text="Только аудио (MP3)", variable=self.audio_only_var).pack(side=tk.LEFT)

        # 4. Кнопка запуска
        self.btn_download = tk.Button(self.root, text="Скачать", bg="#4CAF50", fg="white", font=("Arial", 12, "bold"), command=self.start_download)
        self.btn_download.pack(pady=10)

        # 5. Лог и прогресс
        tk.Label(self.root, text="Статус загрузки:").pack(anchor="w", padx=10)
        self.log_text = tk.Text(self.root, height=10, width=80, state="disabled", bg="#f0f0f0")
        self.log_text.pack(padx=10, pady=5)

    def choose_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.folder_path.set(folder)

    def log(self, message):
        self.log_text.config(state="normal")
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END) # Автоскролл вниз
        self.log_text.config(state="disabled")

    def start_download(self):
        if self.is_downloading:
            return

        urls = self.urls_text.get("1.0", tk.END).strip().split('\n')
        urls = [url.strip() for url in urls if url.strip()] # Убираем пустые строки

        if not urls:
            messagebox.showerror("Ошибка", "Вставьте хотя бы одну ссылку!")
            return
        if not self.folder_path.get():
            messagebox.showerror("Ошибка", "Выберите папку для сохранения!")
            return

        self.is_downloading = True
        self.btn_download.config(state=tk.DISABLED, text="Скачивание...")
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", tk.END)
        self.log_text.config(state="disabled")
        self.log("--- Начало загрузки ---")

        # Запускаем в отдельном потоке, чтобы окно не зависало
        threading.Thread(target=self.download_process, args=(urls,), daemon=True).start()

    def download_process(self, urls):
        folder = self.folder_path.get()

        for url in urls:
            self.log(f"\n▶ Обработка: {url}")

            # Формируем команду yt-dlp
            command = ["yt-dlp", "--newline", "--no-warnings"] # --newline нужен для парсинга прогресса

            # Настройки качества
            if self.audio_only_var.get():
                command.extend(["-x", "--audio-format", "mp3"])
            else:
                q = self.quality_var.get()
                if q == "best":
                    command.extend(["-f", "bestvideo*+bestaudio/best"])
                else:
                    h = q.replace("p", "")
                    command.extend(["-f", f"bestvideo[height<={h}]+bestaudio/best[height<={h}]"])
                command.extend(["--merge-output-format", "mp4"])

            # Путь сохранения
            command.extend(["-o", f"{folder}/%(title)s.%(ext)s", url])

            try:
                process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)

                # Читаем вывод построчно
                for line in process.stdout:
                    line = line.strip()
                    # Парсим прогресс (например: [download]  45.2% of 100.00MiB at 2.50MiB/s ETA 00:15)
                    if "[download]" in line and "%" in line:
                        # Извлекаем процент для красивого вывода
                        percent = line.split('%')[0].split()[-1]
                        self.log(f"  ⬇ Загрузка: {percent}%")
                    elif "[ffmpeg]" in line or "[Merger]" in line:
                        self.log("  🔄 Обработка видео (склейка)...")
                    elif "has already been downloaded" in line:
                        self.log("  ✅ Уже скачано ранее.")

                process.wait()

                if process.returncode == 0:
                    self.log(f"✅ Успешно завершено.")
                else:
                    self.log(f"❌ Ошибка при скачивании (код {process.returncode}).")

            except Exception as e:
                self.log(f"❌ Системная ошибка: {str(e)}")

        self.log("\n--- Все задачи выполнены ---")
        self.is_downloading = False
        self.root.after(0, lambda: self.btn_download.config(state=tk.NORMAL, text="Скачать"))

if __name__ == "__main__":
    root = tk.Tk()
    app = VideoDownloaderApp(root)
    root.mainloop()
