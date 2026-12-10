"""Publish the hidden messenger from the Git checkout on the existing VM."""
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
assert ROOT==Path('/home/cord/orp-workspace'),'This deployment targets the existing ORP VM'
os.umask(0o077)
backup=Path('/home/cord/orp-releases')/time.strftime('messenger-%Y%m%d-%H%M%S',time.gmtime())
backup.mkdir(parents=True,mode=0o700)
def run(args):return subprocess.check_output(args,text=True,stderr=subprocess.STDOUT)
config='/etc/nginx/orp-workspace.conf'
original=run(['sudo','-n','cat',config]);(backup/'nginx-workspace.conf').write_text(original)
with sqlite3.connect(ROOT/'workspace.sqlite3') as src,sqlite3.connect(backup/'workspace.sqlite3') as dst:src.backup(dst)
candidate=original
if not re.search(r'location\s+\^~\s+/messenger/\s*\{',candidate):
    candidate+='''
# Hidden pilot: authenticated page, intentionally absent from the application menu.
location = /messenger { auth_basic off; auth_request off; return 302 /messenger/; }
location ^~ /messenger/ {
    auth_basic off;
    auth_request off;
    proxy_pass http://127.0.0.1:18791;
}
'''
match=re.search(r'location\s+\^~\s+/workspace-api/\s*\{',candidate)
if not match:raise RuntimeError('Workspace API proxy was not found')
start=match.end();end=start;depth=1
while depth and end<len(candidate):
    depth+=(candidate[end]=='{')-(candidate[end]=='}');end+=1
block=candidate[start:end-1]
if re.search(r'client_max_body_size\s+',block):block=re.sub(r'client_max_body_size\s+[^;]+;','client_max_body_size 30m;',block)
else:block+='\n    client_max_body_size 30m;\n'
candidate=candidate[:start]+block+candidate[end-1:]
path=backup/'candidate.conf';path.write_text(candidate)
run(['sudo','-n','install','-m','644',str(path),config])
try:run(['sudo','-n','nginx','-t'])
except Exception:
    run(['sudo','-n','install','-m','644',str(backup/'nginx-workspace.conf'),config]);raise
run(['sudo','-n','systemctl','restart','orp-workspace'])
run(['sudo','-n','systemctl','reload','nginx'])
print('Messenger published. Backup:',backup)
print(run(['sudo','-n','systemctl','is-active','orp-workspace','nginx']).strip())
