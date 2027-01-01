import math
import unittest

from app.services import scam_detection as detector


class SimilarityTests(unittest.TestCase):
    def test_new_words_stay_local_to_each_call(self):
        before = detector._VOCAB.copy()
        detector.known_scam_similarity("arrest zzzsyntheticword")
        self.assertEqual(detector._VOCAB, before)

    def test_repeated_unknown_words_still_count_in_the_norm(self):
        score = detector.known_scam_similarity
        self.assertGreater(score("arrest"), 0)
        self.assertAlmostEqual(
            score("arrest zzzunseen zzzunseen"), score("arrest") / math.sqrt(5)
        )
        self.assertEqual(score("zzzunseen"), 0.0)
        self.assertEqual(score(""), 0.0)
