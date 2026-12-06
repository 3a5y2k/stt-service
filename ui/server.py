"""Independent UI with its own users, job ownership and session boundary."""
import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import struct
import tempfile
import time

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from media_import import download

DATA = Path(os.getenv('UI_DATA_DIR', '/data'))
WEB = Path(__file__).with_name('web')
LIMIT = 100 * 1024 * 1024
DAY = 86400
RETENTION = 5 * DAY
JID = re.compile(r'[a-f0-9]{32}\Z')
LABEL = re.compile(r'SPEAKER_\d{1,3}\Z')
COOKIE = 'stt_ui_session'
log = logging.getLogger(__name__)
BACKENDS = tuple(dict.fromkeys(s.rstrip('/') for s in [os.getenv('STT_URL', 'http://diarization-api:9000'),
                    *os.getenv('STT_ALLOWED_URLS', '').split(',')] if s.strip()))


@contextlib.contextmanager
def db():
    conn = sqlite3.connect(DATA / 'ui.sqlite')
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def valid_job(job_id):
    if not JID.fullmatch(job_id):
        raise HTTPException(404, 'Job nicht gefunden')
    return job_id


async def upstream(method, path, **kwargs):
    try:
        r = await stt_request(method, path, **kwargs)
        if r.is_error:
            try:
                detail = r.json().get('detail')
            except ValueError:
                detail = None
            raise HTTPException(r.status_code if r.status_code < 500 else 502,
                                detail if isinstance(detail, str) else f'STT-API: HTTP {r.status_code}')
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise HTTPException(502, 'STT-API nicht erreichbar oder ungültige Antwort') from e


def backend():
    with db() as c:
        row = c.execute('SELECT url,token FROM backend WHERE id=1').fetchone()
    if row and row['url'] in BACKENDS:
        return row['url'], row['token'] or os.getenv('STT_TOKEN', '')
    return BACKENDS[0], os.getenv('STT_TOKEN', '')


async def stt_request(method, path, **kwargs):
    url, token = backend()
    headers = dict(kwargs.pop('headers', {}))
    if token:
        headers['Authorization'] = 'Bearer ' + token
    return await app.state.http.request(method, url + path, headers=headers, **kwargs)


async def watch():
    while True:
        try:
            with db() as c:
                expired = c.execute('SELECT job FROM audio WHERE expires < ?', (time.time(),)).fetchall()
                for row in expired:
                    (DATA / (row['job'] + '.mp3')).unlink(missing_ok=True)
                    c.execute('DELETE FROM audio WHERE job=?', (row['job'],))
                c.execute('DELETE FROM corrections WHERE expires < ?', (time.time(),))
        except Exception:
            log.exception('UI cleanup failed')
        await asyncio.sleep(30)


@contextlib.asynccontextmanager
async def lifespan(app):
    DATA.mkdir(parents=True, exist_ok=True)
    os.umask(0o077)
    app.state.users = json.loads(Path(os.getenv('UI_USERS_FILE', '/run/secrets/users.json')).read_text())
    if not any(u.get('role') == 'admin' for u in app.state.users.values()):
        raise RuntimeError('Mindestens ein Admin-Konto ist erforderlich')
    app.state.sessions = {}
    app.state.failures = []
    app.state.upload_slot = asyncio.Semaphore(1)
    with db() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS audio(job TEXT PRIMARY KEY, expires REAL, peaks TEXT);
          CREATE TABLE IF NOT EXISTS words(term TEXT PRIMARY KEY COLLATE NOCASE);
          CREATE TABLE IF NOT EXISTS owners(job TEXT PRIMARY KEY, username TEXT NOT NULL, created REAL NOT NULL, backend_url TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS backend(id INTEGER PRIMARY KEY CHECK(id=1), url TEXT NOT NULL, token TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS corrections(job TEXT, segment INTEGER, text TEXT, speaker TEXT, expires REAL,
          PRIMARY KEY(job,segment));''')
        if not any(r['name'] == 'backend_url' for r in c.execute('PRAGMA table_info(owners)')):
            c.execute('ALTER TABLE owners ADD COLUMN backend_url TEXT')
            c.execute('UPDATE owners SET backend_url=?', (BACKENDS[0],))
        if c.execute('PRAGMA user_version').fetchone()[0] == 0:
            # Existing previews used a one-day TTL. Keep files still on disk for five days total.
            c.execute('UPDATE audio SET expires = expires + ?', (RETENTION - DAY,))
            c.execute('UPDATE corrections SET expires = expires + ?', (RETENTION - DAY,))
            c.execute('PRAGMA user_version = 1')
    async with httpx.AsyncClient(timeout=300, trust_env=False) as http:
        app.state.http = http
        watcher = asyncio.create_task(watch())
        try:
            yield
        finally:
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount('/assets', StaticFiles(directory=WEB), name='assets')


@app.middleware('http')
async def boundary(req, call):
    if req.method not in ('GET', 'HEAD'):
        origin = f'{req.url.scheme}://{req.headers.get("host", "")}'
        if req.headers.get('origin') != origin:
            return JSONResponse({'detail': 'Anfrage stammt nicht von dieser Oberfläche'}, status_code=403)
        if req.url.path in ('/api/jobs', '/api/voice-match', '/api/voice-match/interval') and req.headers.get('content-length', '').isdigit() and int(req.headers['content-length']) > LIMIT + 65536:
            return JSONResponse({'detail': 'Datei zu groß (max. 100 MiB)'}, status_code=413)
    response = await call(req)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = "default-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return response


def authenticated(req: Request):
    session = app.state.sessions.get(req.cookies.get(COOKIE, ''))
    if session and session['expires'] >= time.time():
        return session
    raise HTTPException(401, 'Bitte anmelden')


def admin(user=Depends(authenticated)):
    if user['role'] != 'admin':
        raise HTTPException(403, 'Nur für Administratoren')
    return user


def owned_job(job_id, user):
    key = valid_job(job_id)
    with db() as c:
        if not c.execute('SELECT 1 FROM owners WHERE job=? AND backend_url=? AND (? OR username=?)',
                         (key, backend()[0], user['role'] == 'admin', user['username'])).fetchone():
            raise HTTPException(404, 'Job nicht gefunden')
    return key


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(max_length=512)


@app.get('/')
def index():
    return FileResponse(WEB / 'index.html')


@app.post('/api/login')
def login(req: Request, body: Login):
    now = time.time()
    failures = app.state.failures = [t for t in app.state.failures if t > now - 60]
    if len(failures) >= 8:
        raise HTTPException(429, 'Zu viele Anmeldeversuche. Bitte warte eine Minute.')
    username = body.username.strip().lower()
    entry = app.state.users.get(username)
    salt = bytes.fromhex(entry['salt']) if entry else b'\0' * 16
    guess = hashlib.scrypt(body.password.encode(), salt=salt, n=16384, r=8, p=1).hex()
    if not entry or not hmac.compare_digest(guess, entry['hash']):
        failures.append(now)
        raise HTTPException(401, 'Passwort stimmt nicht')
    token = secrets.token_urlsafe(32)
    app.state.sessions = {k: v for k, v in app.state.sessions.items() if v['expires'] >= now}
    session = {'username': username, 'role': entry['role'], 'expires': int(now + 8 * 3600)}
    app.state.sessions[token] = session
    response = JSONResponse(session)
    response.set_cookie(COOKIE, token,
                        httponly=True, samesite='strict', secure=req.url.scheme == 'https', max_age=8 * 3600)
    return response


@app.post('/api/logout', dependencies=[Depends(authenticated)])
def logout(req: Request):
    app.state.sessions.pop(req.cookies.get(COOKIE, ''), None)
    response = JSONResponse({'ok': True})
    response.delete_cookie(COOKIE)
    return response


@app.get('/api/me')
def me(user=Depends(authenticated)):
    return user


class BackendConfig(BaseModel):
    url: str = Field(max_length=512)
    token: str | None = Field(default=None, max_length=1024)


@app.get('/api/admin/backend', dependencies=[Depends(admin)])
def settings():
    url, token = backend()
    return {'url': url, 'configured': bool(token), 'allowed_urls': BACKENDS}


@app.put('/api/admin/backend', dependencies=[Depends(admin)])
async def set_backend(body: BackendConfig):
    url = body.url.rstrip('/')
    if url not in BACKENDS:
        raise HTTPException(422, 'Diese API-Adresse ist in der Docker-Konfiguration nicht freigegeben')
    previous, token = backend()
    if url != previous:
        # Swapping installations while jobs are indexed would mix job namespaces and local artifacts.
        with db() as c:
            if c.execute('SELECT 1 FROM owners LIMIT 1').fetchone():
                raise HTTPException(409, 'API-Wechsel nur vor dem ersten Auftrag; für eine andere Instanz ein separates UI-Datenvolume verwenden')
        if app.state.upload_slot.locked():
            raise HTTPException(409, 'Upload läuft bereits')
        token = ''
    if body.token is not None:
        token = body.token.strip()
        if any(not 32 < ord(ch) < 127 for ch in token):
            raise HTTPException(422, 'Ungültiger Token')
    with db() as c:
        c.execute('INSERT OR REPLACE INTO backend VALUES (1,?,?)', (url, token))
    return settings()


@app.get('/api/admin/backend/health', dependencies=[Depends(admin)])
async def backend_health():
    result = await upstream('GET', '/health')
    return {'status': result.get('status', 'erreichbar')}


@app.get('/api/jobs')
async def list_jobs(user=Depends(authenticated)):
    with db() as c:
        keys = [r['job'] for r in c.execute('SELECT job FROM owners WHERE backend_url=? AND (? OR username=?) ORDER BY created DESC LIMIT 30',
                                           (backend()[0], user['role'] == 'admin', user['username']))]
    async def get(key):
        try:
            return await upstream('GET', '/jobs/' + key)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
    return {'jobs': [j for j in await asyncio.gather(*(get(k) for k in keys)) if j]}


class JobClaim(BaseModel):
    job_id: str = Field(min_length=32, max_length=32)


@app.post('/api/jobs/claim')
async def claim_job(body: JobClaim, user=Depends(admin)):
    key = valid_job(body.job_id)
    backend_url, _ = backend()
    job = await upstream('GET', '/jobs/' + key)
    if job.get('job_id') != key or not isinstance(job.get('created_at'), (int, float)):
        raise HTTPException(502, 'STT-API hat einen ungültigen Auftrag zurückgegeben')
    if backend()[0] != backend_url:
        raise HTTPException(409, 'STT-Backend wurde gewechselt. Bitte erneut versuchen.')
    with db() as c:
        c.execute('INSERT INTO owners VALUES (?,?,?,?) ON CONFLICT(job) DO NOTHING',
                  (key, user['username'], job['created_at'], backend_url))
        existing = c.execute('SELECT backend_url FROM owners WHERE job=?', (key,)).fetchone()
        if existing['backend_url'] != backend_url:
            raise HTTPException(409, 'Der Auftrag gehört zu einem anderen STT-Backend')
    return {'job_id': key}


class Term(BaseModel):
    term: str = Field(min_length=1, max_length=120)


@app.get('/api/words', dependencies=[Depends(authenticated)])
def words():
    with db() as c:
        return [r['term'] for r in c.execute('SELECT term FROM words ORDER BY term')]


def clean_word(body):
    term = ' '.join(body.term.split())
    if not term or ',' in term:
        raise HTTPException(422, 'Bitte einen Begriff ohne Komma eingeben')
    return term


def add_word_value(term):
    with db() as c:
        if c.execute('SELECT 1 FROM words WHERE term=?', (term,)).fetchone():
            return
        if c.execute('SELECT count(*) FROM words').fetchone()[0] >= 100:
            raise HTTPException(409, 'Höchstens 100 Fachwörter')
        c.execute('INSERT OR IGNORE INTO words VALUES (?)', (term,))


@app.post('/api/words', dependencies=[Depends(admin)])
def add_word(body: Term):
    add_word_value(clean_word(body))
    return {'ok': True}


@app.put('/api/words', dependencies=[Depends(admin)])
def edit_word(term: str, body: Term):
    value = clean_word(body)
    with db() as c:
        try:
            if not c.execute('UPDATE words SET term=? WHERE term=?', (value, term)).rowcount:
                raise HTTPException(404, 'Begriff nicht gefunden')
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, 'Begriff bereits vorhanden') from exc
    return {'ok': True}


@app.delete('/api/words', dependencies=[Depends(admin)])
def delete_word(term: str):
    with db() as c:
        c.execute('DELETE FROM words WHERE term=?', (term,))
    return {'ok': True}


async def ffmpeg(*args):
    proc = await asyncio.create_subprocess_exec('ffmpeg', '-nostdin', '-v', 'error', *args,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), 120)
    except (TimeoutError, asyncio.CancelledError):
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise
    if proc.returncode:
        raise HTTPException(422, 'Keine verwertbare Audiospur gefunden')
    return out


async def preview(source, dest):
    try:
        await ffmpeg('-protocol_whitelist', 'file', '-i', str(source), '-map', '0:a:0', '-t', '7200',
                     '-ac', '1', '-ar', '24000', '-b:a', '48k', str(dest))
        raw = await ffmpeg('-i', str(dest), '-ar', '400', '-f', 's16le', '-')
    except TimeoutError as exc:
        raise HTTPException(422, 'Audio-Vorschau konnte nicht rechtzeitig erstellt werden') from exc
    samples = [v for (v,) in struct.iter_unpack('<h', raw)]
    step = max(1, (len(samples) + 719) // 720)
    return [round(max(map(abs, samples[i:i+step])) / 32768, 4) for i in range(0, len(samples), step)]


@app.post('/api/jobs')
async def submit(file: UploadFile = File(...), language: str = Form('de'),
                 glossary: bool = Form(True), match: bool = Form(False),
                 match_start: float | None = Form(None, ge=0, le=7200),
                 match_end: float | None = Form(None, gt=0, le=7200), user=Depends(authenticated)):
    interval = search_interval(match_start, match_end)
    if language not in ('de', 'en') or Path(file.filename or '').suffix.lower() not in ('.mp3', '.mp4', '.wav', '.flac'):
        raise HTTPException(422, 'Erlaubt sind MP3, MP4, WAV und FLAC; Sprache: Deutsch oder Englisch')
    if app.state.upload_slot.locked():
        raise HTTPException(429, 'Ein anderer Upload wird vorbereitet')
    async with app.state.upload_slot:
        with tempfile.TemporaryDirectory(dir=DATA) as work:
            src, mp3 = Path(work) / 'source', Path(work) / 'preview.mp3'
            size = 0
            with src.open('wb') as h:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > LIMIT:
                        raise HTTPException(413, 'Datei zu groß (max. 100 MiB)')
                    h.write(chunk)
            return await queue_file(src, mp3, Path(file.filename).name, language, glossary, match, user, interval)


async def queue_file(src, mp3, name, language, glossary, match, user, interval=None):
    query = {'language': language, 'match_speakers': str(match or interval is not None).lower()}
    if interval is not None:
        try:
            capabilities = await upstream('GET', '/v1/speaker-matches/interval')
        except HTTPException as exc:
            if exc.status_code in (404, 405):
                raise HTTPException(409, 'Für ein Suchintervall muss das STT-Backend aktualisiert werden') from exc
            raise
        if not capabilities.get('job_match_interval'):
            raise HTTPException(409, 'Für ein Suchintervall muss das STT-Backend aktualisiert werden')
        query.update(match_start=interval[0], match_end=interval[1])
    peaks = await preview(src, mp3)
    if glossary:
        query['hotwords'] = ', '.join(words())[:1500]
    with src.open('rb') as h:
        job = await upstream('POST', '/jobs', params=query, files={'audio_file': (name, h)},
                             headers={'Idempotency-Key': secrets.token_hex(16)})
    key = valid_job(job['job_id'])
    mp3.replace(DATA / (key + '.mp3'))
    with db() as c:
        c.execute('INSERT INTO audio VALUES (?,?,?)', (key, time.time() + RETENTION, json.dumps(peaks)))
        c.execute('INSERT INTO owners VALUES (?,?,?,?)', (key, user['username'], time.time(), backend()[0]))
    return job


class ImportJob(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    language: str = 'de'
    glossary: bool = True
    match: bool = False
    match_start: float | None = Field(default=None, ge=0, le=7200)
    match_end: float | None = Field(default=None, gt=0, le=7200)


@app.post('/api/jobs/import')
async def import_job(body: ImportJob, user=Depends(authenticated)):
    interval = search_interval(body.match_start, body.match_end)
    if body.language not in ('de', 'en'):
        raise HTTPException(422, 'Sprache: Deutsch oder Englisch')
    if app.state.upload_slot.locked():
        raise HTTPException(429, 'Ein anderer Upload oder Import wird vorbereitet')
    async with app.state.upload_slot:
        with tempfile.TemporaryDirectory(dir=DATA) as work:
            directory = Path(work)
            try:
                source, provider = await download(body.url.strip(), directory, LIMIT)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            except TimeoutError as exc:
                raise HTTPException(504, 'Download hat zu lange gedauert') from exc
            return await queue_file(source, directory / 'preview.mp3', provider + '-import' + source.suffix,
                                     body.language, body.glossary, body.match, user, interval)


@app.get('/api/jobs/{job_id}')
async def get_job(job_id: str, user=Depends(authenticated)):
    key = owned_job(job_id, user)
    job = await upstream('GET', '/jobs/' + key)
    with db() as c:
        audio = c.execute('SELECT peaks FROM audio WHERE job=? AND expires>?', (key, time.time())).fetchone()
    job['preview'] = bool(audio)
    job['peaks'] = json.loads(audio['peaks']) if audio else []
    if job['status'] == 'done':
        data = await upstream('GET', '/jobs/' + key + '/result')
        job['segments'] = data.get('segments', [])
        job['matches'] = await upstream('GET', '/jobs/' + key + '/speaker-matches')
        with db() as c:
            job['corrections'] = {r['segment']: {'text': r['text'], 'speaker': r['speaker']} for r in c.execute(
                'SELECT segment,text,speaker FROM corrections WHERE job=?', (key,))}
        try:
            job['turns'] = (await upstream('GET', '/jobs/' + key + '/speaker-turns'))['turns']
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
    return job


def preview_path(key):
    path = DATA / (key + '.mp3')
    with db() as c:
        exists = c.execute('SELECT 1 FROM audio WHERE job=? AND expires>?', (key, time.time())).fetchone()
    if not exists or not path.is_file():
        raise HTTPException(404, 'Keine Audio-Vorschau vorhanden')
    return path


@app.get('/api/jobs/{job_id}/audio')
def audio(job_id: str, user=Depends(authenticated)):
    return FileResponse(preview_path(owned_job(job_id, user)), media_type='audio/mpeg')


class Annotation(BaseModel):
    person_id: str | None = Field(default=None, max_length=32)
    name: str | None = Field(default=None, max_length=120)


@app.get('/api/speakers', dependencies=[Depends(authenticated)])
async def speakers():
    return await upstream('GET', '/v1/speakers')


async def clip_request(path, method, source, start, duration, *, interval=False):
    with tempfile.TemporaryDirectory(dir=DATA) as work:
        clip = Path(work) / 'clip.wav'
        try:
            await ffmpeg('-protocol_whitelist', 'file', '-ss', str(start), '-i', str(source), '-t', str(duration), '-ar', '16000', '-ac', '1', str(clip))
        except TimeoutError as exc:
            raise HTTPException(422, 'Ausschnitt konnte nicht erstellt werden') from exc
        data = {'duration': str(duration), **({'start': str(start)} if interval else {'confirmed': 'true'})}
        with clip.open('rb') as f:
            return await upstream(method, path, files={'file': ('clip.wav', f, 'audio/wav')},
                                  data=data)


class Clip(BaseModel):
    start: float = Field(ge=0, le=7200)
    end: float = Field(gt=0, le=7200)

    def duration(self, maximum):
        seconds = round(self.end - self.start, 3)
        if not 2 <= seconds <= maximum:
            raise HTTPException(422, f'Ausschnitt muss 2–{maximum} Sekunden lang sein')
        return seconds


def search_interval(start, end):
    if start is None and end is None:
        return None
    if start is None or end is None:
        raise HTTPException(422, 'Für die Sprechersuche Start und Ende angeben')
    Clip(start=start, end=end).duration(60)
    return start, end


@app.post('/api/voice-match', dependencies=[Depends(authenticated)])
async def voice_match(file: UploadFile = File(...), start: float = Form(0, ge=0, le=7200),
                      end: float = Form(..., gt=0, le=7200)):
    length = Clip(start=start, end=end).duration(10)
    with tempfile.TemporaryDirectory(dir=DATA) as work:
        src = Path(work) / 'upload'
        size = 0
        with src.open('wb') as dest:
            while data := await file.read(1024 * 1024):
                size += len(data)
                if size > LIMIT:
                    raise HTTPException(413, 'Datei zu groß')
                dest.write(data)
        return await clip_request('/v1/speaker-matches', 'POST', src, start, length)


@app.post('/api/voice-match/interval', dependencies=[Depends(authenticated)])
async def voice_interval(start: float = Form(..., ge=0, le=7200), end: float = Form(..., gt=0, le=7200),
                         file: UploadFile | None = File(None), url: str = Form('', max_length=2048)):
    length = Clip(start=start, end=end).duration(60)
    url = url.strip()
    has_file = file is not None and bool(file.filename)
    if has_file == bool(url):
        raise HTTPException(422, 'Bitte entweder eine Datei oder eine Video-URL angeben')
    if app.state.upload_slot.locked():
        raise HTTPException(429, 'Ein anderer Upload oder Import wird vorbereitet')
    async with app.state.upload_slot:
        with tempfile.TemporaryDirectory(dir=DATA) as work:
            directory = Path(work)
            if has_file:
                src = directory / 'upload'
                size = 0
                with src.open('wb') as dest:
                    while data := await file.read(1024 * 1024):
                        size += len(data)
                        if size > LIMIT:
                            raise HTTPException(413, 'Datei zu groß (max. 100 MiB)')
                        dest.write(data)
            else:
                try:
                    src, _ = await download(url, directory, LIMIT)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                except TimeoutError as exc:
                    raise HTTPException(504, 'Download hat zu lange gedauert') from exc
            return await clip_request('/v1/speaker-matches/interval', 'POST', src, start, length, interval=True)


@app.post('/api/jobs/{job_id}/voice-match')
async def voice_job_interval(job_id: str, body: Clip, user=Depends(authenticated)):
    key = owned_job(job_id, user)
    length = body.duration(60)
    return await clip_request(f'/jobs/{key}/speaker-matches/interval', 'POST', preview_path(key),
                              body.start, length, interval=True)


@app.get('/api/speakers/{person}/samples', dependencies=[Depends(admin)])
async def samples(person: str):
    return await upstream('GET', '/v1/speakers/' + valid_job(person) + '/samples')


@app.post('/api/speakers/{person}/samples', dependencies=[Depends(admin)], status_code=201)
async def upload_sample(person: str, file: UploadFile = File(...), start: float = Form(0, ge=0, le=7200),
                        end: float = Form(..., gt=0, le=7200), confirmed: bool = Form(False)):
    if not confirmed:
        raise HTTPException(422, 'Bitte bestätigen, dass im Ausschnitt nur diese Stimme hörbar ist')
    length = Clip(start=start, end=end).duration(12)
    if app.state.upload_slot.locked():
        raise HTTPException(429, 'Ein anderer Upload wird vorbereitet')
    async with app.state.upload_slot:
        with tempfile.TemporaryDirectory(dir=DATA) as work:
            src = Path(work) / 'upload'
            size = 0
            with src.open('wb') as f:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > LIMIT:
                        raise HTTPException(413, 'Datei zu groß (max. 100 MiB)')
                    f.write(chunk)
            return await clip_request('/v1/speakers/' + valid_job(person) + '/samples', 'POST', src, start, length)


@app.get('/api/speakers/{person}/samples/{sample}/audio', dependencies=[Depends(admin)])
async def sample_audio(person: str, sample: str):
    try:
        r = await stt_request('GET', f'/v1/speakers/{valid_job(person)}/samples/{valid_job(sample)}/audio')
    except httpx.HTTPError as exc:
        raise HTTPException(502, 'STT-API nicht erreichbar') from exc
    if r.status_code != 200:
        raise HTTPException(404 if r.status_code == 404 else 502, 'Probe nicht verfügbar')
    return Response(r.content, media_type='audio/wav')


@app.delete('/api/speakers/{person}/samples/{sample}', dependencies=[Depends(admin)], status_code=204)
async def delete_sample(person: str, sample: str):
    try:
        r = await stt_request('DELETE', f'/v1/speakers/{valid_job(person)}/samples/{valid_job(sample)}')
    except httpx.HTTPError as exc:
        raise HTTPException(502, 'STT-API nicht erreichbar') from exc
    if r.status_code != 204:
        raise HTTPException(404 if r.status_code == 404 else 502, 'Probe nicht verfügbar')
    return Response(status_code=204)


class Enrollment(Clip):
    person_id: str
    confirmed: bool = False
    sample_id: str | None = None


@app.post('/api/jobs/{job_id}/samples')
async def enroll_from_job(job_id: str, body: Enrollment, user=Depends(admin)):
    key = owned_job(job_id, user)
    if not body.confirmed:
        raise HTTPException(422, 'Einsprecherprobe bitte ausdrücklich bestätigen')
    route = f'/v1/speakers/{valid_job(body.person_id)}/samples'
    if body.sample_id:
        route += '/' + valid_job(body.sample_id)
    return await clip_request(route, 'PUT' if body.sample_id else 'POST', preview_path(key), body.start, body.duration(12))


class Correction(BaseModel):
    text: str = Field(max_length=8000)
    speaker: str | None = Field(default=None, max_length=16)


@app.put('/api/jobs/{job_id}/segments/{index}')
async def correct(job_id: str, index: int, body: Correction, user=Depends(authenticated)):
    key = owned_job(job_id, user)
    job = await upstream('GET', '/jobs/' + key)
    if job['status'] != 'done':
        raise HTTPException(409, 'Auftrag ist noch nicht fertig')
    segments = (await upstream('GET', '/jobs/' + key + '/result')).get('segments', [])
    if not 0 <= index < len(segments) or (body.speaker and not LABEL.fullmatch(body.speaker)):
        raise HTTPException(422, 'Ungültiger Abschnitt oder Sprecher')
    with db() as c:
        c.execute('INSERT OR REPLACE INTO corrections VALUES (?,?,?,?,?)',
                   (key, index, body.text, body.speaker, job.get('expires_at') or time.time() + RETENTION))
    return {'ok': True}


@app.post('/api/jobs/{job_id}/speakers/{label}')
async def annotate(job_id: str, label: str, body: Annotation, user=Depends(authenticated)):
    key = owned_job(job_id, user)
    name = (body.name or '').strip()
    if not LABEL.fullmatch(label) or bool(name) == bool(body.person_id):
        raise HTTPException(422, 'Ein vorhandenes Profil oder einen neuen Namen angeben')
    person = body.person_id
    if person:
        valid_job(person)
    created = False
    if not person:
        if user['role'] != 'admin':
            raise HTTPException(403, 'Neue Profile legt ein Administrator an')
        result = await upstream('GET', '/jobs/' + key + '/result')
        if not any(s.get('speaker') == label for s in result.get('segments', [])):
            raise HTTPException(409, 'Fertiges Sprechersegment nicht gefunden')
        person = (await upstream('POST', '/v1/speakers', json={'display_name': name}))['person_id']
        created = True
    try:
        return await upstream('PUT', f'/jobs/{key}/speakers/{label}', json={'person_id': person})
    except HTTPException:
        if created:
            with contextlib.suppress(HTTPException, ValueError):
                await stt_request('DELETE', '/v1/speakers/' + person)
        raise
