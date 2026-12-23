"""Local web service for the existing GigaAM-v4 command-line installation."""

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from math import isfinite
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
from threading import Event, Thread
import time
from urllib.parse import unquote, urlsplit
import wave

from protocol import generate_protocol, ProtocolError
import review


ROOT = Path(__file__).resolve().parent
FORMATS = {"aac", "mp3", "m4a", "wav", "flac", "ogg", "opus", "webm"}
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/fonts/Inter.ttf": ("fonts/Inter.ttf", "font/ttf"),
    "/vendor/pdf.min.mjs": ("vendor/pdf.min.mjs", "text/javascript; charset=utf-8"),
    "/vendor/pdf.worker.min.mjs": ("vendor/pdf.worker.min.mjs", "text/javascript; charset=utf-8"),
}
RESULT_TTL = 24 * 60 * 60
JOB_PATH = re.compile(r"/api/jobs/([a-zA-Z0-9_-]{32})")
PROTOCOL_PATH = re.compile(JOB_PATH.pattern + r"/protocol")
REVIEW_PATH = re.compile(JOB_PATH.pattern + r"/review")
PARTICIPANTS_PATH = re.compile(JOB_PATH.pattern + r"/participants")
PDF_PATH = re.compile(JOB_PATH.pattern + r"/pdf")
ACTIVE_JOBS = "state IN ('uploading', 'queued', 'processing') OR protocol_state IN ('queued', 'processing')"
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, state TEXT NOT NULL,
    created REAL NOT NULL, updated REAL NOT NULL, text TEXT, elapsed REAL, error TEXT
);
"""
PROTOCOL_COLUMNS = {
    "segments": "TEXT",
    "protocol_state": "TEXT NOT NULL DEFAULT 'idle'",
    "protocol": "TEXT",
    "protocol_error": "TEXT",
    "review": "TEXT",
    "participants": "TEXT",
}


class JobError(Exception):
    pass


class ProtocolRequestError(JobError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def format_timed_transcript(segments):
    lines = []
    for segment in segments:
        text = segment["text"]
        start = segment.get("start")
        if type(start) in (int, float) and isfinite(start) and start >= 0:
            hours, remainder = divmod(int(start), 3600)
            minutes, seconds = divmod(remainder, 60)
            text = f"[{hours:02d}:{minutes:02d}:{seconds:02d}] {text}"
        lines.append(text)
    return "\n".join(lines)


class Jobs:
    def __init__(self, path, capacity):
        self.path = path
        self.capacity = capacity
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
            for name, definition in PROTOCOL_COLUMNS.items():
                if name not in columns:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
            db.execute("DELETE FROM jobs WHERE state = 'uploading'")
            db.execute("UPDATE jobs SET state = 'queued' WHERE state = 'processing'")
            db.execute("UPDATE jobs SET protocol_state = 'queued' WHERE protocol_state = 'processing'")
            queued = {row[0] for row in db.execute("SELECT id FROM jobs WHERE state = 'queued'")}
        for directory in self.path.iterdir():
            if directory.is_dir() and JOB_PATH.fullmatch("/api/jobs/" + directory.name) and directory.name not in queued:
                shutil.rmtree(directory)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path / "jobs.sqlite3", timeout=10)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def directory(self, job_id):
        return self.path / job_id

    def reserve(self, owner, name):
        job_id = secrets.token_urlsafe(24)
        now = time.time()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(f"SELECT count(*) FROM jobs WHERE {ACTIVE_JOBS}").fetchone()[0]
            if active >= self.capacity:
                return None
            db.execute("INSERT INTO jobs (id, owner, name, state, created, updated) VALUES (?, ?, ?, 'uploading', ?, ?)",
                       (job_id, owner, name, now, now))
        return job_id

    def enqueue(self, job_id):
        with self.db() as db:
            db.execute("UPDATE jobs SET state = 'queued', updated = ? WHERE id = ?", (time.time(), job_id))

    def discard(self, job_id):
        with self.db() as db:
            db.execute("DELETE FROM jobs WHERE id = ? AND state = 'uploading'", (job_id,))
        shutil.rmtree(self.directory(job_id), ignore_errors=True)

    def next(self):
        now = time.time()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(f"DELETE FROM jobs WHERE NOT ({ACTIVE_JOBS}) AND updated < ?", (now - RESULT_TTL,))
            job = db.execute("""
                SELECT id, state, text, segments FROM jobs
                WHERE state = 'queued' OR protocol_state = 'queued' ORDER BY updated LIMIT 1
            """).fetchone()
            if job:
                column = "state" if job["state"] == "queued" else "protocol_state"
                db.execute(f"UPDATE jobs SET {column} = 'processing', updated = ? WHERE id = ?", (now, job["id"]))
        return job

    def finish(self, job_id, *, text=None, segments=None, elapsed=None, error=None):
        stored_segments = json.dumps(segments, ensure_ascii=False) if segments else None
        with self.db() as db:
            db.execute("UPDATE jobs SET state = ?, text = ?, segments = ?, elapsed = ?, error = ?, updated = ? WHERE id = ?",
                       ("failed" if error else "done", text, stored_segments, elapsed, error, time.time(), job_id))
        shutil.rmtree(self.directory(job_id), ignore_errors=True)

    def request_protocol(self, job_id, owner):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("SELECT state, text, protocol_state FROM jobs WHERE id = ? AND owner = ?",
                             (job_id, owner)).fetchone()
            if not job:
                raise ProtocolRequestError(404, "Запись не найдена или срок хранения результата истёк.")
            if job["state"] != "done" or not (job["text"] or "").strip():
                raise ProtocolRequestError(409, "Протокол доступен после завершения расшифровки с текстом.")
            if job["protocol_state"] in {"queued", "processing", "done"}:
                return job["protocol_state"]
            active = db.execute(f"SELECT count(*) FROM jobs WHERE {ACTIVE_JOBS}").fetchone()[0]
            if active >= self.capacity:
                raise ProtocolRequestError(429, "Очередь заполнена. Повторите попытку через несколько минут.")
            db.execute("UPDATE jobs SET protocol_state = 'queued', protocol_error = NULL, updated = ? WHERE id = ?",
                       (time.time(), job_id))
        return "queued"

    def finish_protocol(self, job_id, *, protocol=None, error=None):
        stored_protocol = json.dumps(protocol, ensure_ascii=False) if protocol else None
        with self.db() as db:
            db.execute("UPDATE jobs SET protocol_state = ?, protocol = ?, protocol_error = ?, updated = ? WHERE id = ?",
                       ("failed" if error else "done", stored_protocol, error, time.time(), job_id))

    def get(self, job_id, owner, *, protocol_only=False):
        fields = "protocol_state, protocol, protocol_error"
        if not protocol_only:
            fields = "id, name, state, text, segments, elapsed, error, participants, " + fields
        with self.db() as db:
            job = db.execute(f"SELECT {fields} FROM jobs WHERE id = ? AND owner = ? AND updated >= ?", (job_id, owner, time.time() - RESULT_TTL)).fetchone()
        if job:
            result = dict(job)
            if result["protocol"]:
                result["protocol"] = json.loads(result["protocol"])
            segments = result.pop("segments", None)
            if segments:
                result["timed_text"] = format_timed_transcript(json.loads(segments))
            if not protocol_only:
                result["participants"] = review.participant_roster(result["participants"])
            return result


class Transcriber:
    def __init__(self, project, model_dir, threads, max_hours):
        self.program = project / "transcribe.py"
        self.model_dir = model_dir
        self.threads = threads
        self.max_hours = max_hours

    def __call__(self, directory):
        audio = directory / "audio.wav"
        max_seconds = self.max_hours * 3600
        try:
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
                "-format_whitelist", "aac,mp3,mov,wav,flac,ogg,matroska,webm",
                "-i", str(directory / "upload"), "-map", "0:a:0", "-ac", "1", "-ar", "16000",
                "-c:a", "pcm_s16le", "-t", str(max_seconds + 1), "-y", str(audio),
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            raise JobError("Не удалось прочитать аудиодорожку. Проверьте файл и попробуйте ещё раз.") from error
        with wave.open(str(audio)) as stream:
            frames = stream.getnframes()
            if frames == 0:
                raise JobError("В файле нет аудио.")
            if frames > max_seconds * stream.getframerate():
                raise JobError(f"Запись длиннее допустимого лимита — {self.max_hours} ч.")
        # A short-lived recognizer process releases its model and Torch thread
        # pools before Qwen starts. Repeated uploads also get fresh Torch setup.
        result_path = directory / "recognition.json"
        try:
            subprocess.run([
                sys.executable, str(self.program), "--model-dir", str(self.model_dir),
                "--threads", str(self.threads), "transcribe", str(audio),
                "--batch-size", "8", "--format", "json", "--output", str(result_path),
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                timeout=max(600, self.max_hours * 3600 * 4))
            result = json.loads(result_path.read_text(encoding="utf-8"))
            if not isinstance(result, dict) or not isinstance(result.get("text"), str) or not isinstance(result.get("segments"), list) or not isinstance(result.get("processing_seconds"), (int, float)):
                raise ValueError("Invalid recognizer result")
            return result
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ValueError) as error:
            logging.warning("Отдельный процесс распознавания не завершился (%s).", type(error).__name__)
            raise JobError("Не удалось расшифровать запись. Проверьте доступность модели распознавания и повторите попытку.") from error


def work_loop(jobs, changed, transcribe):
    while True:
        changed.clear()
        job = jobs.next()
        if not job:
            changed.wait(timeout=15)
            continue
        job_id = job["id"]
        label = job_id[:8]
        if job["state"] == "done":
            started = time.monotonic()
            logging.info("[%s] Запускаем Qwen для свода (%d символов).", label, len(job["text"] or ""))
            try:
                segments = json.loads(job["segments"]) if job["segments"] else None
                result = generate_protocol(job["text"], segments)
            except ProtocolError as error:
                logging.warning("[%s] Сбой свода через Qwen. %s", label, error)
                jobs.finish_protocol(job_id, error=str(error))
            except Exception as error:
                logging.error("[%s] Сбой свода через Qwen (%s).", label, type(error).__name__)
                jobs.finish_protocol(job_id, error="Не удалось сформировать протокол. Попробуйте ещё раз.")
            else:
                jobs.finish_protocol(job_id, protocol=result)
                logging.info("[%s] Свод готов за %.1f сек.", label, time.monotonic() - started)
            continue
        logging.info("[%s] Начинаем подготовку и распознавание аудио в GigaAM.", label)
        try:
            result = transcribe(jobs.directory(job_id))
        except JobError as error:
            logging.warning("[%s] Распознавание остановлено. %s", label, error)
            jobs.finish(job_id, error=str(error))
        except Exception:
            logging.exception("[%s] Сбой распознавания в GigaAM.", label)
            jobs.finish(job_id, error="Не удалось расшифровать запись. Попробуйте загрузить её ещё раз.")
        else:
            jobs.finish(job_id, text=result["text"], segments=result["segments"], elapsed=result["processing_seconds"])
            logging.info("[%s] Расшифровка готова за %.1f сек. Фрагментов с таймкодами %d.",
                         label, result["processing_seconds"], len(result["segments"] or ()))


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(45)
        super().setup()

    def log_request(self, code="-", size="-"):
        if self.command == "POST" or isinstance(code, int) and code >= 400:
            super().log_request(code, size)

    def send_content(self, status, content, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-src 'self' blob:; frame-ancestors 'self'; base-uri 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def reply(self, status, payload):
        self.send_content(status, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def owner(self):
        cookie = self.headers.get("Cookie", "")
        return sha256(cookie.encode()).hexdigest()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ASSETS:
            name, mime = ASSETS[path]
            self.send_content(200, (ROOT / name).read_bytes(), mime)
            return
        if path == "/api/limits":
            self.reply(200, {"maxBytes": self.server.max_bytes, "maxHours": self.server.max_hours})
            return
        reviewed = REVIEW_PATH.fullmatch(path) or PDF_PATH.fullmatch(path)
        if reviewed:
            exporting_pdf = path.endswith('/pdf')
            try:
                document = review.read(self.server.jobs, reviewed[1], self.owner())
                if exporting_pdf:
                    from urllib.parse import parse_qs
                    params = parse_qs(urlsplit(self.path).query)
                    revision = params.get('revision', [str(document['revision'])])[0]
                    if revision != str(document['revision']):
                        raise review.ReviewError(409, 'Свод изменился. Обновите предпросмотр перед скачиванием.')
                    draft = params.get('preview') == ['1'] and not review.confirmed(document)
                    result = review.pdf(document, draft=draft)
                    logging.info("[%s] Сформирован %s.", reviewed[1][:8], 'черновик PDF' if draft else 'итоговый PDF')
                    self.send_content(200, result, 'application/pdf')
                else:
                    self.reply(200, document)
            except review.ReviewError as error:
                if exporting_pdf:
                    logging.warning("[%s] Запрос PDF завершился с HTTP %d.", reviewed[1][:8], error.status)
                self.reply(error.status, {'error': str(error)})
            return
        protocol_path = PROTOCOL_PATH.fullmatch(path)
        job_path = protocol_path or JOB_PATH.fullmatch(path)
        if job_path:
            job = self.server.jobs.get(job_path[1], self.owner(), protocol_only=protocol_path is not None)
            if job:
                self.reply(200, job)
                return
        self.reply(404, {"error": "Запись не найдена или срок хранения результата истёк."})

    def do_POST(self):
        path = urlsplit(self.path).path
        participants = PARTICIPANTS_PATH.fullmatch(path)
        edit = participants or REVIEW_PATH.fullmatch(path)
        if edit:
            try:
                if self.headers.get_content_type() != 'application/json' or self.headers.get('Transfer-Encoding'):
                    raise review.ReviewError(415, 'Ожидается JSON.')
                try:
                    size = int(self.headers.get('Content-Length', '0'))
                except ValueError:
                    size = 0
                if not 0 < size <= 131072:
                    raise review.ReviewError(413, 'Слишком большой запрос.')
                try:
                    body = json.loads(self.rfile.read(size))
                except (ValueError, UnicodeError):
                    raise review.ReviewError(400, 'Не удалось прочитать изменения.')
                write = review.write_participants if participants else review.write
                result = write(self.server.jobs, edit[1], self.owner(), body)
                self.reply(200, result)
            except review.ReviewError as error:
                self.reply(error.status, {'error': str(error)})
            return
        protocol_path = PROTOCOL_PATH.fullmatch(path)
        if protocol_path:
            self.start_protocol(protocol_path[1])
            return
        if path != "/api/jobs":
            self.reply(404, {"error": "Страница не найдена."})
            return
        if self.headers.get_content_type() != "application/octet-stream" or self.headers.get("Transfer-Encoding"):
            self.reply(415, {"error": "Передайте один аудиофайл."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size <= 0 or size > self.server.max_bytes:
            self.reply(413, {"error": "Файл пустой или превышает допустимый размер."})
            return
        name = unquote(self.headers.get("X-Filename", "")).replace("\\", "/").rsplit("/", 1)[-1]
        if len(name) > 250 or Path(name).suffix[1:].lower() not in FORMATS:
            self.reply(415, {"error": "Выберите аудиофайл MP3, M4A, AAC, WAV, FLAC, OGG, OPUS или WebM."})
            return
        jobs = self.server.jobs
        job_id = jobs.reserve(self.owner(), name)
        if not job_id:
            self.reply(429, {"error": "Очередь заполнена. Повторите попытку через несколько минут."})
            return
        try:
            directory = jobs.directory(job_id)
            directory.mkdir(mode=0o700)
            with (directory / "upload").open("xb") as file:
                remaining = size
                while remaining:
                    chunk = self.rfile.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        raise JobError("Загрузка оборвалась. Попробуйте ещё раз.")
                    file.write(chunk)
                    remaining -= len(chunk)
            jobs.enqueue(job_id)
        except (JobError, OSError):
            jobs.discard(job_id)
            self.reply(400, {"error": "Не удалось загрузить файл. Попробуйте ещё раз."})
            return
        logging.info("[%s] Аудио в очереди на распознавание (%.1f МиБ).", job_id[:8], size / (1024 * 1024))
        self.server.changed.set()
        self.reply(202, {"id": job_id, "name": name, "state": "queued"})

    def start_protocol(self, job_id):
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Length", "0") != "0":
            self.reply(400, {"error": "Для формирования протокола достаточно выбрать готовую расшифровку."})
            return
        try:
            state = self.server.jobs.request_protocol(job_id, self.owner())
        except ProtocolRequestError as error:
            self.reply(error.status, {"error": str(error)})
            return
        self.server.changed.set()
        self.reply(202, {"protocol_state": state})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.home() / "orp-transcriber")
    parser.add_argument("--models", type=Path)
    parser.add_argument("--state", type=Path, default=Path.home() / ".local/state/orp-transcription")
    parser.add_argument("--port", type=int, default=18792)
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--max-mib", type=int, default=256)
    parser.add_argument("--max-hours", type=int, default=3)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    project = args.project.resolve()
    engine = Transcriber(project, (args.models or project / "models").resolve(), args.threads, args.max_hours)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.jobs = Jobs(args.state.resolve(), capacity=4)
        server.changed = Event()
        server.max_bytes = args.max_mib * 1024 * 1024
        server.max_hours = args.max_hours
        Thread(target=work_loop, args=(server.jobs, server.changed, engine), daemon=True).start()
        logging.info("Listening on http://127.0.0.1:%s/", server.server_port)
        server.serve_forever()


if __name__ == "__main__":
    main()
