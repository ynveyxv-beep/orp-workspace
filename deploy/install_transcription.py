"""Install the Git-tracked CPU transcription worker into an existing Python venv."""
from pathlib import Path
import os
import pwd
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
home=Path.home()
account=pwd.getpwuid(os.getuid()).pw_name
python=home/'orp-transcriber-venv/bin/python'
models=home/'orp-asr-models'
state=home/'.local/state/orp-transcription'
assert python.is_file(),'Install the CPU Python dependencies first'
assert (models/'v4_rnnt.ckpt').is_file(),'Run transcription/engine/transcribe.py warmup first'
state.mkdir(parents=True,exist_ok=True,mode=0o700)
unit=f'''[Unit]
Description=ORP transcription and meeting protocols
After=network.target docker.service
[Service]
User={account}
WorkingDirectory={root}/transcription
Environment=PYTHONUNBUFFERED=1
Environment=ORP_MODEL_THREADS=2
ExecStart={python} {root}/transcription/web.py --project {root}/transcription/engine --models {models} --state {state} --port 18792 --threads 2
Restart=on-failure
RestartSec=3
Nice=5
UMask=0077
PrivateTmp=true
NoNewPrivileges=true
[Install]
WantedBy=multi-user.target
'''
with tempfile.NamedTemporaryFile('w',delete=False,encoding='utf8') as f:f.write(unit)
try:subprocess.run(['sudo','-n','install','-m','644',f.name,'/etc/systemd/system/orp-transcription-web.service'],check=True)
finally:Path(f.name).unlink()
subprocess.run(['sudo','-n','systemctl','daemon-reload'],check=True)
subprocess.run(['sudo','-n','systemctl','enable','--now','orp-transcription-web'],check=True)
