import sys,tempfile,json,time,base64,io,zipfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_access as base
import server,presentation_library as lib

class PresentationTests(base.AccessTests):
    def setUp(self):
        super().setUp();self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        (self.root/'presentations').mkdir();self.blank=(server.ROOT/'presentations/blank.pptx').read_bytes()
        (self.root/'presentations/blank.pptx').write_bytes(self.blank)
        self.config=dict(server_public='http://localhost:8093',server_internal='http://127.0.0.1:8093',app_internal='http://host.docker.internal:18801',jwt_secret='secret-for-unit-tests-only-'+'x'*32)
        (self.root/'onlyoffice.local.json').write_text(json.dumps(self.config))
    def tearDown(self):self.temp.cleanup();super().tearDown()
    def request(self,uid,body=None):
        with patch.object(server,'ROOT',self.root):return self.api(uid,'presentations',body)
    def create(self,uid=1):return self.request(uid,dict(action='create',title='План ОРП',folder='Отчёты'))['id']
    def row(self,id):return self.db.execute('SELECT * FROM presentations WHERE id=?',(id,)).fetchone()
    def changed(self):
        original=zipfile.ZipFile(io.BytesIO(self.blank));out=io.BytesIO()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            for name in original.namelist():
                data=original.read(name)
                if name=='docProps/core.xml':data=data.replace(b'<dc:title/>',b'<dc:title>Edited</dc:title>')
                z.writestr(name,data)
            z.writestr('orp-test.txt',b'changed')
        return out.getvalue()
    def test_create_upload_private_library_and_files(self):
        doc=self.create();self.assertEqual(len(self.request(1)['documents']),1)
        self.assertEqual(self.request(2)['documents'],[])
        with self.assertRaises(PermissionError):self.request(2,dict(action='history',id=doc))
        title,data=lib.file_data(self.db,self.user(1),{'id':[doc]},self.root);self.assertEqual(data,self.blank)
        with self.assertRaises(PermissionError):lib.file_data(self.db,self.user(2),{'id':[doc]},self.root)
        with self.assertRaises(PermissionError):self.request(None)
        self.request(1,dict(action='upload',title='Загружено',data=base64.b64encode(self.blank).decode()))
        self.assertEqual(len(self.request(1)['documents']),2)
        with self.assertRaises(ValueError):self.request(1,dict(action='upload',title='Bad',data=base64.b64encode(b'not a pptx').decode()))
        self.assertEqual(len(self.request(1)['documents']),2)
    def test_config_signed_permissions_and_source_authorization(self):
        doc=self.create();response=self.request(1,dict(action='editor',id=doc));config=response['config']
        payload=lib.verify(config['token'],self.config['jwt_secret']);self.assertEqual(payload['documentType'],'slide')
        self.assertTrue(payload['document']['permissions']['edit'])
        from urllib.parse import urlsplit,parse_qs
        query=parse_qs(urlsplit(payload['document']['url']).query)
        self.assertEqual(lib.file_data(self.db,None,query,self.root)[1],self.blank)
        for permission in ('view','comment','edit'):
            with self.db:
                self.db.execute('DELETE FROM presentation_grants WHERE document=?',(doc,))
                self.db.execute('INSERT INTO presentation_grants VALUES(?,?,NULL,?)',(doc,2,permission))
            p=self.request(2,dict(action='editor',id=doc))['config']
            self.assertEqual(p['document']['key'],config['document']['key'])
            self.assertEqual(p['document']['permissions']['edit'],permission=='edit')
            self.assertEqual(p['document']['permissions']['comment'],permission!='view')
            self.assertEqual(p['editorConfig']['mode'],'view' if permission=='view' else 'edit')
            with self.assertRaises(PermissionError):self.request(2,dict(action='delete',id=doc,version=1))
        query2=parse_qs(urlsplit(p['document']['url']).query)
        self.set_roles(2,[r[0] for r in self.db.execute('SELECT role_id FROM user_roles WHERE user_id=2')],enabled=False)
        with self.assertRaises(PermissionError):lib.file_data(self.db,None,query2,self.root)
    def test_force_save_final_save_and_restore(self):
        doc=self.create();key=self.request(1,dict(action='editor',id=doc))['config']['document']['key'];new=self.changed()
        with self.db:lib.apply_callback(self.db,doc,{'key':key,'status':1,'users':['1']},None)
        with self.assertRaises(ValueError):self.request(1,dict(action='restore',id=doc,version=1,number=1))
        with self.db:lib.apply_callback(self.db,doc,{'key':key,'status':6},new)
        self.assertEqual(self.row(doc)['version'],2)
        self.assertEqual(self.request(1,dict(action='editor',id=doc))['config']['document']['key'],key)
        with self.db:lib.apply_callback(self.db,doc,{'key':key,'status':6},new)
        self.assertEqual(self.row(doc)['version'],2)
        with self.db:lib.apply_callback(self.db,doc,{'key':key,'status':2},new)
        self.assertIsNone(self.row(doc)['active_key'])
        with self.db:self.assertEqual(lib.apply_callback(self.db,doc,{'key':key,'status':2},new),{'error':0})
        self.request(1,dict(action='restore',id=doc,version=2,number=1))
        self.assertEqual(self.row(doc)['version'],3)
        self.assertEqual(lib.file_data(self.db,self.user(1),{'id':[doc]},self.root)[1],self.blank)
        with self.assertRaises(PermissionError):
            with self.db:lib.apply_callback(self.db,doc,{'key':key,'status':2},self.blank)
    def test_callback_auth_download_and_rejection(self):
        doc=self.create();key=self.request(1,dict(action='editor',id=doc))['config']['document']['key']
        payload={'key':key,'status':2,'url':'http://localhost:8093/cache/files/id/output.pptx','users':['1']}
        token=lib.sign({'payload':payload},self.config['jwt_secret'])
        with patch.object(lib,'saved_file',return_value=self.changed()):
            p,data=lib.prepare_callback(self.root,{**payload,'token':token},'');self.assertEqual(p,payload)
            with self.db:lib.apply_callback(self.db,doc,p,data)
        with self.assertRaises(PermissionError):lib.prepare_callback(self.root,{**payload,'status':6,'token':token},'')
        with self.assertRaises(PermissionError):lib.prepare_callback(self.root,payload,'')
        for url in ['http://169.254.169.254/cache/files/a','http://localhost:8093/admin','file:///cache/files/a']:
            with self.assertRaises(ValueError):lib.saved_file(self.root,url)
        with self.assertRaises(PermissionError):lib.verify(lib.sign({'exp':0},self.config['jwt_secret']),self.config['jwt_secret'])
    def test_unchanged_close_and_bad_file_preserve_current(self):
        doc=self.create();key=self.request(1,dict(action='editor',id=doc))['config']['document']['key']
        with self.assertRaises(ValueError):
            with self.db:lib.apply_callback(self.db,doc,{'key':key,'status':2},b'bad')
        self.assertEqual(self.row(doc)['version'],1)
        with self.db:lib.apply_callback(self.db,doc,{'key':key,'status':7},None)
        self.assertTrue(self.row(doc)['save_error'])
        with self.db:lib.apply_callback(self.db,doc,{'key':key,'status':4},None)
        self.assertEqual(self.row(doc)['version'],1)
        next_key=self.request(1,dict(action='editor',id=doc))['config']['document']['key'];self.assertNotEqual(key,next_key)
    def test_not_configured_still_allows_library(self):
        (self.root/'onlyoffice.local.json').unlink();doc=self.create()
        self.assertFalse(self.request(1)['configured'])
        with self.assertRaises(ValueError):self.request(1,dict(action='editor',id=doc))
    def test_virtual_path_onlyoffice_save(self):
        self.config['server_public']='https://orp.example/onlyoffice'
        (self.root/'onlyoffice.local.json').write_text(json.dumps(self.config))
        with patch.object(lib,'build_opener') as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value=self.blank
            data=lib.saved_file(self.root,'https://orp.example/onlyoffice/cache/files/test/output.pptx?token=sample')
            self.assertEqual(data,self.blank)
            request=opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,'http://127.0.0.1:8093/cache/files/test/output.pptx?token=sample')
        for url in ('https://orp.example/onlyoffice-spoof/cache/files/x','https://outside.example/onlyoffice/cache/files/x','https://orp.example/onlyoffice/cache/files/%2e%2e/private'):
            with self.assertRaises(ValueError):lib.saved_file(self.root,url)

if __name__=='__main__':unittest.main()
