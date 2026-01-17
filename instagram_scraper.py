"""
Модуль для скачивания Instagram Reels через Instaloader
"""
import os
import re
import asyncio
from dataclasses import dataclass
from typing import List, Optional
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

import instaloader
import imageio_ffmpeg

import config

# Путь к ffmpeg из imageio
FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()

# Executor для запуска синхронного кода instaloader
executor = ThreadPoolExecutor(max_workers=2)


# Исключения для обработки ошибок Instagram
class InstagramRateLimitError(Exception):
    """Instagram временно заблокировал запросы (401/429)"""
    pass


class InstagramProfileError(Exception):
    """Ошибка доступа к профилю (не существует, приватный)"""
    pass


@dataclass
class ReelData:
    """Данные о Reel"""
    shortcode: str
    url: str
    video_path: Optional[str] = None
    thumbnail_path: Optional[str] = None
    
    # Метрики
    views: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    
    # Информация
    caption: str = ""
    hashtags: List[str] = None
    duration: float = 0.0
    posted_at: Optional[datetime] = None
    
    # Анализ
    transcript: str = ""
    analysis: str = ""
    
    def __post_init__(self):
        if self.hashtags is None:
            self.hashtags = []
    
    @property
    def engagement_rate(self) -> float:
        if self.views == 0:
            return 0.0
        return ((self.likes + self.comments + self.shares) / self.views) * 100
    
    def to_dict(self) -> dict:
        return {
            "shortcode": self.shortcode,
            "url": self.url,
            "views": self.views,
            "likes": self.likes,
            "comments": self.comments,
            "shares": self.shares,
            "engagement_rate": round(self.engagement_rate, 2),
            "caption": self.caption[:200] + "..." if len(self.caption) > 200 else self.caption,
            "hashtags": ", ".join(self.hashtags),
            "duration_sec": round(self.duration, 1),
            "posted_at": self.posted_at.isoformat() if self.posted_at else "",
            "transcript": self.transcript,
            "analysis": self.analysis
        }


class InstagramScraper:
    """Скачивание Instagram Reels через Instaloader"""
    
    def __init__(self):
        self.download_dir = config.DOWNLOADS_DIR
        self.proxy_index = 0
        self.proxies = getattr(config, 'PROXIES', [])
        
        self.loader = instaloader.Instaloader(
            download_videos=True,
            download_video_thumbnails=True,
            download_comments=False,
            save_metadata=False,
            compress_json=False,
            post_metadata_txt_pattern='',
            max_connection_attempts=3
        )
        
        # Устанавливаем прокси
        if self.proxies:
            self._set_proxy()
        
        # Авторизация
        if config.INSTAGRAM_USERNAME and config.INSTAGRAM_PASSWORD:
            self._login()
    
    def _set_proxy(self):
        """Установить прокси для requests сессии (SOCKS5)"""
        if not self.proxies:
            return
        
        proxy_str = self.proxies[self.proxy_index % len(self.proxies)]
        parts = proxy_str.split(':')
        
        if len(parts) == 4:
            ip, port, user, pwd = parts
            # Используем SOCKS5 для мобильных прокси
            proxy_url = f"socks5://{user}:{pwd}@{ip}:{port}"
        else:
            proxy_url = f"socks5://{proxy_str}"
        
        self.loader.context._session.proxies = {
            'http': proxy_url,
            'https': proxy_url
        }
        print(f"[Instagram] Прокси SOCKS5: {ip}:{port}")
    
    def _rotate_proxy(self):
        """Переключиться на следующий прокси"""
        if not self.proxies:
            return
        
        self.proxy_index += 1
        self._set_proxy()
        print(f"[Instagram] Ротация прокси #{self.proxy_index % len(self.proxies) + 1}")
    
    def _login(self):
        """Авторизация в Instagram"""
        import os
        
        session_file = os.path.join(config.DOWNLOADS_DIR, f'session-{config.INSTAGRAM_USERNAME}')
        
        # Пробуем загрузить сохраненную сессию
        if os.path.exists(session_file):
            try:
                self.loader.load_session_from_file(config.INSTAGRAM_USERNAME, session_file)
                print(f"[Instagram] Сессия загружена для @{config.INSTAGRAM_USERNAME}")
                return
            except Exception as e:
                print(f"[Instagram] Не удалось загрузить сессию: {e}")
        
        # Логинимся
        try:
            self.loader.login(config.INSTAGRAM_USERNAME, config.INSTAGRAM_PASSWORD)
            # Сохраняем сессию
            self.loader.save_session_to_file(session_file)
            print(f"[Instagram] Авторизация успешна: @{config.INSTAGRAM_USERNAME}")
        except instaloader.exceptions.BadCredentialsException:
            print("[Instagram] Неверный логин или пароль!")
        except instaloader.exceptions.TwoFactorAuthRequiredException:
            print("[Instagram] Требуется двухфакторная аутентификация!")
        except Exception as e:
            print(f"[Instagram] Ошибка авторизации: {e}")
    
    def extract_username(self, url_or_username: str) -> str:
        """Извлечь username из URL"""
        patterns = [
            r"instagram\.com/([^/?]+)",
            r"instagram\.com/reels?/([^/?]+)",
            r"^@?([a-zA-Z0-9_.]+)$"
        ]
        
        for pattern in patterns:
            match = re.search(pattern, url_or_username)
            if match:
                username = match.group(1)
                return username.lstrip("@")
        
        return url_or_username.lstrip("@")
    
    def _get_reels_sync(self, username: str, max_count: int) -> List[ReelData]:
        """Синхронное получение Reels (для запуска в executor)"""
        reels = []
        
        # Пробуем с ротацией прокси при ошибках
        max_retries = min(len(self.proxies), 3) if self.proxies else 1
        
        for attempt in range(max_retries):
            try:
                profile = instaloader.Profile.from_username(self.loader.context, username)
                print(f"[Instagram] Профиль найден: @{profile.username}, постов: {profile.mediacount}")
                break
            except instaloader.exceptions.ConnectionException as e:
                error_str = str(e)
                if '401' in error_str or 'wait' in error_str.lower() or 'Unauthorized' in error_str:
                    print(f"[Instagram] Блокировка 401, попытка {attempt+1}/{max_retries}")
                    if self.proxies and attempt < max_retries - 1:
                        self._rotate_proxy()
                        # Переавторизуемся с новым прокси
                        if config.INSTAGRAM_USERNAME:
                            try:
                                self.loader.login(config.INSTAGRAM_USERNAME, config.INSTAGRAM_PASSWORD)
                            except:
                                pass
                        continue
                    else:
                        # Бросаем специальное исключение для обработки в боте
                        raise InstagramRateLimitError("Instagram временно заблокировал запросы. Подожди 5-10 минут.")
                else:
                    raise e
            except instaloader.exceptions.ProfileNotExistsException:
                raise InstagramProfileError(f"Профиль @{username} не существует")
            except instaloader.exceptions.PrivateProfileNotFollowedException:
                raise InstagramProfileError(f"Профиль @{username} приватный")
            except Exception as e:
                error_str = str(e)
                if '401' in error_str or 'wait' in error_str.lower():
                    raise InstagramRateLimitError("Instagram временно заблокировал запросы. Подожди 5-10 минут.")
                raise e
        else:
            raise InstagramRateLimitError("Не удалось подключиться к Instagram. Подожди несколько минут.")
        
        try:
            
            count = 0
            for post in profile.get_posts():
                # Берем только видео (Reels)
                if post.is_video:
                    reel = ReelData(
                        shortcode=post.shortcode,
                        url=f"https://www.instagram.com/reel/{post.shortcode}/",
                        views=post.video_view_count or 0,
                        likes=post.likes or 0,
                        comments=post.comments or 0,
                        caption=post.caption or "",
                        duration=post.video_duration or 0,
                        posted_at=post.date_utc
                    )
                    
                    # Извлекаем хештеги
                    if reel.caption:
                        reel.hashtags = re.findall(r'#(\w+)', reel.caption)
                    
                    reels.append(reel)
                    count += 1
                    print(f"[Instagram] Найден Reel {count}: {reel.shortcode} ({reel.views:,} просмотров)")
                    
                    if count >= max_count:
                        break
                        
        except instaloader.exceptions.ProfileNotExistsException:
            print(f"[Instagram] Профиль @{username} не существует")
        except instaloader.exceptions.PrivateProfileNotFollowedException:
            print(f"[Instagram] Профиль @{username} приватный")
        except Exception as e:
            print(f"[Instagram] Ошибка: {e}")
        
        return reels
    
    async def get_reels_list(self, username: str, max_count: int = 20) -> List[ReelData]:
        """Получить список Reels аккаунта"""
        print(f"[Instagram] Получаю Reels для @{username}...")
        
        loop = asyncio.get_event_loop()
        reels = await loop.run_in_executor(
            executor,
            self._get_reels_sync,
            username,
            max_count
        )
        
        print(f"[Instagram] Найдено {len(reels)} Reels")
        return reels
    
    def _download_reel_sync(self, reel: ReelData) -> bool:
        """Синхронное скачивание Reel"""
        try:
            post = instaloader.Post.from_shortcode(self.loader.context, reel.shortcode)
            
            output_dir = os.path.join(self.download_dir, reel.shortcode)
            os.makedirs(output_dir, exist_ok=True)
            
            # Скачиваем
            self.loader.download_post(post, target=output_dir)
            
            # Ищем скачанные файлы
            for f in os.listdir(output_dir):
                filepath = os.path.join(output_dir, f)
                if f.endswith('.mp4'):
                    reel.video_path = filepath
                    # Получаем длительность
                    if reel.duration == 0:
                        reel.duration = self._get_video_duration(filepath)
                elif f.endswith(('.jpg', '.png', '.webp')):
                    reel.thumbnail_path = filepath
            
            return reel.video_path is not None
            
        except Exception as e:
            print(f"[Instagram] Ошибка скачивания {reel.shortcode}: {e}")
            return False
    
    def _get_video_duration(self, video_path: str) -> float:
        """Получить длительность видео"""
        try:
            from moviepy import VideoFileClip
            clip = VideoFileClip(video_path)
            duration = clip.duration
            clip.close()
            return duration
        except:
            return 0.0
    
    async def download_reel(self, reel: ReelData) -> bool:
        """Скачать одно видео"""
        print(f"[Instagram] Скачиваю {reel.shortcode}...")
        
        loop = asyncio.get_event_loop()
        success = await loop.run_in_executor(
            executor,
            self._download_reel_sync,
            reel
        )
        
        if success:
            print(f"[Instagram] Скачано: {reel.shortcode}")
        else:
            print(f"[Instagram] Не удалось скачать: {reel.shortcode}")
        
        return success
    
    async def download_all_reels(self, reels: List[ReelData], 
                                  progress_callback=None) -> List[ReelData]:
        """Скачать все Reels"""
        downloaded = []
        total = len(reels)
        
        for i, reel in enumerate(reels, 1):
            success = await self.download_reel(reel)
            
            if success:
                downloaded.append(reel)
            
            if progress_callback:
                await progress_callback(i, total, reel.shortcode, success)
            
            # Пауза между скачиваниями
            await asyncio.sleep(2)
        
        return downloaded
    
    def cleanup_downloads(self, reels: List[ReelData]):
        """Очистить скачанные файлы"""
        import shutil
        
        for reel in reels:
            if reel.video_path and os.path.exists(reel.video_path):
                folder = os.path.dirname(reel.video_path)
                try:
                    shutil.rmtree(folder)
                except:
                    pass


# Тестирование
if __name__ == "__main__":
    async def test():
        scraper = InstagramScraper()
        reels = await scraper.get_reels_list("instagram", max_count=3)
        print(f"Найдено {len(reels)} reels")
        for r in reels:
            print(f"  - {r.shortcode}: {r.views:,} views")
    
    asyncio.run(test())
