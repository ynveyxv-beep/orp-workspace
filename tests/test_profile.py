import sys,unittest,struct,zlib,binascii,base64,json,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_access as base_tests
import server,personal_profile as profile

def png():
    def chunk(kind,data):return struct.pack('>I',len(data))+kind+data+struct.pack('>I',binascii.crc32(kind+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(b'\x00\x30\x60\xa0\xff'))+chunk(b'IEND',b'')

class ProfileTests(base_tests.AccessTests):
    def test_self_edit_and_avatar(self):
        self.set_roles(2,[])
        before=self.user(2)['role'];data=self.api(2,'profile');self.assertEqual(data['revision'],0)
        photo='data:image/png;base64,'+base64.b64encode(png()).decode()
        self.api(2,'profile',dict(action='save',revision=0,display_name='Юлия',bio='Кадровые процессы',avatar=photo))
        saved=self.api(2,'profile');self.assertEqual(saved['avatar'],photo);self.assertEqual(saved['display_label'],'Юлия');self.assertEqual(saved['bio'],'Кадровые процессы')
        self.assertEqual(self.user(2)['role'],before);self.assertEqual(self.api(2,'state')['profile']['avatar'],photo)
        with self.assertRaises(ValueError):self.api(2,'profile',dict(action='save',revision=1,display_name='X',roles=[9]))
        with self.assertRaises(ValueError):self.api(2,'profile',dict(action='save',revision=0,display_name='X'))
        self.api(2,'profile',dict(action='save',revision=1,display_name='Юлия',avatar=None));self.assertIsNone(self.api(2,'profile')['avatar'])
    def test_invalid_images(self):
        for value in ['https://x/image.png','data:image/svg+xml;base64,PHN2Zz4=', 'data:image/png;base64,@@@@','data:image/png;base64,'+base64.b64encode(png()+b'junk').decode(), 'data:image/png;base64,'+base64.b64encode(png()[:-5]).decode()]:
            with self.assertRaises(ValueError):profile.validate_avatar(value)
    def test_password_and_sessions(self):
        for token in ['session-key','other-session']:
            self.db.execute('INSERT INTO sessions VALUES(?,?,?)',(token,2,int(time.time())+600))
        self.db.commit()
        with self.assertRaises(ValueError):self.api(2,'profile',dict(action='change-password',current_password='wrong',new_password='New_password_2026'))
        self.api(2,'profile',dict(action='change-password',current_password='Testing_password_2026',new_password='New_password_2026'))
        self.assertEqual([r[0] for r in self.db.execute('SELECT token FROM sessions WHERE user_id=2')],['session-key'])
        with self.assertRaises(PermissionError):self.api(None,'login',dict(login='junior',password='Testing_password_2026'))
        self.api(None,'login',dict(login='junior',password='New_password_2026'))
        audit=json.dumps([dict(r) for r in self.db.execute('SELECT * FROM access_audit')]);self.assertNotIn('New_password_2026',audit)

if __name__=='__main__':unittest.main()
