"""Phase 2 profile API and Phase 3 local WebSocket pilot."""

import asyncio
import logging
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import whisperx
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, WebSocket
from pydantic import BaseModel, StringConstraints
from typing import Annotated

from app import jobs as jobs_mod, pipeline
from app.queue import run_in_queue
from app.nemotron_diarize import NemotronStream
from app.sprecherprofile import RATE, VERSION, db, enroll, rank

router = APIRouter()
log = logging.getLogger(__name__)
stream_slot = asyncio.Semaphore(1)
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Profile(BaseModel):
    display_name: Name


class Assignment(BaseModel):
    person_id: str


@router.post('/v1/speakers', status_code=201)
def create_profile(body: Profile):
    pid = uuid.uuid4().hex
    with db() as conn:
        conn.execute('INSERT INTO profiles VALUES (?,?)', (pid, body.display_name))
    return {'person_id': pid, 'display_name': body.display_name}


@router.get('/v1/speakers')
def list_profiles():
    with db() as conn:
        return [dict(r) for r in conn.execute('''
            SELECT p.id AS person_id,p.name AS display_name,count(s.id) AS sample_count
            FROM profiles p LEFT JOIN samples s ON s.person_id=p.id GROUP BY p.id ORDER BY p.name,p.id
        ''')]


@router.delete('/v1/speakers/{person_id}', status_code=204)
def delete_profile(person_id: str):
    with db() as conn:
        if not conn.execute('DELETE FROM profiles WHERE id=?', (person_id,)).rowcount:
            raise HTTPException(404, 'Profil nicht vorhanden')


@router.get('/v1/speakers/{person_id}/samples')
def list_samples(person_id: str):
    with db() as conn:
        if not conn.execute('SELECT 1 FROM profiles WHERE id=?', (person_id,)).fetchone():
            raise HTTPException(404, 'Profil nicht vorhanden')
        return [dict(r) for r in conn.execute('SELECT id AS sample_id,seconds,model FROM samples WHERE person_id=?', (person_id,))]


@router.delete('/v1/speakers/{person_id}/samples/{sample_id}', status_code=204)
def delete_sample(person_id: str, sample_id: str):
    with db() as conn:
        if not conn.execute('DELETE FROM samples WHERE id=? AND person_id=?', (sample_id, person_id)).rowcount:
            raise HTTPException(404, 'Probe nicht vorhanden')


def decode_sample(path, start, seconds):
    # Input protocols limited to the local uploaded file; never fetch media URLs.
    args = ['ffmpeg', '-nostdin', '-v', 'error', '-protocol_whitelist', 'file', '-ss', str(start),
            '-i', str(path), '-t', str(seconds), '-map', '0:a:0', '-ac', '1', '-ar', str(RATE), '-f', 's16le', '-']
    result = subprocess.run(args, capture_output=True, check=True, timeout=20)
    return np.frombuffer(result.stdout, dtype='<i2').astype(np.float32) / 32768


@router.post('/v1/speakers/{person_id}/samples', status_code=201)
async def add_sample(person_id: str, file: UploadFile = File(...),
                     start: float = Form(0, ge=0, le=7200),
                     duration: float = Form(12, ge=2, le=12), confirmed: bool = Form(False)):
    if not confirmed:
        raise HTTPException(422, 'Freigabe einer sauberen Einsprecherprobe erforderlich (confirmed=true)')
    with tempfile.TemporaryDirectory(prefix='speaker-enrollment-') as tmp:
        path = Path(tmp) / 'upload'
        size = 0
        with path.open('wb') as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 32 * 1024 * 1024:
                    raise HTTPException(413, 'Datei zu groß; bitte einen Ausschnitt hochladen')
                f.write(chunk)
        try:
            samples = await asyncio.to_thread(decode_sample, path, start, duration)
            sample_id = await run_in_queue(enroll, person_id, samples)
        except (subprocess.SubprocessError, ValueError) as exc:
            raise HTTPException(422, 'Keine verwertbare Einsprecherprobe') from exc
    if sample_id is None:
        raise HTTPException(404, 'Profil nicht vorhanden')
    return {'sample_id': sample_id, 'model': VERSION, 'seconds': len(samples) / RATE}


def job_labels(job_id):
    from app.main import get_jobs
    try:
        job = get_jobs().store.get(job_id)
        if job.status != jobs_mod.DONE:
            raise HTTPException(409, 'Ergebnis noch nicht verfügbar')
        result = job.load_result()['result']
    except (jobs_mod.JobNotFound, OSError):
        raise HTTPException(404, 'Job nicht vorhanden') from None
    labels = {s['speaker'] for s in result.get('segments', []) if s.get('speaker')}
    return job, labels, result.get('_profile_vectors', {})


@router.get('/jobs/{job_id}/speaker-matches')
def job_matches(job_id: str):
    job, labels, vectors = job_labels(job_id)
    with db() as conn:
        conn.execute('DELETE FROM assignments WHERE expires_at < ?', (time.time(),))
        assignments = {r['label']: {'person_id': r['id'], 'display_name': r['name']} for r in conn.execute(
            'SELECT a.label,p.id,p.name FROM assignments a JOIN profiles p ON p.id=a.person_id WHERE a.job_id=?', (job_id,))}
    return {'job_id': job_id, 'speaker_matches': rank(labels, vectors) if job.params.get('match_speakers') else None,
            'confirmed_assignments': assignments}


@router.put('/jobs/{job_id}/speakers/{label}')
def assign_profile(job_id: str, label: str, body: Assignment):
    job, labels, _ = job_labels(job_id)
    if label not in labels:
        raise HTTPException(404, 'Label nicht vorhanden')
    with db() as conn:
        if not conn.execute('SELECT 1 FROM profiles WHERE id=?', (body.person_id,)).fetchone():
            raise HTTPException(404, 'Profil nicht vorhanden')
        conn.execute('INSERT OR REPLACE INTO assignments VALUES (?,?,?,?)',
                     (job_id, label, body.person_id, job.expires_at()))
    return {'speaker_label': label, 'person_id': body.person_id}


def live_block(pcm, turns, language, hotwords):
    x = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768
    if len(x) < RATE // 4 or np.sqrt(np.mean(x ** 2)) < .001:
        return []
    result = pipeline.align(x, pipeline.transcribe(x, language=language, hotwords=hotwords))
    if turns:
        df = pd.DataFrame(turns, columns=['start', 'end', 'speaker'])
        result = whisperx.assign_word_speakers(df, result, fill_nearest=False)
    from app.qwen3_backend import resegment_by_speaker
    return resegment_by_speaker(result).get('segments', [])


@router.websocket('/v1/transcription-streams/live')
async def live(ws: WebSocket, seconds: int = Query(6, ge=3, le=8),
               language: str = Query('de', pattern='^(de|en)$'), hotwords: str = Query('', max_length=300)):
    # This is a loopback pilot, not a browser cross-origin API.
    if ws.headers.get('origin') not in (None, 'http://' + ws.headers.get('host', '')):
        await ws.close(code=1008)
        return
    await ws.accept()
    if stream_slot.locked():
        await ws.send_json({'type': 'stream.error', 'code': 'busy'})
        await ws.close(code=1013)
        return
    async with stream_slot:
        await ws.send_json({'type': 'stream.ready', 'stream_id': uuid.uuid4().hex,
                            'format': 'pcm_s16le', 'sample_rate': RATE, 'channels': 1, 'chunk_seconds': seconds})
        buf = bytearray()
        offset, counter, received = 0.0, 0, 0
        state = None
        logits = None
        hop = RATE // 100  # Nemotron's output frame advances by 10 ms.
        limit = seconds * RATE * 2
        try:
            end = False
            while not end:
                packet = await asyncio.wait_for(ws.receive(), 30)
                if packet['type'] == 'websocket.disconnect':
                    return
                data = packet.get('bytes')
                if data is not None and 0 < len(data) <= limit and len(data) % 2 == 0:
                    received += len(data)
                    buf.extend(data)
                elif packet.get('text') == 'end':
                    end = True
                else:
                    await ws.send_json({'type': 'stream.error', 'code': 'invalid_pcm'})
                    await ws.close(code=1003)
                    return
                if received > 1800 * RATE * 2:
                    await ws.send_json({'type': 'stream.error', 'code': 'session_limit'})
                    await ws.close(code=1008)
                    return
                if state is None and data:
                    state = NemotronStream(await run_in_queue(pipeline.load_diarize_pipeline))
                if state is not None and (end or len(state.pending) + len(data) >= 2 * state.chunk_samples):
                    chunks = await run_in_queue(state.push, data or b'', end)
                    if chunks:
                        logits = torch.cat(chunks if logits is None else [logits, *chunks], dim=1)
                elif state is not None:
                    state.pending.extend(data)
                while buf and (end or (len(buf) >= limit and logits is not None and logits.shape[1] * 2 * hop >= limit)):
                    pcm = bytes(buf[:limit]); del buf[:limit]
                    block_seconds = len(pcm) / (2 * RATE)
                    frames = (len(pcm) + 2 * hop - 1) // (2 * hop)
                    turns = []
                    if logits is not None and logits.shape[1]:
                        turns = [(a, min(b, block_seconds), label) for a, b, label in state.turns(logits[:, :frames])
                                 if a < block_seconds]
                        logits = logits[:, frames:].clone()
                    segments = await run_in_queue(live_block, pcm, turns, language, hotwords or None)
                    for segment in segments:
                        counter += 1
                        await ws.send_json({'type': 'segment.final', 'segment_id': counter,
                                            'start': round(offset + segment['start'], 3),
                                            'end': round(offset + segment['end'], 3),
                                            'speaker_label': segment.get('speaker'),
                                            'text': segment['text'].strip()})
                    offset += block_seconds
                    await ws.send_json({'type': 'chunk.processed', 'audio_seconds': round(offset, 3)})
            await ws.send_json({'type': 'stream.completed', 'audio_seconds': round(offset, 3)})
            await ws.close()
        except asyncio.TimeoutError:
            await ws.close(code=1008, reason='audio timeout')
        except Exception:
            log.exception('Live session failed')
            await ws.close(code=1011)
