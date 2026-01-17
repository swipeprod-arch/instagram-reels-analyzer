# -*- coding: utf-8 -*-
"""
Парсер Instagram через Bright Data API
"""

import aiohttp
import asyncio
import json
import re
import os
from datetime import datetime
from typing import Optional, List, Dict, Callable
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill

import config


class BrightDataParser:
    """Парсер Instagram Reels через Bright Data API"""
    
    def __init__(self):
        self.api_key = config.BRIGHTDATA_API_KEY
        self.dataset_id = config.BRIGHTDATA_DATASET_ID
        self.base_url = "https://api.brightdata.com/datasets/v3"
        
    def extract_username(self, text: str) -> Optional[str]:
        """Извлекает username из ссылки или текста"""
        text = text.strip()
        
        # instagram.com/username
        match = re.search(r'instagram\.com/([a-zA-Z0-9_.]+)', text)
        if match:
            username = match.group(1)
            if username not in ['p', 'reel', 'reels', 'stories', 'explore']:
                return username
        
        # @username
        if text.startswith('@'):
            return text[1:]
        
        # Просто username
        if re.match(r'^[a-zA-Z0-9_.]+$', text):
            return text
            
        return None
    
    async def parse_reels(self, username: str, max_reels: int = 500,
                          progress_callback: Optional[Callable] = None) -> Optional[List[Dict]]:
        """
        Парсит все рилсы аккаунта через Bright Data API
        
        Args:
            username: Instagram username
            max_reels: Максимум рилсов для парсинга
            progress_callback: Функция для обновления прогресса
            
        Returns:
            Список рилсов с метриками или None при ошибке
        """
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        body = {
            "input": [{
                "url": f"https://www.instagram.com/{username}",
                "num_of_posts": max_reels
            }]
        }
        
        url = f"{self.base_url}/scrape?dataset_id={self.dataset_id}&notify=false&include_errors=true&type=discover_new&discover_by=url_all_reels"
        
        try:
            async with aiohttp.ClientSession() as session:
                # Отправляем запрос
                if progress_callback:
                    await progress_callback("Отправляю запрос к Bright Data...")
                    
                async with session.post(url, headers=headers, json=body) as resp:
                    if resp.status != 200:
                        error_text = await resp.text()
                        print(f"[BrightData] Ошибка API: {resp.status} - {error_text}")
                        return None
                    
                    result = await resp.json()
                
                # Проверяем ответ
                if isinstance(result, list):
                    # Данные получены сразу
                    return result
                
                # Асинхронный запрос - нужно ждать
                snapshot_id = result.get('snapshot_id')
                if not snapshot_id:
                    print(f"[BrightData] Нет snapshot_id в ответе: {result}")
                    return None
                
                if progress_callback:
                    await progress_callback(f"Запрос принят, жду данные...")
                
                # Ждём готовности данных
                status_url = f"{self.base_url}/snapshot/{snapshot_id}?format=json"
                max_attempts = 60  # 5 минут максимум
                
                for attempt in range(max_attempts):
                    await asyncio.sleep(5)  # Проверяем каждые 5 секунд
                    
                    async with session.get(status_url, headers={"Authorization": f"Bearer {self.api_key}"}) as status_resp:
                        if status_resp.status == 200:
                            content_type = status_resp.headers.get('Content-Type', '')
                            
                            if 'application/json' in content_type:
                                data = await status_resp.json()
                                
                                # Если это статус
                                if isinstance(data, dict) and 'status' in data:
                                    status = data.get('status')
                                    if status == 'ready':
                                        # Данные готовы, но нужно загрузить
                                        pass
                                    elif status in ['running', 'starting']:
                                        if progress_callback:
                                            await progress_callback(f"Сбор данных... ({attempt * 5} сек)")
                                        continue
                                    else:
                                        print(f"[BrightData] Неожиданный статус: {status}")
                                        return None
                                
                                # Это уже данные
                                if isinstance(data, list):
                                    return data
                            else:
                                # Данные в другом формате
                                text = await status_resp.text()
                                return self._parse_ndjson(text)
                        else:
                            if progress_callback:
                                await progress_callback(f"Ожидаю данные... ({attempt * 5} сек)")
                
                print("[BrightData] Таймаут ожидания данных")
                return None
                
        except Exception as e:
            print(f"[BrightData] Ошибка: {e}")
            return None
    
    def _parse_ndjson(self, text: str) -> List[Dict]:
        """Парсит NDJSON или последовательность JSON объектов"""
        reels = []
        
        try:
            # Пробуем как обычный JSON массив
            data = json.loads(text)
            if isinstance(data, list):
                return data
            return [data]
        except:
            pass
        
        # Парсим как последовательность JSON
        decoder = json.JSONDecoder()
        idx = 0
        
        while idx < len(text):
            while idx < len(text) and text[idx] in ' \t\n\r':
                idx += 1
            if idx >= len(text):
                break
            if text[idx] == '{':
                try:
                    obj, end_idx = decoder.raw_decode(text, idx)
                    if isinstance(obj, dict) and 'url' in obj:
                        reels.append(obj)
                    idx = end_idx
                except json.JSONDecodeError:
                    idx += 1
            else:
                idx += 1
        
        return reels
    
    def _clean_text(self, text: str) -> str:
        """Очищает текст от битых символов"""
        if not text:
            return '-'
        cleaned = ''
        for char in text:
            code = ord(char)
            if 32 <= code <= 126:  # ASCII
                cleaned += char
            elif 0x0400 <= code <= 0x04FF:  # Кириллица
                cleaned += char
            elif 0x2000 <= code <= 0x2BFF:  # Unicode символы
                cleaned += char
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        return cleaned if cleaned else '-'
    
    def create_excel_report(self, username: str, reels: List[Dict]) -> str:
        """
        Создаёт Excel отчёт из данных рилсов
        
        Args:
            username: Instagram username
            reels: Список рилсов
            
        Returns:
            Путь к созданному файлу
        """
        wb = Workbook()
        ws1 = wb.active
        ws1.title = "Все рилсы"
        
        # Подготавливаем данные
        posts_data = []
        for reel in reels:
            try:
                dt_str = reel.get('date_posted', '')
                if dt_str:
                    dt = datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
                    date_formatted = dt.strftime('%Y-%m-%d %H:%M')
                else:
                    date_formatted = ''
                
                posts_data.append({
                    'Дата': date_formatted,
                    'Просмотры': reel.get('views', 0) or 0,
                    'Воспроизв.': reel.get('video_play_count', 0) or 0,
                    'Лайки': reel.get('likes', 0) or 0,
                    'Комменты': reel.get('num_comments', 0) or 0,
                    'Описание': self._clean_text(reel.get('description') or '')[:100],
                    'Ссылка': reel.get('url', '')
                })
            except:
                continue
        
        if not posts_data:
            return None
        
        # Сортируем по дате
        posts_data.sort(key=lambda x: x['Дата'], reverse=True)
        
        # Заголовки
        headers = ['№', 'Дата', 'Просмотры', 'Воспроизв.', 'Лайки', 'Комменты', 'Описание', 'Ссылка']
        ws1.append(headers)
        
        # Данные
        for i, row_data in enumerate(posts_data, 1):
            ws1.append([
                i, row_data['Дата'], row_data['Просмотры'], row_data['Воспроизв.'],
                row_data['Лайки'], row_data['Комменты'], row_data['Описание'], row_data['Ссылка']
            ])
        
        # Форматирование
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF", size=11)
        
        for cell in ws1[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center', vertical='center')
        
        # Ссылки кликабельные
        for row in range(2, len(posts_data) + 2):
            cell = ws1.cell(row=row, column=8)
            if cell.value:
                cell.hyperlink = cell.value
                cell.font = Font(color="0563C1", underline="single")
            # Форматирование чисел
            for col in [3, 4, 5, 6]:
                ws1.cell(row=row, column=col).number_format = '#,##0'
        
        # Ширина столбцов
        ws1.column_dimensions['A'].width = 6
        ws1.column_dimensions['B'].width = 18
        ws1.column_dimensions['C'].width = 14
        ws1.column_dimensions['D'].width = 14
        ws1.column_dimensions['E'].width = 10
        ws1.column_dimensions['F'].width = 12
        ws1.column_dimensions['G'].width = 50
        ws1.column_dimensions['H'].width = 45
        
        ws1.auto_filter.ref = f"A1:H{len(posts_data) + 1}"
        ws1.freeze_panes = "A2"
        
        # === ЛИСТ 2: Статистика ===
        ws2 = wb.create_sheet("Статистика")
        
        total_views = sum(p['Просмотры'] for p in posts_data)
        total_plays = sum(p['Воспроизв.'] for p in posts_data)
        total_likes = sum(p['Лайки'] for p in posts_data)
        total_comments = sum(p['Комменты'] for p in posts_data)
        
        avg_views = total_views / len(posts_data) if posts_data else 0
        avg_plays = total_plays / len(posts_data) if posts_data else 0
        
        sorted_by_views = sorted(posts_data, key=lambda x: x['Просмотры'], reverse=True)
        
        stats = [
            ['Метрика', 'Значение'],
            ['Аккаунт', f'@{username}'],
            ['Всего рилсов', len(posts_data)],
            ['Сумма воспроизведений', total_plays],
            ['Среднее воспроизведений', round(avg_plays)],
            ['Сумма просмотров', total_views],
            ['Среднее просмотров', round(avg_views)],
            ['Сумма лайков', total_likes],
            ['Сумма комментариев', total_comments],
            ['Макс просмотров', sorted_by_views[0]['Просмотры'] if sorted_by_views else 0],
            ['Мин просмотров', sorted_by_views[-1]['Просмотры'] if sorted_by_views else 0],
            ['Engagement Rate', f"{(total_likes/total_views*100):.2f}%" if total_views > 0 else '-'],
            ['Дата парсинга', datetime.now().strftime('%Y-%m-%d %H:%M:%S')]
        ]
        
        for row in stats:
            ws2.append(row)
        
        for cell in ws2[1]:
            cell.fill = header_fill
            cell.font = header_font
        
        for row in range(3, 12):
            cell = ws2.cell(row=row, column=2)
            if isinstance(cell.value, (int, float)):
                cell.number_format = '#,##0'
        
        ws2.column_dimensions['A'].width = 25
        ws2.column_dimensions['B'].width = 25
        
        # === ЛИСТ 3: ТОП-10 ===
        ws3 = wb.create_sheet("ТОП-10")
        ws3.append(['Место', 'Просмотры', 'Лайки', 'Комменты', 'Дата', 'Ссылка'])
        
        for cell in ws3[1]:
            cell.fill = header_fill
            cell.font = header_font
        
        for i, reel in enumerate(sorted_by_views[:10], 1):
            ws3.append([i, reel['Просмотры'], reel['Лайки'], reel['Комменты'], reel['Дата'], reel['Ссылка']])
        
        for row in range(2, min(12, len(sorted_by_views) + 2)):
            cell = ws3.cell(row=row, column=6)
            if cell.value:
                cell.hyperlink = cell.value
                cell.font = Font(color="0563C1", underline="single")
            for col in [2, 3, 4]:
                ws3.cell(row=row, column=col).number_format = '#,##0'
        
        ws3.column_dimensions['A'].width = 8
        ws3.column_dimensions['B'].width = 14
        ws3.column_dimensions['C'].width = 10
        ws3.column_dimensions['D'].width = 12
        ws3.column_dimensions['E'].width = 18
        ws3.column_dimensions['F'].width = 45
        
        ws3.auto_filter.ref = f"A1:F{min(11, len(sorted_by_views) + 1)}"
        ws3.freeze_panes = "A2"
        
        # Сохраняем
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_path = os.path.join(config.REPORTS_DIR, f"reels_stats_{username}_{timestamp}.xlsx")
        wb.save(output_path)
        
        return output_path
    
    def get_stats_summary(self, username: str, reels: List[Dict]) -> str:
        """Возвращает текстовую статистику"""
        if not reels:
            return "Нет данных"
        
        total_views = sum(r.get('views', 0) or 0 for r in reels)
        total_plays = sum(r.get('video_play_count', 0) or 0 for r in reels)
        total_likes = sum(r.get('likes', 0) or 0 for r in reels)
        total_comments = sum(r.get('num_comments', 0) or 0 for r in reels)
        
        avg_views = total_views / len(reels) if reels else 0
        avg_plays = total_plays / len(reels) if reels else 0
        
        sorted_reels = sorted(reels, key=lambda x: x.get('views', 0) or 0, reverse=True)
        top_reel = sorted_reels[0] if sorted_reels else None
        
        engagement = (total_likes / total_views * 100) if total_views > 0 else 0
        
        text = f"""📊 СТАТИСТИКА @{username}

📹 Всего рилсов: {len(reels):,}

👀 Воспроизведения:
• Всего: {total_plays:,}
• Среднее: {avg_plays:,.0f}

👁 Просмотры:
• Всего: {total_views:,}
• Среднее: {avg_views:,.0f}

❤️ Лайки: {total_likes:,}
💬 Комменты: {total_comments:,}
📈 Engagement: {engagement:.2f}%

🏆 ТОП рилс: {top_reel.get('views', 0):,} просмотров
{top_reel.get('url', '')}"""
        
        return text


# Глобальный экземпляр
brightdata = BrightDataParser()
