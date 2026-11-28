"""One-time online provisioning; the actual API container has no token."""

from pathlib import Path

import torchaudio
from huggingface_hub import snapshot_download

ROOT = Path("/models")
speaker_model = ROOT / "community-1" / "embedding" / "pytorch_model.bin"
if not speaker_model.is_file():
    snapshot_download(
        "pyannote/speaker-diarization-community-1",
        revision="3533c8cf8e369892e6b79ff1bf80f7b0286a54ee",
        local_dir=ROOT / "community-1",
        allow_patterns=["README.md", "embedding/README.md", "embedding/pytorch_model.bin"],
    )
snapshot_download(
    "nvidia/Nemotron-3-Diarization",
    revision="52a432672732425e4c19765b9fec9b5810e6f4ba",
    local_dir=ROOT / "nemotron-3-diarization",
    allow_patterns=["config.json", "processor_config.json", "model.safetensors", "README.md"],
    token=False,
)

snapshot_download(
    "Systran/faster-whisper-large-v3",
    revision="edaa852ec7e145841d8ffdb056a99866b5f0a478",
    local_dir=ROOT / "whisper-large-v3",
    allow_patterns=["*.json", "model.bin", "README.md"],
    token=False,
)
for bundle in (
    torchaudio.pipelines.VOXPOPULI_ASR_BASE_10K_DE,
    torchaudio.pipelines.WAV2VEC2_ASR_BASE_960H,
):
    bundle.get_model(dl_kwargs={"model_dir": str(ROOT / "align")})
