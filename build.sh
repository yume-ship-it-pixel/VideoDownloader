#!/bin/bash
# Сборка Linux-бинарника через PyInstaller
# Результат: dist/downloader

set -e

echo "=== Vibe Downloader — Linux Build ==="

# Устанавливаем зависимости
echo "[1/3] Установка pyinstaller..."
pip3 install --user -r requirements.txt

# Собираем
echo "[2/3] Сборка..."
pyinstaller build.spec

# Делаем бинарник исполняемым
chmod +x dist/downloader

echo "[3/3] Готово!"
echo "Бинарник: dist/downloader"
echo ""
echo "Для тестирования: ./dist/downloader"
