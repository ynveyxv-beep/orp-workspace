"""Disposable browser fixture, never writes to the real workspace database."""
import os
import secrets
import sqlite3
import tempfile
import time
from pathlib import Path
from http.server import ThreadingHTTPServer
from test_messenger import initialize, server, chat
temp=tempfile.TemporaryDirectory();path=Path(temp.name)/'messenger.sqlite3'
def connect():
    db=sqlite3.connect(path);db.row_factory=sqlite3.Row;db.execute('PRAGMA foreign_keys=ON');return db
server.connect=connect
with connect() as db:
    initialize(db)
    if os.getenv('ORP_MESSENGER_SEED')=='1':
        user=db.execute('SELECT * FROM users WHERE id=1').fetchone()
        room=chat.dispatch(db,user,dict(action='group',members=[2,3],title='Проектная команда'),{})['room']
        for uid,text in [(1,'Коллеги, привет! Здесь можно обсудить вопросы по рабочей области ОРП.'),(2,'Доброе утро! Подготовил расчёты по направлениям. Давайте сверим данные перед встречей.'),(3,'Хорошо, посмотрю таблицу и напишу замечания в эту переписку.'),(1,'Отлично. Документы тоже можно отправлять здесь — они сохранятся в истории.')]:
            actor=db.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone();chat.dispatch(db,actor,dict(action='send',room=room,text=text,client_id=secrets.token_urlsafe(18)),{})
        chat.dispatch(db,user,dict(action='dm',members=[2]),{})
with ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
    http.secure_cookie=False;http.app_urls={};print(http.server_port,flush=True)
    try:http.serve_forever()
    except KeyboardInterrupt:pass
temp.cleanup()
