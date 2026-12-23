"""Persist a human-reviewed meeting summary and export the same revision as PDF."""
import copy
import json
import time
from io import BytesIO
from math import ceil, isfinite
from pathlib import Path
from xml.sax.saxutils import escape

from protocol import normalize, transcript_segments

CATEGORIES = ('discussion', 'decisions', 'tasks')
PARTICIPANT_FIELDS = ('name', 'position', 'department', 'organization')
MAX_PARTICIPANTS = 50
MAX_PARTICIPANT_FIELD = 150


def timecode(seconds):
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}'


def valid_time(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def sources_for(entry, indexed_segments):
    sources = []
    for evidence in entry.get('evidence') or []:
        text = evidence.get('text')
        if not isinstance(text, str) or not text.strip():
            continue
        segment = indexed_segments.get(evidence.get('id'))
        # Older protocols recorded only the start. Recover the end from the original ASR segment.
        if segment and normalize(segment['text']) == normalize(text):
            evidence = segment
        start, end = evidence.get('start'), evidence.get('end')
        stamp = ''
        if valid_time(start):
            stamp = timecode(int(start))
            if valid_time(end) and end >= start:
                stamp += ' - ' + timecode(ceil(end))
        sources.append({'time': stamp, 'text': text})
    return sources


def initial(job):
    protocol = job.get('protocol') or {}
    segments = json.loads(job['segments']) if job.get('segments') else None
    indexed = {segment['id']: segment for segment in transcript_segments(job.get('text') or '', segments)}
    sections = {}
    for key in CATEGORIES:
        entries = []
        for number, value in enumerate(protocol.get(key) or [], 1):
            entry = {field: str(value.get(field) or '') for field in ('title', 'description', 'owner', 'deadline')}
            entry.update(source_id=number, sources=sources_for(value, indexed))
            entries.append(entry)
        if key == 'discussion' and not entries and protocol.get('summary'):
            entries.append({'title': protocol['summary'], 'description': '', 'owner': '', 'deadline': '', 'sources': []})
        sections[key] = {'entries': entries, 'confirmed': False}
    return {'title': Path(job['name']).stem[:200], 'sections': sections, 'revision': 0}


class ReviewError(ValueError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def review_for_job(row):
    if not row or row['updated'] < time.time() - 86400:
        raise ReviewError(404, 'Запись не найдена или срок хранения результата истёк.')
    job = dict(row)
    if job['protocol_state'] != 'done' or not job['protocol']:
        raise ReviewError(409, 'Дождитесь формирования краткого свода.')
    job['protocol'] = json.loads(job['protocol'])
    document = json.loads(job['review']) if job['review'] else initial(job)
    if any('sources' not in item for section in document['sections'].values() for item in section['entries']):
        original = initial(job)
        for key, section in document['sections'].items():
            for item in section['entries']:
                if 'sources' in item:
                    continue
                # Match only unchanged, unambiguous titles in a review saved before source links existed.
                matches = [entry for entry in original['sections'][key]['entries']
                           if normalize(entry['title']) == normalize(item['title'])]
                item['sources'] = matches[0]['sources'] if len(matches) == 1 else []
                if len(matches) == 1 and 'source_id' in matches[0]:
                    item['source_id'] = matches[0]['source_id']
    document['participants'] = participant_roster(job['participants'])['entries']
    document['meeting'] = job['protocol'].get('meeting') or {}
    return document


def participant_roster(stored):
    return json.loads(stored) if stored else {'revision': 0, 'entries': []}


def store_review(db, job_id, document):
    stored = {key: value for key, value in document.items() if key not in ('participants', 'meeting')}
    db.execute('UPDATE jobs SET review=? WHERE id=?', (json.dumps(stored, ensure_ascii=False), job_id))


def write_participants(jobs, job_id, owner, body):
    if not isinstance(body, dict) or type(body.get('revision')) is not int:
        raise ReviewError(400, 'Некорректный запрос изменения списка участников.')
    entries = body.get('entries')
    if not isinstance(entries, list) or len(entries) > MAX_PARTICIPANTS:
        raise ReviewError(400, f'Допустимо не больше {MAX_PARTICIPANTS} участников.')
    cleaned = []
    for participant in entries:
        if not isinstance(participant, dict):
            raise ReviewError(400, 'Некорректные данные участника.')
        item = {}
        for field in PARTICIPANT_FIELDS:
            value = participant.get(field, '')
            if not isinstance(value, str) or len(value) > MAX_PARTICIPANT_FIELD:
                raise ReviewError(400, f'Каждое поле участника должно содержать до {MAX_PARTICIPANT_FIELD} символов.')
            cleaned_value = ' '.join(value.split())
            if cleaned_value and not cleaned_value.isprintable():
                raise ReviewError(400, 'В данных участника есть недопустимые символы.')
            item[field] = cleaned_value
        if not item['name']:
            raise ReviewError(400, 'Укажите ФИО каждого участника или удалите пустую строку.')
        cleaned.append(item)
    with jobs.db() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM jobs WHERE id=? AND owner=?', (job_id, owner)).fetchone()
        if not row or row['updated'] < time.time() - 86400:
            raise ReviewError(404, 'Запись не найдена или срок хранения результата истёк.')
        roster = participant_roster(row['participants'])
        document = review_for_job(row) if row['protocol_state'] == 'done' and row['protocol'] else None
        if roster['entries'] != cleaned:
            if roster['revision'] != body['revision']:
                raise ReviewError(409, 'Список участников уже изменён в другой вкладке. Обновите страницу, чтобы увидеть изменения.')
            roster = {'revision': roster['revision'] + 1, 'entries': cleaned}
            db.execute('UPDATE jobs SET participants=? WHERE id=?', (json.dumps(roster, ensure_ascii=False), job_id))
            if document is not None:
                document['participants'] = cleaned
                document['revision'] += 1
                store_review(db, job_id, document)
        return {'participants': roster, 'review': document}


def read(jobs, job_id, owner):
    with jobs.db() as db:
        row = db.execute('SELECT * FROM jobs WHERE id=? AND owner=?', (job_id, owner)).fetchone()
    return review_for_job(row)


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
        if type(value.get('source_id')) is int:
            item['source_id'] = value['source_id']
        cleaned.append(item)
    with jobs.db() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM jobs WHERE id=? AND owner=?', (job_id, owner)).fetchone()
        current = review_for_job(row)
        if current['revision'] != body['revision']:
            raise ReviewError(409, 'Свод уже изменён в другой вкладке. Обновите страницу, чтобы загрузить изменения.')
        previous = {item['source_id']: item['sources'] for item in current['sections'][body['section']]['entries']
                    if 'source_id' in item}
        for item in cleaned:
            source_id = item.get('source_id')
            item['sources'] = previous.get(source_id, [])
            if source_id not in previous:
                item.pop('source_id', None)
        result = copy.deepcopy(current)
        result['sections'][body['section']] = {'entries': cleaned, 'confirmed': body['confirmed']}
        result['revision'] += 1
        # Reviewing does not extend the original 24-hour retention period.
        store_review(db, job_id, result)
        return result


def confirmed(document):
    return all(document['sections'][key]['confirmed'] for key in CATEGORIES)


def pdf(document, *, draft=False):
    if not draft and not confirmed(document):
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
    ink = colors.HexColor('#172941')
    blue = colors.HexColor('#184EB4')
    muted = colors.HexColor('#52657E')
    border = colors.HexColor('#DBE4EF')
    def style(name, size, leading, **options):
        options.setdefault('fontName', 'NotoSerif-Regular')
        options.setdefault('textColor', ink)
        return ParagraphStyle(name, fontSize=size, leading=leading, **options)
    body = style('body', 11, 15, spaceAfter=8)
    heading = style('section', 15, 20, fontName='NotoSerif-Bold', spaceBefore=17, spaceAfter=10, keepWithNext=True)
    topic = style('topic', 11.5, 16, fontName='NotoSerif-Bold', spaceBefore=4, spaceAfter=3, keepWithNext=True)
    stamp = style('stamp', 9, 12, textColor=blue, leftIndent=12, spaceAfter=2, keepWithNext=True)
    quote = style('quote', 9.5, 13, textColor=muted, leftIndent=12, spaceAfter=8)
    def para(text, kind=body):
        return Paragraph(escape(text or '').replace('\n', '<br/>'), kind)
    centered = style('workspace', 10, 15, textColor=blue, spaceAfter=9)
    title = style('title', 22, 29, spaceAfter=8)
    title.fontName = 'NotoSerif-Bold'
    subtitle = style('subtitle', 13, 19, spaceAfter=14)
    content = [para('Рабочая область ОРП', centered)]
    if draft:
        content.append(para('ЧЕРНОВИК', centered))
    meeting = document.get('meeting', {})
    content.extend([para('ПРОТОКОЛ СОВЕЩАНИЯ', title), para(meeting.get('topic') or document['title'], subtitle)])
    for key, label in [('date', 'Дата'), ('location', 'Место проведения')]:
        if meeting.get(key):
            content.append(para(f'{label}: {meeting[key]}'))
    cell_style = style('cell', 10, 13)
    header_style = style('cell-header', 10, 13, fontName='NotoSerif-Bold')

    def report_table(rows, widths):
        table = Table(rows, colWidths=widths, repeatRows=1, hAlign='LEFT', splitByRow=1, splitInRow=0)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#EDF3FC')),
            ('LINEBELOW', (0, 0), (-1, -1), .5, border),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 10), ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        return table

    content.append(para('Участники', heading))
    participants = document.get('participants', [])
    if participants:
        columns = [('name', 'ФИО', 180)]
        columns.extend((field, label, 115) for field, label in (
            ('position', 'Должность'), ('department', 'Подразделение / модуль'), ('organization', 'Организация'),
        ) if any(person[field] for person in participants))
        widths = [30, *(width for _, _, width in columns)]
        widths[1] += 525 - sum(widths)
        rows = [[para('№', header_style), *(para(label, header_style) for _, label, _ in columns)]]
        for number, person in enumerate(participants, 1):
            rows.append([para(str(number), cell_style), *(para(person[field] or '—', cell_style) for field, _, _ in columns)])
        content.append(report_table(rows, widths))
    else:
        content.append(para('Список участников не указан.'))
    for key, label in [('discussion', 'Темы обсуждения'), ('decisions', 'Что решили')]:
        content.append(para(label, heading))
        entries = document['sections'][key]['entries']
        if key == 'discussion' and any(source['time'] for item in entries for source in item.get('sources', [])):
            content.append(para('Время указано от начала записи.', quote))
        if not entries:
            content.append(para('Не зафиксировано.'))
        for item in entries:
            content.append(para(item['title'], topic))
            if item.get('description'):
                content.append(para(item['description']))
            for source in item.get('sources', []):
                if source['time']:
                    content.append(para(source['time'], stamp))
                content.append(para(source['text'], quote))
    content.append(para('Поручения', heading))
    rows = [[para(text, header_style) for text in ('Поручение', 'Ответственный', 'Срок')]]
    def chunks(text, width):
        parts = [para(text, cell_style)]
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
        content.append(report_table(rows, [270, 145, 110]))
    result = BytesIO()
    def footer(canvas, doc):
        canvas.setFillColor(blue)
        canvas.rect(0, 838, 595, 4, stroke=0, fill=1)
        canvas.setStrokeColor(border)
        canvas.line(35, 44, 560, 44)
        canvas.setFillColor(muted)
        canvas.setFont('NotoSerif-Regular', 9)
        if draft:
            canvas.drawString(35, 32, 'Черновик для проверки')
        canvas.drawRightString(560, 32, str(doc.page))
    doc = BaseDocTemplate(result, pagesize=(595, 842), title=document['title'], author='Рабочая область ОРП')
    doc.addPageTemplates(PageTemplate(id='protocol', frames=[Frame(35, 50, 525, 757, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)], onPage=footer))
    doc.build(content)
    return result.getvalue()
