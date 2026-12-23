# Fresh Ubuntu VM

Use a supported Ubuntu LTS with Python 3.10+ and nginx. Clone this repository as
the non-root application account. Restore a consistent SQLite backup to
`workspace.sqlite3` (mode 600) before starting; do not put databases or credentials
in Git. The helper does not create, reset or overwrite accounts.

The initial helper configures a loopback-only systemd service and an HTTP ACME
endpoint. It deliberately does not publish the login form over HTTP.

```bash
python3 deploy/new_vm.py --ip YOUR_IPV4
```

Install Certbot 5.4+ in `/opt/orp-certbot`, then issue the certificate:

```bash
sudo /opt/orp-certbot/bin/certbot certonly --webroot \
  --webroot-path /var/www/orp-acme --ip-address YOUR_IPV4 \
  --preferred-profile shortlived --non-interactive --agree-tos \
  --register-unsafely-without-email --cert-name YOUR_IPV4
python3 deploy/new_vm.py --ip YOUR_IPV4 --https
```

This adds a twice-daily renewal timer and an nginx deploy hook. Verify external
ports 80/443, HTTP-to-HTTPS redirection, authenticated routes and the existing
accounts after deployment. Signed URLs and invitation tokens are excluded from
the new nginx access-log format.

The old calculator/Superset, OCR, ONLYOFFICE and transcription model worker are
separate services; this helper does not install or claim to start them. It keeps
the old calculator URL on the new origin rather than the previous VM's IP.

Orbita is built from its own Git checkout, after installing its locked npm
dependencies and a Node version compatible with its Vite release:

```bash
python3 deploy/build-orbit.py --source /path/to/orbita-checkout
```

The generated `dist/orbit/` stays outside Git. Orbita pages and assets require
both the workspace session and Orbita access. Client-side project files are not
part of the server SQLite backup.

## Additional services

`new_vm.py --ip YOUR_IPV4 --https --services` installs the public ONLYOFFICE
route, its Docker-bridge callback endpoint and the authenticated legacy
calculator/Superset routes. Docker's default bridge must be present at
172.17.0.1. Application and document-server credentials remain in ignored local
configuration files; never commit them.

Use the existing ONLYOFFICE Compose files with a pinned image digest and the
same JWT secret in the document server and `onlyoffice.local.json`. Public SDK
URL: `https://YOUR_IPV4/onlyoffice`; internal server URL: localhost:8093;
application callback URL: `http://host.docker.internal:18794`.

`compose.inference.yaml` runs one CPU Ollama request at a time. Pin the pulled
image through `inference.local.env`. Pull the model named in
`transcription/protocol.py`. Install CPU Torch/Torchaudio and the pinned GigaAM
requirements from `transcription/engine/requirements.txt` in the application's
`~/orp-transcriber-venv`. Warm the models into `~/orp-asr-models`, then run
`python3 deploy/install_transcription.py`. ASR runs in a separate process and
releases memory before the summary request. Use a single processing queue on
the 4-vCPU host; this is not a 300-user inference capacity guarantee.

For existing Superset data, run `export_legacy_data.py` in a desktop terminal
with access to the local Docker Engine. It creates private metadata, PostgreSQL
and credential snapshots and transfers only these data files over SSH. Restore
them before starting `compose.superset.yaml`; keep the original snapshots for
rollback. The metadata database is upgraded by Superset. Existing human
passwords are not reset; a dedicated non-admin Alpha account is provisioned for
the authenticated workspace proxy.
