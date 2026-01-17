"""
Конфигурация бота для анализа Instagram Reels
СКОПИРУЙ ЭТОТ ФАЙЛ КАК config.py И ЗАПОЛНИ СВОИ ДАННЫЕ
"""
import os

# ============================================
# НАСТРОЙКИ - ЗАПОЛНИ ПЕРЕД ЗАПУСКОМ
# ============================================

# Telegram Bot Token (получить у @BotFather в Telegram)
TELEGRAM_BOT_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN"

# GPT Tunnel API (или OpenAI)
OPENAI_API_KEY = "YOUR_OPENAI_API_KEY"
OPENAI_BASE_URL = "https://api.openai.com/v1"  # или https://gptunnel.ru/v1

# Instagram (для авторизации)
INSTAGRAM_USERNAME = "your_instagram_username"
INSTAGRAM_PASSWORD = "your_instagram_password"

# Прокси (опционально)
PROXIES = [
    # "ip:port:username:password",
]

# Bright Data API (для быстрого парсинга метрик)
BRIGHTDATA_API_KEY = "YOUR_BRIGHTDATA_API_KEY"
BRIGHTDATA_DATASET_ID = "gd_lyclm20il4r5helnj"  # Instagram Reels

# ============================================
# НАСТРОЙКИ АНАЛИЗА
# ============================================

# Максимум Reels для анализа за раз
MAX_REELS = 20

# Модель Whisper (tiny, base, small, medium, large)
WHISPER_MODEL = "medium"

# Модель для анализа
GPT_MODEL = "gpt-4o-mini"

# ============================================
# ПУТИ К ПАПКАМ
# ============================================

DOWNLOADS_DIR = os.path.join(os.path.dirname(__file__), "downloads")
REPORTS_DIR = os.path.join(os.path.dirname(__file__), "reports")
DATABASE_PATH = os.path.join(os.path.dirname(__file__), "reels_analysis.db")

os.makedirs(DOWNLOADS_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)
