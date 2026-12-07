@echo off
REM Сборка Windows-бинарника через PyInstaller
REM Результат: dist\downloader.exe

echo === Vibe Downloader — Windows Build ===

REM Устанавливаем зависимости
echo [1/3] Installing pyinstaller...
pip3 install -r requirements.txt

REM Собираем
echo [2/3] Building...
pyinstaller build.spec

echo [3/3] Done!
echo Executable: dist\downloader.exe
echo.
echo To test: dist\downloader.exe
