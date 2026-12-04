"""Shared roadmaps. Every signed-in employee can read; only the author edits."""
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
 task_id INTEGER REFERENCES tasks ON DELETE SET NULL);
"""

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

def dispatch(db, actor, body):
    if body is None:
        maps = [dict(r) for r in db.execute('SELECT * FROM roadmaps ORDER BY id DESC') if access.roadmap_allowed(db,actor,r)]
        visible={m['id'] for m in maps}
        items = [dict(r) for r in db.execute('SELECT * FROM roadmap_items ORDER BY starts,kind,id') if r['roadmap'] in visible]
        return {'roadmaps': maps, 'items': items}
    action = body.get('action')
    if action == 'create':
        access.require(db,actor,'roadmaps','create',actor['id'])
        title = text(body.get('title'), 200, True)
        cursor = db.execute('INSERT INTO roadmaps(title,owner) VALUES(?,?)', (title, actor['id']))
        return {'id': cursor.lastrowid}
    map_id = integer(body.get('roadmap'))
    roadmap = db.execute('SELECT * FROM roadmaps WHERE id=?', (map_id,)).fetchone()
    if not roadmap or not access.roadmap_allowed(db,actor,roadmap,'delete' if action=='delete' else 'edit'):
        raise PermissionError('Нет права изменять эту дорожную карту')
    if type(body.get('revision')) is not int or body['revision'] != roadmap['revision']:
        raise Conflict('Карта изменена в другой вкладке. Обновите её и повторите изменение.')
    if action == 'rename':
        db.execute('UPDATE roadmaps SET title=? WHERE id=?', (text(body.get('title'), 200, True), map_id))
    elif action == 'delete':
        db.execute('DELETE FROM roadmaps WHERE id=?', (map_id,))
        return {}
    elif action == 'delete-item':
        db.execute('DELETE FROM roadmap_items WHERE id=? AND roadmap=?', (integer(body.get('id')), map_id))
    elif action == 'save-item':
        title = text(body.get('title'), 200, True)
        criterion = text(body.get('criterion', ''), 3000)
        kind = body.get('kind')
        if kind not in ('stage', 'milestone'):
            raise ValueError('Неизвестный тип этапа')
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
        task_id = body.get('task_id')
        if task_id is not None:
            task = db.execute('SELECT * FROM tasks WHERE id=?', (integer(task_id),)).fetchone()
            if not task or not access.task_visible(db,actor,task):
                raise PermissionError('Связанная задача недоступна')
        values = (title,kind,start,end,progress,assignee,criterion,task_id)
        if body.get('id') is None:
            db.execute('INSERT INTO roadmap_items(title,kind,starts,ends,progress,assignee,criterion,task_id,roadmap) VALUES(?,?,?,?,?,?,?,?,?)', (*values,map_id))
        else:
            cursor = db.execute('UPDATE roadmap_items SET title=?,kind=?,starts=?,ends=?,progress=?,assignee=?,criterion=?,task_id=? WHERE id=? AND roadmap=?', (*values,integer(body['id']),map_id))
            if not cursor.rowcount:
                raise ValueError('Этап не найден')
    else:
        raise ValueError('Неизвестное действие')
    db.execute('UPDATE roadmaps SET revision=revision+1 WHERE id=?', (map_id,))
    return {'revision': roadmap['revision']+1}
