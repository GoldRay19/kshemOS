import unittest
from unittest.mock import patch

from app.services import scam_detection as detector


class BenchmarkProvenanceTests(unittest.TestCase):
    def test_case_reports_the_model_that_handled_fallback(self):
        target = "v2.0-calibrated-ensemble"
        with patch.dict(detector._MODEL_CONFIG, fallback_enabled=True), patch.object(
            detector, "analyze_transcript_v2_calibrated", side_effect=RuntimeError("offline")
        ):
            report = detector.evaluate_benchmark(target)

        self.assertEqual(report["model_version"], target)
        self.assertTrue(report["cases"])
        for case in report["cases"]:
            self.assertEqual(case["model_version"], "v1.0-legacy-rules")

    def test_explicit_legacy_run(self):
        version = "v1.0-legacy-rules"
        report = detector.evaluate_benchmark(version)
        self.assertTrue(report["cases"])
        for case in report["cases"]:
            self.assertEqual(case["model_version"], version)
