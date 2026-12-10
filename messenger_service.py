"""Private pilot chats. All reads and downloads require room membership."""
import base64
import binascii
import secrets
import time
import re
import access_control as access

MAX_FILE = 20 * 1024 * 1024
MAX_BODY = 28 * 1024 * 1024
SCHEMA = '''
CREATE TABLE IF NOT EXISTS chat_rooms(id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, owner INTEGER REFERENCES users, dm_key TEXT UNIQUE, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS chat_members(room TEXT REFERENCES chat_rooms ON DELETE CASCADE, user_id INTEGER REFERENCES users, last_read INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(room,user_id));
CREATE TABLE IF NOT EXISTS chat_messages(id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL REFERENCES chat_rooms ON DELETE CASCADE, author INTEGER NOT NULL REFERENCES users, text TEXT NOT NULL, created INTEGER NOT NULL, client_id TEXT NOT NULL, UNIQUE(author,client_id));
CREATE INDEX IF NOT EXISTS chat_messages_room ON chat_messages(room,id);
CREATE TABLE IF NOT EXISTS chat_files(id TEXT PRIMARY KEY, message INTEGER UNIQUE NOT NULL REFERENCES chat_messages ON DELETE CASCADE, name TEXT NOT NULL, size INTEGER NOT NULL, data BLOB NOT NULL);
'''

def member(db, actor, room):
    if not access.active(actor) or not db.execute('SELECT 1 FROM chat_members WHERE room=? AND user_id=?',(room,actor['id'])).fetchone():
        raise PermissionError('Нет доступа к переписке')

def people(db):
    return [dict(r) for r in db.execute("SELECT u.id,u.login,coalesce(nullif(p.display_name,''),nullif(u.full_name,''),u.login) AS name,(u.enabled AND NOT u.must_setup) AS enabled FROM users u LEFT JOIN user_profiles p ON p.user_id=u.id ORDER BY name")]

def messages(db, actor, room, before=None):
    member(db,actor,room)
    cursor=int(before) if before else 9223372036854775807
    rows=[dict(r) for r in db.execute('''SELECT m.*,f.id AS file_id,f.name AS file_name,f.size AS file_size
        FROM chat_messages m LEFT JOIN chat_files f ON f.message=m.id
        WHERE m.room=? AND m.id<? ORDER BY m.id DESC LIMIT 101''',(room,cursor))]
    return {'messages':list(reversed(rows[:100])),'hasOlder':len(rows)>100}

def state(db, actor, query):
    users=people(db); names={u['id']:u['name'] for u in users}
    rooms=[]
    for row in db.execute('''SELECT r.*,cm.last_read,
        (SELECT max(id) FROM chat_messages WHERE room=r.id) AS latest,
        (SELECT count(*) FROM chat_messages WHERE room=r.id AND id>cm.last_read AND author<>?) AS unread
        FROM chat_rooms r JOIN chat_members cm ON cm.room=r.id WHERE cm.user_id=?
        ORDER BY coalesce(latest,0) DESC,r.created DESC''',(actor['id'],actor['id'])):
        room=dict(row)
        room['members']=[r[0] for r in db.execute('SELECT user_id FROM chat_members WHERE room=?',(room['id'],))]
        if room['kind']=='dm':room['title']=next((names.get(i,'Пользователь') for i in room['members'] if i!=actor['id']),'Личная переписка')
        last=db.execute('SELECT text,created FROM chat_messages WHERE id=?',(room['latest'],)).fetchone()
        room['preview']=(last['text'][:120] or 'Вложение') if last else 'Переписка создана'
        room['updated']=last['created'] if last else room['created']
        rooms.append(room)
    result={'me':actor['id'],'users':users,'rooms':rooms}
    room=query.get('room',[None])[0]
    if room:result.update(messages(db,actor,room,query.get('before',[None])[0]))
    return result

def dispatch(db, actor, body, query):
    if not access.active(actor):raise PermissionError('Войдите в рабочую область')
    if body is None:return state(db,actor,query)
    action=body.get('action')
    if action in ('dm','group'):
        ids=body.get('members')
        if not isinstance(ids,list) or not 1<=len(ids)<=19 or any(type(i) is not int for i in ids):raise ValueError('Выберите от 1 до 19 участников')
        ids=sorted(set(ids+[actor['id']]))
        if len(ids)<2:raise ValueError('Выберите коллегу')
        for uid in ids:
            if not access.active(db.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()):raise ValueError('Пользователь недоступен')
        title=body.get('title','')
        if not isinstance(title,str):raise ValueError('Укажите название')
        title=title.strip()
        dm_key=None
        if action=='dm':
            if len(ids)!=2:raise ValueError('Личная переписка рассчитана на двух участников')
            dm_key=':'.join(map(str,ids))
            old=db.execute('SELECT id FROM chat_rooms WHERE dm_key=?',(dm_key,)).fetchone()
            if old:return {'room':old['id']}
        elif not 1<=len(title)<=80:raise ValueError('Название группы: от 1 до 80 символов')
        room=secrets.token_urlsafe(18)
        db.execute('INSERT INTO chat_rooms VALUES(?,?,?,?,?,?)',(room,action,title,actor['id'],dm_key,int(time.time())))
        db.executemany('INSERT INTO chat_members(room,user_id) VALUES(?,?)',[(room,i) for i in ids])
        return {'room':room}
    room=body.get('room')
    if not isinstance(room,str):raise ValueError('Выберите переписку')
    member(db,actor,room)
    if action=='read':
        last=body.get('last')
        if type(last) is not int or last<0:raise ValueError('Некорректное сообщение')
        if last and not db.execute('SELECT 1 FROM chat_messages WHERE id=? AND room=?',(last,room)).fetchone():raise ValueError('Сообщение не найдено')
        db.execute('UPDATE chat_members SET last_read=max(last_read,?) WHERE room=? AND user_id=?',(last,room,actor['id']))
        return {'ok':True}
    if action!='send':raise ValueError('Неизвестное действие')
    text=body.get('text','');client=body.get('client_id','')
    if not isinstance(text,str) or len(text)>8000:raise ValueError('Сообщение: до 8000 символов')
    if not isinstance(client,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',client):raise ValueError('Некорректный идентификатор сообщения')
    old=db.execute('SELECT id,room FROM chat_messages WHERE author=? AND client_id=?',(actor['id'],client)).fetchone()
    if old:
        if old['room']!=room:raise ValueError('Идентификатор уже использован')
        return {'id':old['id']}
    attachment=body.get('file');data=None
    if attachment is not None:
        if not isinstance(attachment,dict):raise ValueError('Некорректный файл')
        name=attachment.get('name');encoded=attachment.get('data')
        if not isinstance(name,str) or not name.strip() or len(name)>240 or any(ord(c)<32 for c in name) or '/' in name or '\\' in name:raise ValueError('Некорректное имя файла')
        if not isinstance(encoded,str) or len(encoded)>((MAX_FILE+2)//3)*4:raise ValueError('Файл должен быть не больше 20 МБ')
        try:data=base64.b64decode(encoded,validate=True)
        except (ValueError,binascii.Error):raise ValueError('Не удалось прочитать файл')
        if not 0<len(data)<=MAX_FILE:raise ValueError('Файл пустой или больше 20 МБ')
    if not text.strip() and data is None:raise ValueError('Введите сообщение или прикрепите файл')
    message=db.execute('INSERT INTO chat_messages(room,author,text,created,client_id) VALUES(?,?,?,?,?)',(room,actor['id'],text.strip(),int(time.time()),client)).lastrowid
    if data is not None:db.execute('INSERT INTO chat_files VALUES(?,?,?,?,?)',(secrets.token_urlsafe(18),message,name,len(data),data))
    db.execute('UPDATE chat_members SET last_read=? WHERE room=? AND user_id=?',(message,room,actor['id']))
    return {'id':message}

def file_data(db, actor, file_id):
    if not access.active(actor):raise PermissionError('Войдите в рабочую область')
    row=db.execute('SELECT f.name,f.data,m.room FROM chat_files f JOIN chat_messages m ON m.id=f.message WHERE f.id=?',(file_id,)).fetchone()
    if not row:raise ValueError('Файл не найден')
    member(db,actor,row['room'])
    return row['name'],row['data']
