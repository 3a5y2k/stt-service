from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scoring import distance, summarize, words


class BenchmarkTest(unittest.TestCase):
    def test_normalization_and_edits(self):
        self.assertEqual(words('Übung, Straße! 12'), ['übung', 'straße', '12'])
        self.assertEqual(distance(words('ein kurzer test'), words('ein guter test heute')), 2)
        self.assertEqual(distance(words('ein kurzer test'), []), 3)

    def test_wer_is_weighted_by_reference_words(self):
        scores = summarize([{'suite': 'de', 'errors': 2, 'words': 2, 'audio_s': 3, 'wall_s': 1},
                            {'suite': 'de', 'errors': 1, 'words': 8, 'audio_s': 7, 'wall_s': 1}])
        self.assertEqual(scores['de'], {'clips': 2, 'wer': .3, 'rtf': .2})
