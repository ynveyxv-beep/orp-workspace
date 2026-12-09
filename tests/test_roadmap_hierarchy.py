import json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_access as base
import roadmaps

class HierarchyTests(base.AccessTests):
    def project(self):return self.api(1,'roadmaps',{'action':'create','title':'Проект'})['id']
    def save(self,project,**changes):
        revision=self.db.execute('SELECT revision FROM roadmaps WHERE id=?',(project,)).fetchone()[0]
        old=self.db.execute('SELECT * FROM roadmap_items WHERE id=?',(changes.get('id'),)).fetchone()
        body=dict(action='save-item',roadmap=project,revision=revision,title='Этап',kind='stage',starts='2027-01-01',ends='2027-01-31',progress=0,assignee=1,criterion='')
        if old:body.update({k:old[k] for k in ('title','kind','starts','ends','progress','assignee','criterion')})
        body.update(changes);self.api(1,'roadmaps',body)
        return changes.get('id') or self.db.execute('SELECT max(id) FROM roadmap_items').fetchone()[0]
    def task(self,title='Работа',status=0,author=1):
        with self.db:
            return self.db.execute('INSERT INTO tasks(title,due,author,assignee,status,important) VALUES(?,?,?,?,?,0)',(title,'2027-02-20',author,author,status)).lastrowid
    def item(self,id,uid=1):return next(i for i in self.api(uid,'roadmaps')['items'] if i['id']==id)
    def test_multiple_tasks_and_live_approval(self):
        project=self.project();a=self.task(status=2);b=self.task(status=3)
        item=self.save(project,task_ids=[a,b]);self.assertEqual(self.item(item)['calculated_progress'],50)
        self.api(1,'tasks',{'action':'status','id':b,'expected_status':3,'status':2})
        self.assertEqual(self.item(item)['calculated_progress'],100)
        self.api(1,'tasks',{'action':'status','id':a,'expected_status':2,'status':1})
        self.assertEqual(self.item(item)['calculated_progress'],50)
    def test_parent_dates_and_unique_work_units(self):
        project=self.project();parent=self.save(project,starts='2026-01-01',ends='2026-01-03');a=self.task(status=2);b=self.task(status=0)
        self.save(project,parent_id=parent,starts='2027-02-01',ends='2027-02-10',task_ids=[a])
        self.save(project,parent_id=parent,starts='2027-03-01',ends='2027-03-20',task_ids=[a,b])
        result=self.item(parent);self.assertEqual(result['effective_starts'],'2027-02-01');self.assertEqual(result['effective_ends'],'2027-03-20')
        self.assertEqual(result['calculated_progress'],50);self.assertEqual(result['units_total'],2)
        root=self.api(1,'roadmaps')['roadmaps'][0];self.assertEqual(root['calculated_progress'],50)
        self.assertEqual(root['units_total'],2)
    def test_manual_leaf_and_rounding(self):
        project=self.project();parent=self.save(project);self.save(project,parent_id=parent,progress=99);self.save(project,parent_id=parent,progress=100)
        self.assertEqual(self.item(parent)['calculated_progress'],99)
    def test_cycle_cross_map_and_milestone_parent(self):
        project=self.project();parent=self.save(project);child=self.save(project,parent_id=parent)
        with self.assertRaises(ValueError):self.save(project,id=parent,parent_id=child)
        with self.assertRaises(ValueError):self.save(project,id=parent,kind='milestone',ends='2027-01-01')
        other=self.project()
        with self.assertRaises(ValueError):self.save(other,parent_id=parent)
        point=self.save(project,kind='milestone',ends='2027-01-01')
        with self.assertRaises(ValueError):self.save(project,parent_id=point)
    def test_delete_parent_is_guarded_and_tasks_survive(self):
        project=self.project();parent=self.save(project);task=self.task();child=self.save(project,parent_id=parent,task_ids=[task])
        revision=self.api(1,'roadmaps')['roadmaps'][0]['revision']
        with self.assertRaises(ValueError):self.api(1,'roadmaps',{'action':'delete-item','roadmap':project,'revision':revision,'id':parent})
        self.assertEqual(self.item(parent)['child_count'],1)
        self.api(1,'roadmaps',{'action':'delete','roadmap':project,'revision':revision})
        self.assertEqual(self.db.execute('SELECT count(*) FROM roadmap_item_tasks').fetchone()[0],0)
        self.assertIsNotNone(self.db.execute('SELECT * FROM tasks WHERE id=?',(task,)).fetchone())
    def test_atomic_task_creation_and_conflict(self):
        project=self.project();stage=self.save(project);revision=self.api(1,'roadmaps')['roadmaps'][0]['revision']
        body=dict(action='create-task',roadmap=project,revision=revision,id=stage,title='Новая задача',due='2027-02-01',assignee=1)
        before=self.db.execute('SELECT count(*) FROM tasks').fetchone()[0]
        self.api(1,'roadmaps',body);self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0],before+1)
        self.assertEqual(len(self.item(stage)['task_ids']),1)
        with self.assertRaises(roadmaps.Conflict):self.api(1,'roadmaps',body)
        self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0],before+1)
        body['revision']+=1;body['assignee']=9999
        with self.assertRaises(PermissionError):self.api(1,'roadmaps',body)
        self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0],before+1)
        editor=self.role('Только карты','roadmaps','edit','all');self.set_roles(2,[editor])
        with self.assertRaises(PermissionError):self.api(2,'roadmaps',body)
    def test_hidden_tasks_do_not_leak_and_links_are_preserved(self):
        project=self.project();secret=self.task('SECRET_TASK_TITLE',status=2,author=3);item=self.save(project,task_ids=[secret])
        editor=self.role('Редактор карты','roadmaps','edit','all');self.set_roles(2,[editor])
        result=self.api(2,'roadmaps');self.assertNotIn('SECRET_TASK_TITLE',json.dumps(result))
        i=result['items'][0];self.assertIsNone(i['calculated_progress']);self.assertIsNone(i['units_done']);self.assertEqual(i['hidden_task_count'],1)
        revision=result['roadmaps'][0]['revision']
        self.api(2,'roadmaps',dict(action='save-item',roadmap=project,revision=revision,id=item,title='Новое название',kind='stage',starts=i['starts'],ends=i['ends'],progress=0,assignee=None,criterion=''))
        self.assertEqual(self.item(item)['task_ids'],[secret])
    def test_legacy_migration_is_idempotent(self):
        self.db.execute('DROP TABLE roadmap_item_tasks');self.db.execute('DROP TABLE roadmap_items')
        self.db.execute('''CREATE TABLE roadmap_items(id INTEGER PRIMARY KEY,roadmap INTEGER REFERENCES roadmaps ON DELETE CASCADE,
           title TEXT,kind TEXT,starts TEXT,ends TEXT,progress INTEGER,assignee INTEGER,criterion TEXT,task_id INTEGER REFERENCES tasks ON DELETE SET NULL)''')
        project=self.project();task=self.task(status=2)
        self.db.execute('INSERT INTO roadmap_items VALUES(1,?,?,?,?,?,?,?,?,?)',(project,'Старый этап','stage','2027-01-01','2027-01-31',0,1,'',task))
        self.db.executescript(roadmaps.SCHEMA);roadmaps.migrate(self.db);roadmaps.migrate(self.db)
        item=self.item(1);self.assertEqual(item['task_ids'],[task]);self.assertEqual(item['calculated_progress'],100);self.assertIsNone(item['parent_id'])
    def test_depth_limit_when_creating_and_moving(self):
        project=self.project();deep=self.save(project)
        for _ in range(8):deep=self.save(project,parent_id=deep)
        with self.assertRaises(ValueError):self.save(project,parent_id=deep)
        branch=self.save(project);self.save(project,parent_id=branch)
        with self.assertRaises(ValueError):self.save(project,id=branch,parent_id=deep)
    def test_task_limit_also_applies_to_creation(self):
        project=self.project();tasks=[self.task() for _ in range(100)];stage=self.save(project,task_ids=tasks)
        revision=self.api(1,'roadmaps')['roadmaps'][0]['revision'];before=self.db.execute('SELECT count(*) FROM tasks').fetchone()[0]
        with self.assertRaises(ValueError):self.api(1,'roadmaps',dict(action='create-task',id=stage,roadmap=project,revision=revision,title='Сверх лимита',assignee=1,due=''))
        self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0],before)
    def test_edit_permission_does_not_grant_deletion(self):
        project=self.project();stage=self.save(project)
        editor=self.role('Редактирование без удаления','roadmaps','edit','all');self.set_roles(2,[editor])
        revision=self.api(2,'roadmaps')['roadmaps'][0]['revision']
        with self.assertRaises(PermissionError):self.api(2,'roadmaps',dict(action='delete-item',id=stage,roadmap=project,revision=revision))
        self.assertIsNotNone(self.item(stage))

if __name__=='__main__':unittest.main()
