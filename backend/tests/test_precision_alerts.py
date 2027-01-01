import unittest

from app.services.model_lifecycle import ModelLifecycleService


class PrecisionAlertTests(unittest.TestCase):
    def evaluate(self, pairs):
        service = ModelLifecycleService(min_window_samples=2)
        model = dict(model_id="demo", version="v1", task="scam")
        for score, label in pairs:
            prediction = service.log_prediction(**model, score=score, reason_code="test")
            service.ingest_delayed_label(
                prediction_id=prediction["prediction_id"], verified_label=label
            )
        return service.evaluate_drift_and_quality(**model)

    def test_true_negatives_do_not_trigger_precision_degradation(self):
        report = self.evaluate([(0.1, 0), (0.2, 0)])
        self.assertEqual(report["status"], "evaluated")
        self.assertEqual(report["labeled_size"], 2)
        self.assertEqual(report["alerts"], [])

    def test_measured_zero_precision_still_triggers(self):
        report = self.evaluate([(0.5, 0), (0.6, 0)])
        alert, = report["alerts"]
        self.assertEqual(alert["metric"], "rolling_precision")
        self.assertEqual(alert["observed_value"], 0.0)

    def test_distribution_warning_is_independent(self):
        report = self.evaluate([(0.9, 1), (0.95, 1)])
        self.assertEqual([a["metric"] for a in report["alerts"]], ["prediction_mean_score"])
