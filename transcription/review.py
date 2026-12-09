"""Persist a human-reviewed meeting summary and export the same revision as PDF."""
import copy
import json
import time
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

CATEGORIES = ('discussion', 'decisions', 'tasks')


def initial(job):
    protocol = job.get('protocol') or {}
    sections = {}
    for key in CATEGORIES:
        entries = []
        for value in (protocol.get(key) or []):
            entries.append({field: str(value.get(field) or '') for field in ('title', 'description', 'owner', 'deadline')})
        if key == 'discussion' and not entries and protocol.get('summary'):
            entries.append({'title': protocol['summary'], 'description': '', 'owner': '', 'deadline': ''})
        sections[key] = {'entries': entries, 'confirmed': False}
    return {'title': Path(job['name']).stem[:200], 'sections': sections, 'revision': 0}


class ReviewError(ValueError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def read(jobs, job_id, owner):
    job = jobs.get(job_id, owner)
    if not job:
        raise ReviewError(404, 'Запись не найдена или срок хранения результата истёк.')
    if job['protocol_state'] != 'done' or not job['protocol']:
        raise ReviewError(409, 'Дождитесь формирования краткого свода.')
    with jobs.db() as db:
        stored = db.execute('SELECT review FROM jobs WHERE id=? AND owner=?', (job_id, owner)).fetchone()
    if not stored:
        raise ReviewError(404, 'Запись не найдена или срок хранения результата истёк.')
    return json.loads(stored['review']) if stored['review'] else initial(job)


def write(jobs, job_id, owner, body):
    if not isinstance(body, dict) or body.get('section') not in CATEGORIES or type(body.get('revision')) is not int:
        raise ReviewError(400, 'Некорректный запрос изменения свода.')
    if type(body.get('confirmed')) is not bool:
        raise ReviewError(400, 'Укажите состояние подтверждения.')
    entries = body.get('entries')
    if not isinstance(entries, list) or len(entries) > 100:
        raise ReviewError(400, 'Допустимо не больше 100 пунктов в разделе.')
    cleaned = []
    for value in entries:
        if not isinstance(value, dict):
            raise ReviewError(400, 'Некорректный пункт свода.')
        item = {}
        for field, limit in [('title', 4000), ('description', 10000), ('owner', 200), ('deadline', 200)]:
            text = value.get(field, '')
            if not isinstance(text, str) or len(text) > limit:
                raise ReviewError(400, 'Слишком длинное или некорректное поле: ' + field)
            item[field] = text.strip()
        if not item['title']:
            raise ReviewError(400, 'Заполните текст каждого пункта или удалите пустой пункт.')
        cleaned.append(item)
    with jobs.db() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM jobs WHERE id=? AND owner=?', (job_id, owner)).fetchone()
        if not row or row['updated'] < time.time() - 86400:
            raise ReviewError(404, 'Запись не найдена или срок хранения результата истёк.')
        job = dict(row)
        if job['protocol_state'] != 'done' or not job['protocol']:
            raise ReviewError(409, 'Дождитесь формирования краткого свода.')
        if isinstance(job['protocol'], str):
            job['protocol'] = json.loads(job['protocol'])
        current = json.loads(job['review']) if job['review'] else initial(job)
        if current['revision'] != body['revision']:
            raise ReviewError(409, 'Свод уже изменён в другой вкладке. Обновите страницу, чтобы загрузить изменения.')
        result = copy.deepcopy(current)
        result['sections'][body['section']] = {'entries': cleaned, 'confirmed': body['confirmed']}
        result['revision'] += 1
        # Reviewing does not extend the original 24-hour retention period.
        db.execute('UPDATE jobs SET review=? WHERE id=? AND owner=?', (json.dumps(result, ensure_ascii=False), job_id, owner))
        return result


def confirmed(document):
    return all(document['sections'][key]['confirmed'] for key in CATEGORIES)


def pdf(document):
    if not confirmed(document):
        raise ReviewError(409, 'Подтвердите все три раздела свода перед скачиванием PDF.')
    try:
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Table, TableStyle
    except ImportError as error:
        raise ReviewError(503, 'Для экспорта PDF установите зависимости из transcription/requirements.txt.') from error
    fonts = Path(__file__).with_name('fonts')
    for name in ('Regular', 'Bold'):
        if 'NotoSerif-' + name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont('NotoSerif-' + name, str(fonts / ('NotoSerif-' + name + '.ttf'))))
    def style(name, size, leading, **options):
        options.setdefault('fontName', 'NotoSerif-Regular')
        return ParagraphStyle(name, fontSize=size, leading=leading, textColor=colors.HexColor('#171717'), **options)
    body = style('body', 11, 15, spaceAfter=8)
    heading = style('section', 15, 20, fontName='NotoSerif-Bold', spaceBefore=22, spaceAfter=12, keepWithNext=True)
    def para(text, kind=body):
        return Paragraph(escape(text or '').replace('\n', '<br/>'), kind)
    centered = style('workspace', 10, 15, alignment=1, spaceAfter=16)
    title = style('title', 20, 27, alignment=1, spaceAfter=12)
    title.fontName = 'NotoSerif-Bold'
    subtitle = style('subtitle', 13, 19, alignment=1, spaceAfter=22)
    content = [para('Рабочая область ОРП', centered), para('ПРОТОКОЛ СОВЕЩАНИЯ', title), para(document['title'], subtitle)]
    for key, label in [('discussion', 'Обсуждение'), ('decisions', 'Решения')]:
        content.append(para(label, heading))
        entries = document['sections'][key]['entries']
        if not entries:
            content.append(para('Не зафиксировано.'))
        for item in entries:
            content.append(para(item['title']))
            if item.get('description'):
                content.append(para(item['description']))
    content.append(para('Поручения', heading))
    task_style = style('cell', 10, 13)
    header_style = style('cell-header', 10, 13)
    header_style.fontName = 'NotoSerif-Bold'
    rows = [[para(text, header_style) for text in ('Поручение', 'Ответственный', 'Срок')]]
    def chunks(text, width):
        parts = [para(text, task_style)]
        result = []
        while parts:
            part = parts.pop(0)
            if part.wrap(width, 100000)[1] <= 240:
                result.append(part)
                continue
            split = part.split(width, 240)
            if len(split) < 2:
                raise ReviewError(400, 'Не удалось разместить слишком длинный пункт в PDF.')
            result.append(split[0])
            parts = split[1:] + parts
        return result
    for item in document['sections']['tasks']['entries']:
        text = item['title'] + ('\n' + item['description'] if item.get('description') else '')
        cells = [chunks(text, 250), chunks(item['owner'] or 'Не указан', 125), chunks(item['deadline'] or 'Не указан', 90)]
        for index in range(max(map(len, cells))):
            rows.append([values[index] if index < len(values) else '' for values in cells])
    if len(rows) == 1:
        content.append(para('Не зафиксированы.'))
    else:
        table = Table(rows, colWidths=[270, 145, 110], repeatRows=1, hAlign='LEFT', splitByRow=1, splitInRow=0)
        table.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), .5, colors.HexColor('#555555')), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 10), ('RIGHTPADDING', (0, 0), (-1, -1), 10), ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 8)]))
        content.append(table)
    result = BytesIO()
    def footer(canvas, doc):
        canvas.setFont('NotoSerif-Regular', 9)
        canvas.drawRightString(560, 32, str(doc.page))
    doc = BaseDocTemplate(result, pagesize=(595, 842), title=document['title'], author='Рабочая область ОРП')
    doc.addPageTemplates(PageTemplate(id='protocol', frames=[Frame(35, 50, 525, 757, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)], onPage=footer))
    doc.build(content)
    return result.getvalue()
