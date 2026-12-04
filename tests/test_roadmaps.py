import sqlite3,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server,roadmaps

class RoadmapTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON');self.db.executescript(server.SCHEMA+roadmaps.SCHEMA)
        self.db.executemany('INSERT INTO users(id,login,password,role) VALUES(?,?,?,?)',[(1,'chief','-',3),(2,'junior','-',0),(3,'peer','-',3)])
        server.access.migrate(self.db)
        self.db.execute('UPDATE users SET manager=1 WHERE id=2')
        self.actor=self.db.execute('SELECT * FROM users WHERE id=1').fetchone()
        self.map=roadmaps.dispatch(self.db,self.actor,{'action':'create','title':'План'})['id']
    def tearDown(self): self.db.close()
    def save(self,**changes):
        revision=self.db.execute('SELECT revision FROM roadmaps WHERE id=?',(self.map,)).fetchone()[0]
        data=dict(action='save-item',roadmap=self.map,revision=revision,title='Пилот',kind='stage',starts='2027-01-20',ends='2027-02-10',progress=50,assignee=2,criterion='Проверены расчёты',task_id=None)
        data.update(changes);return roadmaps.dispatch(self.db,self.actor,data)
    def test_persistence_revision_and_conflict(self):
        self.save();self.assertEqual(roadmaps.dispatch(self.db,self.actor,None)['items'][0]['progress'],50)
        with self.assertRaises(roadmaps.Conflict):roadmaps.dispatch(self.db,self.actor,{'action':'rename','roadmap':self.map,'revision':1,'title':'Старое'})
    def test_dates_and_milestone(self):
        for changes in [dict(ends='2027-01-01'),dict(starts='2027-02-30'),dict(kind='milestone'),dict(progress=101),dict(progress=True)]:
            with self.assertRaises(ValueError):self.save(**changes)
        self.save(kind='milestone',ends='2027-01-20',progress=100)
    def test_permissions_and_tasks(self):
        junior=self.db.execute('SELECT * FROM users WHERE id=2').fetchone()
        with self.assertRaises(PermissionError):roadmaps.dispatch(self.db,junior,dict(action='delete',roadmap=self.map,revision=1))
        self.assertEqual(len(roadmaps.dispatch(self.db,junior,None)['roadmaps']),1)
        with self.assertRaises(PermissionError):self.save(assignee=3)
        self.db.execute("INSERT INTO tasks(id,title,due,author,assignee,important) VALUES(1,'Чужая задача','',3,3,0)")
        junior_map=roadmaps.dispatch(self.db,junior,dict(action='create',title='Личная карта'))['id']
        with self.assertRaises(PermissionError):roadmaps.dispatch(self.db,junior,dict(action='save-item',roadmap=junior_map,revision=1,title='Тест',kind='stage',starts='2027-01-01',ends='2027-01-02',progress=0,task_id=1))
    def test_delete_leaves_tasks(self):
        self.db.execute("INSERT INTO tasks(id,title,due,author,important) VALUES(1,'Задача','',1,0)")
        self.save(task_id=1);roadmaps.dispatch(self.db,self.actor,dict(action='delete',roadmap=self.map,revision=2))
        self.assertEqual(self.db.execute('SELECT count(*) FROM roadmap_items').fetchone()[0],0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0],1)

if __name__=='__main__':unittest.main()
