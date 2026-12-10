import base64
import io
import json
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
import messenger_service as chat

def initialize(db):
    db.executescript(server.SCHEMA+server.roadmaps.SCHEMA+server.workload_state.SCHEMA)
    salt='12'*16;password=salt+':'+server.password_hash('Testing_password_2026',salt)
    db.executemany('INSERT INTO users(id,login,password,role) VALUES(?,?,?,?)',[(1,'anna',password,3),(2,'ivan',password,0),(3,'maria',password,1),(4,'outsider',password,3)])
    server.access.migrate(db)
    db.executemany('UPDATE users SET full_name=? WHERE id=?',[('Анна Орлова',1),('Иван Соколов',2),('Мария Волкова',3),('Другой пользователь',4)])
    server.access.bootstrap_admin(db,'outsider')
    db.commit()

class MessengerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'test.sqlite3'
        self.db=self.connect();initialize(self.db)
    def connect(self):
        db=sqlite3.connect(self.path);db.row_factory=sqlite3.Row;db.execute('PRAGMA foreign_keys=ON');return db
    def tearDown(self):self.db.close();self.temp.cleanup()
    def actor(self,uid):return self.db.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
    def call(self,uid=1,**body):
        with self.db:return chat.dispatch(self.db,self.actor(uid),body,{})
    def send(self,room,uid=1,**body):return self.call(uid,action='send',room=room,text='Сообщение',client_id=secrets.token_urlsafe(18),**body)
    def test_dm_reused_and_private_even_from_administrator(self):
        room=self.call(action='dm',members=[2])['room']
        self.assertEqual(self.call(2,action='dm',members=[1])['room'],room)
        self.send(room)
        self.assertEqual(len(chat.messages(self.db,self.actor(2),room)['messages']),1)
        self.assertEqual(chat.state(self.db,self.actor(4),{})['rooms'],[])
        with self.assertRaises(PermissionError):chat.messages(self.db,self.actor(4),room)
        with self.assertRaises(PermissionError):self.send(room,4)
    def test_groups_and_disabled_accounts(self):
        room=self.call(action='group',members=[2,3,2],title='Команда проекта')['room']
        self.send(room,3)
        self.assertEqual(chat.state(self.db,self.actor(2),{})['rooms'][0]['members'],[1,2,3])
        self.db.execute('UPDATE users SET enabled=0 WHERE id=2');self.db.commit()
        with self.assertRaises(PermissionError):chat.dispatch(self.db,self.actor(2),None,{})
        with self.assertRaises(ValueError):self.call(action='dm',members=[2])
    def test_file_roundtrip_persistence_and_retry_deduplication(self):
        room=self.call(action='dm',members=[2])['room'];client=secrets.token_urlsafe(18)
        payload=dict(action='send',room=room,text='',client_id=client,file={'name':'Расчёт.xlsx','data':base64.b64encode(b'test\x00file').decode()})
        first=self.call(**payload);self.assertEqual(self.call(**payload),first)
        rows=chat.messages(self.db,self.actor(2),room)['messages'];self.assertEqual(len(rows),1)
        file_id=rows[0]['file_id'];self.assertEqual(chat.file_data(self.db,self.actor(2),file_id),('Расчёт.xlsx',b'test\x00file'))
        with self.assertRaises(PermissionError):chat.file_data(self.db,self.actor(4),file_id)
        self.db.close();self.db=self.connect()
        self.assertEqual(chat.file_data(self.db,self.actor(1),file_id)[1],b'test\x00file')
    def test_history_pagination_and_read_cursor(self):
        room=self.call(action='dm',members=[2])['room']
        for i in range(105):self.send(room)
        page=chat.messages(self.db,self.actor(2),room);self.assertTrue(page['hasOlder']);self.assertEqual(len(page['messages']),100)
        older=chat.messages(self.db,self.actor(2),room,page['messages'][0]['id']);self.assertEqual(len(older['messages']),5)
        state=chat.state(self.db,self.actor(2),{});self.assertEqual(state['rooms'][0]['unread'],105)
        self.call(2,action='read',room=room,last=page['messages'][-1]['id']);self.assertEqual(chat.state(self.db,self.actor(2),{})['rooms'][0]['unread'],0)
        self.call(2,action='read',room=room,last=1);self.assertEqual(chat.state(self.db,self.actor(2),{})['rooms'][0]['unread'],0)
    def test_bad_payloads_do_not_create_messages(self):
        room=self.call(action='dm',members=[2])['room']
        for changes in [{'text':''},{'text':'x'*8001},{'file':{'name':'../bad','data':'YQ=='}},{'file':{'name':'a','data':'bad'}},{'file':{'name':'a','data':''}},{'client_id':'bad'}]:
            body=dict(action='send',room=room,text='test',client_id=secrets.token_urlsafe(18));body.update(changes)
            with self.assertRaises(ValueError):self.call(**body)
        self.assertEqual(self.db.execute('SELECT count(*) FROM chat_messages').fetchone()[0],0)
    def test_http_authentication_hidden_page_and_attachment_headers(self):
        room=self.call(action='dm',members=[2])['room'];self.send(room,file={'name':'пример.html','data':base64.b64encode(b'<script>bad()</script>').decode()})
        file_id=chat.messages(self.db,self.actor(1),room)['messages'][0]['file_id'];token=secrets.token_urlsafe(24)
        self.db.execute('INSERT INTO sessions VALUES(?,?,?)',(server.token_key(token),1,int(time.time())+600));self.db.commit()
        with patch.object(server,'connect',self.connect),ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
            http.secure_cookie=False;http.app_urls={};thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start();origin='http://127.0.0.1:'+str(http.server_port)
            try:
                with urlopen(origin+'/messenger/') as response:
                    self.assertIn('?next=%2Fmessenger%2F',response.url)
                with self.assertRaises(HTTPError) as e:urlopen(origin+'/workspace-api/messenger')
                self.assertEqual(e.exception.code,403)
                e.exception.close()
                with urlopen(Request(origin+'/messenger/',headers={'Cookie':'orp_session='+token})) as response:self.assertIn('Мессенджер'.encode(),response.read())
                url=origin+'/workspace-api/messenger-file?id='+file_id
                with self.assertRaises(HTTPError) as e:urlopen(url)
                e.exception.close()
                with urlopen(Request(url,headers={'Cookie':'orp_session='+token})) as response:
                    self.assertEqual(response.headers['Content-Type'],'application/octet-stream');self.assertTrue(response.headers['Content-Disposition'].startswith('attachment;'));self.assertEqual(response.read(),b'<script>bad()</script>')
                handler=server.Handler.__new__(server.Handler);handler.server=SimpleNamespace(secure_cookie=False,app_urls={});handler.path='/workspace-api/apps';handler.headers={}
                self.assertNotIn('messenger',str(handler.dispatch(self.db,self.actor(1),'',None)))
            finally:http.shutdown();thread.join()

if __name__=='__main__':unittest.main()
