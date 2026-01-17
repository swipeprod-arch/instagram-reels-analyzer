@echo off
chcp 65001 >nul
echo ========================================
echo   УСТАНОВКА БОТА АНАЛИЗА INSTAGRAM REELS
echo ========================================
echo.

REM Проверяем Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ОШИБКА] Python не установлен!
    echo Скачай Python с https://python.org и установи
    echo Обязательно поставь галочку "Add to PATH" при установке
    pause
    exit /b 1
)

echo [1/4] Python найден
python --version

REM Создаем виртуальное окружение
echo.
echo [2/4] Создаю виртуальное окружение...
python -m venv venv
if errorlevel 1 (
    echo [ОШИБКА] Не удалось создать виртуальное окружение
    pause
    exit /b 1
)

REM Активируем и устанавливаем зависимости
echo.
echo [3/4] Устанавливаю зависимости (это займет 5-10 минут)...
call venv\Scripts\activate.bat
pip install --upgrade pip
pip install -r requirements.txt

if errorlevel 1 (
    echo [ОШИБКА] Ошибка установки зависимостей
    pause
    exit /b 1
)

REM Проверяем ffmpeg
echo.
echo [4/4] Проверяю ffmpeg...
ffmpeg -version >nul 2>&1
if errorlevel 1 (
    echo.
    echo [ВНИМАНИЕ] ffmpeg не найден!
    echo Для работы с видео нужен ffmpeg.
    echo.
    echo Как установить ffmpeg:
    echo 1. Скачай с https://github.com/BtbN/FFmpeg-Builds/releases
    echo 2. Выбери ffmpeg-master-latest-win64-gpl.zip
    echo 3. Распакуй в C:\ffmpeg
    echo 4. Добавь C:\ffmpeg\bin в переменную PATH
    echo.
) else (
    echo ffmpeg найден!
)

echo.
echo ========================================
echo   УСТАНОВКА ЗАВЕРШЕНА!
echo ========================================
echo.
echo Теперь нужно:
echo 1. Получить токен Telegram бота у @BotFather
echo 2. Открыть файл config.py
echo 3. Вставить токен в строку TELEGRAM_BOT_TOKEN
echo 4. Запустить start_bot.bat
echo.
pause
