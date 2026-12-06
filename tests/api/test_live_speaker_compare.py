from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from live_speaker_compare import compare


class SpeakerComparisonTest(unittest.TestCase):
    def test_label_order_and_split(self):
        report = compare([(0, 4, 'A'), (4, 8, 'B')],
                         [(0, 3, '2'), (3, 4, '3'), (4, 8, '1')], 8)
        self.assertEqual(report['label_mapping_live_to_offline'], {'1': 'B', '2': 'A'})
        self.assertEqual(report['agreement_percent_of_comparable'], 87.5)

    def test_overlaps_and_missing_segments(self):
        report = compare([(0, 8, 'A'), (1, 2, 'B')],
                         [(0, 4, '1'), (2, 3, '2'), (4, 6, None)], 7)
        self.assertEqual(report['duration_s'], {'offline_single_speaker': 6,
                                               'offline_multiple_speakers': 1,
                                               'no_live_segment': 1,
                                               'live_unassigned_or_ambiguous': 3})
        self.assertEqual(report['comparable_s'], 2)

    def test_empty_comparison(self):
        self.assertIsNone(compare([(0, 3, 'A')], [], 3)['agreement_percent_of_comparable'])


if __name__ == '__main__':
    unittest.main()
