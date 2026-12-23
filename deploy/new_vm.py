"""Install the Git checkout on a fresh Ubuntu VM. Never copies or resets user data."""
import argparse
import ipaddress
import os
from pathlib import Path
import pwd
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run(args, check=True)


def install(text, path, mode='644'):
    with tempfile.NamedTemporaryFile('w', encoding='utf8', delete=False) as f:
        f.write(text)
    try:
        run('sudo', '-n', 'install', '-m', mode, f.name, str(path))
    finally:
        Path(f.name).unlink()


def http_server(address, redirect):
    fallback = 'return 301 https://$host$request_uri;' if redirect else 'return 503;'
    return f'''server {{
    listen 80;
    server_name {address};
    location ^~ /.well-known/acme-challenge/ {{ root /var/www/orp-acme; try_files $uri =404; }}
    location / {{ {fallback} }}
}}
'''


def https_server(address, services=False):
    extra = 'include /etc/nginx/orp-services-public.conf;' if services else ''
    return f'''server {{
    listen 443 ssl;
    server_name {address};
    ssl_certificate /etc/letsencrypt/live/{address}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{address}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    client_max_body_size 330m;
    client_body_timeout 600s;
    access_log /var/log/nginx/orp-access.log orp_private;
    error_log /var/log/nginx/orp-error.log;
    {extra}
    location / {{
        proxy_pass http://127.0.0.1:18791;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 600s;
        proxy_send_timeout 600s;
        proxy_request_buffering off;
    }}
}}
'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ip', required=True)
    p.add_argument('--https', action='store_true', help='Enable TLS after obtaining the certificate')
    p.add_argument('--services', action='store_true', help='Publish ONLYOFFICE and the legacy calculator proxy')
    args = p.parse_args()
    address = str(ipaddress.IPv4Address(args.ip))
    account = pwd.getpwuid(os.getuid()).pw_name
    if os.getuid() == 0:
        p.error('Run as the application account, with sudo privileges, not as root')
    if any(c in str(ROOT) for c in '\n\r"%') or ' ' in str(ROOT):
        p.error('Use a checkout path without spaces or service-file special characters')
    if not (ROOT / 'workspace.sqlite3').is_file():
        p.error('Restore workspace.sqlite3 first; this script does not create user accounts')
    if args.https:
        # Certificate directories are root-only; use sudo for the existence check.
        run('sudo','-n','test','-f',f'/etc/letsencrypt/live/{address}/fullchain.pem')
    run('sudo','-n','install','-d','-m','755','/var/www/orp-acme')
    service = f'''[Unit]
Description=ORP Workspace
After=network.target

[Service]
User={account}
WorkingDirectory={ROOT}
Environment=PYTHONUNBUFFERED=1
Environment=ORP_CALCULATOR_URL=/calculator/
Environment=ORP_ORBIT_URL=/orbit/
ExecStart=/usr/bin/python3 {ROOT}/server.py --bind 127.0.0.1 --port 18791 --secure-cookie
Restart=on-failure
RestartSec=3
UMask=0077
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
'''
    install(service, '/etc/systemd/system/orp-workspace.service')
    run('sudo','-n','systemctl','daemon-reload')
    run('sudo','-n','systemctl','enable','orp-workspace')
    run('sudo','-n','systemctl','restart','orp-workspace')

    # Avoid logging signed URLs or invitation tokens in access logs.
    install('log_format orp_private \'$remote_addr [$time_local] "$request_method $uri $server_protocol" $status $body_bytes_sent\';\n'
            'map $http_upgrade $orp_office_connection { default upgrade; "" close; }\n',
            '/etc/nginx/conf.d/orp-private-log.conf')
    services = args.services or Path('/etc/nginx/orp-services-public.conf').is_file()
    if services:
        install((ROOT/'deploy/nginx-services-public.conf').read_text(),'/etc/nginx/orp-services-public.conf')
        install('''server {
    listen 172.17.0.1:18794;
    server_name _;
    access_log off;
    location = /workspace-api/presentation-file { proxy_pass http://127.0.0.1:18791; }
    location = /workspace-api/onlyoffice-callback { client_max_body_size 128k; proxy_pass http://127.0.0.1:18791; }
    location / { return 404; }
}
''','/etc/nginx/conf.d/orp-office-internal.conf')
    site = Path('/etc/nginx/sites-available/orp-workspace')
    previous = site.read_text() if site.exists() else None
    link = Path('/etc/nginx/sites-enabled/orp-workspace')
    if link.exists() and link.resolve() != site:
        p.error('Existing nginx symlink points elsewhere; refusing to replace it')
    install(http_server(address,args.https)+(https_server(address,services) if args.https else ''), site)
    if not link.exists():run('sudo','-n','ln','-s',str(site),str(link))
    try:
        run('sudo','-n','nginx','-t')
        run('sudo','-n','systemctl','reload','nginx')
    except subprocess.CalledProcessError:
        if previous is not None:install(previous,site)
        else:run('sudo','-n','rm','-f',str(link),str(site))
        raise

    if args.https:
        run('sudo','-n','install','-d','-m','755','/etc/letsencrypt/renewal-hooks/deploy')
        install('#!/bin/sh\n/usr/sbin/nginx -t && /usr/bin/systemctl reload nginx\n',
                '/etc/letsencrypt/renewal-hooks/deploy/orp-nginx.sh','755')
        install('''[Unit]
Description=Renew ORP HTTPS certificate
[Service]
Type=oneshot
ExecStart=/opt/orp-certbot/bin/certbot renew --quiet
''','/etc/systemd/system/orp-certbot.service')
        install('''[Unit]
Description=Check ORP HTTPS certificate twice a day
[Timer]
OnCalendar=*-*-* 00,12:10:00
RandomizedDelaySec=600
Persistent=true
[Install]
WantedBy=timers.target
''','/etc/systemd/system/orp-certbot.timer')
        run('sudo','-n','systemctl','daemon-reload')
        run('sudo','-n','systemctl','enable','--now','orp-certbot.timer')
    print('ORP configured on',address,'TLS:',args.https,flush=True)


if __name__ == '__main__':
    main()
