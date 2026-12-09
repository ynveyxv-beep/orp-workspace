"""Run the real API dispatcher over stdio when localhost is unavailable."""
import sys,json,sqlite3,secrets,tempfile
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server,roadmaps,workload_state
sys.stdin.reconfigure(encoding="utf-8")

with tempfile.TemporaryDirectory() as tmp:
    db=sqlite3.connect(Path(tmp)/'test.sqlite3');db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON');db.executescript(server.SCHEMA+roadmaps.SCHEMA+workload_state.SCHEMA)
    salt=secrets.token_hex(16)
    db.execute('INSERT INTO users(login,password,role) VALUES(?,?,?)',('integration',salt+':'+server.password_hash('Integration_test_2026',salt),3));db.commit()
    server.access.migrate(db)
    server.access.bootstrap_admin(db,'integration');db.commit()
    actor=None
    for line in sys.stdin:
        try:
            message=json.loads(line)
            handler=server.Handler.__new__(server.Handler)
            handler.path=message['path']
            handler.server=SimpleNamespace(secure_cookie=False,app_urls={'presentations':'/presentations/','roadmaps':'/roadmaps/','calculatorPlan':'/calculator-plan/','orgStructure':'/org-structure/','orbit':'/orbit/'})
            with db:
                result,cookie=server.Handler.dispatch(handler,db,actor,'test-session',message.get('body'))
            if handler.path=='/workspace-api/login':actor=db.execute('SELECT * FROM users WHERE login=?',(message['body']['login'],)).fetchone()
            if handler.path=='/workspace-api/logout':actor=None
            response={'status':200,'body':result}
        except roadmaps.Conflict as e:response={'status':409,'body':{'error':str(e)}}
        except PermissionError as e:response={'status':403,'body':{'error':str(e)}}
        except (ValueError,TypeError,KeyError) as e:response={'status':400,'body':{'error':str(e)}}
        print(json.dumps(response,ensure_ascii=True),flush=True)
