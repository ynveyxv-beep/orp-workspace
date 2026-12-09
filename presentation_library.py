"""Private PPTX library and signed ONLYOFFICE Docs integration."""
import base64,hashlib,hmac,io,json,os,secrets,time,uuid,zipfile
from urllib.parse import urlsplit,urlunsplit,urlencode,unquote
from urllib.request import build_opener,HTTPRedirectHandler,Request
from xml.etree import ElementTree as ET
import access_control as access

MAX_FILE=20*1024*1024
MAX_BODY=28*1024*1024
SCHEMA='''
CREATE TABLE IF NOT EXISTS presentations(id TEXT PRIMARY KEY,title TEXT NOT NULL,folder TEXT NOT NULL DEFAULT '',
 owner INTEGER NOT NULL REFERENCES users,created INTEGER NOT NULL,updated INTEGER NOT NULL,
 version INTEGER NOT NULL,active_key TEXT,editing INTEGER NOT NULL DEFAULT 0,save_error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS presentation_versions(document TEXT REFERENCES presentations ON DELETE CASCADE,
 number INTEGER NOT NULL,data BLOB NOT NULL,digest TEXT NOT NULL,created INTEGER NOT NULL,source TEXT NOT NULL,
 PRIMARY KEY(document,number));
CREATE TABLE IF NOT EXISTS presentation_sessions(key TEXT PRIMARY KEY,document TEXT REFERENCES presentations ON DELETE CASCADE,
 source_version INTEGER NOT NULL,closed INTEGER NOT NULL DEFAULT 0,last_hash TEXT);
CREATE TABLE IF NOT EXISTS presentation_grants(document TEXT REFERENCES presentations ON DELETE CASCADE,
 user_id INTEGER REFERENCES users,role_id INTEGER REFERENCES access_roles,
 permission TEXT NOT NULL CHECK(permission IN ('view','comment','edit')),
 CHECK((user_id IS NULL)!=(role_id IS NULL)));
'''

def settings(root):
    p=root/'onlyoffice.local.json'
    data=json.loads(p.read_text(encoding='utf-8-sig')) if p.exists() else {}
    for key in ('server_public','server_internal','app_internal','jwt_secret'):
        value=os.getenv('ORP_ONLYOFFICE_'+key.upper())
        if value is not None:data[key]=value
    return data

def configured(config):
    try:
        for key in ('server_public','server_internal','app_internal'):
            u=urlsplit(config[key]);assert u.scheme in ('http','https') and u.netloc and not u.username and not u.password and not u.query and not u.fragment
        return isinstance(config.get('jwt_secret'),str) and len(config['jwt_secret'])>=32
    except (KeyError,ValueError,AssertionError):return False

def validate_pptx(data):
    if not isinstance(data,bytes) or not 1<=len(data)<=MAX_FILE:raise ValueError('Размер PPTX — до 20 МБ')
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entries=z.infolist();names=[i.filename for i in entries]
            if len(entries)>5000 or len(names)!=len(set(names)) or sum(i.file_size for i in entries)>250*1024*1024:raise ValueError
            for i in entries:
                if i.flag_bits&1 or i.filename.startswith(('/','\\')) or '..' in i.filename.replace('\\','/').split('/') or 'vbaproject' in i.filename.lower():raise ValueError
            if z.testzip() is not None:raise ValueError
            for name in ('[Content_Types].xml','_rels/.rels','ppt/presentation.xml'):
                if z.getinfo(name).file_size>2*1024*1024:raise ValueError
                raw=z.read(name)
                if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():raise ValueError
                tree=ET.fromstring(raw)
                if name=='ppt/presentation.xml' and tree.tag!='{http://schemas.openxmlformats.org/presentationml/2006/main}presentation':raise ValueError
    except (zipfile.BadZipFile,KeyError,ValueError,ET.ParseError,RuntimeError,NotImplementedError):raise ValueError('Не удалось открыть PPTX. Файл повреждён, защищён паролем или имеет другой формат.')
    return data

def b64(data):return base64.urlsafe_b64encode(data).rstrip(b'=').decode()
def sign(payload,secret):
    body=b64(b'{"alg":"HS256","typ":"JWT"}')+'.'+b64(json.dumps(payload,separators=(',',':'),ensure_ascii=False).encode())
    return body+'.'+b64(hmac.new(secret.encode(),body.encode(),hashlib.sha256).digest())

def verify(token,secret):
    try:
        if not isinstance(token,str) or len(token)>100000:raise ValueError
        h,p,s=token.split('.');header=json.loads(base64.urlsafe_b64decode(h+'='*(-len(h)%4)))
        assert isinstance(header,dict) and header.get('alg')=='HS256' and len(secret)>=32
        assert hmac.compare_digest(s,b64(hmac.new(secret.encode(),(h+'.'+p).encode(),hashlib.sha256).digest()))
        payload=json.loads(base64.urlsafe_b64decode(p+'='*(-len(p)%4)))
        assert isinstance(payload,dict)
        if 'exp' in payload:assert type(payload['exp']) is int and payload['exp']>time.time()
        return payload
    except (ValueError,TypeError,AssertionError,UnicodeError):raise PermissionError('Недействительная подпись ONLYOFFICE')

def permission(db,user,doc):
    if not access.allowed(db,user,'presentations',entry=True):return None
    if access.is_admin(db,user) or doc['owner']==user['id']:return 'edit'
    levels={'view':1,'comment':2,'edit':3};result=None
    for row in db.execute('''SELECT permission FROM presentation_grants WHERE document=? AND
         (user_id=? OR role_id IN (SELECT role_id FROM user_roles WHERE user_id=?))''',(doc['id'],user['id'],user['id'])):
        if levels.get(row[0],0)>levels.get(result,0):result=row[0]
    return result

def document(db,user,identifier):
    if not isinstance(identifier,str):raise ValueError('Выберите презентацию')
    doc=db.execute('SELECT * FROM presentations WHERE id=?',(identifier,)).fetchone()
    level=permission(db,user,doc) if doc else None
    if not level:raise PermissionError('Презентация недоступна')
    return doc,level

def manageable(db,user,doc):
    return doc['owner']==user['id'] or access.is_admin(db,user)

def append_version(db,doc,data,source):
    digest=hashlib.sha256(data).hexdigest()
    current=db.execute('SELECT digest FROM presentation_versions WHERE document=? AND number=?',(doc['id'],doc['version'])).fetchone()
    if current and current[0]==digest:return doc['version'],digest
    number=doc['version']+1;now=int(time.time())
    db.execute('INSERT INTO presentation_versions VALUES(?,?,?,?,?,?)',(doc['id'],number,data,digest,now,source))
    db.execute("UPDATE presentations SET version=?,updated=?,save_error='' WHERE id=?",(number,now,doc['id']))
    return number,digest

def list_documents(db,user,root):
    result=[]
    for row in db.execute('SELECT * FROM presentations ORDER BY updated DESC'):
        level=permission(db,user,row)
        if level:
            item=dict(row);item.pop('active_key');item['permission']=level;item['manage']=manageable(db,user,row)
            item['bytes']=db.execute('SELECT length(data) FROM presentation_versions WHERE document=? AND number=?',(row['id'],row['version'])).fetchone()[0]
            result.append(item)
    return {'documents':result,'configured':configured(settings(root)),
            'can_create':access.allowed(db,user,'presentations','create',entry=True),'me':user['id']}

def dispatch(db,user,body,root):
    access.require(db,user,'presentations',entry=True)
    if body is None:return list_documents(db,user,root)
    action=body.get('action')
    if action in ('create','upload'):
        access.require(db,user,'presentations','create',entry=True)
        title=access.text(body.get('title'),200);folder=access.text(body.get('folder',''),100,False)
        if action=='create':data=(root/'presentations/blank.pptx').read_bytes()
        else:
            raw=body.get('data')
            if not isinstance(raw,str) or len(raw)>MAX_BODY:raise ValueError('Размер PPTX — до 20 МБ')
            try:data=base64.b64decode(raw,validate=True)
            except ValueError:raise ValueError('Не удалось прочитать файл')
        validate_pptx(data);identifier=uuid.uuid4().hex;now=int(time.time())
        db.execute('INSERT INTO presentations(id,title,folder,owner,created,updated,version) VALUES(?,?,?,?,?,?,1)',(identifier,title,folder,user['id'],now,now))
        db.execute('INSERT INTO presentation_versions VALUES(?,?,?,?,?,?)',(identifier,1,data,hashlib.sha256(data).hexdigest(),now,action))
        access.audit(db,user['id'],'presentation-'+action,{'document':identifier,'title':title})
        return {'id':identifier}
    doc,level=document(db,user,body.get('id'))
    if action=='history':
        return {'versions':[dict(r) for r in db.execute('SELECT number,created,source,length(data) AS bytes FROM presentation_versions WHERE document=? ORDER BY number DESC',(doc['id'],))]}
    if action=='editor':return editor_config(db,user,doc,level,root)
    if not manageable(db,user,doc):raise PermissionError('Управлять файлом может владелец или администратор')
    if type(body.get('version')) is not int or body['version']!=doc['version']:raise access.Conflict('Презентация уже обновлена. Обновите список.')
    if action=='rename':
        db.execute('UPDATE presentations SET title=?,folder=? WHERE id=?',(access.text(body.get('title'),200),access.text(body.get('folder',''),100,False),doc['id']))
    elif action=='restore':
        if doc['editing']:raise ValueError('Сначала закройте редактор у всех участников и дождитесь сохранения')
        number=body.get('number')
        if type(number) is not int or number<1:raise ValueError('Выберите версию')
        row=db.execute('SELECT data FROM presentation_versions WHERE document=? AND number=?',(doc['id'],number)).fetchone()
        if not row:raise ValueError('Версия не найдена')
        append_version(db,doc,row[0],'restore')
        if doc['active_key']:db.execute('UPDATE presentation_sessions SET closed=1 WHERE key=?',(doc['active_key'],))
        db.execute('UPDATE presentations SET active_key=NULL WHERE id=?',(doc['id'],))
    elif action=='delete':
        if doc['editing']:raise ValueError('Закройте редактор у всех участников перед удалением')
        db.execute('DELETE FROM presentations WHERE id=?',(doc['id'],))
    else:raise ValueError('Неизвестное действие')
    access.audit(db,user['id'],'presentation-'+action,{'document':doc['id']})
    return {}

def editor_config(db,user,doc,level,root):
    config=settings(root)
    if not configured(config):raise ValueError('Редактор ONLYOFFICE ещё не настроен. Каталог и файлы доступны.')
    key=doc['active_key']
    if not key:
        key='orp-'+doc['id']+'-'+secrets.token_hex(12)
        db.execute('INSERT INTO presentation_sessions(key,document,source_version) VALUES(?,?,?)',(key,doc['id'],doc['version']))
        db.execute('UPDATE presentations SET active_key=? WHERE id=?',(key,doc['id']))
    session=db.execute('SELECT * FROM presentation_sessions WHERE key=?',(key,)).fetchone()
    token=sign({'type':'source','id':doc['id'],'version':session['source_version'],'key':key,'user':user['id'],'exp':int(time.time())+28800},config['jwt_secret'])
    base=config['app_internal'].rstrip('/')
    payload={'documentType':'slide','type':'desktop','width':'100%','height':'100%',
      'document':{'fileType':'pptx','title':doc['title']+'.pptx','key':key,
                  'url':base+'/workspace-api/presentation-file?'+urlencode({'token':token}),
                  'permissions':{'edit':level=='edit','comment':level in ('edit','comment'),'review':False,'fillForms':False,'download':True,'print':True}},
      'editorConfig':{'mode':'view' if level=='view' else 'edit','lang':'ru',
                     'user':{'id':str(user['id']),'name':user['full_name'] or user['login']},
                     'callbackUrl':base+'/workspace-api/onlyoffice-callback?'+urlencode({'id':doc['id']}),
                     'customization':{'forcesave':True,'autosave':True}}}
    payload['token']=sign(payload,config['jwt_secret'])
    return {'config':payload,'script_url':config['server_public'].rstrip('/')+'/web-apps/apps/api/documents/api.js'}

def file_data(db,user,query,root):
    if query.get('token'):
        config=settings(root)
        if not configured(config):raise PermissionError('Редактор не настроен')
        claim=verify(query['token'][0],config['jwt_secret'])
        if claim.get('type')!='source':raise PermissionError('Недействительная ссылка')
        user=db.execute('SELECT * FROM users WHERE id=?',(claim.get('user'),)).fetchone()
        if not access.active(user):raise PermissionError('Войдите в рабочую область')
        doc,level=document(db,user,claim.get('id'))
        session=db.execute('SELECT * FROM presentation_sessions WHERE key=? AND document=?',(claim.get('key'),doc['id'])).fetchone()
        if not session or session['closed'] or doc['active_key']!=session['key'] or claim.get('version')!=session['source_version']:raise PermissionError('Ссылка устарела')
        number=session['source_version']
    else:
        if not access.active(user):raise PermissionError('Войдите в рабочую область')
        doc,level=document(db,user,query.get('id',[None])[0])
        try:number=int(query.get('version',[doc['version']])[0])
        except (ValueError,TypeError):raise ValueError('Некорректная версия')
    row=db.execute('SELECT data FROM presentation_versions WHERE document=? AND number=?',(doc['id'],number)).fetchone()
    if not row:raise ValueError('Версия не найдена')
    return doc['title'],row[0]

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('Перенаправление при сохранении запрещено')

def saved_file(root,url):
    config=settings(root);u=urlsplit(url if isinstance(url,str) else '')
    allowed=[urlsplit(config[k]) for k in ('server_public','server_internal')]
    relative=None
    for origin in allowed:
        prefix=origin.path.rstrip('/')
        if (u.scheme,u.netloc)==(origin.scheme,origin.netloc) and u.path.startswith(prefix+'/cache/files/'):
            relative=u.path[len(prefix):]
            break
    if u.username or u.password or u.fragment or relative is None or any(p in ('.','..') for p in unquote(relative).split('/')):
        raise ValueError('Неизвестный адрес сохранения ONLYOFFICE')
    internal=urlsplit(config['server_internal']);target=urlunsplit((internal.scheme,internal.netloc,internal.path.rstrip('/')+relative,u.query,''))
    with build_opener(NoRedirect).open(Request(target),timeout=15) as response:
        data=response.read(MAX_FILE+1)
    return validate_pptx(data)

def callback_payload(root,body,authorization):
    config=settings(root)
    if not configured(config):raise PermissionError('Редактор не настроен')
    token=body.get('token') or (authorization[7:] if authorization.startswith('Bearer ') else None)
    claims=verify(token,config['jwt_secret']);payload=claims.get('payload',claims)
    if not isinstance(payload,dict):raise PermissionError('Некорректная подпись')
    for key in ('key','status','url','users'):
        if key in body and body[key]!=payload.get(key):raise PermissionError('Данные callback не совпадают с подписью')
    status=payload.get('status')
    if type(status) is not int or status not in (1,2,3,4,6,7) or not isinstance(payload.get('key'),str):raise ValueError('Некорректный callback')
    return payload

def prepare_callback(root,body,authorization):
    payload=callback_payload(root,body,authorization)
    return payload,saved_file(root,payload.get('url')) if payload['status'] in (2,6) else None

def apply_callback(db,identifier,payload,data):
    session=db.execute('SELECT * FROM presentation_sessions WHERE key=? AND document=?',(payload['key'],identifier)).fetchone()
    doc=db.execute('SELECT * FROM presentations WHERE id=?',(identifier,)).fetchone()
    if not session or not doc:raise PermissionError('Сессия редактирования не найдена')
    status=payload['status'];digest=hashlib.sha256(data).hexdigest() if data else None
    if session['closed']:
        if status in (2,6) and digest==session['last_hash']:return {'error':0}
        if status==4:return {'error':0}
        raise PermissionError('Сессия редактирования уже закрыта')
    if doc['active_key']!=session['key']:raise PermissionError('Сессия устарела')
    if status in (2,6):
        validate_pptx(data);number,digest=append_version(db,doc,data,'onlyoffice')
        db.execute("UPDATE presentations SET save_error='',editing=? WHERE id=?",(status==6,identifier))
        db.execute('UPDATE presentation_sessions SET last_hash=? WHERE key=?',(digest,session['key']))
    elif status in (3,7):db.execute('UPDATE presentations SET save_error=? WHERE id=?',('ONLYOFFICE сообщил об ошибке сохранения. Предыдущая версия сохранена.',identifier))
    elif status==1:db.execute('UPDATE presentations SET editing=? WHERE id=?',(bool(payload.get('users')),identifier))
    if status in (2,4):
        db.execute('UPDATE presentation_sessions SET closed=1 WHERE key=?',(session['key'],))
        db.execute('UPDATE presentations SET active_key=NULL,editing=0 WHERE id=?',(identifier,))
    return {'error':0}
