"""
Instagram скрапер через Playwright (браузер)
Работает как настоящий пользователь - меньше блокировок
"""
import os
import re
import asyncio
import json
import sys
from dataclasses import dataclass
from typing import List, Optional
from datetime import datetime
from urllib.parse import urlparse

from playwright.async_api import async_playwright, Browser, Page, BrowserContext
import aiohttp

import config

# Путь к yt-dlp в виртуальном окружении
YTDLP_PATH = os.path.join(os.path.dirname(sys.executable), "yt-dlp.exe")


@dataclass
class ReelData:
    """Данные о Reel"""
    shortcode: str
    url: str
    video_url: Optional[str] = None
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


# Исключения
class InstagramRateLimitError(Exception):
    """Instagram временно заблокировал запросы"""
    pass


class InstagramProfileError(Exception):
    """Ошибка доступа к профилю"""
    pass


class InstagramBrowserScraper:
    """Скрапер Instagram через браузер Playwright"""
    
    def __init__(self):
        self.download_dir = config.DOWNLOADS_DIR
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.logged_in = False
        
        # Путь к сохранённой сессии
        self.session_file = os.path.join(self.download_dir, "instagram_session.json")
        
        # Прокси - отключаем, используем VPN
        self.proxy = None
        print("[Browser] Прокси отключен, используем VPN")
    
    async def start(self):
        """Запуск браузера"""
        if self.browser:
            return
            
        print("[Browser] Запускаю браузер...")
        
        self.playwright = await async_playwright().start()
        
        # Параметры запуска
        launch_options = {
            "headless": True,  # Фоновый режим (невидимый)
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage"
            ]
        }
        
        self.browser = await self.playwright.chromium.launch(**launch_options)
        
        # Создаём контекст
        context_options = {
            "viewport": {"width": 1920, "height": 1080},
            "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "locale": "en-US",
            "timezone_id": "America/New_York"
        }
        
        if self.proxy:
            context_options["proxy"] = self.proxy
        
        # Загружаем сохранённую сессию если есть
        if os.path.exists(self.session_file):
            context_options["storage_state"] = self.session_file
            print(f"[Browser] Загружаю сохранённую сессию: {self.session_file}", flush=True)
            self.logged_in = True  # Считаем что уже залогинены
        
        self.context = await self.browser.new_context(**context_options)
        self.page = await self.context.new_page()
        
        # Убираем признаки автоматизации
        await self.page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
        """)
        
        print("[Browser] Браузер запущен")
    
    async def stop(self):
        """Остановка браузера"""
        if self.browser:
            await self.browser.close()
            await self.playwright.stop()
            self.browser = None
            self.context = None
            self.page = None
            self.logged_in = False
            print("[Browser] Браузер остановлен")
    
    async def login(self, username: str = None, password: str = None):
        """Авторизация в Instagram"""
        if self.logged_in:
            return True
        
        username = username or config.INSTAGRAM_USERNAME
        password = password or config.INSTAGRAM_PASSWORD
        
        if not username or not password:
            print("[Browser] Нет данных для входа")
            return False
        
        await self.start()
        
        print(f"[Browser] Вхожу как @{username}...")
        
        try:
            # Переходим на страницу входа
            await self.page.goto("https://www.instagram.com/accounts/login/", wait_until="domcontentloaded", timeout=60000)
            await asyncio.sleep(3)
            
            # Закрываем окно cookies - пробуем разные варианты кнопок
            print("[Browser] Ищу окно cookies...", flush=True)
            cookie_buttons = [
                'button:has-text("Allow all cookies")',
                'button:has-text("Allow essential and optional cookies")',
                'button:has-text("Decline optional cookies")',
                'button:has-text("Only allow essential cookies")',
                'button:has-text("Accept")',
                'button:has-text("Allow")',
            ]
            
            for selector in cookie_buttons:
                try:
                    btn = await self.page.query_selector(selector)
                    if btn:
                        print(f"[Browser] Нажимаю: {selector}", flush=True)
                        await btn.click()
                        await asyncio.sleep(2)
                        break
                except:
                    pass
            
            # Ждём форму логина
            try:
                await self.page.wait_for_selector('input[name="username"]', timeout=15000)
            except Exception as e:
                # Сохраняем скриншот для отладки
                screenshot_path = os.path.join(self.download_dir, "debug_login.png")
                await self.page.screenshot(path=screenshot_path)
                print(f"[Browser] Скриншот сохранён: {screenshot_path}", flush=True)
                print(f"[Browser] Текущий URL: {self.page.url}", flush=True)
                raise
            
            # Вводим данные
            await self.page.fill('input[name="username"]', username)
            await asyncio.sleep(0.5)
            await self.page.fill('input[name="password"]', password)
            await asyncio.sleep(0.5)
            
            # Нажимаем войти
            await self.page.click('button[type="submit"]')
            
            # Ждём результат
            await asyncio.sleep(5)
            
            # Проверяем успех
            current_url = self.page.url
            
            if "challenge" in current_url:
                print("[Browser] Требуется подтверждение! Проверь Instagram на телефоне.")
                # Ждём подтверждения
                for _ in range(30):  # 30 секунд
                    await asyncio.sleep(1)
                    if "challenge" not in self.page.url:
                        break
            
            # Проверяем вход
            if "login" not in self.page.url and "challenge" not in self.page.url:
                self.logged_in = True
                print(f"[Browser] Успешный вход: @{username}")
                
                # Закрываем уведомления если есть
                try:
                    not_now = await self.page.query_selector('button:has-text("Not Now")')
                    if not_now:
                        await not_now.click()
                except:
                    pass
                
                return True
            else:
                print("[Browser] Не удалось войти")
                return False
                
        except Exception as e:
            print(f"[Browser] Ошибка входа: {e}")
            return False
    
    def _convert_cookies_to_netscape(self, output_file: str):
        """Конвертировать Playwright cookies в Netscape формат для yt-dlp"""
        if not os.path.exists(self.session_file):
            return
        
        try:
            with open(self.session_file, 'r') as f:
                data = json.load(f)
            
            cookies = data.get('cookies', [])
            
            with open(output_file, 'w') as f:
                f.write("# Netscape HTTP Cookie File\n")
                for cookie in cookies:
                    domain = cookie.get('domain', '')
                    if not domain.startswith('.'):
                        domain = '.' + domain
                    include_subdomains = "TRUE"
                    path = cookie.get('path', '/')
                    secure = "TRUE" if cookie.get('secure', False) else "FALSE"
                    expires = int(cookie.get('expires', 0))
                    name = cookie.get('name', '')
                    value = cookie.get('value', '')
                    f.write(f"{domain}\t{include_subdomains}\t{path}\t{secure}\t{expires}\t{name}\t{value}\n")
        except Exception as e:
            print(f"[Browser] Ошибка конвертации cookies: {e}", flush=True)
    
    def _parse_views_text(self, text: str) -> int:
        """Парсить текст просмотров из галереи Instagram
        
        Форматы:
        - "451 тыс." -> 451000
        - "3,8 млн" -> 3800000  
        - "22,6 тыс." -> 22600
        - "1.2M" -> 1200000
        - "500K" -> 500000
        - "12345" -> 12345
        """
        if not text:
            return 0
        
        import re
        
        # Ищем числа с суффиксами
        patterns = [
            # Русские форматы: "3,8 млн", "451 тыс."
            (r'([\d,\.]+)\s*млн', 1000000),
            (r'([\d,\.]+)\s*тыс', 1000),
            # Английские форматы: "3.8M", "451K"
            (r'([\d,\.]+)\s*[Mm]', 1000000),
            (r'([\d,\.]+)\s*[Kk]', 1000),
            # Просто число
            (r'(\d[\d\s,\.]*)', 1),
        ]
        
        for pattern, multiplier in patterns:
            match = re.search(pattern, text)
            if match:
                num_str = match.group(1)
                # Убираем пробелы, заменяем запятую на точку
                num_str = num_str.replace(' ', '').replace(',', '.')
                try:
                    num = float(num_str)
                    return int(num * multiplier)
                except:
                    pass
        
        return 0
    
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
    
    def extract_shortcode_from_url(self, url: str) -> Optional[str]:
        """Извлечь shortcode из ссылки на пост/рил
        
        Поддерживает форматы:
        - https://www.instagram.com/p/DRuUGl_Av2D/
        - https://www.instagram.com/reel/DRuUGl_Av2D/
        - https://instagram.com/p/DRuUGl_Av2D
        """
        patterns = [
            r"instagram\.com/p/([A-Za-z0-9_-]+)",
            r"instagram\.com/reel/([A-Za-z0-9_-]+)",
        ]
        
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        
        return None
    
    def is_single_video_url(self, url: str) -> bool:
        """Проверить, является ли ссылка ссылкой на отдельное видео"""
        return bool(self.extract_shortcode_from_url(url))
    
    async def get_video_author(self, shortcode: str) -> Optional[str]:
        """Получить автора видео по shortcode через браузер"""
        await self.start()
        
        # Исключаем служебные имена и залогиненного пользователя
        excluded = ['instagram', 'explore', 'reels', 'direct', 'accounts', 'p', 'reel', 'stories', 'tags']
        
        # Получаем залогиненного пользователя чтобы исключить его
        logged_user = None
        try:
            cookies = await self.context.cookies()
            for c in cookies:
                if c.get('name') == 'ds_user_id':
                    # Есть cookie - значит залогинены, но username там нет
                    pass
        except:
            pass
        
        try:
            url = f"https://www.instagram.com/reel/{shortcode}/"
            print(f"[Browser] Получаю автора видео {shortcode}...", flush=True)
            
            await self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(5)
            
            page_content = await self.page.content()
            
            # Способ 1: Ищем "user":{"...", "username":"xxx"} в JSON
            # Это самый надёжный способ - автор видео в структуре user
            matches = re.findall(r'"user"\s*:\s*\{[^}]*"username"\s*:\s*"([a-zA-Z][a-zA-Z0-9_.]+)"', page_content)
            if matches:
                # Первый username в структуре "user":{} это автор видео
                for username in matches:
                    if username.lower() not in excluded:
                        print(f"[Browser] Автор (user.username): @{username}", flush=True)
                        return username
            
            # Способ 2: Ищем все "username":"xxx" и берём второй (первый - залогиненный)
            all_usernames = re.findall(r'"username"\s*:\s*"([a-zA-Z][a-zA-Z0-9_.]+)"', page_content)
            unique_usernames = list(dict.fromkeys(all_usernames))  # убираем дубли сохраняя порядок
            for username in unique_usernames:
                if username.lower() not in excluded:
                    # Пропускаем первый (залогиненный), берём следующий
                    continue
            # Если дошли сюда - берём второй уникальный
            valid_usernames = [u for u in unique_usernames if u.lower() not in excluded]
            if len(valid_usernames) >= 2:
                author = valid_usernames[1]  # второй - автор (первый - залогиненный)
                print(f"[Browser] Автор (2й username): @{author}", flush=True)
                return author
            elif len(valid_usernames) == 1:
                author = valid_usernames[0]
                print(f"[Browser] Автор (единственный): @{author}", flush=True)
                return author
            
            print(f"[Browser] Не удалось найти автора", flush=True)
            return None
            
        except Exception as e:
            print(f"[Browser] Ошибка получения автора: {e}", flush=True)
            return None
    
    async def get_single_video_with_views(self, shortcode: str) -> Optional[ReelData]:
        """Получить данные одного видео с просмотрами из галереи автора"""
        
        # 1. Получаем автора видео
        author = await self.get_video_author(shortcode)
        if not author:
            print(f"[Browser] Не удалось определить автора, создаю ReelData без просмотров из галереи", flush=True)
            return ReelData(
                shortcode=shortcode,
                url=f"https://www.instagram.com/reel/{shortcode}/"
            )
        
        # 2. Заходим в галерею автора и ищем это видео
        print(f"[Browser] Ищу видео {shortcode} в галерее @{author}...", flush=True)
        
        await self.start()
        
        try:
            profile_url = f"https://www.instagram.com/{author}/reels/"
            await self.page.goto(profile_url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(4)
            
            # Скроллим и ищем нужное видео
            views = 0
            max_scrolls = 15  # Ищем дольше для одного видео
            
            for scroll in range(max_scrolls):
                # Ищем все ссылки на Reels
                links = await self.page.query_selector_all('a[href*="/reel/"]')
                
                for link in links:
                    href = await link.get_attribute("href")
                    if href and shortcode in href:
                        # Нашли нужное видео! Парсим просмотры
                        try:
                            link_text = await link.inner_text()
                            views = self._parse_views_text(link_text)
                        except:
                            pass
                        
                        if views == 0:
                            try:
                                parent = await link.evaluate_handle("el => el.parentElement")
                                parent_text = await parent.inner_text()
                                views = self._parse_views_text(parent_text)
                            except:
                                pass
                        
                        print(f"[Browser] Найдено видео {shortcode}: {views:,} просмотров", flush=True)
                        
                        return ReelData(
                            shortcode=shortcode,
                            url=f"https://www.instagram.com/reel/{shortcode}/",
                            views=views
                        )
                
                # Скроллим дальше
                await self.page.evaluate("window.scrollBy(0, 800)")
                await asyncio.sleep(1.5)
            
            # Видео не найдено в галерее, но создаём ReelData
            print(f"[Browser] Видео {shortcode} не найдено в галерее, создаю без просмотров", flush=True)
            return ReelData(
                shortcode=shortcode,
                url=f"https://www.instagram.com/reel/{shortcode}/"
            )
            
        except Exception as e:
            print(f"[Browser] Ошибка поиска в галерее: {e}", flush=True)
            return ReelData(
                shortcode=shortcode,
                url=f"https://www.instagram.com/reel/{shortcode}/"
            )
    
    async def get_reels_list(self, username: str, max_count: int = 20) -> List[ReelData]:
        """Получить список Reels с профиля"""
        import sys
        print(f"[Browser] === Начинаю get_reels_list для @{username} ===", flush=True)
        sys.stdout.flush()
        
        # Убедимся что залогинены
        if not self.logged_in:
            print("[Browser] Не залогинен, вызываю login()...", flush=True)
            await self.login()
        else:
            print("[Browser] Уже залогинен", flush=True)
        
        print("[Browser] Вызываю start()...", flush=True)
        await self.start()
        print("[Browser] Браузер готов", flush=True)
        
        # Проверяем что сессия рабочая - заходим на главную
        print("[Browser] Проверяю сессию на главной странице...", flush=True)
        try:
            await self.page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=60000)
            await asyncio.sleep(3)
            
            # Проверяем URL - если редирект на логин, сессия не работает
            current_url = self.page.url
            print(f"[Browser] Текущий URL: {current_url}", flush=True)
            
            if "login" in current_url or "accounts/login" in current_url:
                print("[Browser] Сессия истекла! Нужно перелогиниться.", flush=True)
                self.logged_in = False
                await self.login()
        except Exception as e:
            print(f"[Browser] Ошибка проверки сессии: {e}", flush=True)
        
        reels = []
        
        try:
            # Переходим на страницу Reels профиля
            profile_url = f"https://www.instagram.com/{username}/reels/"
            print(f"[Browser] Загружаю {profile_url}...", flush=True)
            
            try:
                await self.page.goto(profile_url, wait_until="domcontentloaded", timeout=60000)
                print("[Browser] Страница загружена, жду контент...", flush=True)
                await asyncio.sleep(5)
            except Exception as nav_error:
                # Сохраняем скриншот при ошибке навигации
                screenshot_path = os.path.join(self.download_dir, "debug_profile.png")
                await self.page.screenshot(path=screenshot_path)
                print(f"[Browser] Скриншот ошибки: {screenshot_path}", flush=True)
                raise nav_error
            
            # Проверяем что профиль существует
            page_content = await self.page.content()
            
            if "Sorry, this page isn't available" in page_content:
                raise InstagramProfileError(f"Профиль @{username} не существует")
            
            if "This account is private" in page_content:
                raise InstagramProfileError(f"Профиль @{username} приватный")
            
            # Ищем Reels на странице и парсим просмотры из галереи
            # Скроллим чтобы загрузить больше
            reels_found = {}  # shortcode -> views
            scroll_attempts = 0
            max_scrolls = 10
            
            while len(reels_found) < max_count and scroll_attempts < max_scrolls:
                # Ищем все элементы Reels в галерее
                # Каждый Reel это ссылка с превью, внутри которой есть текст просмотров
                links = await self.page.query_selector_all('a[href*="/reel/"]')
                
                for link in links:
                    href = await link.get_attribute("href")
                    if href and "/reel/" in href:
                        # Извлекаем shortcode
                        match = re.search(r"/reel/([^/]+)", href)
                        if match:
                            shortcode = match.group(1)
                            if shortcode not in reels_found:
                                # Пробуем найти просмотры в этом элементе
                                views = 0
                                try:
                                    # Ищем текст с просмотрами внутри ссылки
                                    link_text = await link.inner_text()
                                    views = self._parse_views_text(link_text)
                                except:
                                    pass
                                
                                # Если не нашли, ищем в родительском элементе
                                if views == 0:
                                    try:
                                        parent = await link.evaluate_handle("el => el.parentElement")
                                        parent_text = await parent.inner_text()
                                        views = self._parse_views_text(parent_text)
                                    except:
                                        pass
                                
                                reels_found[shortcode] = views
                                print(f"[Browser] Найден Reel: {shortcode} ({views:,} просмотров)")
                                
                                if len(reels_found) >= max_count:
                                    break
                
                if len(reels_found) >= max_count:
                    break
                
                # Скроллим вниз
                await self.page.evaluate("window.scrollBy(0, 1000)")
                await asyncio.sleep(2)
                scroll_attempts += 1
            
            # Создаём объекты ReelData с просмотрами из галереи
            for shortcode, views in list(reels_found.items())[:max_count]:
                reel = ReelData(
                    shortcode=shortcode,
                    url=f"https://www.instagram.com/reel/{shortcode}/",
                    views=views  # Просмотры из галереи!
                )
                reels.append(reel)
            
            print(f"[Browser] Найдено {len(reels)} Reels")
            
        except InstagramProfileError:
            raise
        except Exception as e:
            error_str = str(e)
            if "timeout" in error_str.lower():
                raise InstagramRateLimitError("Таймаут загрузки. Возможно Instagram ограничил доступ.")
            print(f"[Browser] Ошибка: {e}")
        
        return reels
    
    async def _parse_views_from_page(self, reel: ReelData) -> bool:
        """Парсинг просмотров напрямую со страницы через браузер"""
        try:
            print(f"[Browser] Парсинг просмотров {reel.shortcode} через браузер...", flush=True)
            
            await self.page.goto(reel.url, wait_until="networkidle", timeout=45000)
            await asyncio.sleep(4)
            
            page_content = await self.page.content()
            
            # Сначала пробуем найти JSON данные в script тегах
            # Instagram хранит данные в window._sharedData или в script type="application/ld+json"
            
            # Паттерн 1: video_view_count в JSON
            json_views_patterns = [
                r'"video_view_count"\s*:\s*(\d+)',
                r'"play_count"\s*:\s*(\d+)',
                r'"view_count"\s*:\s*(\d+)',
                r'"viewCount"\s*:\s*(\d+)',
                r'"video_play_count"\s*:\s*(\d+)',
                r'"ig_play_count"\s*:\s*(\d+)',
                r'video_view_count\\?":\s*(\d+)',
                r'play_count\\?":\s*(\d+)',
                r'"interactionCount"\s*:\s*"?(\d+)"?',
                r'"userInteractionCount"\s*:\s*"?(\d+)"?',
            ]
            
            for pattern in json_views_patterns:
                matches = re.findall(pattern, page_content)
                if matches:
                    # Берём максимальное значение (просмотров обычно больше всего)
                    for match in matches:
                        try:
                            views = int(match)
                            if views > reel.views:
                                reel.views = views
                                print(f"[Browser] JSON просмотры: {views}", flush=True)
                        except:
                            pass
            
            # Паттерн 2: текстовый формат "1,234 views" или "1.2M views"
            text_views_patterns = [
                r'([\d,\.]+)\s*(?:views|просмотр)',
                r'([\d,\.]+[KkMm]?)\s*(?:views|просмотр)',
                r'(\d+(?:[,\.]\d+)?[KkMm]?)\s+views',
            ]
            
            for pattern in text_views_patterns:
                match = re.search(pattern, page_content, re.IGNORECASE)
                if match and reel.views == 0:
                    views_str = match.group(1).upper()
                    try:
                        # Обрабатываем K и M
                        if 'K' in views_str:
                            views = int(float(views_str.replace('K', '').replace(',', '.')) * 1000)
                        elif 'M' in views_str:
                            views = int(float(views_str.replace('M', '').replace(',', '.')) * 1000000)
                        else:
                            views = int(views_str.replace(',', '').replace('.', ''))
                        if views > 0:
                            reel.views = views
                            print(f"[Browser] Текстовые просмотры: {views}", flush=True)
                            break
                    except:
                        pass
            
            # Ищем лайки в JSON
            likes_patterns = [
                r'"like_count"\s*:\s*(\d+)',
                r'"likeCount"\s*:\s*(\d+)',
                r'"edge_liked_by"\s*:\s*\{\s*"count"\s*:\s*(\d+)',
                r'"edge_media_preview_like"\s*:\s*\{\s*"count"\s*:\s*(\d+)',
                r'like_count\\?":\s*(\d+)',
            ]
            
            for pattern in likes_patterns:
                matches = re.findall(pattern, page_content)
                if matches:
                    for match in matches:
                        try:
                            likes = int(match)
                            if likes > reel.likes:
                                reel.likes = likes
                                print(f"[Browser] JSON лайки: {likes}", flush=True)
                        except:
                            pass
            
            # Ищем комментарии
            comments_patterns = [
                r'"comment_count"\s*:\s*(\d+)',
                r'"edge_media_to_comment"\s*:\s*\{\s*"count"\s*:\s*(\d+)',
                r'"edge_media_to_parent_comment"\s*:\s*\{\s*"count"\s*:\s*(\d+)',
            ]
            
            for pattern in comments_patterns:
                match = re.search(pattern, page_content)
                if match and reel.comments == 0:
                    try:
                        reel.comments = int(match.group(1))
                        print(f"[Browser] Комментарии: {reel.comments}", flush=True)
                    except:
                        pass
            
            # Ищем описание если ещё нет
            if not reel.caption:
                desc_patterns = [
                    r'"caption"\s*:\s*\{[^}]*"text"\s*:\s*"([^"]*)"',
                    r'"edge_media_to_caption"[^}]*"text"\s*:\s*"([^"]*)"',
                    r'"description"\s*:\s*"([^"]*)"',
                ]
                for pattern in desc_patterns:
                    desc_match = re.search(pattern, page_content)
                    if desc_match:
                        reel.caption = desc_match.group(1).encode().decode('unicode_escape')
                        reel.hashtags = re.findall(r'#(\w+)', reel.caption)
                        break
            
            print(f"[Browser] Итог {reel.shortcode}: views={reel.views}, likes={reel.likes}, comments={reel.comments}", flush=True)
            return reel.views > 0
            
        except Exception as e:
            print(f"[Browser] Ошибка парсинга просмотров: {e}", flush=True)
            return False
    
    async def _get_views_via_graphql(self, reel: ReelData) -> bool:
        """Получение просмотров через GraphQL API Instagram"""
        try:
            print(f"[Browser] Пробую GraphQL API для {reel.shortcode}...", flush=True)
            
            # GraphQL endpoint для получения данных о посте
            graphql_url = f"https://www.instagram.com/api/v1/media/{reel.shortcode}/info/"
            
            # Пробуем через браузер (с авторизацией)
            response = await self.page.evaluate(f'''
                async () => {{
                    try {{
                        const res = await fetch("{graphql_url}", {{
                            method: "GET",
                            headers: {{
                                "X-Requested-With": "XMLHttpRequest",
                                "Accept": "application/json"
                            }},
                            credentials: "include"
                        }});
                        return await res.text();
                    }} catch(e) {{
                        return null;
                    }}
                }}
            ''')
            
            if response:
                try:
                    data = json.loads(response)
                    items = data.get('items', [])
                    if items:
                        item = items[0]
                        
                        # Просмотры
                        views = item.get('play_count', 0) or item.get('view_count', 0) or 0
                        if views > reel.views:
                            reel.views = views
                            print(f"[Browser] GraphQL просмотры: {views}", flush=True)
                        
                        # Лайки
                        likes = item.get('like_count', 0)
                        if likes > reel.likes:
                            reel.likes = likes
                        
                        # Комментарии
                        comments = item.get('comment_count', 0)
                        if comments > reel.comments:
                            reel.comments = comments
                        
                        # Описание
                        caption_obj = item.get('caption', {})
                        if caption_obj and not reel.caption:
                            reel.caption = caption_obj.get('text', '')
                            reel.hashtags = re.findall(r'#(\w+)', reel.caption)
                        
                        return True
                except json.JSONDecodeError:
                    pass
            
            # Альтернативный GraphQL endpoint
            alt_url = f"https://www.instagram.com/p/{reel.shortcode}/?__a=1&__d=dis"
            
            response2 = await self.page.evaluate(f'''
                async () => {{
                    try {{
                        const res = await fetch("{alt_url}", {{
                            method: "GET",
                            headers: {{
                                "X-Requested-With": "XMLHttpRequest"
                            }},
                            credentials: "include"
                        }});
                        return await res.text();
                    }} catch(e) {{
                        return null;
                    }}
                }}
            ''')
            
            if response2:
                try:
                    data = json.loads(response2)
                    graphql = data.get('graphql', {}).get('shortcode_media', {})
                    if not graphql:
                        graphql = data.get('items', [{}])[0] if data.get('items') else {}
                    
                    views = graphql.get('video_view_count', 0) or graphql.get('play_count', 0) or 0
                    if views > reel.views:
                        reel.views = views
                        print(f"[Browser] Alt GraphQL просмотры: {views}", flush=True)
                    
                    likes = graphql.get('edge_media_preview_like', {}).get('count', 0) or graphql.get('like_count', 0)
                    if likes > reel.likes:
                        reel.likes = likes
                    
                    return True
                except:
                    pass
            
            return False
            
        except Exception as e:
            print(f"[Browser] GraphQL ошибка: {e}", flush=True)
            return False
    
    async def get_reel_details(self, reel: ReelData) -> bool:
        """Получить детали Reel через yt-dlp + браузер"""
        try:
            # Конвертируем cookies из Playwright в Netscape формат
            cookies_file = os.path.join(self.download_dir, "instagram_cookies.txt")
            self._convert_cookies_to_netscape(cookies_file)
            
            # Используем yt-dlp для получения метаданных
            cmd = [
                YTDLP_PATH,
                "--dump-json",
                "--no-download",
                "--cookies", cookies_file,
                reel.url
            ]
            
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=30)
            
            if process.returncode == 0 and stdout:
                data = json.loads(stdout.decode())
                
                # Сохраняем просмотры из галереи (они уже могут быть заполнены!)
                gallery_views = reel.views
                
                # Извлекаем метрики из yt-dlp
                ytdlp_views = data.get('view_count', 0) or 0
                ytdlp_likes = data.get('like_count', 0) or 0
                ytdlp_comments = data.get('comment_count', 0) or 0
                
                # Просмотры: приоритет галерее, потом yt-dlp
                if ytdlp_views > 0:
                    reel.views = ytdlp_views
                # Если yt-dlp вернул 0, оставляем просмотры из галереи
                
                # Лайки и комменты: обновляем если получили
                if ytdlp_likes > reel.likes:
                    reel.likes = ytdlp_likes
                if ytdlp_comments > reel.comments:
                    reel.comments = ytdlp_comments
                
                # Описание и хештеги
                if not reel.caption:
                    reel.caption = data.get('description', '') or ''
                    reel.hashtags = re.findall(r'#(\w+)', reel.caption)
                
                # Длительность
                if reel.duration == 0:
                    reel.duration = data.get('duration', 0) or 0
                
                # URL видео
                reel.video_url = data.get('url', '')
                
                print(f"[Browser] yt-dlp метрики {reel.shortcode}: views={reel.views} (gallery={gallery_views}), likes={reel.likes}", flush=True)
            
            # Просмотры уже получены из галереи - не тратим время на лишние запросы
            return True
                
        except asyncio.TimeoutError:
            print(f"[Browser] Таймаут yt-dlp (просмотры из галереи: {reel.views})", flush=True)
            return True
        except Exception as e:
            print(f"[Browser] Ошибка yt-dlp: {e} (просмотры из галереи: {reel.views})", flush=True)
            return True
    
    async def download_video(self, reel: ReelData) -> bool:
        """Скачать видео через yt-dlp с авторизацией"""
        import subprocess
        
        try:
            # Создаём папку
            output_dir = os.path.join(self.download_dir, reel.shortcode)
            os.makedirs(output_dir, exist_ok=True)
            
            video_path = os.path.join(output_dir, f"{reel.shortcode}.mp4")
            
            # Конвертируем cookies для yt-dlp
            cookies_file = os.path.join(self.download_dir, "instagram_cookies.txt")
            self._convert_cookies_to_netscape(cookies_file)
            
            # Используем yt-dlp для скачивания с cookies
            cmd = [
                YTDLP_PATH,
                "--quiet",
                "--no-warnings",
                "--cookies", cookies_file,
                "-o", video_path,
                reel.url
            ]
            
            print(f"[Browser] Скачиваю {reel.shortcode} через yt-dlp...", flush=True)
            
            # Запускаем асинхронно
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=120)
            
            if process.returncode == 0 and os.path.exists(video_path):
                reel.video_path = video_path
                print(f"[Browser] Скачано: {reel.shortcode}", flush=True)
                return True
            else:
                # Проверяем может файл с другим расширением
                for ext in ['.mp4', '.webm', '.mkv']:
                    alt_path = os.path.join(output_dir, f"{reel.shortcode}{ext}")
                    if os.path.exists(alt_path):
                        reel.video_path = alt_path
                        print(f"[Browser] Скачано: {reel.shortcode}", flush=True)
                        return True
                
                error_msg = stderr.decode() if stderr else "Unknown error"
                print(f"[Browser] Ошибка скачивания {reel.shortcode}: {error_msg[:100]}", flush=True)
                return False
                        
        except asyncio.TimeoutError:
            print(f"[Browser] Таймаут скачивания {reel.shortcode}", flush=True)
            return False
        except Exception as e:
            print(f"[Browser] Ошибка скачивания {reel.shortcode}: {e}", flush=True)
            return False
    
    async def download_all_reels(self, reels: List[ReelData], progress_callback=None) -> List[ReelData]:
        """Скачать все Reels"""
        downloaded = []
        total = len(reels)
        
        for i, reel in enumerate(reels, 1):
            # Получаем детали
            await self.get_reel_details(reel)
            await asyncio.sleep(1)
            
            # Скачиваем
            success = await self.download_video(reel)
            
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


# Тест
if __name__ == "__main__":
    async def test():
        scraper = InstagramBrowserScraper()
        try:
            await scraper.login()
            reels = await scraper.get_reels_list("instagram", max_count=3)
            print(f"Найдено {len(reels)} reels")
            for r in reels:
                print(f"  - {r.shortcode}")
        finally:
            await scraper.stop()
    
    asyncio.run(test())
