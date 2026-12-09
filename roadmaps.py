"""Scoped roadmaps with stage hierarchies and planner task links."""
from datetime import date
import access_control as access

SCHEMA = """
CREATE TABLE IF NOT EXISTS roadmaps(
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, owner INTEGER NOT NULL REFERENCES users,
 revision INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS roadmap_items(
 id INTEGER PRIMARY KEY, roadmap INTEGER NOT NULL REFERENCES roadmaps ON DELETE CASCADE,
 title TEXT NOT NULL, kind TEXT NOT NULL, starts TEXT NOT NULL, ends TEXT NOT NULL,
 progress INTEGER NOT NULL, assignee INTEGER REFERENCES users, criterion TEXT NOT NULL,
 task_id INTEGER REFERENCES tasks ON DELETE SET NULL,
 parent_id INTEGER REFERENCES roadmap_items ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS roadmap_item_tasks(
 item_id INTEGER NOT NULL REFERENCES roadmap_items ON DELETE CASCADE,
 task_id INTEGER NOT NULL REFERENCES tasks ON DELETE CASCADE,
 PRIMARY KEY(item_id,task_id));
"""

def migrate(db):
    # Keep the legacy task_id synchronized for old clients and migrate existing links.
    if 'parent_id' not in {r['name'] for r in db.execute('PRAGMA table_info(roadmap_items)')}:
        db.execute('ALTER TABLE roadmap_items ADD COLUMN parent_id INTEGER REFERENCES roadmap_items ON DELETE CASCADE')
    db.execute('INSERT OR IGNORE INTO roadmap_item_tasks SELECT id,task_id FROM roadmap_items WHERE task_id IS NOT NULL')

def summary(units):
    known=all(v is not None for v in units.values())
    return {'calculated_progress':(100 if all(v==100 for v in units.values()) else min(99,round(sum(units.values())/len(units)))) if units and known else None,
            'units_total':len(units),'units_done':sum(v==100 for v in units.values()) if known else None}

def read(db,actor):
    maps=[dict(r) for r in db.execute('SELECT * FROM roadmaps ORDER BY id DESC') if access.roadmap_allowed(db,actor,r)]
    visible={m['id'] for m in maps}
    items=[dict(r) for r in db.execute('SELECT * FROM roadmap_items ORDER BY starts,id') if r['roadmap'] in visible]
    by_id={i['id']:i for i in items};children={i['id']:[] for i in items}
    for i in items:
        if i['parent_id'] in children:children[i['parent_id']].append(i)
    links={i['id']:[] for i in items}
    for r in db.execute('SELECT item_id,task_id FROM roadmap_item_tasks ORDER BY task_id'):
        if r['item_id'] in links:links[r['item_id']].append(r['task_id'])
    task_rows={r['id']:r for r in db.execute('SELECT * FROM tasks')}
    cache={}
    def calculate(i):
        if i['id'] in cache:return cache[i['id']]
        units={};direct=[];hidden=0
        for tid in links[i['id']]:
            task=task_rows.get(tid)
            if task is None:continue
            can_read=access.task_visible(db,actor,task)
            units['task:'+str(tid)]=100 if can_read and task['status']==2 else 0 if can_read else None
            if can_read:direct.append({k:task[k] for k in ('id','title','due','status','assignee','author','description','important')})
            else:hidden+=1
        descendants=children[i['id']]
        starts=[];ends=[]
        for child in descendants:
            units.update(calculate(child));starts.append(child['effective_starts']);ends.append(child['effective_ends'])
        if not descendants and not units:units['item:'+str(i['id'])]=i['progress']
        i.update(summary(units))
        i.update({'task_ids':links[i['id']],'linked_tasks':direct,'hidden_task_count':hidden,
                  'effective_starts':min(starts) if starts else i['starts'],
                  'effective_ends':max(ends) if ends else i['ends'],
                  'child_count':len(descendants),
                  'progress_source':'children' if descendants else 'tasks' if links[i['id']] else 'manual'})
        cache[i['id']]=units
        return units
    for i in items:calculate(i)
    for m in maps:
        units={}
        for i in items:
            if i['roadmap']==m['id'] and i['parent_id'] is None:units.update(cache[i['id']])
        m.update(summary(units))
    return {'roadmaps':maps,'items':items}

def check_parent(db,item_id,map_id,parent_id):
    seen={item_id} if item_id else set();depth=0
    while parent_id is not None:
        if parent_id in seen:raise ValueError('Этап нельзя вложить в себя или своего потомка')
        seen.add(parent_id);depth+=1
        if depth>8:raise ValueError('Допустимо не более 8 уровней вложенности')
        parent=db.execute('SELECT * FROM roadmap_items WHERE id=? AND roadmap=?',(parent_id,map_id)).fetchone()
        if not parent or parent['kind']!='stage':raise ValueError('Родителем должен быть этап из этой карты')
        parent_id=parent['parent_id']
    # Moving an existing branch must not push its descendants beyond the limit.
    if item_id:
        subtree=db.execute('''WITH RECURSIVE tree(id,depth) AS (SELECT ?,0 UNION ALL
             SELECT i.id,t.depth+1 FROM roadmap_items i JOIN tree t ON i.parent_id=t.id)
             SELECT max(depth) FROM tree''',(item_id,)).fetchone()[0]
        if depth+subtree>8:raise ValueError('Допустимо не более 8 уровней вложенности')

class Conflict(ValueError):
    pass

def integer(value):
    if type(value) is not int or value < 1:
        raise ValueError('Некорректный идентификатор')
    return value

def text(value, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError('Проверьте название и описание')
    return value.strip()

def dispatch(db, actor, body, task_writer=None):
    if body is None:
        return read(db,actor)
    action = body.get('action')
    if action == 'create':
        access.require(db,actor,'roadmaps','create',actor['id'])
        title = text(body.get('title'), 200, True)
        cursor = db.execute('INSERT INTO roadmaps(title,owner) VALUES(?,?)', (title, actor['id']))
        return {'id': cursor.lastrowid}
    map_id = integer(body.get('roadmap'))
    roadmap = db.execute('SELECT * FROM roadmaps WHERE id=?', (map_id,)).fetchone()
    if not roadmap or not access.roadmap_allowed(db,actor,roadmap,'delete' if action in ('delete','delete-item') else 'edit'):
        raise PermissionError('Нет права изменять эту дорожную карту')
    if type(body.get('revision')) is not int or body['revision'] != roadmap['revision']:
        raise Conflict('Карта изменена в другой вкладке. Обновите её и повторите изменение.')
    if action == 'rename':
        db.execute('UPDATE roadmaps SET title=? WHERE id=?', (text(body.get('title'), 200, True), map_id))
    elif action == 'delete':
        db.execute('DELETE FROM roadmaps WHERE id=?', (map_id,))
        return {}
    elif action == 'delete-item':
        iid=integer(body.get('id'))
        if not db.execute('SELECT 1 FROM roadmap_items WHERE id=? AND roadmap=?',(iid,map_id)).fetchone():
            raise ValueError('Этап не найден')
        if db.execute('SELECT 1 FROM roadmap_items WHERE parent_id=?',(iid,)).fetchone():
            raise ValueError('Сначала перенесите или удалите подэтапы. Задачи планировщика сохраняются.')
        if not db.execute('DELETE FROM roadmap_items WHERE id=? AND roadmap=?', (iid, map_id)).rowcount:
            raise ValueError('Этап не найден')
    elif action == 'create-task':
        item=db.execute('SELECT * FROM roadmap_items WHERE id=? AND roadmap=?',(integer(body.get('id')),map_id)).fetchone()
        if not item or item['kind']!='stage':raise ValueError('Выберите этап для новой задачи')
        if db.execute('SELECT count(*) FROM roadmap_item_tasks WHERE item_id=?',(item['id'],)).fetchone()[0]>=100:
            raise ValueError('Допустимо до 100 связанных задач на этап')
        access.require(db,actor,'planner','create',actor['id'])
        if task_writer is None:raise ValueError('Создание задач недоступно')
        tid=task_writer({'action':'create','title':body.get('title'),'description':text(body.get('description',''),2000),
                         'due':body.get('due',''),'assignee':body.get('assignee'),'important':body.get('important',False)})
        db.execute('INSERT INTO roadmap_item_tasks VALUES(?,?)',(item['id'],tid))
        db.execute('UPDATE roadmap_items SET task_id=COALESCE(task_id,?) WHERE id=?',(tid,item['id']))
    elif action == 'save-item':
        title = text(body.get('title'), 200, True)
        criterion = text(body.get('criterion', ''), 3000)
        kind = body.get('kind')
        if kind not in ('stage', 'milestone'):
            raise ValueError('Неизвестный тип этапа')
        iid=integer(body.get('id')) if body.get('id') is not None else None
        old=db.execute('SELECT * FROM roadmap_items WHERE id=? AND roadmap=?',(iid,map_id)).fetchone() if iid else None
        if iid and not old:raise ValueError('Этап не найден')
        parent_id=body.get('parent_id',old['parent_id'] if old else None)
        if parent_id is not None:integer(parent_id)
        check_parent(db,iid,map_id,parent_id)
        if kind=='milestone' and iid and db.execute('SELECT 1 FROM roadmap_items WHERE parent_id=?',(iid,)).fetchone():
            raise ValueError('Этап с подэтапами нельзя превратить в контрольную точку')
        start, end = body.get('starts'), body.get('ends')
        if not isinstance(start, str) or not isinstance(end, str):
            raise ValueError('Укажите даты')
        a, b = date.fromisoformat(start), date.fromisoformat(end)
        if a.isoformat() != start or b.isoformat() != end or b < a or b.year-a.year > 5:
            raise ValueError('Конец должен быть не раньше начала; длительность — до 5 лет')
        if kind == 'milestone' and start != end:
            raise ValueError('У контрольной точки одна дата')
        progress = body.get('progress')
        if type(progress) is not int or not 0 <= progress <= 100 or (kind == 'milestone' and progress not in (0,100)):
            raise ValueError('Проверьте готовность этапа')
        assignee = body.get('assignee')
        if assignee is not None:
            user = db.execute('SELECT * FROM users WHERE id=?', (integer(assignee),)).fetchone()
            if not user or not access.can_assign(db,actor,user,'roadmaps'):
                # Preserve an existing assignee when the user's role later changed.
                existing = db.execute('SELECT assignee FROM roadmap_items WHERE id=? AND roadmap=?', (body.get('id'),map_id)).fetchone()
                if not existing or existing['assignee'] != assignee:
                    raise PermissionError('Ответственный должен быть вами или ниже по иерархии')
        previous={r[0] for r in db.execute('SELECT task_id FROM roadmap_item_tasks WHERE item_id=?',(iid,))} if iid else set()
        task_ids=body.get('task_ids',([body['task_id']] if body.get('task_id') is not None else [])) if 'task_ids' in body or 'task_id' in body else sorted(previous)
        if not isinstance(task_ids,list) or len(task_ids)>100:raise ValueError('Допустимо до 100 связанных задач на этап')
        task_ids=sorted({integer(tid) for tid in task_ids})
        for tid in task_ids:
            task=db.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone()
            if not task or (tid not in previous and not access.task_visible(db,actor,task)):
                raise PermissionError('Связанная задача недоступна')
        values = (title,kind,start,end,progress,assignee,criterion,task_ids[0] if task_ids else None,parent_id)
        if iid is None:
            iid=db.execute('INSERT INTO roadmap_items(title,kind,starts,ends,progress,assignee,criterion,task_id,parent_id,roadmap) VALUES(?,?,?,?,?,?,?,?,?,?)', (*values,map_id)).lastrowid
        else:
            db.execute('UPDATE roadmap_items SET title=?,kind=?,starts=?,ends=?,progress=?,assignee=?,criterion=?,task_id=?,parent_id=? WHERE id=? AND roadmap=?', (*values,iid,map_id))
        db.execute('DELETE FROM roadmap_item_tasks WHERE item_id=?',(iid,))
        db.executemany('INSERT INTO roadmap_item_tasks VALUES(?,?)',[(iid,tid) for tid in task_ids])
    else:
        raise ValueError('Неизвестное действие')
    db.execute('UPDATE roadmaps SET revision=revision+1 WHERE id=?', (map_id,))
    return {'revision': roadmap['revision']+1}
