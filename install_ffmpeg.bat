@echo off
chcp 65001 >nul
echo ========================================
echo   УСТАНОВКА FFMPEG
echo ========================================
echo.

REM Проверяем права администратора
net session >nul 2>&1
if errorlevel 1 (
    echo Для установки нужны права администратора!
    echo Запусти этот файл от имени администратора:
    echo Правый клик - "Запуск от имени администратора"
    pause
    exit /b 1
)

REM Проверяем установлен ли уже
ffmpeg -version >nul 2>&1
if not errorlevel 1 (
    echo ffmpeg уже установлен!
    ffmpeg -version
    pause
    exit /b 0
)

echo Скачиваю ffmpeg...

REM Создаем папку
mkdir C:\ffmpeg 2>nul

REM Скачиваем через PowerShell
powershell -Command "& {[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip' -OutFile 'C:\ffmpeg\ffmpeg.zip'}"

if errorlevel 1 (
    echo [ОШИБКА] Не удалось скачать ffmpeg
    echo Скачай вручную: https://github.com/BtbN/FFmpeg-Builds/releases
    pause
    exit /b 1
)

echo Распаковываю...
powershell -Command "Expand-Archive -Path 'C:\ffmpeg\ffmpeg.zip' -DestinationPath 'C:\ffmpeg' -Force"

REM Перемещаем файлы из подпапки
for /d %%i in (C:\ffmpeg\ffmpeg-*) do (
    xcopy "%%i\bin\*.*" "C:\ffmpeg\bin\" /Y /I >nul
)

REM Удаляем архив и лишние папки
del C:\ffmpeg\ffmpeg.zip 2>nul
for /d %%i in (C:\ffmpeg\ffmpeg-*) do rd /s /q "%%i" 2>nul

REM Добавляем в PATH
setx PATH "%PATH%;C:\ffmpeg\bin" /M

echo.
echo ========================================
echo   FFMPEG УСТАНОВЛЕН!
echo ========================================
echo.
echo Перезапусти терминал и проверь командой: ffmpeg -version
echo.
pause
