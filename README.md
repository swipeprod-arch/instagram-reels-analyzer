# Instagram Reels Analyzer Bot

Telegram-бот для анализа Instagram Reels конкурентов.

## Что делает бот

1. Получает ссылку на Instagram аккаунт
2. Скачивает Reels с аккаунта (настраивается в config.py, MAX_REELS)
3. Получает метрики: просмотры, лайки, комментарии, описание, длительность
4. Транскрибирует аудио через локальный Whisper (GPU-ускорение, временные метки)
5. Анализирует контент через GPT-4 Vision (Gemini-style):
   - Детальный сценарий по таймкодам (визуал + голос)
   - Причины успеха видео
   - Суть контента
6. Находит паттерны успешного контента
7. Генерирует Excel-отчет со статистикой и полными ссылками

## Структура проекта

```
bot_analiz_reels/
├── bot.py                 # Главный файл Telegram бота
├── instagram_browser.py   # Скачивание Reels через Playwright браузер
├── transcriber.py         # Транскрибация аудио (Whisper)
├── analyzer.py            # AI-анализ видео (GPT)
├── report_generator.py    # Генерация Excel отчетов
├── config.py              # Конфигурация (токены, ключи, лимиты)
├── manual_login.py        # Ручной логин в Instagram для сохранения сессии
├── requirements.txt       # Зависимости Python
├── downloads/             # Скачанные видео + сессия Instagram
│   ├── instagram_session.json   # Сохранённая сессия Playwright
│   └── instagram_cookies.txt    # Cookies для yt-dlp
├── reports/               # Готовые отчеты
└── venv/                  # Виртуальное окружение
```

## Установка

1. Запустить `install.bat` - установит все зависимости
2. Запустить `install_ffmpeg.bat` - установит ffmpeg (нужен для видео)
3. Запустить `start_bot.bat` - запустит бота

## Конфигурация (config.py)

- `TELEGRAM_BOT_TOKEN` - токен Telegram бота
- `OPENAI_API_KEY` - ключ GPTunnel API
- `OPENAI_BASE_URL` - https://gptunnel.ru/v1
- `GPT_MODEL` - gpt-4o-mini
- `WHISPER_MODEL` - medium (рекомендуется для русского языка)
- `MAX_REELS` - максимум Reels для анализа (по умолчанию 5)
- `INSTAGRAM_USERNAME` - логин Instagram для авторизации
- `INSTAGRAM_PASSWORD` - пароль Instagram
- `PROXIES` - список прокси (SOCKS5)

---

## История разработки и решенные проблемы

### Проблема 1: UnicodeEncodeError с эмодзи

**Ошибка:**
```
UnicodeEncodeError: 'charmap' codec can't encode character '\U0001f680'
```

**Причина:** Windows консоль не поддерживает UTF-8 по умолчанию.

**Решение:** Явно указать encoding='utf-8' в print() или использовать sys.stdout с UTF-8.

---

### Проблема 2: ffmpeg не найден

**Ошибка:**
```
ffmpeg: The term 'ffmpeg' is not recognized
```

**Причина:** ffmpeg не установлен или не в PATH.

**Решение:** Использовать `imageio_ffmpeg.get_ffmpeg_exe()` для получения пути к встроенному ffmpeg.

---

### Проблема 3: GPTunnel gpt-5-nano возвращает пустой ответ

**Ошибка:**
```
Status: 200, Response: {...,"content":"","finish_reason":"length",...}
```

**Причина:** Модель gpt-5-nano некорректно работает, возвращает пустой content.

**Решение:** Переключиться на модель `gpt-4o-mini`.

---

### Проблема 4: Конфликт нескольких экземпляров бота

**Ошибка:**
```
telegram.error.Conflict: terminated by other getUpdates request
```

**Причина:** Запущено несколько процессов бота одновременно.

**Решение:** Перед запуском убивать все процессы python:
```powershell
Get-Process python* | Stop-Process -Force
```

---

### Проблема 5: Instagram блокирует запросы (401/403)

**Ошибка:**
```
401 Unauthorized - "Please wait a few minutes before you try again"
```

**Причина:** Instagram активно блокирует парсинг. Блокируются:
- Запросы с российских IP (даже через VPN)
- Запросы без авторизации
- Датацентровые прокси

**Что НЕ помогло:**
1. VPN - Instagram определяет VPN-сервера
2. Cookies из браузера (Chrome, Edge, Yandex) - зашифрованы, сложно извлечь
3. Датацентровые прокси - моментально блокируются Instagram

**Решение:** Использовать мобильные прокси (5G/4G) через SOCKS5:
```python
proxy_url = f"socks5://{user}:{pwd}@{ip}:{port}"
```

Мобильные прокси работают потому что:
- IP адреса разделяются между тысячами реальных пользователей
- Instagram не может заблокировать целые мобильные сети

---

### Проблема 6: HTTP прокси не работает

**Ошибка:**
```
RemoteDisconnected: Remote end closed connection without response
```

**Причина:** Мобильные прокси часто работают только через SOCKS5, а не HTTP.

**Решение:** Использовать протокол SOCKS5 вместо HTTP:
```python
# Было (не работает):
proxy_url = f"http://{user}:{pwd}@{ip}:{port}"

# Стало (работает):
proxy_url = f"socks5://{user}:{pwd}@{ip}:{port}"
```

Требуется библиотека `pysocks`:
```
pip install pysocks
```

---

## Текущая конфигурация прокси

Используется мобильный 5G прокси (US, T-Mobile):
```
IP: 74.101.30.84:5303
Тип: SOCKS5
Реальный IP: 172.56.165.75 (T-Mobile)
```

---

## Как работают большие сервисы (TrendHero, LiveDune)

Сервисы типа TrendHero и LiveDune используют:
1. Пулы из тысяч мобильных прокси
2. Ротацию прокси каждые несколько запросов
3. Распределенные системы (много серверов)
4. Возможно официальный API Instagram (Partner Program)
5. Автоматическую ротацию аккаунтов

Для домашнего использования достаточно 1-2 мобильных прокси с ротацией.

---

## Зависимости

```
python-telegram-bot==20.7
playwright
yt-dlp
openai
pandas
openpyxl
python-dotenv
aiohttp
openai-whisper
pysocks
```

---

## Последние изменения (Январь 2026)

### Переход на Playwright браузер

**Было:** Использовался Instaloader для скачивания Reels.

**Проблема:** Instagram блокирует API-запросы, требует авторизацию.

**Решение:** Полный переход на Playwright - эмулирует реальный браузер:
- Headless Chromium с отключенными признаками автоматизации
- Сохранение сессии в `instagram_session.json`
- Ручной логин через `manual_login.py` для обхода капчи

---

### Скачивание видео через yt-dlp

**Было:** Прямое скачивание через aiohttp (не работало с blob: URLs).

**Проблема:** Instagram использует blob: URLs для видео, которые нельзя скачать напрямую.

**Решение:** Интеграция yt-dlp:
- Конвертация Playwright cookies в Netscape формат
- Скачивание через `yt-dlp --cookies cookies.txt URL`
- Поддержка авторизации Instagram

---

### Получение метрик через yt-dlp

**Было:** Парсинг HTML селекторами (перестало работать после изменений Instagram).

**Решение:** Использование `yt-dlp --dump-json` для получения метаданных:
- Лайки (like_count)
- Комментарии (comment_count)
- Описание (description)
- Длительность (duration)

**Примечание:** Instagram не возвращает просмотры (views) через API - это их ограничение.

---

### FFmpeg для Whisper

**Проблема:** `[WinError 2] Не удалось найти указанный файл` при транскрипции.

**Причина:** Whisper требует ffmpeg для извлечения аудио из видео.

**Решение:** 
1. Установка ffmpeg через `winget install Gyan.FFmpeg`
2. Добавление пути ffmpeg в PATH прямо в коде:
```python
FFMPEG_PATH = r"C:\Users\...\ffmpeg-8.0.1-full_build\bin"
os.environ["PATH"] = FFMPEG_PATH + os.pathsep + os.environ.get("PATH", "")
```

---

### Отключение автоочистки для отладки

**Изменение:** Закомментирован `scraper.cleanup_downloads()` в bot.py.

**Причина:** Чтобы видео оставались в папке downloads для отладки и повторного тестирования без повторного скачивания.

---

### Настраиваемый лимит Reels

**Изменение:** Параметр `MAX_REELS` в config.py.

**Было:** Жёстко заданные 20 Reels.

**Стало:** Настраивается в config.py (сейчас 5 для тестов).

---

## Как использовать

### Первый запуск

1. Установить зависимости: `pip install -r requirements.txt`
2. Установить Playwright: `playwright install chromium`
3. Установить ffmpeg: `winget install Gyan.FFmpeg`
4. Заполнить config.py (токены, ключи)
5. Запустить `manual_login.py` и залогиниться в Instagram вручную
6. Запустить `bot.py`

### Повторные запуски

Если сессия сохранена (`instagram_session.json` существует):
- Просто запустить `bot.py`

Если сессия истекла:
- Запустить `manual_login.py` заново

---

### Улучшенная транскрипция Whisper с GPU (Январь 2026)

**Было:** Whisper на CPU с моделью `base`, неполная транскрипция.

**Проблема:** 
- Медленная транскрипция на CPU
- Модель `base` плохо распознаёт русскую речь
- Транскрипция без временных меток

**Решение:**
1. Переход на модель `medium` (лучше для русского языка)
2. Автодетект CUDA для GPU-ускорения (RTX 4060 и выше)
3. Добавлены временные метки для каждого сегмента речи

**Установка PyTorch с CUDA:**
```bash
pip uninstall torch -y
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121
```

**Рекомендуемые модели Whisper:**
| Модель | VRAM | Качество русского |
|--------|------|-------------------|
| tiny   | ~1 GB | Плохое |
| base   | ~1 GB | Среднее |
| small  | ~2 GB | Хорошее |
| medium | ~5 GB | Отличное ✓ |
| large-v3 | ~10 GB | Лучшее |

---

### Gemini-style анализ видео

**Было:** Простой AI-анализ без детализации.

**Стало:** Подробный анализ в стиле Gemini:
1. **Сценарий по таймкодам** - что происходит визуально и аудиально каждые 3 секунды
2. **Причины успеха** - почему видео потенциально популярно
3. **Суть видео** - краткое описание контента

**Как работает:**
- Извлекаются кадры каждые 3 секунды
- Whisper даёт транскрипцию с временными метками
- GPT-4 Vision анализирует кадры + транскрипцию вместе

---

### Исправлен путь к yt-dlp

**Проблема:** `[WinError 2] Не удается найти указанный файл` при скачивании.

**Причина:** yt-dlp установлен в venv, но вызывался глобально.

**Решение:** Используется полный путь к yt-dlp из venv:
```python
YTDLP_PATH = os.path.join(os.path.dirname(sys.executable), "yt-dlp.exe")
```

---

### Полные ссылки в Excel

**Было:** В Excel выводился только ID видео (shortcode).

**Стало:** Полная ссылка на видео `https://www.instagram.com/reel/SHORTCODE/`

---

### Парсинг просмотров через браузер

**Проблема:** yt-dlp не возвращает просмотры (всегда 0).

**Решение:** Fallback на парсинг HTML страницы через Playwright:
- Если yt-dlp вернул views=0, открываем страницу Reel в браузере
- Парсим просмотры из HTML (разные форматы: "1.2M", "500K", "10 000")
- Также парсим лайки и описание если не получили через API

---

## Автор

Создано с помощью Claude (Cursor AI)

Дата: Январь 2026
