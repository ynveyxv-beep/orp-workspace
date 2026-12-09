"""Local Windows/Linux development launcher. No default accounts or passwords."""
from pathlib import Path
import json,secrets,subprocess,sys,time,urllib.request,sqlite3

root=Path(__file__).resolve().parent
def run(*args,**kwargs):return subprocess.run(args,cwd=root,check=True,**kwargs)
try:
    run('docker','info',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
except (FileNotFoundError,subprocess.CalledProcessError):
    sys.exit('Откройте Docker Desktop, дождитесь Engine running и повторите запуск.')
config_path=root/'onlyoffice.local.json'
if config_path.exists():config=json.loads(config_path.read_text(encoding='utf-8-sig'))
else:
    config={'server_public':'http://localhost:8093','server_internal':'http://127.0.0.1:8093',
            'app_internal':'http://host.docker.internal:18801','jwt_secret':secrets.token_urlsafe(48)}
    config_path.write_text(json.dumps(config,indent=2),encoding='utf-8')
(root/'onlyoffice.local.env').write_text('ORP_ONLYOFFICE_JWT_SECRET='+config['jwt_secret']+'\n',encoding='utf-8')
database=root/'workspace.sqlite3'
needs_user=not database.exists()
if database.exists():
    with sqlite3.connect(database) as db:
        needs_user=not db.execute("SELECT 1 FROM sqlite_master WHERE name='users'").fetchone() or not db.execute('SELECT 1 FROM users LIMIT 1').fetchone()
if needs_user:
    print('В этой локальной установке пока нет пользователей. Создайте свою учётную запись.',flush=True)
    login=input('Логин администратора: ').strip()
    if not login:sys.exit('Логин не указан')
    run(sys.executable,'server.py','--add-user',login,'ГС')
    run(sys.executable,'server.py','--grant-admin',login)
print('Запускаем ONLYOFFICE. Первая загрузка образа может занять несколько минут.',flush=True)
run('docker','compose','--project-name','orp-onlyoffice','--env-file','onlyoffice.local.env','-f','onlyoffice/compose.yaml','up','-d')
print('Ожидаем готовности редактора…',flush=True)
for attempt in range(120):
    try:
        with urllib.request.urlopen(config['server_internal'].rstrip('/')+'/healthcheck',timeout=3) as response:
            if response.status==200:break
    except Exception:pass
    if attempt==119:sys.exit('Редактор ещё не готов. Посмотрите docker compose logs и повторите запуск.')
    time.sleep(2)
print('Откройте http://localhost:18801/presentations/ и войдите в ОРП.\nОкно оставьте открытым.',flush=True)
run(sys.executable,'server.py','--port','18801','--bind','0.0.0.0')
