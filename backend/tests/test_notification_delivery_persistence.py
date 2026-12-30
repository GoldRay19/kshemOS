"""Durability and lease-claiming tests for NotificationDeliveryService."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import update

from app.services.notification_delivery import (
    DEFAULT_DELIVERY_PAGE_SIZE,
    MAX_DELIVERY_PAGE_SIZE,
    NotificationDeliveryService,
)
from app.services.notification_delivery_models import NotificationDeliveryRow


def test_notification_persistence_and_lease_claiming(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'notif.db'}"
    s1 = NotificationDeliveryService(database_url=db_url)
    d1 = s1.record_delivery(
        tenant_id="t1",
        event_ref="INC-99",
        recipient_id="u-1",
        channel="email",
        status="queued",
        provider_code="",
        idempotency_key="idem-persist",
    )

    # Restart simulation: idempotency key survives.
    s2 = NotificationDeliveryService(database_url=db_url)
    d2 = s2.record_delivery(
        tenant_id="t1",
        event_ref="INC-99",
        recipient_id="u-1",
        channel="email",
        status="queued",
        provider_code="",
        idempotency_key="idem-persist",
    )
    assert d1["delivery_id"] == d2["delivery_id"]

    t0 = datetime.now(timezone.utc)
    assert s2.claim_due_delivery(delivery_id=d1["delivery_id"], worker_id="w1", lease_seconds=10, now=t0) is True
    assert s2.claim_due_delivery(delivery_id=d1["delivery_id"], worker_id="w2", lease_seconds=10, now=t0 + timedelta(seconds=5)) is False
    # After lease expires, w2 recovers cleanly.
    assert s2.claim_due_delivery(delivery_id=d1["delivery_id"], worker_id="w2", lease_seconds=10, now=t0 + timedelta(seconds=15)) is True


def test_processing_delivery_with_missing_lease_can_be_reclaimed(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'missing-lease.db'}"
    svc = NotificationDeliveryService(database_url=db_url)

    delivery = svc.record_delivery(
        tenant_id="tenant-a",
        event_ref="INC-100",
        recipient_id="user-1",
        channel="email",
        status="queued",
        provider_code="",
        idempotency_key="missing-lease-test",
    )

    now = datetime.now(timezone.utc)

    assert svc.claim_due_delivery(
        delivery_id=delivery["delivery_id"],
        worker_id="worker-1",
        lease_seconds=30,
        now=now,
    ) is True

    # Simulate legacy or incomplete processing data with no lease expiry.
    with svc._open_session() as session:
        session.execute(
            update(NotificationDeliveryRow)
            .where(NotificationDeliveryRow.delivery_id == delivery["delivery_id"])
            .values(lease_expires_at=None)
        )
        session.commit()

    # A second worker should be able to recover the missing lease.
    assert svc.claim_due_delivery(
        delivery_id=delivery["delivery_id"],
        worker_id="worker-2",
        lease_seconds=30,
        now=now + timedelta(seconds=1),
    ) is True

    with svc._open_session() as session:
        row = session.get(NotificationDeliveryRow, delivery["delivery_id"])
        assert row.status == "processing"
        assert row.lease_owner == "worker-2"
        assert row.lease_expires_at is not None


def test_delivery_history_cursor_pages_are_stable_and_bounded(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'delivery-pages.db'}"
    svc = NotificationDeliveryService(database_url=db_url)
    records = [
        svc.record_delivery(
            tenant_id="tenant-a",
            event_ref=f"INC-{index}",
            recipient_id="user-a",
            channel="email",
            status="queued",
            provider_code="",
            idempotency_key=f"page-{index}",
        )
        for index in range(4)
    ]
    tied_timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with svc._open_session() as session:
        session.execute(
            update(NotificationDeliveryRow)
            .where(NotificationDeliveryRow.tenant_id == "tenant-a")
            .values(created_at=tied_timestamp)
        )
        session.commit()

    expected_ids = sorted(
        (record["delivery_id"] for record in records),
        reverse=True,
    )
    first_page = svc.list_for_recipient(
        tenant_id="tenant-a",
        recipient_id="user-a",
        page_size=2,
    )
    assert [item["delivery_id"] for item in first_page["deliveries"]] == expected_ids[:2]
    assert first_page["page_size"] == 2
    assert first_page["next_cursor"] is not None

    final_page = svc.list_for_recipient(
        tenant_id="tenant-a",
        recipient_id="user-a",
        page_size=2,
        cursor=first_page["next_cursor"],
    )
    assert [item["delivery_id"] for item in final_page["deliveries"]] == expected_ids[2:]
    assert final_page["next_cursor"] is None

    empty_page = svc.list_for_recipient(
        tenant_id="tenant-a",
        recipient_id="no-deliveries",
    )
    assert empty_page["deliveries"] == []
    assert empty_page["next_cursor"] is None
    assert empty_page["page_size"] == DEFAULT_DELIVERY_PAGE_SIZE

    maximum_page = svc.list_for_tenant(
        tenant_id="tenant-a",
        page_size=MAX_DELIVERY_PAGE_SIZE,
    )
    assert maximum_page["page_size"] == MAX_DELIVERY_PAGE_SIZE
    with pytest.raises(ValueError, match="page_size"):
        svc.list_for_tenant(
            tenant_id="tenant-a",
            page_size=MAX_DELIVERY_PAGE_SIZE + 1,
        )
    with pytest.raises(ValueError, match="page_size"):
        svc.list_for_tenant(tenant_id="tenant-a", page_size=0)
    with pytest.raises(ValueError, match="Invalid delivery cursor"):
        svc.list_for_tenant(tenant_id="tenant-a", cursor="not-a-cursor")


def test_delivery_cursor_is_bound_to_tenant_and_recipient(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'delivery-cursor-scope.db'}"
    svc = NotificationDeliveryService(database_url=db_url)
    for index in range(2):
        svc.record_delivery(
            tenant_id="tenant-a",
            event_ref=f"INC-{index}",
            recipient_id="user-a",
            channel="email",
            status="queued",
            provider_code="",
            idempotency_key=f"scoped-page-{index}",
        )

    recipient_page = svc.list_for_recipient(
        tenant_id="tenant-a",
        recipient_id="user-a",
        page_size=1,
    )
    cursor = recipient_page["next_cursor"]
    assert cursor is not None

    with pytest.raises(ValueError, match="requested scope"):
        svc.list_for_recipient(
            tenant_id="tenant-a",
            recipient_id="user-b",
            page_size=1,
            cursor=cursor,
        )
    with pytest.raises(ValueError, match="requested scope"):
        svc.list_for_recipient(
            tenant_id="tenant-b",
            recipient_id="user-a",
            page_size=1,
            cursor=cursor,
        )

    tenant_page = svc.list_for_tenant(tenant_id="tenant-a", page_size=1)
    assert tenant_page["next_cursor"] is not None
    with pytest.raises(ValueError, match="requested scope"):
        svc.list_for_tenant(
            tenant_id="tenant-b",
            page_size=1,
            cursor=tenant_page["next_cursor"],
        )
