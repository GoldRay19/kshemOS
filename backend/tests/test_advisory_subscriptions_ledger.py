"""Tests for durable advisory subscriptions, opt-out & automated bounce suppression."""

from app.services.advisory_subscriptions_ledger import AdvisorySubscriptionsLedger


def test_subscription_idempotency_suppression_and_restart(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'adv_sub.db'}"
    l1 = AdvisorySubscriptionsLedger(database_url=db_url, bounce_threshold=2)
    s1 = l1.subscribe(tenant_id="t1", subscriber_id="u1", topic="upi_alerts", channel="sms")
    s2 = l1.subscribe(tenant_id="t1", subscriber_id="u1", topic="upi_alerts", channel="email")
    assert s1["subscription_id"] == s2["subscription_id"]
    assert len(l1.list_deliverable(tenant_id="t1", topic="upi_alerts")) == 1

    # Two bounces trigger durable suppression.
    l1.record_bounce(subscription_id=s1["subscription_id"])
    b2 = l1.record_bounce(subscription_id=s1["subscription_id"])
    assert b2["suppressed"] is True

    l2 = AdvisorySubscriptionsLedger(database_url=db_url, bounce_threshold=2)
    assert l2.list_deliverable(tenant_id="t1", topic="upi_alerts") == []
    assert l2.unsubscribe(tenant_id="t1", subscriber_id="u1", topic="upi_alerts")["active"] is False
