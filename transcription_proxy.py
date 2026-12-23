"""Serve the protocol UI behind ORP sessions and forward its local worker API."""
import http.client
import os
import re
import time
from contextlib import closing
from http.cookies import SimpleCookie
from urllib.parse import quote, urlsplit

API = re.compile(r'/transcription/api/(limits|jobs(?:/[A-Za-z0-9_-]{32}(?:/(?:protocol|review|participants|pdf))?)?)$')
FILES = {'/transcription/vendor/pdf.min.mjs': ('vendor/pdf.min.mjs', 'text/javascript; charset=utf-8'), '/transcription/vendor/pdf.worker.min.mjs': ('vendor/pdf.worker.min.mjs', 'text/javascript; charset=utf-8'), '/transcription/': ('index.html', 'text/html; charset=utf-8'), '/transcription/app.js': ('app.js', 'text/javascript; charset=utf-8'), '/transcription/style.css': ('style.css', 'text/css; charset=utf-8'), '/transcription/fonts/Inter.ttf': ('fonts/Inter.ttf', 'font/ttf')}


def serve(handler, connect, access, root, token_key):
    path = urlsplit(handler.path).path
    is_api = path.startswith('/transcription/api/')
    cookies = SimpleCookie()
    try:
        cookies.load(handler.headers.get('Cookie', ''))
    except Exception:
        pass
    token = cookies.get('orp_session')
    with closing(connect()) as db:
        actor = db.execute('SELECT users.* FROM users JOIN sessions ON users.id=sessions.user_id WHERE sessions.token=? AND sessions.expires>?', (token_key(token.value), time.time())).fetchone() if token else None
        allowed = access.active(actor) and access.allowed(db, actor, 'transcription', entry=True)
    if not allowed:
        if is_api:
            handler.reply(403, {'error': 'Войдите в ОРП с доступом к автопротоколированию.'})
        elif not access.active(actor):
            handler.send_response(302)
            handler.send_header('Location', '/?next=' + quote('/transcription/', safe=''))
            handler.end_headers()
        else:
            handler.send_error(403, 'Access denied')
        return
    if path == '/transcription':
        handler.send_response(302)
        handler.send_header('Location', '/transcription/')
        handler.end_headers()
        return
    if not is_api:
        item = FILES.get(path)
        if not item or handler.command != 'GET':
            handler.send_error(404)
            return
        data = (root / 'transcription' / item[0]).read_bytes()
        handler.send_response(200)
        handler.send_header('Content-Type', item[1])
        handler.send_header('Content-Length', str(len(data)))
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('X-Content-Type-Options', 'nosniff')
        handler.send_header('Content-Security-Policy', "default-src 'self'; object-src 'none'; frame-src 'self' blob:; frame-ancestors 'self'; base-uri 'none'")
        handler.end_headers()
        handler.wfile.write(data)
        return
    if not API.fullmatch(path):
        handler.reply(404, {'error': 'Страница не найдена.'})
        return
    if handler.headers.get('Transfer-Encoding'):
        handler.reply(400, {'error': 'Не поддерживается передача частями.'})
        return
    try:
        size = int(handler.headers.get('Content-Length', '0'))
    except ValueError:
        size = -1
    limit = 256 * 1024 * 1024 if path == '/transcription/api/jobs' else 131072
    if size < 0 or size > limit:
        handler.reply(413, {'error': 'Превышен допустимый размер запроса.'})
        return
    backend = urlsplit(os.getenv('ORP_TRANSCRIPTION_BACKEND', 'http://127.0.0.1:18792'))
    if backend.scheme != 'http' or backend.hostname not in ('127.0.0.1', 'localhost', '::1') or backend.username or backend.password or backend.path not in ('', '/') or backend.query or backend.fragment:
        handler.reply(503, {'error': 'Некорректный адрес локального сервиса распознавания.'})
        return
    connection = http.client.HTTPConnection(backend.hostname, backend.port or 80, timeout=90)
    forwarded = False
    try:
        target = handler.path[len('/transcription'):]
        connection.putrequest(handler.command, target)
        for header in ('Content-Type', 'X-Filename', 'Cookie'):
            if handler.headers.get(header):
                connection.putheader(header, handler.headers[header])
        connection.putheader('Content-Length', str(size))
        connection.endheaders()
        remaining = size
        while remaining:
            chunk = handler.rfile.read(min(remaining, 65536))
            if not chunk:
                raise OSError('Incomplete request')
            connection.send(chunk)
            remaining -= len(chunk)
        response = connection.getresponse()
        handler.send_response(response.status)
        for header in ('Content-Type', 'Content-Length', 'Content-Disposition'):
            if response.getheader(header):
                handler.send_header(header, response.getheader(header))
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('X-Content-Type-Options', 'nosniff')
        handler.end_headers()
        forwarded = True
        while chunk := response.read(65536):
            handler.wfile.write(chunk)
    except (OSError, http.client.HTTPException):
        if not forwarded:
            handler.reply(503, {'error': 'Сервис распознавания не запущен. Запустите локальный обработчик и повторите попытку.'})
    finally:
        connection.close()
