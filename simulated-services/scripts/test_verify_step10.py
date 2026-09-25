"""Checks that the live verifier cannot silently accept stale or duplicate evidence."""
import unittest
from unittest.mock import patch
import urllib.error

from verify_step10 import correlated_event, poll, unique_active


class VerifierTests(unittest.TestCase):
    def test_old_event_cannot_satisfy_current_request(self):
        rows = [{"operation": "EVENT_RECEIVED", "eventType": "PaymentFailed",
                 "eventId": "old", "correlationId": "previous-run"}]
        self.assertFalse(correlated_event(rows, "PaymentFailed", "current-run"))
        rows.append({**rows[0], "eventId": "new", "correlationId": "current-run"})
        self.assertTrue(correlated_event(rows, "PaymentFailed", "current-run"))

    def test_missing_event_id_is_not_delivery_proof(self):
        self.assertFalse(correlated_event([{"operation": "EVENT_RECEIVED", "eventType": "PaymentFailed",
                                           "correlationId": "current"}], "PaymentFailed", "current"))

    def test_duplicate_active_key_rejected_even_with_distinct_ids(self):
        row = {"incidentType": "PAYMENT_FAILURE", "affectedService": "payment-service", "status": "OPEN"}
        self.assertFalse(unique_active([{**row, "incidentId": "a"}, {**row, "incidentId": "b"}]))

    def test_resolved_history_and_different_dependencies_are_not_duplicates(self):
        row = {"incidentType": "DOWNSTREAM_FAILURE", "affectedService": "order-service", "status": "OPEN"}
        self.assertTrue(unique_active([{**row, "downstreamService": "payment-service"},
                                       {**row, "downstreamService": "inventory-service"},
                                       {**row, "downstreamService": "payment-service", "status": "RESOLVED"}]))

    def test_poll_retries_transport_error(self):
        with patch("verify_step10.time.sleep"), patch("verify_step10.time.monotonic", side_effect=[0, 0, 0, 1]):
            with patch("builtins.input", side_effect=[urllib.error.URLError("down"), {"status": "UP"}]) as probe:
                self.assertEqual(poll(probe, "health", timeout=5), {"status": "UP"})

    def test_poll_does_not_hide_assertions(self):
        def invalid():
            raise AssertionError("wrong JSON contract")
        with self.assertRaisesRegex(AssertionError, "wrong JSON contract"):
            poll(invalid, "contract")

    def test_poll_timeout_is_bounded_and_named(self):
        with patch("verify_step10.time.monotonic", side_effect=[0, 6]):
            with self.assertRaisesRegex(AssertionError, "payment detection"):
                poll(lambda: False, "payment detection", timeout=5)


if __name__ == "__main__":
    unittest.main()
