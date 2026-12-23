"""Run in a normal desktop terminal to copy local Superset data to the new VM.

Only data and runtime credentials are transferred. No private key or app sources
are uploaded. Output files contain credentials: keep the destination private.
"""
import argparse
import json
from pathlib import Path
import subprocess

def run(*args,**kw):return subprocess.run(args,check=True,**kw)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--destination',required=True)
    p.add_argument('--identity',required=True)
    p.add_argument('--known-hosts',required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    for name in ['orp-demo-postgres','superset']:
        if subprocess.check_output(['docker','inspect',name,'--format','{{.State.Running}}'],text=True).strip()!='true':
            run('docker','start',name)
    export=r'''
import json,sqlite3,os
from pathlib import Path
from importlib.metadata import version
from sqlalchemy.engine import make_url
from superset.app import create_app
app=create_app()
folder=Path('/tmp/orp-migration');folder.mkdir(mode=0o700,exist_ok=True)
with app.app_context():
    url=make_url(app.config['SQLALCHEMY_DATABASE_URI'])
    if url.drivername!='sqlite':raise RuntimeError('Expected local SQLite metadata; use a database-native backup')
    source=sqlite3.connect('file:'+url.database+'?mode=ro',uri=True)
    target=sqlite3.connect(str(folder/'superset.db'))
    source.backup(target);assert target.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    source.close();target.close()
    secret=app.config['SECRET_KEY']
    if isinstance(secret,bytes):secret=secret.decode()
    (folder/'superset-runtime.json').write_text(json.dumps({'secret_key':secret,'version':version('apache-superset')}))
    os.chmod(folder/'superset.db',0o600);os.chmod(folder/'superset-runtime.json',0o600)
print('Superset metadata snapshot ready')
'''
    run('docker','exec','-i','superset','python','-',input=export,text=True)
    for filename in ['superset.db','superset-runtime.json']:
        run('docker','cp','superset:/tmp/orp-migration/'+filename,str(out/filename))
    env=json.loads(subprocess.check_output(['docker','inspect','orp-demo-postgres','--format','{{json .Config.Env}}'],text=True))
    settings=dict(item.split('=',1) for item in env if '=' in item)
    database=settings.get('POSTGRES_DB',settings.get('POSTGRES_USER','postgres'))
    user=settings.get('POSTGRES_USER','postgres')
    (out/'postgres-runtime.json').write_text(json.dumps({'database':database,'user':user,'password':settings.get('POSTGRES_PASSWORD','')}),encoding='utf8')
    for filename,command in [
        ('postgres-roles.sql','PGPASSWORD="$POSTGRES_PASSWORD" pg_dumpall -U "$POSTGRES_USER" --globals-only'),
        ('postgres-data.sql','PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U "$POSTGRES_USER" -d "${POSTGRES_DB:-$POSTGRES_USER}" --no-owner'),
    ]:
        with (out/filename).open('wb') as f:run('docker','exec','orp-demo-postgres','sh','-c',command,stdout=f)
    files=[str(out/n) for n in ['superset.db','superset-runtime.json','postgres-runtime.json','postgres-roles.sql','postgres-data.sql']]
    run('scp','-B','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+args.known_hosts,
        '-i',args.identity,*files,args.destination+':/home/ubuntu/orp-import/')
    print('Data uploaded to the VM. Local backup is private; do not commit it to Git.')

if __name__=='__main__':main()
