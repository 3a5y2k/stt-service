"""Wire the pinned upstream job pipeline to the local Nemotron 3 adapter."""

from pathlib import Path

# Upstream's shell wrapper wipes all job directories on each container start.
# The application already runs an age-limited sweep and recovers saved state.
entrypoint = Path('/workspace/entrypoint.sh')
source = entrypoint.read_text()
key = 'python3 -m app.audio_io --all || true'
if source.count(key) != 1:
    raise RuntimeError('Upstream startup cleanup changed; review job retention')
entrypoint.write_text(source.replace(key, '# Managed by the application job TTL and recovery.', 1))

path = Path("/workspace/app/pipeline.py")
source = path.read_text()
for old, new in (
    ('''                logger.info("Loading diarization pipeline: pyannote/speaker-diarization-community-1")
                pipeline = DiarizationPipeline(
                    model_name="pyannote/speaker-diarization-community-1",
                    use_auth_token=HF_TOKEN,
                    device=torch.device(DEVICE),
                )
                _apply_diarize_tuning(pipeline)''', '''                from app.nemotron_diarize import NemotronDiarizer

                logger.info("Loading local Nemotron 3 Diarization")
                pipeline = NemotronDiarizer(device=torch.device(DEVICE))'''),
    ('''    if not HF_TOKEN:
        logger.warning("Speaker diarization requested but HF_TOKEN not set")
        result["_diarization"] = {"status": "unavailable", "error": "HF_TOKEN is not set"}
        return result, None

''', ''),
    ('result["_diarization"] = {"status": "ok"}',
     'result["_diarization"] = {"status": "ok", "model": "nvidia/Nemotron-3-Diarization"}'),
):
    if source.count(old) != 1:
        raise RuntimeError("Pinned upstream pipeline changed; review offline patch")
    source = source.replace(old, new, 1)
compile(source, str(path), "exec")
path.write_text(source)

# Keep old job IDs usable but do not return old pyannote results for new uploads.
path = path.with_name("main.py")
source = path.read_text()
for old, new in (
    ('''    preload_whisper_model("startup")
    yield''', '''    preload_whisper_model("startup")
    from asyncio import create_task, sleep, CancelledError
    from contextlib import suppress

    async def remove_expired_jobs():
        while True:
            try:
                get_jobs().store.forget_expired()
            except Exception:
                logger.exception("Periodic job cleanup failed")
            await sleep(60)

    cleanup = create_task(remove_expired_jobs()) if jobs_mod.async_jobs_enabled() else None
    try:
        yield
    finally:
        if cleanup is not None:
            cleanup.cancel()
            with suppress(CancelledError):
                await cleanup'''),
    ('    params = {\n        "model": model,\n', '''    if (match_start is None) != (match_end is None):
        raise HTTPException(422, "Für die Sprechersuche Start und Ende angeben")
    if match_start is not None:
        if not match_speakers or not should_diarize or not 2 <= round(match_end - match_start, 3) <= 60:
            raise HTTPException(422, "Das Suchintervall muss 2–60 Sekunden lang sein und Sprecherprofile müssen aktiviert sein")
    params = {
        "model": model,
        "diarization_model": "nemotron-3@52a4326",
        "match_speakers": match_speakers,
        **({"match_interval": [match_start, match_end]} if match_start is not None else {}),
'''),
    ('    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),',
     '''    match_speakers: bool = Query(False),
    match_start: Optional[float] = Query(None, ge=0, le=7200),
    match_end: Optional[float] = Query(None, gt=0, le=7200),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),'''),
    ('    return run_pipeline(load_pcm(pcm_path), **kwargs)', '''    audio = load_pcm(pcm_path)
    match = kwargs.pop("match_speakers", False)
    interval = kwargs.pop("match_interval", None)
    result, embeddings = run_pipeline(audio, **kwargs)
    if match and kwargs.get("should_diarize", True):
        from app.sprecherprofile import embedding_windows
        result["_profile_vectors"] = embedding_windows(audio, result.get("_speaker_turns", []), interval)
    return result, embeddings'''),
    ('        hotwords=params.get("hotwords"),', '        hotwords=params.get("hotwords"),\n        match_speakers=params.get("match_speakers", False),\n        match_interval=params.get("match_interval"),'),
    ('app.include_router(models_router)', '''app.include_router(models_router)
from app.erweiterungen import router as extensions_router
app.include_router(extensions_router)
from app.api_auth import install as install_api_auth
install_api_auth(app)'''),
):
    if source.count(old) != 1:
        raise RuntimeError("Pinned upstream job API changed; review extension patch")
    source = source.replace(old, new, 1)
compile(source, str(path), "exec")
path.write_text(source)

path = path.with_name('job_runner.py')
source = path.read_text()
key = '            self._controller.check_length(staging.duration)\n'
if source.count(key) != 1:
    raise RuntimeError('Upstream job staging changed')
source = source.replace(key, key + '''            interval = params.get("match_interval")
            if interval and interval[1] > staging.duration + .001:
                raise audio_io.AudioDecodeError("Das Suchintervall reicht über das Ende der Aufnahme hinaus")
''')
compile(source, str(path), 'exec')
path.write_text(source)

path = path.with_name('pipeline.py')
source = path.read_text()
key = '    return result, speaker_embeddings\n\n\n# ---------------------------------------------------------------------------\n# Output formatting helpers'
if source.count(key) != 1:
    raise RuntimeError('Upstream speaker assignment changed')
source = source.replace(key, '    result["_speaker_turns"] = list(diarize_segments[["start", "end", "speaker"]].itertuples(index=False, name=None))\n' + key)
compile(source, str(path), 'exec')
path.write_text(source)
