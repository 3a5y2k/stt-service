"""Adapt the local Nemotron 3 checkpoint to WhisperX's diarization interface."""

import numpy as np
import pandas as pd
import torch
from transformers import AutoModelForAudioFrameClassification, AutoProcessor

MODEL_DIR = "/models/nemotron-3-diarization"
SAMPLE_RATE = 16000


class NemotronDiarizer:
    def __init__(self, device):
        self.processor = AutoProcessor.from_pretrained(MODEL_DIR, local_files_only=True)
        self.model = AutoModelForAudioFrameClassification.from_pretrained(
            MODEL_DIR, local_files_only=True
        ).to(device).eval()

    @torch.inference_mode()
    def turns(self, audio):
        inputs = self.processor(audio, sampling_rate=16000).to(
            self.model.device, dtype=self.model.dtype
        )
        logits = self.model(**inputs).logits
        rows = self.processor.extract_speaker_dict(logits, inputs.attention_mask)[0]
        return [(float(t['Start']), float(t['End']), f'SPEAKER_{int(t["Speaker"]):02d}') for t in rows]

    def __call__(self, audio, num_speakers=None, min_speakers=None, max_speakers=None,
                 return_embeddings=False):
        if return_embeddings:
            raise ValueError("Nemotron 3 does not provide speaker profile embeddings")
        turns = self.turns(audio)
        # Count hints are assertions, not controls on the NVIDIA model's output.
        count = len({turn[2] for turn in turns})
        lower = num_speakers if num_speakers is not None else min_speakers
        upper = num_speakers if num_speakers is not None else max_speakers
        if (lower is not None and count < lower) or (upper is not None and count > upper):
            raise ValueError(f"Nemotron 3 detected {count} speakers, outside the requested range")
        return pd.DataFrame(
            turns,
            columns=["start", "end", "speaker"],
        ).astype({"start": "float64", "end": "float64"})


class NemotronStream:
    """Model-native streaming state; never shared between WebSocket sessions."""

    def __init__(self, diarizer):
        self.diarizer = diarizer
        self.cache = None
        self.pending = bytearray()
        self.pending_start = self.mel_frame = 0

    @property
    def chunk_samples(self):
        p = self.diarizer.processor
        return p.num_samples_per_audio_chunk if self.mel_frame else p.num_samples_first_audio_chunk

    @torch.inference_mode()
    def push(self, pcm, final=False):
        p, m = self.diarizer.processor, self.diarizer.model
        self.pending.extend(pcm)
        chunks = []
        while self.pending:
            first = not self.mel_frame
            size = self.chunk_samples
            last = final and len(self.pending) <= 2 * size
            if not last and len(self.pending) < 2 * size:
                break
            x = np.frombuffer(bytes(self.pending[:2 * size]), dtype='<i2').astype(np.float32) / 32768
            if last and len(x) < p.feature_extractor.n_fft:
                x = np.pad(x, (0, p.feature_extractor.n_fft - len(x)))
            inputs = p(x, sampling_rate=SAMPLE_RATE, is_streaming=True,
                       is_first_audio_chunk=first, is_last_audio_chunk=last).to(m.device, dtype=m.dtype)
            result = m(**inputs, speaker_cache=self.cache)
            self.cache = result.speaker_cache
            chunks.append(result.logits.cpu())
            if last:
                self.pending.clear()
                break
            self.mel_frame += p.num_mel_frames_per_step
            new_start = p.audio_chunk_start(self.mel_frame)
            del self.pending[:2 * (new_start - self.pending_start)]
            self.pending_start = new_start
        return chunks

    def turns(self, logits):
        return [(t['Start'], t['End'], f'SPEAKER_{t["Speaker"]:02d}')
                for t in self.diarizer.processor.extract_speaker_dict(logits)[0]]
