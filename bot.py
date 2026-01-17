"""
Telegram бот для анализа Instagram Reels
"""
import os
import asyncio
import logging
from datetime import datetime

# Добавляем ffmpeg в PATH (нужен для Whisper)
FFMPEG_PATH = r"C:\Users\45318\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.0.1-full_build\bin"
os.environ["PATH"] = FFMPEG_PATH + os.pathsep + os.environ.get("PATH", "")

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, 
    CommandHandler, 
    MessageHandler, 
    CallbackQueryHandler,
    ContextTypes,
    filters
)

import config
# Используем браузерный скрапер (Playwright) - работает надёжнее
from instagram_browser import InstagramBrowserScraper, ReelData, InstagramRateLimitError, InstagramProfileError
from transcriber import Transcriber
from analyzer import VideoAnalyzer
from report_generator import ReportGenerator
from brightdata_parser import brightdata  # Быстрый парсинг через API

# Логирование
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Глобальные объекты
scraper = InstagramBrowserScraper()
transcriber = Transcriber()
analyzer = VideoAnalyzer()
report_gen = ReportGenerator()

# Хранение активных задач
active_tasks = {}

def get_stop_keyboard():
    """Клавиатура с кнопкой остановки"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛑 Остановить анализ", callback_data="stop_analysis")]
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /start"""
    welcome_text = """👋 Привет! Я бот для анализа Instagram Reels.

🔍 Что я умею:
• Быстрый парсинг метрик через API (/stats)
• Скачивать Reels и транскрибировать речь
• Анализировать контент через AI
• Находить паттерны успешных видео
• Создавать Excel отчеты

📝 Как использовать:
Просто отправь мне ссылку на Instagram аккаунт или username:
• https://instagram.com/username
• @username
• username

⚙️ Команды:
/start - это сообщение
/stats username - быстрая статистика рилсов (API)
/help - подробная справка
/status - статус текущего анализа
/cancel - отменить текущий анализ

🚀 Отправь ссылку или /stats username для начала!"""
    
    await update.message.reply_text(welcome_text)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /help"""
    help_text = """📖 ПОДРОБНАЯ СПРАВКА

🔗 Поддерживаемые форматы ссылок:
• https://instagram.com/username
• https://www.instagram.com/username/
• instagram.com/username/reels
• @username
• username

📊 Что входит в анализ:
1. Скачивание до 20 последних Reels
2. Извлечение метрик (просмотры, лайки, комменты)
3. Транскрипция аудио через Whisper
4. AI-анализ каждого видео (GPT-4 Vision)
5. Поиск паттернов успешного контента
6. Генерация Excel отчета

⏱️ Время анализа:
• ~2-5 минут на 20 видео
• Зависит от длины видео и скорости интернета

💡 Советы:
• Анализируй конкурентов в своей нише
• Сравнивай несколько аккаунтов
• Обращай внимание на "залетевшие" видео

❓ Проблемы?
• Приватный аккаунт - не получится скачать
• Слишком новый аккаунт - мало данных"""
    
    await update.message.reply_text(help_text)


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /status"""
    user_id = update.effective_user.id
    
    if user_id in active_tasks:
        task = active_tasks[user_id]
        await update.message.reply_text(
            f"⏳ Идет анализ аккаунта @{task.get('username', 'unknown')}\n"
            f"Этап: {task.get('stage', 'подготовка')}\n"
            f"Прогресс: {task.get('progress', '0%')}"
        )
    else:
        await update.message.reply_text("✅ Нет активных задач. Отправь ссылку для анализа!")


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /cancel"""
    user_id = update.effective_user.id
    
    if user_id in active_tasks:
        active_tasks[user_id]['cancelled'] = True
        await update.message.reply_text("🛑 Анализ будет отменен...")
    else:
        await update.message.reply_text("❌ Нет активного анализа для отмены")


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /stats - быстрый парсинг метрик через Bright Data API"""
    user_id = update.effective_user.id
    
    # Проверяем аргументы
    if not context.args:
        await update.message.reply_text(
            "📊 Быстрый парсинг статистики рилсов\n\n"
            "Использование:\n"
            "/stats username - парсинг всех рилсов\n"
            "/stats username 100 - парсинг 100 рилсов\n\n"
            "Примеры:\n"
            "/stats krilovleha\n"
            "/stats chikchao 200"
        )
        return
    
    username = context.args[0].lstrip('@')
    max_reels = 500  # по умолчанию
    
    if len(context.args) > 1:
        try:
            max_reels = int(context.args[1])
        except:
            pass
    
    # Проверяем, нет ли активной задачи
    if user_id in active_tasks and not active_tasks[user_id].get('completed'):
        await update.message.reply_text("⚠️ Дождись завершения текущей задачи")
        return
    
    active_tasks[user_id] = {
        'username': username,
        'type': 'stats',
        'stage': 'парсинг API',
        'cancelled': False,
        'completed': False
    }
    
    chat_id = update.effective_chat.id
    
    try:
        # Отправляем начальное сообщение
        progress_msg = await update.message.reply_text(
            f"📊 Парсинг @{username} через API...\n"
            f"Максимум рилсов: {max_reels}\n\n"
            f"⏳ Это займёт 1-3 минуты..."
        )
        
        # Функция обновления прогресса
        async def update_progress(text):
            try:
                await progress_msg.edit_text(
                    f"📊 Парсинг @{username}\n\n{text}"
                )
            except:
                pass
        
        # Парсим через Bright Data
        reels = await brightdata.parse_reels(username, max_reels, update_progress)
        
        if not reels:
            await progress_msg.edit_text(
                f"❌ Не удалось получить данные для @{username}\n\n"
                "Возможные причины:\n"
                "• Аккаунт приватный\n"
                "• Аккаунт не существует\n"
                "• Нет рилсов"
            )
            active_tasks[user_id]['completed'] = True
            return
        
        await progress_msg.edit_text(f"✅ Получено {len(reels)} рилсов!\n\nСоздаю отчёт...")
        
        # Отправляем текстовую статистику
        stats_text = brightdata.get_stats_summary(username, reels)
        await context.bot.send_message(chat_id, stats_text)
        
        # Создаём Excel
        report_path = brightdata.create_excel_report(username, reels)
        
        if report_path and os.path.exists(report_path):
            await context.bot.send_document(
                chat_id,
                document=open(report_path, 'rb'),
                filename=os.path.basename(report_path),
                caption=f"📊 Полный отчёт @{username} ({len(reels)} рилсов)"
            )
        
        # Стоимость
        cost_usd = len(reels) * 0.00175
        cost_rub = cost_usd * 100
        await context.bot.send_message(
            chat_id,
            f"💰 Стоимость запроса: ~${cost_usd:.2f} (~{cost_rub:.0f} руб)"
        )
        
    except Exception as e:
        logger.error(f"Ошибка stats: {e}", exc_info=True)
        await context.bot.send_message(chat_id, f"❌ Ошибка: {str(e)}")
    
    finally:
        active_tasks[user_id]['completed'] = True


async def process_instagram_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка ссылки на Instagram"""
    user_id = update.effective_user.id
    message_text = update.message.text.strip()
    
    # Проверяем, нет ли уже активной задачи
    if user_id in active_tasks and not active_tasks[user_id].get('completed'):
        await update.message.reply_text(
            "⚠️ У тебя уже есть активный анализ. Дождись завершения или отмени через /cancel"
        )
        return
    
    # Проверяем, это ссылка на отдельное видео?
    shortcode = scraper.extract_shortcode_from_url(message_text)
    if shortcode:
        # Это ссылка на конкретное видео
        active_tasks[user_id] = {
            'shortcode': shortcode,
            'type': 'single_video',
            'stage': 'начало',
            'progress': '0%',
            'cancelled': False,
            'completed': False
        }
        
        keyboard = [
            [
                InlineKeyboardButton("🎬 Анализ этого видео", callback_data=f"single_{shortcode}"),
                InlineKeyboardButton("❌ Отмена", callback_data="cancel")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            f"🎬 Найдено видео: {shortcode}\n\n"
            f"Будет проанализировано 1 видео:\n"
            f"• Поиск просмотров в галерее автора\n"
            f"• Транскрипция речи\n"
            f"• AI-анализ контента\n\n"
            f"Начать анализ?",
            reply_markup=reply_markup
        )
        return
    
    # Иначе это ссылка на профиль
    username = scraper.extract_username(message_text)
    
    if not username or len(username) < 2:
        await update.message.reply_text(
            "❌ Не могу распознать Instagram ссылку.\n\n"
            "Поддерживаемые форматы:\n"
            "• instagram.com/username — анализ аккаунта\n"
            "• instagram.com/p/XXXXX/ — анализ 1 видео\n"
            "• instagram.com/reel/XXXXX/ — анализ 1 видео"
        )
        return
    
    # Создаем задачу для анализа профиля
    active_tasks[user_id] = {
        'username': username,
        'type': 'profile',
        'stage': 'начало',
        'progress': '0%',
        'cancelled': False,
        'completed': False
    }
    
    # Подтверждение
    keyboard = [
        [
            InlineKeyboardButton("✅ Начать анализ", callback_data=f"start_{username}"),
            InlineKeyboardButton("❌ Отмена", callback_data="cancel")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        f"🔍 Найден аккаунт: @{username}\n\n"
        f"Будет проанализировано до {config.MAX_REELS} последних Reels.\n"
        f"Это может занять 2-5 минут.\n\n"
        f"Начать анализ?",
        reply_markup=reply_markup
    )


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка нажатий на кнопки"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data
    
    if data == "cancel":
        if user_id in active_tasks:
            del active_tasks[user_id]
        await query.edit_message_text("❌ Анализ отменен")
        return
    
    if data == "stop_analysis":
        if user_id in active_tasks:
            active_tasks[user_id]['cancelled'] = True
            await query.edit_message_text("🛑 Останавливаю анализ...")
        else:
            await query.edit_message_text("❌ Нет активного анализа")
        return
    
    if data.startswith("single_"):
        shortcode = data.replace("single_", "")
        await query.edit_message_text(f"🎬 Начинаю анализ видео {shortcode}...")
        
        # Запускаем анализ одного видео
        asyncio.create_task(run_single_video_analysis(update, context, shortcode, user_id))
        return
    
    if data.startswith("start_"):
        username = data.replace("start_", "")
        await query.edit_message_text(f"🚀 Начинаю анализ @{username}...")
        
        # Запускаем анализ
        asyncio.create_task(run_analysis(update, context, username, user_id))


async def run_analysis(update: Update, context: ContextTypes.DEFAULT_TYPE, 
                       username: str, user_id: int):
    """Основной процесс анализа"""
    chat_id = update.effective_chat.id
    
    try:
        # === ЭТАП 1: Получение списка Reels ===
        active_tasks[user_id]['stage'] = 'получение списка видео'
        await context.bot.send_message(
            chat_id, "📋 Получаю список Reels...",
            reply_markup=get_stop_keyboard()
        )
        
        print(f"[BOT] Вызываю scraper.get_reels_list для @{username}...", flush=True)
        logger.info(f"Вызываю get_reels_list для @{username}")
        try:
            reels = await scraper.get_reels_list(username, max_count=config.MAX_REELS)
            print(f"[BOT] get_reels_list вернул {len(reels)} reels", flush=True)
        except Exception as e:
            print(f"[BOT] ОШИБКА в get_reels_list: {type(e).__name__}: {e}", flush=True)
            logger.error(f"ОШИБКА в get_reels_list: {e}", exc_info=True)
            raise
        
        if not reels:
            await context.bot.send_message(
                chat_id, 
                f"❌ Не удалось получить Reels для @{username}.\n"
                "Возможные причины:\n"
                "• Аккаунт приватный\n"
                "• Аккаунт не существует\n"
                "• Нет Reels в аккаунте"
            )
            active_tasks[user_id]['completed'] = True
            return
        
        await context.bot.send_message(chat_id, f"✅ Найдено {len(reels)} Reels")
        
        # Проверка отмены
        if active_tasks[user_id].get('cancelled'):
            await context.bot.send_message(chat_id, "🛑 Анализ отменен")
            return
        
        # === ЭТАП 2: Скачивание видео ===
        active_tasks[user_id]['stage'] = 'скачивание видео'
        progress_msg = await context.bot.send_message(
            chat_id, f"⬇️ Скачиваю видео: 0/{len(reels)}",
            reply_markup=get_stop_keyboard()
        )
        
        async def download_progress(current, total, shortcode, success):
            if current % 3 == 0 or current == total:  # Обновляем каждые 3 видео
                try:
                    await progress_msg.edit_text(
                        f"⬇️ Скачиваю видео: {current}/{total}\n"
                        f"{'✅' if success else '❌'} {shortcode}"
                    )
                except:
                    pass
            active_tasks[user_id]['progress'] = f"{current}/{total}"
        
        downloaded_reels = await scraper.download_all_reels(reels, download_progress)
        
        if not downloaded_reels:
            await context.bot.send_message(chat_id, "❌ Не удалось скачать видео")
            active_tasks[user_id]['completed'] = True
            return
        
        await progress_msg.edit_text(f"✅ Скачано {len(downloaded_reels)} видео")
        
        # Проверка отмены
        if active_tasks[user_id].get('cancelled'):
            scraper.cleanup_downloads(downloaded_reels)
            await context.bot.send_message(chat_id, "🛑 Анализ отменен")
            return
        
        # === ЭТАП 3: Транскрипция с таймкодами ===
        active_tasks[user_id]['stage'] = 'транскрипция аудио (GPU)'
        progress_msg = await context.bot.send_message(
            chat_id, f"🎙️ Транскрибирую аудио (GPU): 0/{len(downloaded_reels)}",
            reply_markup=get_stop_keyboard()
        )
        
        async def transcribe_progress(current, total, filename):
            try:
                await progress_msg.edit_text(
                    f"🎙️ Транскрибирую (GPU): {current}/{total}\n{filename}"
                )
            except:
                pass
            active_tasks[user_id]['progress'] = f"{current}/{total}"
        
        # Храним транскрипции с таймкодами для анализа
        timestamped_transcripts = {}
        
        for i, reel in enumerate(downloaded_reels, 1):
            if reel.video_path:
                # Используем новый метод с таймкодами
                full_text, timestamped_text, segments = await transcriber.transcribe_with_timestamps(reel.video_path)
                reel.transcript = full_text
                timestamped_transcripts[reel.shortcode] = timestamped_text
            await transcribe_progress(i, len(downloaded_reels), reel.shortcode)
            
            if active_tasks[user_id].get('cancelled'):
                break
        
        await progress_msg.edit_text(f"✅ Транскрипция завершена")
        
        # Проверка отмены
        if active_tasks[user_id].get('cancelled'):
            scraper.cleanup_downloads(downloaded_reels)
            await context.bot.send_message(chat_id, "🛑 Анализ отменен")
            return
        
        # === ЭТАП 4: AI Анализ (сценарий + визуал) ===
        active_tasks[user_id]['stage'] = 'AI анализ (сценарий)'
        progress_msg = await context.bot.send_message(
            chat_id, f"🤖 Создаю сценарий: 0/{len(downloaded_reels)}",
            reply_markup=get_stop_keyboard()
        )
        
        async def analyze_progress(current, total, shortcode):
            try:
                await progress_msg.edit_text(
                    f"🤖 Сценарий + анализ: {current}/{total}\n{shortcode}"
                )
            except:
                pass
            active_tasks[user_id]['progress'] = f"{current}/{total}"
        
        # Анализируем каждый Reel с транскрипцией с таймкодами
        for i, reel in enumerate(downloaded_reels, 1):
            timestamped = timestamped_transcripts.get(reel.shortcode, "")
            reel.analysis = await analyzer.analyze_reel(reel, timestamped)
            await analyze_progress(i, len(downloaded_reels), reel.shortcode)
            await asyncio.sleep(1)  # пауза между запросами
            
            if active_tasks[user_id].get('cancelled'):
                break
        
        await progress_msg.edit_text(f"✅ AI анализ завершен")
        
        # === ЭТАП 5: Анализ паттернов ===
        active_tasks[user_id]['stage'] = 'поиск паттернов'
        await context.bot.send_message(chat_id, "🔍 Ищу паттерны успешного контента...")
        
        patterns = await analyzer.analyze_account_patterns(downloaded_reels)
        
        # === ЭТАП 6: Генерация отчета ===
        active_tasks[user_id]['stage'] = 'создание отчета'
        await context.bot.send_message(chat_id, "📊 Создаю Excel отчет...")
        
        report_path = report_gen.generate_report(username, downloaded_reels, patterns)
        
        # === ЭТАП 7: Отправка результатов ===
        # Текстовое резюме
        summary = report_gen.generate_text_summary(username, downloaded_reels)
        await context.bot.send_message(chat_id, summary)
        
        # Паттерны
        if patterns:
            # Разбиваем на части если слишком длинный
            if len(patterns) > 4000:
                parts = [patterns[i:i+4000] for i in range(0, len(patterns), 4000)]
                for i, part in enumerate(parts):
                    await context.bot.send_message(
                        chat_id, 
                        f"🔍 ПАТТЕРНЫ УСПЕХА ({i+1}/{len(parts)}):\n\n{part}"
                    )
            else:
                await context.bot.send_message(
                    chat_id, 
                    f"🔍 ПАТТЕРНЫ УСПЕХА:\n\n{patterns}"
                )
        
        # Excel файл
        if os.path.exists(report_path):
            await context.bot.send_document(
                chat_id,
                document=open(report_path, 'rb'),
                filename=os.path.basename(report_path),
                caption="📊 Полный Excel отчет"
            )
        
        # Очистка (отключена для отладки)
        # scraper.cleanup_downloads(downloaded_reels)
        
        await context.bot.send_message(
            chat_id, 
            "✅ Анализ завершен!\n\nОтправь ссылку на другой аккаунт для нового анализа."
        )
        
    except InstagramRateLimitError as e:
        logger.warning(f"Instagram rate limit: {e}")
        await context.bot.send_message(
            chat_id, 
            f"⚠️ {str(e)}\n\n"
            "Instagram временно ограничил доступ.\n"
            "Что делать:\n"
            "1. Подожди 5-10 минут\n"
            "2. Попробуй другой аккаунт\n"
            "3. Или перезапусти бота позже"
        )
    except InstagramProfileError as e:
        logger.warning(f"Instagram profile error: {e}")
        await context.bot.send_message(
            chat_id, 
            f"❌ {str(e)}\n\nПроверь правильность имени аккаунта."
        )
    except Exception as e:
        logger.error(f"Ошибка анализа: {e}", exc_info=True)
        error_str = str(e)
        if '401' in error_str or 'wait' in error_str.lower() or 'Unauthorized' in error_str:
            await context.bot.send_message(
                chat_id, 
                "⚠️ Instagram временно заблокировал запросы.\n\n"
                "Подожди 5-10 минут и попробуй снова."
            )
        else:
            await context.bot.send_message(
                chat_id, 
                f"❌ Произошла ошибка: {str(e)}\n\nПопробуй еще раз или выбери другой аккаунт."
            )
    
    finally:
        active_tasks[user_id]['completed'] = True


async def run_single_video_analysis(update: Update, context: ContextTypes.DEFAULT_TYPE,
                                     shortcode: str, user_id: int):
    """Анализ одного видео по ссылке"""
    chat_id = update.effective_chat.id
    
    try:
        # === ЭТАП 1: Получение данных видео с просмотрами из галереи ===
        active_tasks[user_id]['stage'] = 'поиск видео'
        await context.bot.send_message(
            chat_id, "🔍 Ищу видео и просмотры в галерее автора...",
            reply_markup=get_stop_keyboard()
        )
        
        reel = await scraper.get_single_video_with_views(shortcode)
        
        if not reel:
            await context.bot.send_message(chat_id, "❌ Не удалось найти видео")
            active_tasks[user_id]['completed'] = True
            return
        
        await context.bot.send_message(
            chat_id, 
            f"✅ Видео найдено!\n"
            f"Просмотры: {reel.views:,}" if reel.views > 0 else f"✅ Видео найдено!"
        )
        
        # Проверка отмены
        if active_tasks[user_id].get('cancelled'):
            await context.bot.send_message(chat_id, "🛑 Анализ отменен")
            return
        
        # === ЭТАП 2: Получение метрик и скачивание ===
        active_tasks[user_id]['stage'] = 'скачивание'
        await context.bot.send_message(
            chat_id, "⬇️ Скачиваю видео...",
            reply_markup=get_stop_keyboard()
        )
        
        await scraper.get_reel_details(reel)
        success = await scraper.download_video(reel)
        
        if not success:
            await context.bot.send_message(chat_id, "❌ Не удалось скачать видео")
            active_tasks[user_id]['completed'] = True
            return
        
        await context.bot.send_message(chat_id, "✅ Видео скачано")
        
        # Проверка отмены
        if active_tasks[user_id].get('cancelled'):
            await context.bot.send_message(chat_id, "🛑 Анализ остановлен")
            active_tasks[user_id]['completed'] = True
            return
        
        # === ЭТАП 3: Транскрипция ===
        active_tasks[user_id]['stage'] = 'транскрипция'
        await context.bot.send_message(
            chat_id, "🎙️ Транскрибирую аудио...",
            reply_markup=get_stop_keyboard()
        )
        
        timestamped_transcript = ""
        if reel.video_path:
            full_text, timestamped_text, segments = await transcriber.transcribe_with_timestamps(reel.video_path)
            reel.transcript = full_text
            timestamped_transcript = timestamped_text
        
        await context.bot.send_message(chat_id, "✅ Транскрипция готова")
        
        # Проверка отмены
        if active_tasks[user_id].get('cancelled'):
            await context.bot.send_message(chat_id, "🛑 Анализ остановлен")
            active_tasks[user_id]['completed'] = True
            return
        
        # === ЭТАП 4: AI Анализ ===
        active_tasks[user_id]['stage'] = 'AI анализ'
        await context.bot.send_message(
            chat_id, "🤖 Анализирую через AI...",
            reply_markup=get_stop_keyboard()
        )
        
        reel.analysis = await analyzer.analyze_reel(reel, timestamped_transcript)
        
        await context.bot.send_message(chat_id, "✅ Анализ готов")
        
        # === ЭТАП 5: Результаты ===
        # Формируем текстовый результат
        result_text = f"""🎬 АНАЛИЗ ВИДЕО

📊 МЕТРИКИ:
• Просмотры: {reel.views:,}
• Лайки: {reel.likes:,}
• Комментарии: {reel.comments:,}
• Длительность: {reel.duration:.1f} сек
• ER: {reel.engagement_rate:.2f}%

🔗 Ссылка: {reel.url}

📝 ТРАНСКРИПЦИЯ:
{reel.transcript[:500] + '...' if len(reel.transcript) > 500 else reel.transcript if reel.transcript else 'Нет речи'}
"""
        await context.bot.send_message(chat_id, result_text)
        
        # Отправляем анализ (может быть длинным)
        analysis_text = f"🤖 AI АНАЛИЗ:\n\n{reel.analysis}"
        if len(analysis_text) > 4000:
            parts = [analysis_text[i:i+4000] for i in range(0, len(analysis_text), 4000)]
            for part in parts:
                await context.bot.send_message(chat_id, part)
        else:
            await context.bot.send_message(chat_id, analysis_text)
        
        # Генерируем Excel
        report_path = report_gen.generate_report(f"video_{shortcode}", [reel], "")
        
        if os.path.exists(report_path):
            await context.bot.send_document(
                chat_id,
                document=open(report_path, 'rb'),
                filename=os.path.basename(report_path),
                caption="📊 Excel отчет"
            )
        
        await context.bot.send_message(
            chat_id, 
            "✅ Анализ завершен!\n\nОтправь ссылку на другое видео или аккаунт."
        )
        
    except Exception as e:
        logger.error(f"Ошибка анализа видео: {e}", exc_info=True)
        await context.bot.send_message(
            chat_id, 
            f"❌ Ошибка: {str(e)}\n\nПопробуй еще раз."
        )
    
    finally:
        active_tasks[user_id]['completed'] = True


async def init_browser(application):
    """Инициализация браузера при старте"""
    print("[BOT] Инициализация браузера...")
    await scraper.start()
    await scraper.login()
    print("[BOT] Браузер готов")


async def shutdown_browser(application):
    """Остановка браузера при выключении"""
    print("[BOT] Останавливаю браузер...")
    await scraper.stop()


def main():
    """Запуск бота"""
    # Устанавливаем кодировку UTF-8 для консоли Windows
    import sys
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    
    # Проверка токена
    if config.TELEGRAM_BOT_TOKEN == "ВСТАВЬ_СЮДА_ТОКЕН_ОТ_BOTFATHER":
        print("=" * 50)
        print("ОШИБКА: Не указан Telegram Bot Token!")
        print("")
        print("1. Открой @BotFather в Telegram")
        print("2. Создай нового бота командой /newbot")
        print("3. Скопируй токен")
        print("4. Вставь токен в файл config.py")
        print("=" * 50)
        return
    
    print("[BOT] Запуск бота (с Playwright браузером)...")
    print(f"[BOT] Папка загрузок: {config.DOWNLOADS_DIR}")
    print(f"[BOT] Папка отчетов: {config.REPORTS_DIR}")
    print(f"[BOT] Модель Whisper: {config.WHISPER_MODEL}")
    print(f"[BOT] Макс. Reels: {config.MAX_REELS}")
    
    # Создаем приложение
    application = Application.builder().token(config.TELEGRAM_BOT_TOKEN).build()
    
    # Добавляем инициализацию браузера при старте
    application.post_init = init_browser
    application.post_shutdown = shutdown_browser
    
    # Регистрируем обработчики
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("status", status_command))
    application.add_handler(CommandHandler("cancel", cancel_command))
    application.add_handler(CommandHandler("stats", stats_command))  # Быстрый парсинг API
    application.add_handler(CallbackQueryHandler(button_callback))
    
    # Обработка текстовых сообщений (ссылок)
    application.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND, 
        process_instagram_link
    ))
    
    print("[BOT] Бот запущен! Ожидаю сообщения...")
    
    # Запуск
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
