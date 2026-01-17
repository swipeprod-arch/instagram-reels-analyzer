"""
Модуль генерации отчетов Excel
"""
import os
from datetime import datetime
from typing import List

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils.dataframe import dataframe_to_rows

import config
from instagram_scraper import ReelData


class ReportGenerator:
    """Генерация Excel отчетов"""
    
    def __init__(self):
        self.reports_dir = config.REPORTS_DIR
    
    def generate_report(self, username: str, reels: List[ReelData], 
                        patterns_analysis: str = "") -> str:
        """Создать полный Excel отчет"""
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"reels_analysis_{username}_{timestamp}.xlsx"
        filepath = os.path.join(self.reports_dir, filename)
        
        wb = Workbook()
        
        # Удаляем стандартный лист
        wb.remove(wb.active)
        
        # Создаем листы
        self._create_summary_sheet(wb, username, reels)
        self._create_details_sheet(wb, reels)
        self._create_analysis_sheet(wb, reels)
        if patterns_analysis:
            self._create_patterns_sheet(wb, patterns_analysis)
        
        # Сохраняем
        wb.save(filepath)
        print(f"[Report] Отчет сохранен: {filepath}")
        
        return filepath
    
    def _create_summary_sheet(self, wb: Workbook, username: str, reels: List[ReelData]):
        """Лист с общей статистикой"""
        ws = wb.create_sheet("Общая статистика")
        
        # Стили
        title_font = Font(bold=True, size=14)
        header_font = Font(bold=True, size=11)
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_font_white = Font(bold=True, color="FFFFFF")
        
        # Заголовок
        ws['A1'] = f"Анализ Instagram Reels: @{username}"
        ws['A1'].font = title_font
        ws.merge_cells('A1:D1')
        
        ws['A2'] = f"Дата анализа: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        ws['A3'] = f"Количество проанализированных Reels: {len(reels)}"
        
        # Расчет статистики
        if reels:
            total_views = sum(r.views for r in reels)
            total_likes = sum(r.likes for r in reels)
            total_comments = sum(r.comments for r in reels)
            total_shares = sum(r.shares for r in reels)
            total_duration = sum(r.duration for r in reels)
            
            avg_views = total_views / len(reels)
            avg_likes = total_likes / len(reels)
            avg_comments = total_comments / len(reels)
            avg_shares = total_shares / len(reels)
            avg_duration = total_duration / len(reels)
            avg_engagement = sum(r.engagement_rate for r in reels) / len(reels)
            
            # Таблица статистики
            stats = [
                ["Метрика", "Всего", "Среднее"],
                ["Просмотры", f"{total_views:,}", f"{avg_views:,.0f}"],
                ["Лайки", f"{total_likes:,}", f"{avg_likes:,.0f}"],
                ["Комментарии", f"{total_comments:,}", f"{avg_comments:,.0f}"],
                ["Репосты", f"{total_shares:,}", f"{avg_shares:,.0f}"],
                ["Длительность (сек)", f"{total_duration:,.0f}", f"{avg_duration:.1f}"],
                ["Вовлеченность (%)", "-", f"{avg_engagement:.2f}%"],
            ]
            
            start_row = 5
            for i, row in enumerate(stats):
                for j, value in enumerate(row):
                    cell = ws.cell(row=start_row + i, column=j + 1, value=value)
                    if i == 0:  # Заголовок
                        cell.font = header_font_white
                        cell.fill = header_fill
                    cell.alignment = Alignment(horizontal='center')
            
            # Топ-5 по просмотрам
            ws.cell(row=start_row + len(stats) + 2, column=1, 
                   value="ТОП-5 по просмотрам:").font = header_font
            
            sorted_reels = sorted(reels, key=lambda x: x.views, reverse=True)[:5]
            for i, reel in enumerate(sorted_reels, 1):
                ws.cell(row=start_row + len(stats) + 2 + i, column=1,
                       value=f"{i}. {reel.shortcode}")
                ws.cell(row=start_row + len(stats) + 2 + i, column=2,
                       value=f"{reel.views:,} просмотров")
                ws.cell(row=start_row + len(stats) + 2 + i, column=3,
                       value=f"ER: {reel.engagement_rate:.2f}%")
        
        # Автоширина колонок
        for col in ['A', 'B', 'C', 'D']:
            ws.column_dimensions[col].width = 20
    
    def _create_details_sheet(self, wb: Workbook, reels: List[ReelData]):
        """Лист с детальной статистикой по каждому видео"""
        ws = wb.create_sheet("Детали по видео")
        
        # Заголовки
        headers = [
            "№", "Ссылка", "Просмотры", "Лайки", "Комменты", "Репосты",
            "ER %", "Длина (сек)", "Дата", "Хештеги", "Описание"
        ]
        
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF")
        
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center')
        
        # Данные
        for i, reel in enumerate(reels, 1):
            row = i + 1
            ws.cell(row=row, column=1, value=i)
            ws.cell(row=row, column=2, value=reel.url)
            ws.cell(row=row, column=3, value=reel.views)
            ws.cell(row=row, column=4, value=reel.likes)
            ws.cell(row=row, column=5, value=reel.comments)
            ws.cell(row=row, column=6, value=reel.shares)
            ws.cell(row=row, column=7, value=round(reel.engagement_rate, 2))
            ws.cell(row=row, column=8, value=round(reel.duration, 1))
            ws.cell(row=row, column=9, value=reel.posted_at.strftime("%d.%m.%Y") if reel.posted_at else "")
            ws.cell(row=row, column=10, value=", ".join(reel.hashtags[:5]))
            ws.cell(row=row, column=11, value=reel.caption[:100] if reel.caption else "")
        
        # Автоширина
        ws.column_dimensions['A'].width = 5
        ws.column_dimensions['B'].width = 45  # Ссылка (длинная)
        ws.column_dimensions['C'].width = 12
        ws.column_dimensions['D'].width = 10
        ws.column_dimensions['E'].width = 10
        ws.column_dimensions['F'].width = 10
        ws.column_dimensions['G'].width = 8
        ws.column_dimensions['H'].width = 12
        ws.column_dimensions['I'].width = 12
        ws.column_dimensions['J'].width = 25
        ws.column_dimensions['K'].width = 40
    
    def _parse_analysis(self, analysis: str) -> dict:
        """Разбить анализ на 3 части: суть, успех, сценарий"""
        result = {
            "суть": "",
            "успех": "",
            "сценарий": ""
        }
        
        if not analysis:
            return result
        
        import re
        
        # Ищем секции по разделителям
        суть_match = re.search(r'===СУТЬ===(.*?)(?:===|$)', analysis, re.DOTALL | re.IGNORECASE)
        успех_match = re.search(r'===УСПЕХ===(.*?)(?:===|$)', analysis, re.DOTALL | re.IGNORECASE)
        сценарий_match = re.search(r'===СЦЕНАРИЙ===(.*?)(?:===|$)', analysis, re.DOTALL | re.IGNORECASE)
        
        if суть_match:
            result["суть"] = суть_match.group(1).strip()
        if успех_match:
            result["успех"] = успех_match.group(1).strip()
        if сценарий_match:
            result["сценарий"] = сценарий_match.group(1).strip()
        
        # Если разделители не найдены, попробуем по ключевым словам
        if not result["суть"] and not result["успех"] and not result["сценарий"]:
            # Пробуем найти по заголовкам
            parts = re.split(r'\n(?=\d+\.\s*(?:СУТЬ|УСПЕХ|СЦЕНАРИЙ|суть|успех|сценарий))', analysis)
            
            for part in parts:
                part_lower = part.lower()
                if 'суть' in part_lower[:50]:
                    result["суть"] = re.sub(r'^\d+\.\s*(?:СУТЬ|суть)[:\s]*', '', part, flags=re.IGNORECASE).strip()
                elif 'успех' in part_lower[:50] or 'почему' in part_lower[:50]:
                    result["успех"] = re.sub(r'^\d+\.\s*(?:УСПЕХ|ПОЧЕМУ)[^:]*[:\s]*', '', part, flags=re.IGNORECASE).strip()
                elif 'сценарий' in part_lower[:50]:
                    result["сценарий"] = re.sub(r'^\d+\.\s*(?:СЦЕНАРИЙ|сценарий)[:\s]*', '', part, flags=re.IGNORECASE).strip()
        
        # Если всё ещё пусто, кладём весь текст в "суть"
        if not result["суть"] and not result["успех"] and not result["сценарий"]:
            result["суть"] = analysis
        
        return result
    
    def _create_analysis_sheet(self, wb: Workbook, reels: List[ReelData]):
        """Лист с анализом каждого видео"""
        ws = wb.create_sheet("AI Анализ")
        
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF")
        
        # Новые заголовки: Суть -> Успех -> Сценарий
        headers = ["№", "Ссылка", "Просмотры", "1. Суть видео", "2. В чём успех", "3. Сценарий", "Транскрипция"]
        
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center', wrap_text=True)
        
        for i, reel in enumerate(reels, 1):
            row = i + 1
            
            # Парсим анализ на 3 части
            parsed = self._parse_analysis(reel.analysis)
            
            ws.cell(row=row, column=1, value=i)
            ws.cell(row=row, column=2, value=reel.url)
            ws.cell(row=row, column=3, value=reel.views)
            
            # 1. Суть видео
            cell_суть = ws.cell(row=row, column=4, value=parsed["суть"] if parsed["суть"] else "—")
            cell_суть.alignment = Alignment(wrap_text=True, vertical='top')
            
            # 2. В чём успех
            cell_успех = ws.cell(row=row, column=5, value=parsed["успех"] if parsed["успех"] else "—")
            cell_успех.alignment = Alignment(wrap_text=True, vertical='top')
            
            # 3. Сценарий
            cell_сценарий = ws.cell(row=row, column=6, value=parsed["сценарий"] if parsed["сценарий"] else "—")
            cell_сценарий.alignment = Alignment(wrap_text=True, vertical='top')
            
            # Транскрипция
            cell_транс = ws.cell(row=row, column=7, value=reel.transcript if reel.transcript else "Нет текста")
            cell_транс.alignment = Alignment(wrap_text=True, vertical='top')
            
            # Высота строки для длинного текста
            ws.row_dimensions[row].height = 150
        
        # Ширина колонок
        ws.column_dimensions['A'].width = 5
        ws.column_dimensions['B'].width = 40  # Ссылка
        ws.column_dimensions['C'].width = 12  # Просмотры
        ws.column_dimensions['D'].width = 40  # Суть
        ws.column_dimensions['E'].width = 50  # Успех
        ws.column_dimensions['F'].width = 70  # Сценарий (самый длинный)
        ws.column_dimensions['G'].width = 50  # Транскрипция
    
    def _create_patterns_sheet(self, wb: Workbook, patterns_analysis: str):
        """Лист с общим анализом паттернов"""
        ws = wb.create_sheet("Паттерны успеха")
        
        ws['A1'] = "АНАЛИЗ ПАТТЕРНОВ УСПЕШНОГО КОНТЕНТА"
        ws['A1'].font = Font(bold=True, size=14)
        
        ws['A3'] = patterns_analysis
        ws['A3'].alignment = Alignment(wrap_text=True, vertical='top')
        
        ws.column_dimensions['A'].width = 100
        ws.row_dimensions[3].height = 400
    
    def generate_text_summary(self, username: str, reels: List[ReelData]) -> str:
        """Создать текстовое резюме для Telegram"""
        if not reels:
            return "Нет данных для анализа"
        
        total_views = sum(r.views for r in reels)
        total_likes = sum(r.likes for r in reels)
        total_comments = sum(r.comments for r in reels)
        avg_views = total_views / len(reels)
        avg_likes = total_likes / len(reels)
        avg_duration = sum(r.duration for r in reels) / len(reels)
        avg_engagement = sum(r.engagement_rate for r in reels) / len(reels)
        
        # Топ-3
        top_reels = sorted(reels, key=lambda x: x.views, reverse=True)[:3]
        
        summary = f"""📊 АНАЛИЗ АККАУНТА @{username}

📈 ОБЩАЯ СТАТИСТИКА:
• Reels проанализировано: {len(reels)}
• Всего просмотров: {total_views:,}
• Среднее просмотров: {avg_views:,.0f}
• Всего лайков: {total_likes:,}
• Среднее лайков: {avg_likes:,.0f}
• Средняя вовлеченность: {avg_engagement:.2f}%
• Средняя длина видео: {avg_duration:.1f} сек

🏆 ТОП-3 ПО ПРОСМОТРАМ:
"""
        
        for i, reel in enumerate(top_reels, 1):
            summary += f"{i}. {reel.views:,} просмотров (ER: {reel.engagement_rate:.1f}%)\n"
        
        return summary


# Тестирование
if __name__ == "__main__":
    gen = ReportGenerator()
    print("ReportGenerator готов")
