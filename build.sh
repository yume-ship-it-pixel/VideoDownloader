#!/bin/bash
# Сборка Linux-бинарника через PyInstaller
# Результат: dist/downloader

set -e

echo "=== Vibe Downloader — Linux Build ==="

# Собираем
echo "[1/2] Сборка..."
pyinstaller build.spec

# Делаем бинарник исполняемым
chmod +x dist/downloader

echo "[2/2] Готово!"
echo "Бинарник: dist/downloader"
echo ""
echo "Для тестирования: ./dist/downloader"
