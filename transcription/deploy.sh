#!/usr/bin/env bash
set -euo pipefail

source_dir=$(cd -- "$(dirname -- "$0")" && pwd)
web=/opt/orp-transcription-web
proxy_root=/etc/nginx/orp-workspace.conf
proxy_route=/etc/nginx/orp-transcription-web.conf
proxy_include="include $proxy_route;"
backup=$(mktemp)
candidate=$(mktemp)
route_backup=$(mktemp)
trap 'rm -f -- "$backup" "$candidate" "$route_backup"' EXIT

test "$(id -un)" = cord
test -x "$HOME/orp-transcriber/.venv312/bin/python"
test -r "$HOME/orp-transcriber/models/v4_rnnt.ckpt"
test -x "$HOME/.local/bin/ffmpeg"
"$HOME/orp-transcriber/.venv312/bin/python" -m pip install -r "$source_dir/requirements.txt"
sudo -n test -f "$proxy_root"
sudo -n cat "$proxy_root" > "$backup"
has_route=0
if sudo -n test -f "$proxy_route"; then
    sudo -n cat "$proxy_route" > "$route_backup"
    has_route=1
fi

sudo -n install -d -m 755 "$web"
sudo -n install -m 644 "$source_dir"/{web.py,protocol.py,review.py,index.html,style.css,app.js,requirements.txt} "$web/"
sudo -n install -d -m 755 "$web/fonts" "$web/vendor"
sudo -n install -m 644 "$source_dir"/fonts/* "$web/fonts/"
sudo -n install -m 644 "$source_dir"/vendor/* "$web/vendor/"
sudo -n install -m 644 "$source_dir/orp-transcription-web.service" /etc/systemd/system/
sudo -n systemctl daemon-reload
sudo -n systemctl enable orp-transcription-web.service
sudo -n systemctl restart orp-transcription-web.service

ready=0
for attempt in {1..20}; do
    if curl --noproxy '*' -fsS --max-time 2 http://127.0.0.1:18792/api/limits; then
        ready=1
        break
    fi
    sleep 1
done
test "$ready" -eq 1

sudo -n install -m 644 "$source_dir/nginx.conf" "$proxy_route"
if ! grep -Fxq "$proxy_include" "$backup"; then
    cat "$backup" > "$candidate"
    printf '\n%s\n' "$proxy_include" >> "$candidate"
    sudo -n install -m 644 "$candidate" "$proxy_root"
fi
if ! sudo -n nginx -t || ! sudo -n systemctl reload nginx; then
    sudo -n install -m 644 "$backup" "$proxy_root"
    if [ "$has_route" -eq 1 ]; then
        sudo -n install -m 644 "$route_backup" "$proxy_route"
    else
        sudo -n rm -f -- "$proxy_route"
    fi
    sudo -n nginx -t
    sudo -n systemctl reload nginx
    exit 1
fi
