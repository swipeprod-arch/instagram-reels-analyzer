"""
Модуль анализа видео через GPT (GPTunnel API)
"""
import os
import base64
import asyncio
import aiohttp
from typing import List, Optional
from dataclasses import dataclass

import imageio_ffmpeg

import config
from instagram_scraper import ReelData

# Путь к ffmpeg из imageio
FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()


class VideoAnalyzer:
    """Анализ видео через GPT (GPTunnel)"""
    
    def __init__(self):
        self.api_key = config.OPENAI_API_KEY
        self.api_url = f"{config.OPENAI_BASE_URL}/chat/completions"
        self.model = config.GPT_MODEL
    
    async def _make_request(self, messages: list, max_tokens: int = 1000) -> str:
        """Отправить запрос к GPTunnel API"""
        headers = {
            "Authorization": self.api_key,
            "Content-Type": "application/json"
        }
        
        data = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.post(self.api_url, headers=headers, json=data, timeout=aiohttp.ClientTimeout(total=120)) as response:
                if response.status == 200:
                    result = await response.json()
                    return result["choices"][0]["message"]["content"]
                else:
                    error_text = await response.text()
                    raise Exception(f"API Error {response.status}: {error_text}")
    
    async def extract_frames_with_time(self, video_path: str, interval: float = 1.0) -> List[dict]:
        """Извлечь кадры из видео каждые N секунд с информацией о времени"""
        if not os.path.exists(video_path):
            return []
        
        frames = []
        output_dir = os.path.dirname(video_path)
        
        try:
            # Извлекаем кадры через ffmpeg каждые interval секунд
            cmd = [
                FFMPEG_PATH,
                "-i", video_path,
                "-vf", f"fps=1/{interval},scale=640:-1",
                "-q:v", "3",
                "-y",
                os.path.join(output_dir, "frame_%03d.jpg")
            ]
            
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            await process.communicate()
            
            # Собираем кадры с информацией о времени
            for i in range(1, 100):  # максимум 100 кадров
                frame_path = os.path.join(output_dir, f"frame_{i:03d}.jpg")
                if os.path.exists(frame_path):
                    with open(frame_path, "rb") as f:
                        frame_base64 = base64.b64encode(f.read()).decode("utf-8")
                    
                    time_sec = (i - 1) * interval
                    frames.append({
                        "time": time_sec,
                        "time_label": self._format_time(time_sec),
                        "base64": frame_base64
                    })
                    os.remove(frame_path)
                else:
                    break
            
            print(f"[Analyzer] Извлечено {len(frames)} кадров (каждые {interval}с)")
            
        except Exception as e:
            print(f"[Analyzer] Ошибка извлечения кадров: {e}")
        
        return frames
    
    def _format_time(self, seconds: float) -> str:
        """Форматировать секунды в MM:SS"""
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins:02d}:{secs:02d}"
    
    async def analyze_reel(self, reel: ReelData, timestamped_transcript: str = "") -> str:
        """Проанализировать один Reel с визуальным анализом и создать сценарий"""
        if not reel.video_path or not os.path.exists(reel.video_path):
            return "Видео недоступно для анализа"
        
        print(f"[Analyzer] Анализирую {reel.shortcode} (сценарий + визуал)...")
        
        # Извлекаем кадры каждую секунду
        frames = await self.extract_frames_with_time(reel.video_path, interval=1.0)
        
        # Используем транскрипцию с таймкодами если есть
        transcript_for_prompt = timestamped_transcript if timestamped_transcript else reel.transcript
        
        # Формируем промпт для Gemini
        prompt = f"""Ты эксперт по вирусному контенту. Проанализируй это видео покадрово.

ТРАНСКРИПЦИЯ (по времени):
{transcript_for_prompt if transcript_for_prompt else "Нет речи или текст не распознан"}

МЕТРИКИ:
- Просмотры: {reel.views:,}
- Лайки: {reel.likes:,}  
- ER: {reel.engagement_rate:.2f}%
- Длительность: {reel.duration:.1f} сек

ОПИСАНИЕ: {reel.caption[:300] if reel.caption else "Нет"}

Ответь СТРОГО по структуре:

===СУТЬ===
О чём видео? Какую идею/эмоцию/ценность автор хочет донести до зрителя? (2-3 предложения)

===УСПЕХ===
Разбери ТЕХНИКИ и ПРИЁМЫ, которые делают видео цепляющим:

КРЮЧОК (первые 1-3 сек):
- Что заставляет остановить скролл?
- Какой приём использован (вопрос, шок, интрига, действие)?

УДЕРЖАНИЕ:
- Как автор держит внимание на протяжении видео?
- Какие визуальные/звуковые переходы между кадрами?
- Где и как меняется динамика?

ЗАВЕРШЕНИЕ:
- Как закончено видео? Есть ли призыв к действию?
- Почему хочется пересмотреть или поделиться?

===СЦЕНАРИЙ===
Посекундный разбор. Для КАЖДОЙ секунды опиши:

00:00
КАДР: [что в кадре, крупность плана, движение камеры]
ИЗМЕНЕНИЕ: [что изменилось с прошлого кадра — новый объект, смена плана, движение]
ТЕКСТ/ГОЛОС: [что говорится]
ПРИЁМ: [какая техника использована — интрига, демонстрация, эмоция]

00:01
... и так далее для каждой секунды

Отвечай на русском. ОБЯЗАТЕЛЬНО используй разделители ===СУТЬ===, ===УСПЕХ===, ===СЦЕНАРИЙ==="""
        
        try:
            # Формируем сообщение с кадрами и их таймкодами
            content = [{"type": "text", "text": prompt}]
            
            # Добавляем кадры с указанием времени
            for frame in frames:
                content.append({
                    "type": "text", 
                    "text": f"--- Кадр на {frame['time_label']} ---"
                })
                content.append({
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{frame['base64']}",
                        "detail": "low"
                    }
                })
            
            messages = [{"role": "user", "content": content}]
            analysis = await self._make_request(messages, max_tokens=2500)
            print(f"[Analyzer] Готово: {reel.shortcode}")
            return analysis
            
        except Exception as e:
            print(f"[Analyzer] Ошибка анализа {reel.shortcode}: {e}")
            # Fallback на текстовый анализ без картинок
            try:
                print(f"[Analyzer] Пробую без картинок...")
                messages = [{"role": "user", "content": prompt}]
                return await self._make_request(messages, max_tokens=1500)
            except Exception as e2:
                return f"Ошибка анализа: {str(e2)}"
    
    async def analyze_account_patterns(self, reels: List[ReelData]) -> str:
        """Проанализировать паттерны всего аккаунта"""
        if not reels:
            return "Нет данных для анализа"
        
        print(f"[Analyzer] Анализирую паттерны {len(reels)} видео...")
        
        # Собираем статистику
        total_views = sum(r.views for r in reels)
        avg_views = total_views / len(reels) if reels else 0
        
        # Определяем "залетевшие" видео
        viral_reels = [r for r in reels if r.views > avg_views * 1.5]
        
        # Формируем сводку
        summary = "СВОДКА ПО АККАУНТУ:\n\n"
        
        for i, reel in enumerate(reels, 1):
            is_viral = "[VIRAL]" if reel in viral_reels else ""
            summary += f"""{i}. {reel.shortcode} {is_viral}
   Просмотры: {reel.views:,} | Лайки: {reel.likes:,} | ER: {reel.engagement_rate:.1f}%
   Длина: {reel.duration:.0f}с | Хештеги: {len(reel.hashtags)}
   Описание: {reel.caption[:80] if reel.caption else 'Нет'}...
"""
        
        prompt = f"""Ты эксперт по вирусному контенту Instagram. Проанализируй паттерны успешных Reels этого аккаунта.

{summary}

ЗАЛЕТЕВШИЕ ВИДЕО (просмотры выше среднего в 1.5+ раза): {len(viral_reels)} из {len(reels)}
СРЕДНИЕ ПРОСМОТРЫ: {avg_views:,.0f}

Дай развернутый анализ:

1. ОБЩИЕ ПАТТЕРНЫ УСПЕХА
   - Что общего у видео с высокими просмотрами?
   - Оптимальная длительность видео
   - Какие темы/форматы работают лучше?

2. ЧТО НЕ РАБОТАЕТ
   - Почему некоторые видео не набирают просмотров?
   - Какие ошибки допускает автор?
   
3. РЕКОМЕНДАЦИИ ДЛЯ СОЗДАНИЯ ВИРУСНОГО КОНТЕНТА
   - Конкретные советы на основе данных
   - Что повторить из успешных видео
   - Какие эксперименты стоит попробовать

Отвечай на русском, структурированно и по делу."""

        try:
            messages = [{"role": "user", "content": prompt}]
            return await self._make_request(messages, max_tokens=2000)
            
        except Exception as e:
            print(f"[Analyzer] Ошибка анализа паттернов: {e}")
            return f"Ошибка анализа: {str(e)}"
    
    async def analyze_all_reels(self, reels: List[ReelData], 
                                 progress_callback=None) -> List[ReelData]:
        """Проанализировать все Reels"""
        total = len(reels)
        
        for i, reel in enumerate(reels, 1):
            reel.analysis = await self.analyze_reel(reel)
            
            if progress_callback:
                await progress_callback(i, total, reel.shortcode)
            
            # Пауза между запросами
            await asyncio.sleep(1)
        
        return reels


# Тестирование
if __name__ == "__main__":
    async def test():
        analyzer = VideoAnalyzer()
        # Тест API
        try:
            result = await analyzer._make_request(
                [{"role": "user", "content": "Привет! Скажи 'работает' если ты меня слышишь."}],
                max_tokens=50
            )
            print(f"API ответ: {result}")
        except Exception as e:
            print(f"Ошибка: {e}")
    
    asyncio.run(test())
