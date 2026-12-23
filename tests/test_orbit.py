import io
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import access_control as access
import orbit_service
import roadmaps
import server
import workload_state


class Handler:
    def __init__(self,path,cookie=''):
        self.path=path;self.headers={'Cookie':cookie};self.response_headers={};self.wfile=io.BytesIO()
    def send_response(self,status):self.status=status
    def send_header(self,name,value):self.response_headers[name]=value
    def end_headers(self):pass
    def reply(self,status,data):self.status=status;self.json=data
    def send_error(self,status):self.status=status


class OrbitTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.dbpath=self.root/'workspace.sqlite3'
        with sqlite3.connect(self.dbpath) as db:
            db.row_factory=sqlite3.Row
            db.executescript(server.SCHEMA+roadmaps.SCHEMA+workload_state.SCHEMA)
            db.executemany('INSERT INTO users(id,login,password,role) VALUES(?,?,?,?)',[(1,'admin','unused',3),(2,'restricted','unused',0)])
            access.migrate(db);access.bootstrap_admin(db,'admin');db.execute('DELETE FROM user_roles WHERE user_id=2')
            for uid,token in [(1,'test-admin'),(2,'test-restricted')]:
                db.execute('INSERT INTO sessions VALUES(?,?,?)',(server.token_key(token),uid,int(time.time())+600))
        db.close()
        folder=self.root/'dist/orbit';folder.mkdir(parents=True)
        (folder/'index.html').write_text('<html><body>Orbit</body></html>')
        (folder/'assets').mkdir();(folder/'assets/test.js').write_text('void 0;')
    def tearDown(self):self.temp.cleanup()
    def connect(self):
        db=sqlite3.connect(self.dbpath);db.row_factory=sqlite3.Row;return db
    def request(self,path,token=None):
        h=Handler(path,'orp_session='+token if token else '')
        orbit_service.serve(h,self.connect,access,self.root,server.token_key);return h
    def test_anonymous_page_redirect_and_asset_denial(self):
        self.assertEqual(self.request('/orbit/').status,302)
        self.assertEqual(self.request('/orbit/assets/test.js').status,403)
    def test_permission_required(self):
        self.assertEqual(self.request('/orbit/','test-restricted').status,403)
    def test_authenticated_index_and_assets(self):
        h=self.request('/orbit/','test-admin')
        self.assertEqual(h.status,200)
        self.assertIn(b'/workspace-api/navigation.js',h.wfile.getvalue())
        self.assertEqual(self.request('/orbit/assets/test.js','test-admin').status,200)
    def test_traversal_and_private_files_denied(self):
        for path in ['/orbit/../workspace.sqlite3','/orbit/assets/%2e%2e/%2e%2e/workspace.sqlite3','/orbit/workspace.sqlite3']:
            self.assertEqual(self.request(path,'test-admin').status,404)


if __name__=='__main__':unittest.main()
