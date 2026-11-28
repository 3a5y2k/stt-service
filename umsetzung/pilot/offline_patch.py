"""Wire the pinned upstream job pipeline to the local Nemotron 3 adapter."""

from pathlib import Path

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
    ('    params = {\n        "model": model,\n', '    params = {\n        "model": model,\n        "diarization_model": "nemotron-3@52a4326",\n        "match_speakers": match_speakers,\n'),
    ('    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),',
     '    match_speakers: bool = Query(False),\n    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),'),
    ('    return run_pipeline(load_pcm(pcm_path), **kwargs)', '''    audio = load_pcm(pcm_path)
    match = kwargs.pop("match_speakers", False)
    result, embeddings = run_pipeline(audio, **kwargs)
    if match and kwargs.get("should_diarize", True):
        from app.sprecherprofile import embedding_windows
        result["_profile_vectors"] = embedding_windows(audio, result.pop("_speaker_turns", []))
    else:
        result.pop("_speaker_turns", None)
    return result, embeddings'''),
    ('        hotwords=params.get("hotwords"),', '        hotwords=params.get("hotwords"),\n        match_speakers=params.get("match_speakers", False),'),
    ('app.include_router(models_router)', 'app.include_router(models_router)\nfrom app.erweiterungen import router as extensions_router\napp.include_router(extensions_router)'),
):
    if source.count(old) != 1:
        raise RuntimeError("Pinned upstream job API changed; review extension patch")
    source = source.replace(old, new, 1)
compile(source, str(path), "exec")
path.write_text(source)

path = path.with_name('pipeline.py')
source = path.read_text()
key = '    return result, speaker_embeddings\n\n\n# ---------------------------------------------------------------------------\n# Output formatting helpers'
if source.count(key) != 1:
    raise RuntimeError('Upstream speaker assignment changed')
source = source.replace(key, '    result["_speaker_turns"] = list(diarize_segments[["start", "end", "speaker"]].itertuples(index=False, name=None))\n' + key)
compile(source, str(path), 'exec')
path.write_text(source)
