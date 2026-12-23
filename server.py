import argparse
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import date
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, quote
import workload_state
import roadmaps
import access_control as access
import personal_profile
import presentation_library as presentations
import transcription_proxy
import messenger_service as messenger
import orbit_service

ROOT = Path(__file__).resolve().parent
def app_url(name, default=""):
    value = os.getenv(name, default).strip()
    parsed = urlsplit(value)
    if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password:
        return value
    if parsed.path.startswith("/") and not parsed.netloc and not parsed.scheme and not value.startswith("//") and "\\" not in value:
        return value
    if not value:
        return ""
    raise ValueError(f"{name}: ожидается HTTP(S)-адрес или путь от корня")

ROLES = ("Младший специалист", "Специалист", "Ведущий специалист", "Главный специалист")
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, login TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, due TEXT NOT NULL, author INTEGER NOT NULL REFERENCES users, assignee INTEGER REFERENCES users, status INTEGER NOT NULL DEFAULT 0, important INTEGER NOT NULL, published INTEGER NOT NULL DEFAULT 0, created_at INTEGER, description TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users, title TEXT NOT NULL, starts TEXT NOT NULL, description TEXT NOT NULL DEFAULT "");
CREATE TABLE IF NOT EXISTS claims(task_id INTEGER REFERENCES tasks, user_id INTEGER REFERENCES users, state TEXT NOT NULL DEFAULT 'pending', PRIMARY KEY(task_id,user_id));
"""
SCHEMA += personal_profile.SCHEMA + presentations.SCHEMA + messenger.SCHEMA

def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()

def connect():
    db = sqlite3.connect(ROOT / "workspace.sqlite3")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db

def can_assign(actor, target):
    return actor["id"] == target["id"] or actor["role"] > target["role"]

def token_key(token):
    return hashlib.sha256(token.encode()).hexdigest()

class Handler(BaseHTTPRequestHandler):
    def log_request(self, code='-', size='-'):
        # Do not log signed download tokens or other URL query parameters.
        self.log_message('"%s %s %s" %s %s',self.command,urlsplit(self.path).path,self.request_version,str(code),str(size))

    def reply(self, code, value, cookie=None):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/orbit' or path.startswith('/orbit/'):
            return orbit_service.serve(self, connect, access, ROOT, token_key)
        if path in {'/messenger', '/messenger/'}:
            cookies=SimpleCookie();cookies.load(self.headers.get('Cookie',''));token=cookies.get('orp_session')
            with closing(connect()) as db:
                actor=db.execute('SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND s.expires>?',(token_key(token.value),int(time.time()))).fetchone() if token else None
            if not access.active(actor):
                self.send_response(302);self.send_header('Location','/?next=%2Fmessenger%2F');self.send_header('Cache-Control','no-store');self.end_headers();return
            data=(ROOT/'dist/messenger.html').read_bytes()
            self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
        if path=='/workspace-api/messenger':
            return self.api()
        if path=='/workspace-api/messenger-file':
            return self.messenger_file()
        if path in {'/workspace-api/navigation.js', '/workspace-api/navigation.css'}:
            name=path.rsplit('/',1)[1]
            data=(ROOT/'shared'/name).read_bytes()
            self.send_response(200)
            self.send_header('Content-Type','text/javascript; charset=utf-8' if name.endswith('.js') else 'text/css; charset=utf-8')
            self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.end_headers()
            self.wfile.write(data)
            return
        if path.startswith('/workspace-assets/'):
            name = path.removeprefix('/workspace-assets/')
            if name not in {'login-grid.svg','login-accents.svg','layers.svg','user.svg','lock.svg','eye.svg','Inter.ttf'}:
                self.send_error(404)
                return
            data = (ROOT / 'workspace' / 'assets' / name).read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'image/svg+xml' if name.endswith('.svg') else 'font/ttf')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(data)
            return
        if path == '/transcription' or path.startswith('/transcription/'):
            return transcription_proxy.serve(self, connect, access, ROOT, token_key)
        if urlsplit(self.path).path in {"/calculator-plan", "/calculator-plan/", "/org-structure", "/org-structure/", "/roadmaps", "/roadmaps/", "/admin", "/admin/", "/profile", "/profile/", "/presentations", "/presentations/"}:
            cookies = SimpleCookie()
            cookies.load(self.headers.get("Cookie", ""))
            token = cookies.get("orp_session")
            with connect() as db:
                authorized = token and db.execute(
                    "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?",
                    (token_key(token.value), int(time.time())),
                ).fetchone()
            if not access.active(authorized):
                self.send_response(302)
                self.send_header("Location", "/?next="+quote(self.path,safe="") if urlsplit(self.path).path.startswith("/presentations") else "/")
                self.end_headers()
                return
            route=urlsplit(self.path).path
            resource='presentations' if route.startswith('/presentations') else 'profile' if route.startswith('/profile') else 'admin' if route.startswith('/admin') else 'roadmaps' if route.startswith('/roadmaps') else 'orgStructure' if route.startswith('/org-structure') else 'calculatorPlan'
            with connect() as db:
                permitted=True if resource=='profile' else access.is_admin(db,authorized) if resource=='admin' else access.allowed(db,authorized,resource,entry=True)
            if not permitted:
                self.reply(403,{'error':'Нет доступа к разделу'})
                return
            filename="presentations.html" if resource=="presentations" else "profile.html" if resource=="profile" else "admin.html" if resource=="admin" else "roadmaps.html" if urlsplit(self.path).path.startswith("/roadmaps") else "org-structure.html" if urlsplit(self.path).path.startswith("/org-structure") else "calculator-plan.html"
            data = (ROOT / "dist" / filename).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif urlsplit(self.path).path in {"/workspace-api/state", "/workspace-api/session", "/workspace-api/load-calculation", "/workspace-api/apps", "/workspace-api/roadmaps", "/workspace-api/admin", "/workspace-api/profile", "/workspace-api/presentations"}:
            self.api()
        elif urlsplit(self.path).path in {"/", "/accept-invite/"}:
            data = (ROOT / "dist" / ("invite.html" if urlsplit(self.path).path=="/accept-invite/" else "index.html")).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif urlsplit(self.path).path=='/workspace-api/presentation-file':
            self.presentation_file()
        else:
            self.send_error(404)

    def presentation_file(self):
        from urllib.parse import quote
        cookies=SimpleCookie();cookies.load(self.headers.get('Cookie',''));token=cookies.get('orp_session')
        db=connect()
        try:
            actor=db.execute('SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND s.expires>?',(token_key(token.value),int(time.time()))).fetchone() if token else None
            title,data=presentations.file_data(db,actor,parse_qs(urlsplit(self.path).query),ROOT)
            self.send_response(200)
            self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.presentationml.presentation')
            self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(title+'.pptx',safe=''))
            self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        except PermissionError as e:self.reply(403,{'error':str(e)})
        except ValueError as e:self.reply(400,{'error':str(e)})
        finally:db.close()

    def messenger_file(self):
        cookies=SimpleCookie();cookies.load(self.headers.get('Cookie',''));token=cookies.get('orp_session')
        with closing(connect()) as db:
            actor=db.execute('SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND s.expires>?',(token_key(token.value),int(time.time()))).fetchone() if token else None
            try:
                name,data=messenger.file_data(db,actor,parse_qs(urlsplit(self.path).query).get('id',[''])[0])
            except PermissionError as e:self.reply(403,{'error':str(e)});return
            except ValueError as e:self.reply(404,{'error':str(e)});return
        self.send_response(200);self.send_header('Content-Type','application/octet-stream')
        self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(name,safe=''))
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)

    def onlyoffice_callback(self,body):
        db=None;payload=None
        try:
            payload=presentations.callback_payload(ROOT,body,self.headers.get('AuthorizationJwt',''))
            data=presentations.saved_file(ROOT,payload.get('url')) if payload['status'] in (2,6) else None
            db=connect()
            with db:
                db.execute('BEGIN IMMEDIATE')
                result=presentations.apply_callback(db,parse_qs(urlsplit(self.path).query).get('id',[None])[0],payload,data)
            self.reply(200,result)
        except PermissionError:self.reply(403,{'error':1})
        except Exception:
            if payload is not None:
                failure_db=connect()
                try:
                    with failure_db:failure_db.execute('UPDATE presentations SET save_error=? WHERE id=? AND active_key=?',('Не удалось сохранить файл из ONLYOFFICE. Предыдущая версия сохранена.',parse_qs(urlsplit(self.path).query).get('id',[None])[0],payload['key']))
                finally:failure_db.close()
            self.log_error('ONLYOFFICE callback failed; previous version retained')
            self.reply(502,{'error':1})
        finally:
            if db is not None:db.close()

    def do_POST(self):
        if urlsplit(self.path).path.startswith('/transcription/'):
            return transcription_proxy.serve(self, connect, access, ROOT, token_key)
        if not self.path.startswith("/workspace-api/") or self.headers.get_content_type() != "application/json":
            self.reply(415, {"error": "Ожидается JSON"})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if urlsplit(self.path).path=='/workspace-api/messenger' and size>65536:
                cookies=SimpleCookie();cookies.load(self.headers.get('Cookie',''));token=cookies.get('orp_session')
                with closing(connect()) as db:
                    actor=db.execute('SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND s.expires>?',(token_key(token.value),int(time.time()))).fetchone() if token else None
                if not access.active(actor):
                    self.close_connection=True;self.reply(403,{'error':'Войдите в рабочую область'});return
            limit=presentations.MAX_BODY if urlsplit(self.path).path=="/workspace-api/presentations" else 131072 if urlsplit(self.path).path=="/workspace-api/onlyoffice-callback" else personal_profile.MAX_BODY if urlsplit(self.path).path=="/workspace-api/profile" else workload_state.MAX_LOAD_BODY if urlsplit(self.path).path=="/workspace-api/load-calculation" else 65536 if urlsplit(self.path).path=="/workspace-api/admin" else 32768 if urlsplit(self.path).path=="/workspace-api/roadmaps" else 8192
            if urlsplit(self.path).path=='/workspace-api/messenger':limit=messenger.MAX_BODY
            if not 0 < size <= limit or self.headers.get("Transfer-Encoding"):
                raise ValueError
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeError):
            self.reply(400, {"error": "Некорректные данные"})
            return
        if urlsplit(self.path).path=="/workspace-api/onlyoffice-callback":self.onlyoffice_callback(body)
        else:self.api(body)

    def api(self, body=None):
        cookies = SimpleCookie()
        cookies.load(self.headers.get("Cookie", ""))
        token = cookies.get("orp_session")
        key = token_key(token.value) if token else ""
        db = connect()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE" if body is not None else "BEGIN")
                actor = db.execute(
                    "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?",
                    (key, int(time.time())),
                ).fetchone()
                result, cookie = self.dispatch(db, actor, key, body)
            self.reply(200, result, cookie)
        except (roadmaps.Conflict, access.Conflict) as error:
            self.reply(409, {"error": str(error)})
        except workload_state.CalculationConflict as error:
            self.reply(409, {"error": str(error), "revision": error.revision})
        except PermissionError as error:
            self.reply(403, {"error": str(error)})
        except (ValueError, TypeError, KeyError, OverflowError) as error:
            self.reply(400, {"error": str(error) or "Некорректные данные"})
        finally:
            db.close()

    def dispatch(self, db, actor, key, body):
        cookie_flags = "; Path=/; HttpOnly; SameSite=Strict"
        if self.server.secure_cookie:
            cookie_flags += "; Secure"
        if self.path == "/workspace-api/accept-invite" and body is not None:
            return access.accept_invite(db,body,password_hash), None
        if self.path == "/workspace-api/login" and body is not None:
            login, password = body.get("login"), body.get("password")
            if not isinstance(login, str) or not isinstance(password, str) or len(password) > 256:
                raise PermissionError("Неверный логин или пароль")
            user = db.execute("SELECT * FROM users WHERE login=?", (login.strip(),)).fetchone()
            salt, expected = user["password"].split(":") if user else ("0"*32, "0"*128)
            if not hmac.compare_digest(password_hash(password, salt), expected) or not access.active(user):
                raise PermissionError("Неверный логин или пароль")
            token = secrets.token_urlsafe(32)
            now = int(time.time())
            db.execute("DELETE FROM sessions WHERE token=? OR expires<=?", (key, now))
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (token_key(token), user["id"], now + 28800))
            return {}, "orp_session=" + token + cookie_flags
        if actor is not None:
            actor=db.execute('SELECT * FROM users WHERE id=?',(actor['id'],)).fetchone()
        if not access.active(actor):
            raise PermissionError("Войдите в рабочую область")
        route=urlsplit(self.path).path
        if route == '/workspace-api/messenger':
            return messenger.dispatch(db,actor,body,parse_qs(urlsplit(self.path).query)), None
        if route == "/workspace-api/presentations":
            return presentations.dispatch(db,actor,body,ROOT), None
        if route == "/workspace-api/profile":
            result=personal_profile.dispatch(db,actor,key,body,password_hash)
            if body is None:result['apps']=access.filtered_apps(db,actor,self.server.app_urls)
            return result, None
        if route == "/workspace-api/admin":
            return access.dispatch(db,actor,body,password_hash), None
        if route == "/workspace-api/roadmaps":
            access.require(db,actor,'roadmaps',entry=True)
            return roadmaps.dispatch(db, actor, body,lambda payload:self.update_task(db,actor,payload)), None
        if route == "/workspace-api/apps" and body is None:
            return access.filtered_apps(db,actor,self.server.app_urls), None
        if route == "/workspace-api/load-calculation":
            if body is None:
                if not (access.allowed(db,actor,'calculatorPlan',entry=True) or access.allowed(db,actor,'orgStructure',entry=True)):
                    raise PermissionError('Нет доступа к расчёту')
            else: access.require(db,actor,'calculatorPlan','edit',entry=True)
            if body is None:
                result=workload_state.read_state(db, ROOT, parse_qs(urlsplit(self.path).query).get("after",[None])[0])
                result['canEdit']=access.allowed(db,actor,'calculatorPlan','edit',entry=True)
                return result, None
            return workload_state.write_state(db,actor,body), None
        if route == "/workspace-api/session" and body is None:
            original=getattr(self,'headers',{}).get('X-Original-URI','')
            resource=parse_qs(urlsplit(self.path).query).get('resource',[None])[0]
            if original:
                resource=None
                for prefix,name in [('/calculator/','calculator'),('/orbit/','orbit'),('/ocr/','ocr'),('/transcription/','transcription')]:
                    if urlsplit(original).path.startswith(prefix):resource=name;break
                if original and not resource:resource='calculator'
            if resource:
                if resource not in access.RESOURCES:raise PermissionError('Неизвестный раздел')
                access.require(db,actor,resource,entry=True)
            return access.context(db,actor), None
        if self.path == "/workspace-api/logout" and body is not None:
            db.execute("DELETE FROM sessions WHERE token=?", (key,))
            return {}, "orp_session=; Max-Age=0" + cookie_flags
        if self.path == "/workspace-api/state" and body is None:
            users = [access.public_user(row) for row in db.execute('SELECT * FROM users ORDER BY login')]
            tasks = [dict(row) for row in db.execute('SELECT * FROM tasks ORDER BY important DESC, due, id DESC') if access.task_visible(db,actor,row)]
            visible_ids={t['id'] for t in tasks}
            claims=[dict(row) for row in db.execute('SELECT c.* FROM claims c JOIN tasks t ON t.id=c.task_id WHERE t.author=? OR c.user_id=?',(actor['id'],actor['id'])) if row['task_id'] in visible_ids]
            ctx=access.context(db,actor)
            return {'me':actor['id'],'users':users,'tasks':tasks,'claims':claims,
                    'events':[dict(row) for row in db.execute('SELECT * FROM events WHERE owner=? ORDER BY starts',(actor['id'],))] if access.allowed(db,actor,'planner',entry=True) else [],
                    'profile':personal_profile.card(db,actor),'roles':ROLES,'apps':access.filtered_apps(db,actor,self.server.app_urls),'access':ctx,
                    'sections':[key for key in access.RESOURCES if access.allowed(db,actor,key,entry=True)],'positions':access.POSITIONS}, None
        if self.path == "/workspace-api/events" and body is not None:
            access.require(db,actor,'planner','edit' if body.get('action')=='delete' else 'create',actor['id'])
            if body.get("action") == "delete":
                db.execute("DELETE FROM events WHERE id=? AND owner=?", (int(body["id"]), actor["id"]))
            elif body.get("action") == "create":
                title, starts, description = body.get("title"), body.get("starts"), body.get("description", "")
                if not isinstance(title, str) or not title.strip() or len(title) > 200:
                    raise ValueError("Введите название встречи")
                if not isinstance(description, str) or len(description) > 10000 or not isinstance(starts, str):
                    raise ValueError("Некорректное описание или время")
                from datetime import datetime
                datetime.strptime(starts, "%Y-%m-%dT%H:%M")
                db.execute("INSERT INTO events(owner,title,starts,description) VALUES(?,?,?,?)",
                           (actor["id"], title.strip(), starts, description))
            else:
                raise ValueError("Неизвестное действие")
            return {}, None
        if self.path != "/workspace-api/tasks" or body is None:
            raise ValueError("Неизвестная операция")
        access.require(db,actor,'planner',entry=True)
        self.update_task(db, actor, body)
        return {}, None

    def update_task(self, db, actor, body):
        action = body["action"]
        def assignee(value):
            if value is None:
                return None
            user = db.execute("SELECT * FROM users WHERE id=?", (int(value),)).fetchone()
            # Keep the existing assignee when editing a task after a hierarchy change.
            previous=db.execute('SELECT assignee FROM tasks WHERE id=?',(body.get('id'),)).fetchone() if action=='edit' else None
            same=previous is not None and previous['assignee']==(user['id'] if user else None)
            if not user or (not same and not access.can_assign(db, actor, user)):
                raise PermissionError("Назначение вне вашей иерархии")
            return user["id"]

        if action in {"create", "edit"}:
            access.require(db,actor,'planner','create' if action=='create' else 'edit',actor['id'])
            title, due = body["title"], body.get("due", "")
            if not isinstance(title, str) or not isinstance(due, str):
                raise ValueError("Некорректное название или срок")
            title = title.strip()
            if not title or len(title) > 200:
                raise ValueError("Введите название длиной до 200 символов")
            if due:
                date.fromisoformat(due)
            target = assignee(body.get("assignee"))
            description = body.get("description", "")
            if not isinstance(description, str) or len(description) > 10000:
                raise ValueError("Описание должно содержать до 10000 символов")
            important = body.get("important") is True
            if action == "create":
                cursor=db.execute("INSERT INTO tasks(title,due,author,assignee,important,created_at,description) VALUES(?,?,?,?,?,?,?)",
                           (title, due, actor["id"], target, important, int(time.time()), description))
            else:
                task_id = int(body["id"])
                task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
                if not task:
                    raise PermissionError("Задача не найдена")
                access.require(db,actor,'planner','edit',task['author'])
                db.execute("UPDATE tasks SET title=?,due=?,assignee=?,important=?,description=?,status=? WHERE id=?",
                           (title, due, target, important, description, task["status"] if task["assignee"] == target else 0, task_id))
                if target is not None:
                    db.execute("UPDATE claims SET state='rejected' WHERE task_id=? AND state='pending'", (task_id,))
            return cursor.lastrowid if action=="create" else None

        if action in {"approve","reject"}:
            access.require(db,actor,'planner','edit',actor['id'])
        task_id = int(body["id"])
        task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not task:
            raise ValueError("Задача не найдена")
        if not access.task_visible(db,actor,task):raise PermissionError('Задача недоступна')
        if action == "publish":
            access.require(db,actor,'planner','publish',task['author'])
            db.execute("UPDATE tasks SET published=? WHERE id=?", (body.get("published") is True, task_id))
        elif action == "status":
            access.require(db,actor,'planner','edit',actor['id'])
            status = int(body["status"])
            if status not in range(4):
                raise ValueError("Неизвестный статус")
            if int(body.get("expected_status", -1)) != task["status"]:
                raise ValueError("Статус уже изменился. Обновите список задач")
            own = task["assignee"] == actor["id"]
            author = task["author"] == actor["id"]
            transitions = {0: {1}, 1: {0, 3}, 3: {1, 2}, 2: {1}}
            allowed = status in transitions.get(task["status"], set())
            permitted = author if task["status"] in {2, 3} else own
            if not allowed or not permitted:
                raise PermissionError("Переход недоступен. Результат принимает автор задачи")
            db.execute("UPDATE tasks SET status=? WHERE id=?", (status, task_id))
        elif action == "claim" and task["assignee"] is None:
            access.require(db,actor,'planner','create',actor['id'])
            db.execute("INSERT OR IGNORE INTO claims(task_id,user_id) VALUES(?,?)", (task_id, actor["id"]))
        elif action in {"approve", "reject"} and task["author"] == actor["id"] and task["assignee"] is None:
            candidate = int(body["user"])
            claim = db.execute("SELECT state FROM claims WHERE task_id=? AND user_id=?", (task_id, candidate)).fetchone()
            if not claim or claim["state"] != "pending":
                raise ValueError("Заявка уже закрыта или отсутствует")
            if action == "approve":
                db.execute("UPDATE tasks SET assignee=? WHERE id=?", (assignee(candidate), task_id))
                db.execute("UPDATE claims SET state='rejected' WHERE task_id=? AND state='pending'", (task_id,))
            db.execute("UPDATE claims SET state=? WHERE task_id=? AND user_id=?",
                       ("approved" if action == "approve" else "rejected", task_id, candidate))
        else:
            raise PermissionError("Операция недоступна")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--add-user", nargs=2, metavar=("LOGIN", "ROLE"))
    parser.add_argument("--grant-admin", metavar="LOGIN")
    parser.add_argument("--bind",default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--secure-cookie", action="store_true")
    args = parser.parse_args()
    db = connect()
    try:
        with db:
            db.executescript(SCHEMA + workload_state.SCHEMA + roadmaps.SCHEMA)
            roadmaps.migrate(db)
            access.migrate(db)
            db.commit()
            db.execute('BEGIN IMMEDIATE')
            columns = {column['name'] for column in db.execute('PRAGMA table_info(tasks)')}
            if 'description' not in columns:
                db.execute("ALTER TABLE tasks ADD COLUMN description TEXT NOT NULL DEFAULT ''")
            if 'created_at' not in columns:
                db.execute('ALTER TABLE tasks ADD COLUMN created_at INTEGER')
            if args.grant_admin:
                access.bootstrap_admin(db,args.grant_admin)
                print('Администратор назначен:',args.grant_admin)
                return
            if args.add_user:
                login, role = args.add_user
                position=role if role in access.POSITIONS else {'0':'МС','1':'С','2':'ВС','3':'ГС'}.get(role)
                if not login.strip() or not position:
                    parser.error('Укажите логин и должность: МС, С, ВС, СС, ГС, РП1, РП2, РП3 (или прежний номер 0–3)')
                legacy={'МС':0,'С':1,'ВС':2,'СС':2,'ГС':3,'РП1':3,'РП2':3,'РП3':3}[position]
                password = getpass.getpass("Password: ")
                if not 12 <= len(password) <= 256:
                    parser.error("Пароль должен содержать 12–256 символов")
                salt = secrets.token_hex(16)
                db.execute("INSERT INTO users(login,password,role) VALUES(?,?,?)",
                           (login.strip(), salt + ":" + password_hash(password, salt), legacy))
                created=db.execute('SELECT id FROM users WHERE login=?',(login.strip(),)).fetchone()[0]
                db.execute('UPDATE users SET position=? WHERE id=?',(position,created))
                access.assign_position_role(db,created,position)
                return
    finally:
        db.close()
    with ThreadingHTTPServer((args.bind, args.port), Handler) as server:
        server.secure_cookie = args.secure_cookie
        server.app_urls = {
            "calculatorPlan": "/calculator-plan/",
            "orgStructure": "/org-structure/",
            "roadmaps": "/roadmaps/",
            "presentations": "/presentations/",
            "ocr": app_url("ORP_OCR_URL", "/ocr/"),
            "transcription": app_url("ORP_TRANSCRIPTION_URL", "/transcription/"),
            "calculator": app_url("ORP_CALCULATOR_URL", "https://153.51.160.244/calculator/"),
            "orbit": app_url("ORP_ORBIT_URL", "/orbit/"),
        }
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()

if __name__ == "__main__":
    main()
