import sys,tempfile,sqlite3,secrets,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server,workload_state
from http.server import ThreadingHTTPServer
root=tempfile.TemporaryDirectory();database=Path(root.name)/'test.sqlite3'
def connect():
 db=sqlite3.connect(database);db.row_factory=sqlite3.Row;db.execute('PRAGMA foreign_keys=ON');return db
server.connect=connect
with connect() as db:
 db.executescript(server.SCHEMA+workload_state.SCHEMA+server.roadmaps.SCHEMA);salt=secrets.token_hex(16)
 db.execute('INSERT INTO users(login,password,role) VALUES(?,?,?)',('integration',salt+':'+server.password_hash('Integration_test_2026',salt),3))
with connect() as db:
 server.access.migrate(db)
 server.access.bootstrap_admin(db,'integration')
with ThreadingHTTPServer((os.getenv('ORP_TEST_BIND','127.0.0.1'),int(os.getenv('ORP_TEST_PORT','0'))),server.Handler) as http:
 http.secure_cookie=False;http.app_urls={'calculatorPlan':'/calculator-plan/','presentations':'/presentations/','roadmaps':'/roadmaps/','orgStructure':'/org-structure/','calculator':'/calculator/','orbit':'/orbit/'}
 print(http.server_port,flush=True)
 try:http.serve_forever()
 except KeyboardInterrupt:pass
root.cleanup()
