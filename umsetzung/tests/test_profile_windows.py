from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'service'))
try:
    import numpy as np
    import sprecherprofile as profiles
except ModuleNotFoundError as exc:
    if exc.name not in {'numpy', 'torch', 'pyannote', 'pyannote.audio'}:
        raise
    profiles = None


@unittest.skipIf(profiles is None, 'Requires the STT image dependencies')
class ProfileWindowTest(unittest.TestCase):
    def test_clips_interval_and_excludes_other_speakers(self):
        spans = profiles.clean_spans([(0, 9, 'A'), (1, 7, 'A'), (3, 5, 'B')], 2, 8)
        self.assertEqual(dict(spans), {'A': [(2, 3), (5, 8)]})

    def test_continues_after_three_unusable_windows(self):
        rate = profiles.RATE
        audio = np.repeat(np.arange(35, dtype=np.float32), rate)
        turns = [(0, 7, 'A'), (8, 14, 'A'), (15, 20, 'A'), (21, 25, 'A'), (26, 30, 'A')]

        def embed(samples):
            return None if samples[0] < 21 else np.array([samples[0]])

        with patch.object(profiles, 'embed', side_effect=embed) as mocked:
            self.assertEqual(profiles.embedding_windows(audio, turns), {'A': [[21.0], [26.0]]})
            self.assertEqual(mocked.call_count, 5)

    def test_prefers_distinct_spans_and_caps_lengths(self):
        rate = profiles.RATE
        audio = np.repeat(np.arange(31, dtype=np.float32), rate)
        turns = [(0, 23, 'A'), (25, 31, 'A')]
        with patch.object(profiles, 'embed', side_effect=lambda x: np.array([x[0]])) as mocked:
            result = profiles.embedding_windows(audio, turns)
            self.assertEqual(len(result['A']), 3)
            self.assertEqual(result['A'][1], [25.0])
            self.assertTrue(all(2 * rate <= len(c.args[0]) <= 8 * rate for c in mocked.call_args_list))
