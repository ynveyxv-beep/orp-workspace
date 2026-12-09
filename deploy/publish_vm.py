"""Publish the checked-out ORP release on the existing VM; run as cord after git pull."""
import json,os,re,secrets,sqlite3,subprocess,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
assert ROOT==Path('/home/cord/orp-workspace'),'This deployment targets the existing ORP VM'
os.umask(0o077)
STAMP=time.strftime('%Y%m%d-%H%M%S',time.gmtime())
BACKUP=Path('/home/cord/orp-releases')/('publish-'+STAMP)
BACKUP.mkdir(parents=True,mode=0o700)
def run(args):
 p=subprocess.run(args,text=True,capture_output=True)
 if p.returncode:raise RuntimeError('Command failed: '+str(args[:3])+'\n'+p.stdout[-1500:]+p.stderr[-1500:])
 return p.stdout
def note(value):print(value,flush=True)
def read(path):return run(['sudo','-n','cat',path])
def install(text,path):
 temp=BACKUP/('candidate-'+str(len(list(BACKUP.iterdir()))));temp.write_text(text)
 run(['sudo','-n','install','-m','644',str(temp),path])
def add_to_location(text,pattern,lines,condition=None):
 for match in re.finditer(pattern,text):
  depth=1;end=match.end()
  while depth and end<len(text):
   depth+=(text[end]=='{')-(text[end]=='}');end+=1
  block=text[match.start():end]
  if condition and condition not in block:continue
  for line in lines:
   if line not in block:block=block[:-1]+'    '+line+'\n}'
  return text[:match.start()]+block+text[end:]
 raise RuntimeError('Expected proxy location not found: '+pattern)
with sqlite3.connect(ROOT/'workspace.sqlite3') as src,sqlite3.connect(BACKUP/'workspace.sqlite3') as dest:src.backup(dest)
files=['/etc/nginx/orp-workspace.conf','/etc/nginx/sites-available/orp-calculator','/etc/nginx/orp-transcription-web.conf']
original={p:read(p) for p in files}
for i,(p,data) in enumerate(original.items()):(BACKUP/('nginx-'+str(i))).write_text(data)
office_path='/etc/nginx/conf.d/orp-office-internal.conf'
office_old=read(office_path) if Path(office_path).exists() else None
workspace=original[files[0]]
if 'location ^~ /workspace-assets/' not in workspace:
 workspace+='\nlocation ^~ /workspace-assets/ { auth_basic off; auth_request off; proxy_pass http://127.0.0.1:18791; }\n'
if 'location ^~ /presentations/' not in workspace:
 workspace+='\nlocation = /presentations { return 302 /presentations/; }\nlocation ^~ /presentations/ { auth_basic off; proxy_pass http://127.0.0.1:18791; }\n'
workspace=add_to_location(workspace,r'location\s+\^~\s+/workspace-api/\s*\{',['client_max_body_size 30m;'])
inject='include /home/cord/orp-workspace/deploy/nginx-shared-navigation.conf;'
for prefix in ('orbit','ocr'):
 workspace=add_to_location(workspace,r'location\s+\^~\s+/'+prefix+r'/\s*\{',[inject])
site=add_to_location(original[files[1]],r'location\s+/\s*\{',[inject],condition='proxy_pass http://127.0.0.1:8768;')
transcription=original[files[2]].replace('proxy_pass http://127.0.0.1:18791/workspace-api/session;','proxy_pass http://127.0.0.1:18791/workspace-api/session?resource=transcription;')
if 'location ^~ /onlyoffice/' not in workspace:
 workspace+='''
location = /onlyoffice { auth_basic off; return 302 /onlyoffice/; }
location ^~ /onlyoffice/ {
 auth_basic off;
 auth_request off;
 proxy_pass http://127.0.0.1:8093/;
 proxy_http_version 1.1;
 proxy_set_header Host $http_host;
 proxy_set_header X-Forwarded-Host $http_host/onlyoffice;
 proxy_set_header X-Forwarded-Proto $scheme;
 proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
 proxy_set_header Upgrade $http_upgrade;
 proxy_set_header Connection $orp_office_connection;
 proxy_read_timeout 3600s;
 client_max_body_size 30m;
 proxy_redirect off;
}
'''
internal='''map $http_upgrade $orp_office_connection { default upgrade; "" close; }
server {
 listen 172.17.0.1:18794;
 server_name _;
 access_log off;
 location = /workspace-api/presentation-file { proxy_pass http://127.0.0.1:18791; }
 location = /workspace-api/onlyoffice-callback { client_max_body_size 128k; proxy_pass http://127.0.0.1:18791; }
 location / { return 404; }
}
'''
try:
 install(internal,office_path)
 for path,text in zip(files,[workspace,site,transcription]):install(text,path)
 run(['sudo','-n','nginx','-t'])
 run(['sudo','-n','systemctl','reload','nginx'])
except Exception:
 for path,text in original.items():install(text,path)
 if office_old is not None:install(office_old,office_path)
 else:run(['sudo','-n','rm','-f',office_path])
 run(['sudo','-n','nginx','-t']);run(['sudo','-n','systemctl','reload','nginx']);raise
note('Public routes and shared navigation published; backups: '+str(BACKUP))
config_path=ROOT/'onlyoffice.local.json'
config=json.loads(config_path.read_text()) if config_path.exists() else {}
config.update(server_public='https://153.51.160.244/onlyoffice',server_internal='http://127.0.0.1:8093',app_internal='http://host.docker.internal:18794')
config.setdefault('jwt_secret',secrets.token_urlsafe(48))
image=run(['sudo','-n','docker','image','inspect','onlyoffice/documentserver:latest','--format','{{index .RepoDigests 0}}']).strip()
assert image.startswith('onlyoffice/documentserver@sha256:')
env=ROOT/'onlyoffice.local.env'
env.write_text('ORP_ONLYOFFICE_JWT_SECRET='+config['jwt_secret']+'\nONLYOFFICE_IMAGE='+image+'\n');env.chmod(0o600)
run(['sudo','-n','docker','compose','--env-file',str(env),'-f',str(ROOT/'onlyoffice/compose.yaml'),'-f',str(ROOT/'onlyoffice/compose.vm.yaml'),'-p','orp-onlyoffice','up','-d'])
for i in range(120):
 p=subprocess.run(['curl','--noproxy','*','-fsS','--max-time','2','http://127.0.0.1:8093/healthcheck'],text=True,capture_output=True)
 if p.returncode==0 and p.stdout.strip()=='true':break
 if i%10==0:note('Waiting for ONLYOFFICE initialization...')
 time.sleep(2)
else:raise RuntimeError('ONLYOFFICE is not ready yet; main ORP routes remain available')
config_path.write_text(json.dumps(config));config_path.chmod(0o600)
note('ONLYOFFICE ready on the existing HTTPS address; JWT secret kept private')
for name in ['orp-superset-pilot-db-1','orp-superset-pilot-superset-1','passport-ocr-web']:
 run(['sudo','-n','docker','update','--restart','unless-stopped',name])
 run(['sudo','-n','docker','start',name])
run(['sudo','-n','systemctl','restart','orp-workspace','orp-transcription-web'])
note('Deployment completed. Verify the public pages before ending the maintenance session.')
