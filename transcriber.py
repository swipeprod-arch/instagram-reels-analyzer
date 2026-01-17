"""
Модуль транскрипции видео через Whisper (локально) с GPU ускорением
"""
import os
import asyncio
from typing import Optional, List, Dict
import tempfile

import imageio_ffmpeg
import torch

import config

# Путь к ffmpeg из imageio
FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()

# Проверяем доступность GPU
CUDA_AVAILABLE = torch.cuda.is_available()


class Transcriber:
    """Транскрипция аудио из видео через Whisper с GPU"""
    
    def __init__(self):
        self.model = None
        self.model_name = config.WHISPER_MODEL
        self._initialized = False
        self.device = "cuda" if CUDA_AVAILABLE else "cpu"
        print(f"[Whisper] Устройство: {self.device.upper()}" + 
              (f" ({torch.cuda.get_device_name(0)})" if CUDA_AVAILABLE else ""))
    
    async def initialize(self):
        """Загрузить модель Whisper"""
        if self._initialized:
            return
        
        print(f"[Whisper] Загружаю модель {self.model_name} на {self.device.upper()}...")
        
        # Загружаем в отдельном потоке чтобы не блокировать
        loop = asyncio.get_event_loop()
        self.model = await loop.run_in_executor(None, self._load_model)
        
        self._initialized = True
        print(f"[Whisper] Модель загружена")
    
    def _load_model(self):
        """Загрузить модель (синхронно)"""
        import whisper
        return whisper.load_model(self.model_name, device=self.device)
    
    async def transcribe_video(self, video_path: str) -> str:
        """Транскрибировать видео"""
        if not self._initialized:
            await self.initialize()
        
        if not os.path.exists(video_path):
            return ""
        
        print(f"[Whisper] Транскрибирую {os.path.basename(video_path)}...")
        
        try:
            # Извлекаем аудио из видео
            audio_path = await self._extract_audio(video_path)
            
            if not audio_path or not os.path.exists(audio_path):
                print(f"[Whisper] Не удалось извлечь аудио")
                return ""
            
            # Транскрибируем в отдельном потоке
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None, 
                self._transcribe_audio,
                audio_path
            )
            
            # Удаляем временный аудио файл
            try:
                os.remove(audio_path)
            except:
                pass
            
            text = result.get("text", "").strip()
            print(f"[Whisper] Готово: {len(text)} символов")
            
            return text
            
        except Exception as e:
            print(f"[Whisper] Ошибка транскрипции: {e}")
            return ""
    
    async def _extract_audio(self, video_path: str) -> Optional[str]:
        """Извлечь аудио из видео через ffmpeg"""
        try:
            # Создаем временный файл для аудио
            audio_path = video_path.replace('.mp4', '_audio.wav')
            
            cmd = [
                FFMPEG_PATH,
                "-i", video_path,
                "-vn",  # без видео
                "-acodec", "pcm_s16le",  # формат для Whisper
                "-ar", "16000",  # частота дискретизации
                "-ac", "1",  # моно
                "-y",  # перезаписать если есть
                audio_path
            ]
            
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            await process.communicate()
            
            if os.path.exists(audio_path):
                return audio_path
            
        except Exception as e:
            print(f"[Whisper] Ошибка извлечения аудио: {e}")
        
        return None
    
    def _transcribe_audio(self, audio_path: str) -> dict:
        """Транскрибировать аудио (синхронно)"""
        return self.model.transcribe(
            audio_path,
            language=None,  # автоопределение языка
            fp16=CUDA_AVAILABLE,  # GPU ускорение если доступно
            verbose=False,  # без лишних логов
            condition_on_previous_text=True,  # лучше для длинного аудио
        )
    
    def format_timestamp(self, seconds: float) -> str:
        """Форматировать секунды в MM:SS"""
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins:02d}:{secs:02d}"
    
    async def transcribe_with_timestamps(self, video_path: str) -> tuple:
        """Транскрибировать видео и вернуть текст + сегменты с таймкодами"""
        if not self._initialized:
            await self.initialize()
        
        if not os.path.exists(video_path):
            return "", []
        
        print(f"[Whisper] Транскрибирую {os.path.basename(video_path)} с таймкодами...")
        
        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None, 
                self._transcribe_audio,
                video_path  # Whisper может работать напрямую с видео
            )
            
            # Полный текст
            full_text = result.get("text", "").strip()
            
            # Сегменты с таймкодами
            segments = []
            for seg in result.get("segments", []):
                segments.append({
                    "start": seg["start"],
                    "end": seg["end"],
                    "text": seg["text"].strip(),
                    "time_label": f"[{self.format_timestamp(seg['start'])} - {self.format_timestamp(seg['end'])}]"
                })
            
            # Формируем текст с таймкодами для анализа
            timestamped_text = ""
            for seg in segments:
                timestamped_text += f"{seg['time_label']}: {seg['text']}\n"
            
            print(f"[Whisper] Готово: {len(full_text)} символов, {len(segments)} сегментов")
            
            return full_text, timestamped_text, segments
            
        except Exception as e:
            print(f"[Whisper] Ошибка транскрипции: {e}")
            return "", "", []
    
    async def transcribe_batch(self, video_paths: list, 
                               progress_callback=None) -> dict:
        """Транскрибировать несколько видео"""
        results = {}
        total = len(video_paths)
        
        for i, path in enumerate(video_paths, 1):
            text = await self.transcribe_video(path)
            results[path] = text
            
            if progress_callback:
                await progress_callback(i, total, os.path.basename(path))
        
        return results


# Тестирование
if __name__ == "__main__":
    async def test():
        t = Transcriber()
        await t.initialize()
        print("Whisper готов к работе")
    
    asyncio.run(test())
