"""Serve the separate Orbita browser build behind the existing ORP session."""
import os
import re
import time
from contextlib import closing
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

ASSET = re.compile(r'assets/[A-Za-z0-9_.-]+\.(js|css|wasm|svg|png|jpg|webp|woff|woff2|ttf)')
MIME = {'html': 'text/html; charset=utf-8', 'js': 'text/javascript; charset=utf-8',
        'css': 'text/css; charset=utf-8', 'wasm': 'application/wasm', 'svg': 'image/svg+xml',
        'png': 'image/png', 'jpg': 'image/jpeg', 'webp': 'image/webp',
        'woff': 'font/woff', 'woff2': 'font/woff2', 'ttf': 'font/ttf'}


def serve(handler, connect, access, root, token_key):
    path = unquote(urlsplit(handler.path).path)
    is_page = path in ('/orbit', '/orbit/', '/orbit/index.html')
    cookies = SimpleCookie()
    try:
        cookies.load(handler.headers.get('Cookie', ''))
    except CookieError:
        pass
    token = cookies.get('orp_session')
    with closing(connect()) as db:
        actor = db.execute(
            'SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id '
            'WHERE s.token=? AND s.expires>?',
            (token_key(token.value), time.time())).fetchone() if token else None
        if not access.active(actor):
            if is_page:
                handler.send_response(302)
                handler.send_header('Location', '/?next=' + quote('/orbit/', safe=''))
                handler.send_header('Cache-Control', 'no-store')
                handler.end_headers()
            else:
                handler.reply(403, {'error': 'Войдите в рабочую область ОРП.'})
            return
        if not access.allowed(db, actor, 'orbit', entry=True):
            handler.reply(403, {'error': 'Нет доступа к Орбите.'})
            return
    if path == '/orbit':
        handler.send_response(302)
        handler.send_header('Location', '/orbit/')
        handler.end_headers()
        return
    resource = path.removeprefix('/orbit/')
    if resource in ('', 'index.html'):
        resource = 'index.html'
    elif not ASSET.fullmatch(resource):
        handler.send_error(404)
        return
    folder = Path(os.getenv('ORP_ORBIT_DIST') or root / 'dist' / 'orbit').resolve()
    target = (folder / resource).resolve()
    if not target.is_relative_to(folder):
        handler.send_error(404)
        return
    try:
        data = target.read_bytes()
    except FileNotFoundError:
        if resource == 'index.html':
            handler.reply(503, {'error': 'Орбита пока не подключена. Обратитесь к администратору ОРП.'})
        else:
            handler.send_error(404)
        return
    if resource == 'index.html' and b'/workspace-api/navigation.js' not in data:
        data = data.replace(b'</body>', b'<script src="/workspace-api/navigation.js" defer></script></body>')
    handler.send_response(200)
    handler.send_header('Content-Type', MIME[target.suffix[1:]])
    handler.send_header('Content-Length', str(len(data)))
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.send_header('Content-Security-Policy', "frame-ancestors 'self'; object-src 'none'; base-uri 'self'")
    handler.end_headers()
    handler.wfile.write(data)
