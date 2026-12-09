"""Positions, additive role grants and administrative access management."""
import hashlib
import json
import secrets
import sqlite3
import time

POSITIONS = {'МС':'Младший специалист','С':'Специалист','ВС':'Ведущий специалист',
             'СС':'Старший специалист','ГС':'Главный специалист','РП1':'Руководитель проекта первого уровня',
             'РП2':'Руководитель проекта второго уровня','РП3':'Руководитель проекта третьего уровня'}
RESOURCES = {'presentations':'Презентации','planner':'Планировщик','roadmaps':'Дорожные карты','calculatorPlan':'Калькулятор 2.0',
             'orgStructure':'Оргструктура','calculator':'Калькулятор 1.0','orbit':'Орбита',
             'ocr':'OCR','transcription':'Автопротоколирование'}
ACTIONS = {'view':'Просмотр','create':'Создание','edit':'Изменение','delete':'Удаление',
           'assign':'Назначение','publish':'Публикация'}
SCOPES = {'own':'Свои записи','team':'Своя команда','department':'Своё подразделение','all':'Весь ОРП'}
# External applications have their own editor; ORP controls entry, not their inner controls.
RESOURCE_ACTIONS = {'presentations':['view','create'],'planner':['view','create','edit','assign','publish'],
                    'roadmaps':['view','create','edit','delete','assign'],
                    'calculatorPlan':['view','edit'], 'orgStructure':['view'],
                    'calculator':['view'],'orbit':['view'],'ocr':['view'],'transcription':['view']}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS access_meta(id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL, revision INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS departments(id INTEGER PRIMARY KEY, name TEXT NOT NULL, parent INTEGER REFERENCES departments);
CREATE TABLE IF NOT EXISTS access_roles(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, system_key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS role_grants(role_id INTEGER REFERENCES access_roles ON DELETE CASCADE,
 resource TEXT NOT NULL, action TEXT NOT NULL, scope TEXT NOT NULL, PRIMARY KEY(role_id,resource,action,scope));
CREATE TABLE IF NOT EXISTS user_roles(user_id INTEGER REFERENCES users ON DELETE CASCADE,
 role_id INTEGER REFERENCES access_roles ON DELETE CASCADE, PRIMARY KEY(user_id,role_id));
CREATE TABLE IF NOT EXISTS access_invites(token TEXT PRIMARY KEY, user_id INTEGER REFERENCES users,
 expires INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS access_audit(id INTEGER PRIMARY KEY, actor INTEGER REFERENCES users,
 action TEXT NOT NULL, detail TEXT NOT NULL, created_at INTEGER NOT NULL);
'''

class Conflict(ValueError):
    pass

def migrate(db):
    db.executescript(SCHEMA)
    cols={r['name'] for r in db.execute('PRAGMA table_info(users)')}
    for name,definition in [('position',"TEXT NOT NULL DEFAULT 'МС'"),('full_name',"TEXT NOT NULL DEFAULT ''"),
                            ('department','INTEGER REFERENCES departments'),('manager','INTEGER REFERENCES users'),
                            ('enabled','INTEGER NOT NULL DEFAULT 1'),('must_setup','INTEGER NOT NULL DEFAULT 0')]:
        if name not in cols:db.execute(f'ALTER TABLE users ADD COLUMN {name} {definition}')
    if not db.execute('SELECT 1 FROM access_meta WHERE id=1').fetchone():
        for position in POSITIONS:
            db.execute('INSERT INTO access_roles(name,system_key) VALUES(?,?)',(position,'position:'+position))
        db.execute("INSERT INTO access_roles(name,system_key) VALUES('Администратор','admin')")
        # Preserve current users' section access, without granting administrative rights.
        for position in POSITIONS:
            role=db.execute('SELECT id FROM access_roles WHERE system_key=?',('position:'+position,)).fetchone()[0]
            for resource in RESOURCES:
                db.execute('INSERT INTO role_grants VALUES(?,?,?,?)',(role,resource,'view','own' if resource=='planner' else 'all'))
            for resource,action in [('planner','create'),('planner','edit'),('roadmaps','create'),('roadmaps','edit'),('roadmaps','delete')]:
                db.execute('INSERT INTO role_grants VALUES(?,?,?,?)',(role,resource,action,'own'))
            db.execute('INSERT INTO role_grants VALUES(?,?,?,?)',(role,'calculatorPlan','edit','all'))
            if position not in ('МС','С'):
                for resource,action in [('planner','view'),('planner','assign'),('planner','publish'),('planner','edit'),('roadmaps','view'),('roadmaps','assign')]:
                    db.execute('INSERT OR IGNORE INTO role_grants VALUES(?,?,?,?)',(role,resource,action,'team'))
        for user in db.execute('SELECT id,role FROM users').fetchall():
            position={0:'МС',1:'С',2:'ВС',3:'ГС'}.get(user['role'],'МС')
            db.execute('UPDATE users SET position=? WHERE id=?',(position,user['id']))
            assign_position_role(db,user['id'],position)
        db.execute('INSERT INTO access_meta VALUES(1,1,1)')
        audit(db,None,'migration',{'version':1})
    if db.execute('SELECT version FROM access_meta WHERE id=1').fetchone()[0]<2:
        for role in db.execute("SELECT id FROM access_roles WHERE system_key LIKE 'position:%'").fetchall():
            for action in ('view','create'):
                db.execute('INSERT OR IGNORE INTO role_grants VALUES(?,?,?,?)',(role[0],'presentations',action,'all'))
        db.execute('UPDATE access_meta SET version=2,revision=revision+1 WHERE id=1')


def assign_position_role(db,user_id,position):
    role=db.execute('SELECT id FROM access_roles WHERE system_key=?',('position:'+position,)).fetchone()
    if role:db.execute('INSERT OR IGNORE INTO user_roles VALUES(?,?)',(user_id,role[0]))

def active(user):
    return bool(user is not None and user['enabled'] and not user['must_setup'])

def is_admin(db,user):
    return active(user) and bool(db.execute("SELECT 1 FROM user_roles ur JOIN access_roles r ON r.id=ur.role_id WHERE ur.user_id=? AND r.system_key='admin'",(user['id'],)).fetchone())

def grants(db,user):
    if not active(user):return []
    if is_admin(db,user):return [{'resource':r,'action':a,'scope':'all'} for r in RESOURCES for a in RESOURCE_ACTIONS[r]]
    return [dict(r) for r in db.execute('SELECT DISTINCT resource,action,scope FROM role_grants g JOIN user_roles ur ON ur.role_id=g.role_id WHERE ur.user_id=?',(user['id'],))]

def subordinates(db,user_id):
    return {r[0] for r in db.execute('''WITH RECURSIVE team(id) AS
      (SELECT id FROM users WHERE manager=? UNION SELECT u.id FROM users u JOIN team t ON u.manager=t.id)
      SELECT id FROM team''',(user_id,))}

def in_scope(db,user,scope,target):
    if scope=='all':return True
    if target is None:return False
    if user['id']==target:return True
    if scope=='team':return target in subordinates(db,user['id'])
    if scope=='department' and user['department'] is not None:
        return bool(db.execute('SELECT 1 FROM users WHERE id=? AND department=?',(target,user['department'])).fetchone())
    return False

def allowed(db,user,resource,action='view',target=None,entry=False):
    if is_admin(db,user):return True
    return any(g['resource']==resource and g['action']==action and
               (entry or in_scope(db,user,g['scope'],target)) for g in grants(db,user))

def require(db,user,resource,action='view',target=None,entry=False):
    if not allowed(db,user,resource,action,target,entry):raise PermissionError('Нет доступа: '+RESOURCES.get(resource,resource))

def can_assign(db,user,target,resource='planner'):
    if not active(target):return False
    if user['id']==target['id']:return allowed(db,user,resource,'create',user['id'])
    return allowed(db,user,resource,'assign',target['id'])

def task_visible(db,user,task):
    if not allowed(db,user,'planner',entry=True):return False
    return (task['author']==user['id'] or task['assignee']==user['id'] or task['published'] or task['assignee'] is None
            or allowed(db,user,'planner','view',task['author'])
            or (task['assignee'] is not None and allowed(db,user,'planner','view',task['assignee'])))

def roadmap_allowed(db,user,roadmap,action='view'):
    return allowed(db,user,'roadmaps',action,roadmap['owner'])

def public_user(row):
    return {key:row[key] for key in ('id','login','full_name','position','role','department','manager','enabled','must_setup')}

def context(db,user):
    return {'admin':is_admin(db,user),'grants':grants(db,user),
            'assignedRoles':[dict(r) for r in db.execute('SELECT r.id,r.name FROM access_roles r JOIN user_roles ur ON ur.role_id=r.id WHERE ur.user_id=? ORDER BY r.name',(user['id'],))],
            'team':sorted(subordinates(db,user['id'])),
            'roadmapAssignable':[r['id'] for r in db.execute('SELECT * FROM users') if can_assign(db,user,r,'roadmaps')],
            'assignable':[r['id'] for r in db.execute('SELECT * FROM users') if can_assign(db,user,r)]}

def filtered_apps(db,user,apps):
    return {key:value for key,value in apps.items() if value and allowed(db,user,key,entry=True)}

def audit(db,actor,action,detail):
    db.execute('INSERT INTO access_audit(actor,action,detail,created_at) VALUES(?,?,?,?)',(actor,action,json.dumps(detail,ensure_ascii=False),int(time.time())))

def admin_count(db):
    return db.execute("SELECT count(DISTINCT u.id) FROM users u JOIN user_roles ur ON ur.user_id=u.id JOIN access_roles r ON r.id=ur.role_id WHERE r.system_key='admin' AND u.enabled=1 AND u.must_setup=0").fetchone()[0]

def bootstrap_admin(db,login):
    user=db.execute('SELECT * FROM users WHERE login=?',(login,)).fetchone()
    if not active(user):raise ValueError('Нужен существующий активный пользователь с заданным паролем')
    role=db.execute("SELECT id FROM access_roles WHERE system_key='admin'").fetchone()[0]
    db.execute('INSERT OR IGNORE INTO user_roles VALUES(?,?)',(user['id'],role))
    db.execute('UPDATE access_meta SET revision=revision+1 WHERE id=1')
    audit(db,user['id'],'bootstrap-admin',{'user':user['id']})

def identifier(value,nullable=False):
    if nullable and value is None:return None
    if type(value) is not int or value<1:raise ValueError('Некорректный идентификатор')
    return value

def text(value,max_length=200,required=True):
    if not isinstance(value,str) or len(value)>max_length or (required and not value.strip()):raise ValueError('Проверьте название или логин')
    return value.strip()

def check_cycle(db,table,current,parent):
    seen={current} if current else set()
    while parent is not None:
        if parent in seen:raise ValueError('Получается цикл подчинённости')
        seen.add(parent)
        row=db.execute('SELECT '+('manager' if table=='users' else 'parent')+' FROM '+table+' WHERE id=?',(parent,)).fetchone()
        if not row:raise ValueError('Руководитель или подразделение не найдены')
        parent=row[0]

def invite(db,user_id):
    token=secrets.token_urlsafe(32)
    db.execute('UPDATE access_invites SET used=1 WHERE user_id=?',(user_id,))
    db.execute('INSERT INTO access_invites VALUES(?,?,?,0)',(hashlib.sha256(token.encode()).hexdigest(),user_id,int(time.time())+86400))
    db.execute('DELETE FROM sessions WHERE user_id=?',(user_id,))
    db.execute('UPDATE users SET must_setup=1 WHERE id=?',(user_id,))
    return '/accept-invite/#'+token

def accept_invite(db,body,hash_password):
    token=body.get('token');password=body.get('password')
    if not isinstance(token,str) or not 30<=len(token)<=200:raise ValueError('Ссылка недействительна или истекла')
    if not isinstance(password,str) or not 12<=len(password)<=256:raise ValueError('Пароль должен содержать 12–256 символов')
    row=db.execute('SELECT i.*,u.enabled FROM access_invites i JOIN users u ON u.id=i.user_id WHERE token=?',(hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    if not row or row['used'] or row['expires']<=int(time.time()) or not row['enabled']:raise ValueError('Ссылка недействительна или истекла')
    salt=secrets.token_hex(16)
    db.execute('UPDATE users SET password=?,must_setup=0 WHERE id=?',(salt+':'+hash_password(password,salt),row['user_id']))
    db.execute('UPDATE access_invites SET used=1 WHERE token=?',(row['token'],))
    db.execute('DELETE FROM sessions WHERE user_id=?',(row['user_id'],))
    audit(db,row['user_id'],'password-set',{'user':row['user_id']})
    return {}

def dispatch(db,actor,body,hash_password):
    if not is_admin(db,actor):raise PermissionError('Требуется роль администратора')
    if body is None:
        users=[public_user(u) for u in db.execute('SELECT * FROM users ORDER BY login')]
        for u in users:u['roles']=[r[0] for r in db.execute('SELECT role_id FROM user_roles WHERE user_id=?',(u['id'],))]
        roles=[dict(r) for r in db.execute('SELECT * FROM access_roles ORDER BY id')]
        for r in roles:r['grants']=[dict(g) for g in db.execute('SELECT resource,action,scope FROM role_grants WHERE role_id=?',(r['id'],))]
        return {'users':users,'roles':roles,'departments':[dict(r) for r in db.execute('SELECT * FROM departments ORDER BY name')],
                'positions':POSITIONS,'resources':RESOURCES,'actions':ACTIONS,'resourceActions':RESOURCE_ACTIONS,'scopes':SCOPES,
                'revision':db.execute('SELECT revision FROM access_meta WHERE id=1').fetchone()[0],
                'audit':[dict(r) for r in db.execute('SELECT * FROM access_audit ORDER BY id DESC LIMIT 100')]}
    if type(body.get('revision')) is not int or body.get('revision')!=db.execute('SELECT revision FROM access_meta WHERE id=1').fetchone()[0]:raise Conflict('Настройки уже изменились. Обновите страницу.')
    had_admin=admin_count(db)>0
    action=body.get('action');result={};detail={}
    if action=='save-user':
        uid=identifier(body.get('id'),True);old=db.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone() if uid else None
        if uid and not old:raise ValueError('Пользователь не найден')
        login=text(body.get('login'),100);name=text(body.get('full_name',''),200,False);position=body.get('position')
        if position not in POSITIONS:raise ValueError('Выберите должность')
        dept=identifier(body.get('department'),True);manager=identifier(body.get('manager'),True)
        if dept and not db.execute('SELECT 1 FROM departments WHERE id=?',(dept,)).fetchone():raise ValueError('Подразделение не найдено')
        check_cycle(db,'users',uid,manager)
        if manager and not db.execute('SELECT 1 FROM users WHERE id=? AND enabled=1',(manager,)).fetchone():raise ValueError('Руководитель заблокирован')
        roles=body.get('roles')
        if not isinstance(roles,list) or len(roles)>100:raise ValueError('Выберите роли')
        roles=set(identifier(r) for r in roles)
        for role in roles:
            if not db.execute('SELECT 1 FROM access_roles WHERE id=?',(role,)).fetchone():raise ValueError('Роль не найдена')
        enabled=body.get('enabled',True)
        if type(enabled) is not bool:raise ValueError('Некорректное состояние учётной записи')
        legacy={'МС':0,'С':1,'ВС':2,'СС':2,'ГС':3,'РП1':3,'РП2':3,'РП3':3}[position]
        try:
            if old:
                db.execute('UPDATE users SET login=?,full_name=?,position=?,department=?,manager=?,enabled=?,role=? WHERE id=?',(login,name,position,dept,manager,enabled,legacy,uid))
            else:
                salt=secrets.token_hex(16);password=salt+':'+hash_password(secrets.token_urlsafe(48),salt)
                uid=db.execute('INSERT INTO users(login,password,role,position,full_name,department,manager,enabled,must_setup) VALUES(?,?,?,?,?,?,?,?,1)',(login,password,legacy,position,name,dept,manager,enabled)).lastrowid
        except sqlite3.IntegrityError:raise ValueError('Такой логин уже занят')
        previous=[r[0] for r in db.execute('SELECT role_id FROM user_roles WHERE user_id=?',(uid,))]
        db.execute('DELETE FROM user_roles WHERE user_id=?',(uid,))
        db.executemany('INSERT INTO user_roles VALUES(?,?)',[(uid,r) for r in roles])
        if old and not enabled:
            db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
            db.execute('UPDATE access_invites SET used=1 WHERE user_id=?',(uid,))
        if not old and enabled:result['invite']=invite(db,uid)
        detail={'user':uid,'login':login,'roles_before':previous,'roles_after':sorted(roles),'enabled':enabled,'department':dept,'manager':manager,'position':position}
        result['id']=uid
    elif action=='save-role':
        rid=identifier(body.get('id'),True);old=db.execute('SELECT * FROM access_roles WHERE id=?',(rid,)).fetchone() if rid else None
        if rid and not old:raise ValueError('Роль не найдена')
        if old and old['system_key']=='admin':raise ValueError('Системную роль администратора изменять нельзя')
        name=text(body.get('name'),100);permissions=body.get('grants')
        if not isinstance(permissions,list) or len(permissions)>100:raise ValueError('Некорректные права')
        cleaned=set()
        for g in permissions:
            if not isinstance(g,dict):raise ValueError('Некорректное право')
            resource,act,scope=g.get('resource'),g.get('action'),g.get('scope')
            if resource not in RESOURCES or act not in RESOURCE_ACTIONS[resource] or scope not in SCOPES:raise ValueError('Неизвестный доступ')
            if resource not in ('planner','roadmaps') and scope!='all':raise ValueError('Для этого раздела доступ задаётся целиком')
            cleaned.add((resource,act,scope));cleaned.add((resource,'view',scope))
        previous=[dict(r) for r in db.execute('SELECT resource,action,scope FROM role_grants WHERE role_id=?',(rid,))] if rid else []
        try:
            if old:db.execute('UPDATE access_roles SET name=? WHERE id=?',(name,rid))
            else:rid=db.execute('INSERT INTO access_roles(name) VALUES(?)',(name,)).lastrowid
        except sqlite3.IntegrityError:raise ValueError('Название роли уже используется')
        db.execute('DELETE FROM role_grants WHERE role_id=?',(rid,))
        db.executemany('INSERT INTO role_grants VALUES(?,?,?,?)',[(rid,*g) for g in sorted(cleaned)])
        detail={'role':rid,'name':name,'grants_before':previous,'grants_after':sorted(cleaned)};result['id']=rid
    elif action=='delete-role':
        rid=identifier(body.get('id'));role=db.execute('SELECT * FROM access_roles WHERE id=?',(rid,)).fetchone()
        if not role or role['system_key']:raise ValueError('Можно удалить только пользовательскую роль')
        if db.execute('SELECT 1 FROM user_roles WHERE role_id=?',(rid,)).fetchone():raise ValueError('Сначала снимите роль с пользователей')
        db.execute('DELETE FROM access_roles WHERE id=?',(rid,));detail={'role':rid,'name':role['name']}
    elif action=='save-department':
        did=identifier(body.get('id'),True);parent=identifier(body.get('parent'),True);name=text(body.get('name'))
        check_cycle(db,'departments',did,parent)
        if did:
            if not db.execute('UPDATE departments SET name=?,parent=? WHERE id=?',(name,parent,did)).rowcount:raise ValueError('Подразделение не найдено')
        else:did=db.execute('INSERT INTO departments(name,parent) VALUES(?,?)',(name,parent)).lastrowid
        detail={'department':did,'name':name,'parent':parent};result['id']=did
    elif action in ('invite','revoke-sessions'):
        uid=identifier(body.get('id'));user=db.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        if not user:raise ValueError('Пользователь не найден')
        if action=='invite':
            if not user['enabled']:raise ValueError('Сначала разблокируйте пользователя')
            result['invite']=invite(db,uid)
        else:db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
        detail={'user':uid}
    else:raise ValueError('Неизвестное действие')
    if had_admin and not admin_count(db):raise ValueError('Нельзя отключить последнего активного администратора')
    audit(db,actor['id'],action,detail)
    db.execute('UPDATE access_meta SET revision=revision+1 WHERE id=1')
    return result
