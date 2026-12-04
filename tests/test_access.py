import json,sqlite3,sys,unittest,time,io,tempfile
from unittest.mock import patch
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server,access_control as access,roadmaps,workload_state

class AccessTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript(server.SCHEMA+roadmaps.SCHEMA+workload_state.SCHEMA)
        salt='12'*16;password=salt+':'+server.password_hash('Testing_password_2026',salt)
        self.db.executemany('INSERT INTO users(id,login,password,role) VALUES(?,?,?,?)',[(1,'chief',password,3),(2,'junior',password,0),(3,'other',password,3),(4,'child',password,1)])
        self.db.execute("INSERT INTO tasks(title,due,author,assignee,important) VALUES('Existing task','2027-01-01',1,2,0)")
        access.migrate(self.db);self.db.execute('UPDATE users SET manager=1 WHERE id=2');self.db.execute('UPDATE users SET manager=2 WHERE id=4')
        access.bootstrap_admin(self.db,'chief');self.db.commit()
        self.handler=server.Handler.__new__(server.Handler);self.handler.server=SimpleNamespace(secure_cookie=False,app_urls={'calculatorPlan':'/calculator-plan/','orgStructure':'/org-structure/','roadmaps':'/roadmaps/','orbit':'/orbit/'})
        self.handler.headers={}
    def tearDown(self):self.db.close()
    def user(self,id):return self.db.execute('SELECT * FROM users WHERE id=?',(id,)).fetchone()
    def change(self,**body):
        revision=self.db.execute('SELECT revision FROM access_meta').fetchone()[0]
        with self.db:return access.dispatch(self.db,self.user(1),{'revision':revision,**body},server.password_hash)
    def role(self,name,resource,action='view',scope='all'):
        return self.change(action='save-role',name=name,grants=[dict(resource=resource,action=action,scope=scope)])['id']
    def set_roles(self,uid,roles,**changes):
        u=self.user(uid);body=dict(action='save-user',id=uid,login=u['login'],full_name=u['full_name'],position=u['position'],department=u['department'],manager=u['manager'],enabled=bool(u['enabled']),roles=roles);body.update(changes);return self.change(**body)
    def api(self,uid,path,body=None):
        self.handler.path='/workspace-api/'+path
        with self.db:return server.Handler.dispatch(self.handler,self.db,self.user(uid) if uid else None,'session-key',body)[0]
    def test_migration_preserves_accounts_and_tasks(self):
        old=self.user(2)['password'];access.migrate(self.db);self.db.commit()
        self.assertEqual(self.user(2)['position'],'МС');self.assertEqual(self.user(3)['position'],'ГС')
        self.assertEqual(old,self.user(2)['password']);self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0],1)
        self.assertFalse(access.is_admin(self.db,self.user(3)))
        self.assertEqual(self.db.execute('SELECT count(*) FROM access_roles').fetchone()[0],9)
    def test_multiple_roles_union_and_no_implicit_position_rights(self):
        viewer=self.role('Org viewer','orgStructure');editor=self.role('Load editor','calculatorPlan','edit')
        self.set_roles(2,[viewer,editor],position='РП3')
        u=self.user(2);self.assertEqual(len(access.context(self.db,u)['assignedRoles']),2)
        self.assertTrue(access.allowed(self.db,u,'calculatorPlan','edit',entry=True));self.assertTrue(access.allowed(self.db,u,'orgStructure',entry=True))
        self.assertFalse(access.allowed(self.db,u,'planner',entry=True));self.assertFalse(access.is_admin(self.db,u))
        self.set_roles(2,[viewer]);self.assertFalse(access.allowed(self.db,self.user(2),'calculatorPlan',entry=True))
        self.set_roles(2,[]);self.assertEqual(access.grants(self.db,self.user(2)),[])
    def test_scope_and_hierarchy(self):
        team=self.role('Team planner','planner','assign','team');self.set_roles(2,[team])
        self.assertTrue(access.can_assign(self.db,self.user(2),self.user(4)));self.assertFalse(access.can_assign(self.db,self.user(2),self.user(3)))
        self.assertFalse(access.can_assign(self.db,self.user(2),self.user(1)))
        self.assertEqual(access.subordinates(self.db,1),{2,4})
        department=self.change(action='save-department',name='КДП',parent=None)['id']
        self.set_roles(2,[team],department=department)
        role=self.role('Department view','planner','view','department');self.set_roles(4,[role],department=department)
        self.assertTrue(access.allowed(self.db,self.user(4),'planner','view',2));self.assertFalse(access.allowed(self.db,self.user(4),'planner','view',3))
    def test_cycles_and_revision(self):
        roles=[r[0] for r in self.db.execute('SELECT role_id FROM user_roles WHERE user_id=1')]
        with self.assertRaises(ValueError):self.set_roles(1,roles,manager=4)
        self.assertIsNone(self.user(1)['manager'])
        parent=self.change(action='save-department',name='Отдел',parent=None)['id'];child=self.change(action='save-department',name='Группа',parent=parent)['id']
        with self.assertRaises(ValueError):self.change(action='save-department',id=parent,name='Отдел',parent=child)
        with self.assertRaises(access.Conflict):
            with self.db:access.dispatch(self.db,self.user(1),dict(action='delete-role',id=2,revision=0),server.password_hash)
    def test_admin_api_and_last_admin(self):
        with self.assertRaises(PermissionError):self.api(2,'admin')
        with self.assertRaises(ValueError):self.set_roles(1,[])
        self.assertTrue(access.is_admin(self.db,self.user(1)))
        with self.assertRaises(ValueError):self.change(action='invite',id=1)
        self.assertFalse(self.user(1)['must_setup'])
        self.assertNotIn('password',json.dumps(self.api(1,'admin')['users']))
    def test_invite_once_expiry_and_login(self):
        viewer=self.role('Observer','orgStructure')
        result=self.change(action='save-user',login='new',full_name='Новый сотрудник',position='СС',department=None,manager=1,enabled=True,roles=[viewer])
        uid=result['id'];token=result['invite'].split('#')[1]
        with self.assertRaises(PermissionError):self.api(None,'login',dict(login='new',password='Testing_password_2026'))
        self.api(None,'accept-invite',dict(token=token,password='My_new_password_2026'))
        self.api(None,'login',dict(login='new',password='My_new_password_2026'))
        with self.assertRaises(ValueError):self.api(None,'accept-invite',dict(token=token,password='My_new_password_2026'))
        new=self.change(action='invite',id=uid)['invite'].split('#')[1]
        self.db.execute('UPDATE access_invites SET expires=0');self.db.commit()
        with self.assertRaises(ValueError):self.api(None,'accept-invite',dict(token=new,password='My_new_password_2026'))
        self.assertNotIn(token,json.dumps([dict(r) for r in self.db.execute('SELECT * FROM access_audit')]))
    def test_block_and_revoke(self):
        self.api(None,'login',dict(login='junior',password='Testing_password_2026'))
        self.assertGreater(self.db.execute('SELECT count(*) FROM sessions WHERE user_id=2').fetchone()[0],0)
        self.change(action='revoke-sessions',id=2);self.assertEqual(self.db.execute('SELECT count(*) FROM sessions WHERE user_id=2').fetchone()[0],0)
        self.set_roles(2,[],enabled=False)
        with self.assertRaises(PermissionError):self.api(2,'state')
        with self.assertRaises(PermissionError):self.api(None,'login',dict(login='junior',password='Testing_password_2026'))
    def test_readonly_and_direct_api_denial(self):
        role=self.role('Read only','calculatorPlan');self.set_roles(2,[role])
        self.assertFalse(self.api(2,'load-calculation')['canEdit'])
        with self.assertRaises(PermissionError):self.api(2,'load-calculation',dict(revision=0,state={}))
        with self.assertRaises(PermissionError):self.api(2,'roadmaps')
        with self.assertRaises(PermissionError):self.api(2,'tasks',dict(action='create',title='Forged',due='',assignee=2))
        self.assertEqual(self.api(2,'state')['sections'],['calculatorPlan'])
        self.handler.headers={'X-Original-URI':'/orbit/assets/index.js'}
        with self.assertRaises(PermissionError):self.api(2,'session')
        with self.assertRaises(PermissionError):self.api(2,'session?resource=calculatorPlan')
        self.handler.headers={'X-Original-URI':'/api/v1/chart/data'}
        with self.assertRaises(PermissionError):self.api(2,'session')
    def test_roadmap_scopes_and_view_only(self):
        m=self.api(1,'roadmaps',dict(action='create',title='Chief plan'))['id']
        own=self.role('Own roadmap','roadmaps','view','own');self.set_roles(2,[own])
        self.assertEqual(self.api(2,'roadmaps')['roadmaps'],[])
        allview=self.role('All roadmap','roadmaps','view','all');self.set_roles(2,[allview])
        self.assertEqual(len(self.api(2,'roadmaps')['roadmaps']),1)
        with self.assertRaises(PermissionError):self.api(2,'roadmaps',dict(action='delete',roadmap=m,revision=1))
        self.assertEqual(len(self.api(1,'roadmaps')['roadmaps']),1)
    def test_protected_html_routes(self):
        role=self.role('Calculator page viewer','calculatorPlan');self.set_roles(2,[role])
        token='temporary_test_session';self.db.execute('INSERT INTO sessions VALUES(?,?,?)',(server.token_key(token),2,int(time.time())+60));self.db.commit()
        self.handler.headers={'Cookie':'orp_session='+token}
        codes=[];headers={}
        self.handler.send_response=lambda status:codes.append(status)
        self.handler.send_header=lambda k,v:headers.update({k:v})
        self.handler.end_headers=lambda:None
        for path,expected in [('/calculator-plan/',200),('/admin/',403),('/roadmaps/',403),('/org-structure/',403)]:
            self.handler.path=path;self.handler.wfile=io.BytesIO()
            with patch.object(server,'connect',return_value=self.db):server.Handler.do_GET(self.handler)
            self.assertEqual(codes[-1],expected)
        self.handler.headers={};self.handler.path='/admin/'
        with patch.object(server,'connect',return_value=self.db):server.Handler.do_GET(self.handler)
        self.assertEqual(codes[-1],302)
    def test_fresh_cli_and_explicit_admin(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(server,'ROOT',Path(temp)),patch.object(server.getpass,'getpass',return_value='Test_password_2026'),patch.object(sys,'argv',['server.py','--add-user','chief','РП3']):server.main()
            with closing(sqlite3.connect(Path(temp)/'workspace.sqlite3')) as db:
                db.row_factory=sqlite3.Row;u=db.execute('SELECT * FROM users').fetchone()
                self.assertEqual(u['position'],'РП3');self.assertFalse(access.is_admin(db,u))
            with patch.object(server,'ROOT',Path(temp)),patch.object(sys,'argv',['server.py','--grant-admin','chief']),patch('sys.stdout',new_callable=io.StringIO):server.main()
            with closing(sqlite3.connect(Path(temp)/'workspace.sqlite3')) as db:
                db.row_factory=sqlite3.Row;self.assertTrue(access.is_admin(db,db.execute('SELECT * FROM users').fetchone()))

if __name__=='__main__':unittest.main()
