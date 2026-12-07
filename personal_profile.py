"""Self-service profile; job position and role grants remain administrative."""
import base64
import binascii
import hmac
import secrets
import struct
import time
import zlib
from datetime import datetime, timezone
import access_control as access

MAX_AVATAR_BYTES=300*1024
MAX_BODY=450*1024
SCHEMA='''CREATE TABLE IF NOT EXISTS user_profiles(
 user_id INTEGER PRIMARY KEY REFERENCES users ON DELETE CASCADE,
 display_name TEXT NOT NULL DEFAULT '', bio TEXT NOT NULL DEFAULT '', avatar BLOB,
 revision INTEGER NOT NULL DEFAULT 1);'''

def validate_avatar(value):
    if value is None:return None
    prefix='data:image/png;base64,'
    if not isinstance(value,str) or not value.startswith(prefix) or len(value)>len(prefix)+(MAX_AVATAR_BYTES+2)//3*4:
        raise ValueError('Фото должно быть PNG размером до 300 КБ')
    try:data=base64.b64decode(value[len(prefix):],validate=True)
    except (ValueError,binascii.Error):raise ValueError('Не удалось прочитать фото')
    if not 50<=len(data)<=MAX_AVATAR_BYTES or not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Не удалось прочитать PNG')
    offset=8;compressed=[];width=height=channels=None;ended=False
    try:
        while offset<len(data):
            length=struct.unpack('>I',data[offset:offset+4])[0]
            kind=data[offset+4:offset+8];payload=data[offset+8:offset+8+length]
            finish=offset+12+length
            if finish>len(data) or len(kind)!=4:raise ValueError
            crc=struct.unpack('>I',data[offset+8+length:finish])[0]
            if binascii.crc32(kind+payload)&0xffffffff!=crc:raise ValueError
            if offset==8 and kind!=b'IHDR':raise ValueError
            if kind==b'IHDR':
                if width is not None or length!=13:raise ValueError
                width,height,depth,color,compression,filtering,interlace=struct.unpack('>IIBBBBB',payload)
                if not 1<=width<=512 or not 1<=height<=512 or depth!=8 or color not in (2,6) or compression or filtering or interlace:raise ValueError
                channels=3 if color==2 else 4
            elif kind==b'IDAT':compressed.append(payload)
            elif kind==b'IEND':
                if length or finish!=len(data):raise ValueError
                ended=True
            elif kind not in (b'sRGB',b'gAMA',b'cHRM',b'pHYs'):raise ValueError
            offset=finish
        if not ended or width is None or not compressed:raise ValueError
        expected=(width*channels+1)*height
        decoder=zlib.decompressobj();pixels=decoder.decompress(b''.join(compressed),expected+1)
        if len(pixels)!=expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:raise ValueError
        if any(pixels[y*(width*channels+1)]>4 for y in range(height)):raise ValueError
    except (ValueError,TypeError,struct.error,zlib.error):raise ValueError('Фото повреждено. Загрузите его заново через личный кабинет.')
    return data

def card(db,user):
    row=db.execute('SELECT * FROM user_profiles WHERE user_id=?',(user['id'],)).fetchone()
    display=row['display_name'] if row else ''
    return {'display_name':display,'display_label':display or user['full_name'] or user['login'],
            'avatar':'data:image/png;base64,'+base64.b64encode(row['avatar']).decode() if row and row['avatar'] else None,
            'revision':row['revision'] if row else 0}

def read(db,user):
    result=card(db,user);row=db.execute('SELECT bio FROM user_profiles WHERE user_id=?',(user['id'],)).fetchone()
    result.update({'user':access.public_user(user),'bio':row['bio'] if row else '',
                   'position_label':access.POSITIONS.get(user['position'],user['position']),
                   'roles':access.context(db,user)['assignedRoles'],
                   'sections':[{'key':k,'title':v} for k,v in access.RESOURCES.items() if access.allowed(db,user,k,entry=True)],
                   'department':None,'manager':None,
                   'active_sessions':db.execute('SELECT count(*) FROM sessions WHERE user_id=? AND expires>?',(user['id'],int(time.time()))).fetchone()[0]})
    if user['department']:
        r=db.execute('SELECT id,name FROM departments WHERE id=?',(user['department'],)).fetchone()
        result['department']=dict(r) if r else None
    if user['manager']:
        r=db.execute('SELECT id,login,full_name,position FROM users WHERE id=?',(user['manager'],)).fetchone()
        result['manager']=dict(r) if r else None
    result['work']=None
    if access.allowed(db,user,'planner',entry=True):
        tasks=db.execute('SELECT status,due FROM tasks WHERE assignee=?',(user['id'],)).fetchall()
        now=datetime.now(timezone.utc);late=0
        for task in tasks:
            if task['status']!=2 and task['due']:
                try:late+=datetime.fromisoformat(task['due']+'T17:00:00+03:00')<now
                except ValueError:pass
        result['work']={'assigned':len(tasks),'open':sum(t['status']!=2 for t in tasks),
                        'in_progress':sum(t['status']==1 for t in tasks),'done':sum(t['status']==2 for t in tasks),'overdue':late}
    return result

def dispatch(db,user,key,body,hash_password):
    if body is None:return read(db,user)
    action=body.get('action')
    if action=='save':
        if set(body)-{'action','revision','display_name','bio','avatar'}:raise ValueError('Должность и доступы меняет администратор')
        display=access.text(body.get('display_name',''),80,False);bio=access.text(body.get('bio',''),1000,False)
        row=db.execute('SELECT * FROM user_profiles WHERE user_id=?',(user['id'],)).fetchone();revision=row['revision'] if row else 0
        if type(body.get('revision')) is not int or body['revision']!=revision:raise access.Conflict('Профиль изменён в другой вкладке. Обновите страницу.')
        avatar=validate_avatar(body['avatar']) if 'avatar' in body else row['avatar'] if row else None
        db.execute('INSERT INTO user_profiles VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET display_name=excluded.display_name,bio=excluded.bio,avatar=excluded.avatar,revision=excluded.revision',(user['id'],display,bio,avatar,revision+1))
        access.audit(db,user['id'],'profile-updated',{'user':user['id'],'avatar_changed':'avatar' in body})
        return {'revision':revision+1}
    if action=='change-password':
        if set(body)!={'action','current_password','new_password'}:raise ValueError('Некорректные данные')
        current=body['current_password'];new=body['new_password']
        if not isinstance(current,str) or len(current)>256 or not isinstance(new,str) or not 12<=len(new)<=256:raise ValueError('Новый пароль должен содержать 12–256 символов')
        salt,expected=user['password'].split(':')
        if not hmac.compare_digest(hash_password(current,salt),expected):raise ValueError('Текущий пароль неверен')
        if current==new:raise ValueError('Новый пароль должен отличаться от текущего')
        salt=secrets.token_hex(16)
        db.execute('UPDATE users SET password=? WHERE id=?',(salt+':'+hash_password(new,salt),user['id']))
        db.execute('DELETE FROM sessions WHERE user_id=? AND token<>?',(user['id'],key))
        db.execute('UPDATE access_invites SET used=1 WHERE user_id=?',(user['id'],))
        access.audit(db,user['id'],'own-password-change',{'user':user['id']})
        return {}
    if action=='revoke-others':
        if set(body)!={'action'}:raise ValueError('Некорректные данные')
        db.execute('DELETE FROM sessions WHERE user_id=? AND token<>?',(user['id'],key))
        access.audit(db,user['id'],'own-sessions-revoked',{'user':user['id']})
        return {}
    raise ValueError('Неизвестное действие')
