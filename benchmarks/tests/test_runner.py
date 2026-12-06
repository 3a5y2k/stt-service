import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runner import allocator_budget, gpu_setup, make_paced_replay, MIB, RATE


class GPUPreflightTest(unittest.TestCase):
    def test_keeps_reserve_on_partly_used_gpu(self):
        self.assertEqual(allocator_budget(9540), 9540 - 1024 - 768)

    def test_caps_cost_even_on_large_gpu(self):
        self.assertLessEqual((allocator_budget(100_000) + 768) * MIB, 14_000_000_000)

    @patch('runner.gpu_free', return_value=9540)
    def test_voxtral_rejected_before_loading(self, _):
        with self.assertRaisesRegex(RuntimeError, 'mindestens 10000 MiB'):
            gpu_setup('voxtral')


class PacedReplayTest(unittest.TestCase):
    def test_chunks_wait_for_audio_and_pad_only_at_end(self):
        now = [0.0]
        received = []

        class Processor:
            num_samples_first_audio_chunk = RATE
            num_samples_per_audio_chunk = RATE
            num_mel_frames_first_audio_chunk = 3
            raw_audio_length_per_tok = RATE
            num_right_pad_tokens = 1
            audio_length_per_tok = 2
            feature_extractor = SimpleNamespace(hop_length=RATE // 2, win_length=RATE)
            tokenizer = object()

            def __call__(self, samples, **kwargs):
                received.append((now[0], samples[-1], kwargs['is_first_audio_chunk']))
                inputs = SimpleNamespace(input_ids=None, input_features=None, num_delay_tokens=0)
                inputs.to = lambda *_args, **_kwargs: inputs
                return inputs

            def batch_decode(self, _tokens, **_kwargs):
                return ['fertig']

        class Streamer:
            def __init__(self, *_args, **_kwargs):
                pass

        def generate(*, input_features, streamer, **_kwargs):
            next(input_features)
            streamer.on_finalized_text(' ')
            next(input_features)
            streamer.on_finalized_text('fertig')
            self.assertEqual(len(list(input_features)), 1)

        def sleep(delay):
            now[0] += delay

        modules = {
            'numpy': SimpleNamespace(pad=lambda samples, widths: samples + [0] * widths[1]),
            'transformers': SimpleNamespace(TextStreamer=Streamer),
        }
        with patch.dict(sys.modules, modules), patch('runner.time.monotonic', side_effect=lambda: now[0]), \
                patch('runner.time.sleep', side_effect=sleep):
            replay = make_paced_replay(Processor(), SimpleNamespace(generate=generate), 'fake', None)
            text, timing = replay([1] * (RATE * 5 // 2), None)
        self.assertEqual(received, [(1.0, 1, True), (2.0, 1, False), (2.5, 0, False)])
        self.assertEqual(text, 'fertig')
        self.assertEqual(timing, {'first_text_s': 2.0, 'finish_after_audio_s': 0.0})
