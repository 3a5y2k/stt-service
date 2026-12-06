FROM learnedmachine/whisperx-asr-service:0.5.0-blackwell@sha256:58a95ccbacdfbbe6c30e0b7d620338929d4a071dd824f8693b98bb8b1f03e10c

RUN python3 -m pip install --no-cache-dir --no-deps \
    librosa==0.11.0 numba==0.63.1 llvmlite==0.46.0 pooch==1.9.0 \
    soxr==1.1.0 lazy-loader==0.6 msgpack==1.2.4 decorator==5.3.2
COPY nemotron_diarize.py speaker_profiles.py extensions.py api_auth.py /workspace/app/
COPY inference_queue.py /workspace/app/queue.py
COPY upstream_patch.py /tmp/upstream_patch.py
RUN python3 /tmp/upstream_patch.py
