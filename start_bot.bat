@echo off
chcp 65001 >nul
echo ========================================
echo   ЗАПУСК БОТА АНАЛИЗА REELS
echo ========================================
echo.

cd /d "%~dp0"

REM Проверяем виртуальное окружение
if not exist "venv\Scripts\activate.bat" (
    echo [ОШИБКА] Виртуальное окружение не найдено!
    echo Сначала запусти install.bat
    pause
    exit /b 1
)

REM Активируем окружение
call venv\Scripts\activate.bat

echo Запускаю бота...
echo Для остановки нажми Ctrl+C
echo.

python bot.py

pause
