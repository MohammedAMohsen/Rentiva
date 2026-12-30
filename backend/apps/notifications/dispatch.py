import logging
from datetime import timedelta
from uuid import uuid4

from celery import current_app
from django.conf import settings
from django.db import DatabaseError, transaction
from django.db.models import F, Q
from django.utils import timezone
from kombu.exceptions import OperationalError

from .channels import ChannelResult, match_attempt, send_message
from .content import message_digest, render_message
from .eligibility import eligible, lock_context, split_outdated_digest
from .grouping import group_events, group_support_replies, release_group
from .kinds import STAFF_DIGEST, mailed_kinds, reminders_enabled
from .models import Delivery, DeliveryAttempt, DeliveryReconciliation

logger = logging.getLogger(__name__)
RETRY_GAPS = (60, 300, 900, 3600, 21600)
ROUND_ATTEMPTS = len(RETRY_GAPS) + 1
PREPARATION_GAP = timedelta(minutes=15)
PREPARATION_LIMIT = timedelta(days=1)


def every_kind_enabled():
    # Demo mail goes to files. A real SMTP run keeps to the kinds a server may
    # send, and the rest wait instead of failing in the closed channel.
    return settings.DEMO_MODE and not settings.DEMO_SMTP


def dispatchable_deliveries():
    if every_kind_enabled():
        return Delivery.objects.all()
    scope = Q(notification__event__kind__startswith="security.")
    scope |= Q(notification__event__kind__in=mailed_kinds(), switched_on=True)
    return Delivery.objects.filter(scope)


def enabled(identifier):
    if every_kind_enabled():
        return True
    return dispatchable_deliveries().filter(pk=identifier).exists()


def delivery_row(identifier):
    return Delivery.objects.select_related(
        "notification__event", "notification__recipient__profile"
    ).get(pk=identifier)


def prepare_message(delivery, now):
    try:
        return render_message(delivery)
    except DatabaseError:
        raise
    except Exception as error:
        # The error text can quote private values, so log its type only.
        logger.error("Delivery %s was not prepared: %s.", delivery.pk, type(error).__name__)
    if now - delivery.due_at >= PREPARATION_LIMIT:
        delivery.state = "needs_review"
    else:
        # A faulty release can be fixed within a day without losing account mail.
        delivery.state, delivery.available_at = "pending", now + PREPARATION_GAP
    delivery.outcome, delivery.lease_until = "not_prepared", None
    delivery.save(update_fields=["state", "available_at", "outcome", "lease_until"])


def suppress(delivery):
    """Stop a message nobody needs. Work that joined a digest still gets its own turn."""
    delivery.state, delivery.outcome = "suppressed", "ineligible"
    delivery.lease_until = None
    delivery.save(update_fields=["state", "outcome", "lease_until"])
    if delivery.notification.event.kind in STAFF_DIGEST:
        release_group(delivery)


@transaction.atomic
def begin_send(identifier, token=None):
    delivery = delivery_row(identifier)
    lock_context(delivery)
    Delivery.objects.select_for_update().get(pk=identifier)
    delivery = delivery_row(identifier)
    now = timezone.now()
    if delivery.state == "queued":
        if str(delivery.queue_token) != str(token) or delivery.lease_until <= now:
            return
    elif delivery.state != "pending" or token is not None:
        return
    if delivery.due_at > now or (delivery.available_at and delivery.available_at > now):
        return
    split_outdated_digest(delivery)
    if not eligible(delivery, now=now):
        suppress(delivery)
        return
    group_events(delivery, now)
    prepared = prepare_message(delivery, now)
    if prepared is None:
        return
    message, language = prepared
    digest = message_digest(message)
    if delivery.payload_digest and delivery.payload_digest != digest:
        delivery.state, delivery.outcome = "needs_review", "immutable_message_changed"
        delivery.save(update_fields=["state", "outcome"])
        return
    if delivery.attempts >= delivery.attempt_limit:
        delivery.state, delivery.outcome = "needs_review", "attempts_exhausted"
        delivery.save(update_fields=["state", "outcome"])
        return
    group_support_replies(delivery, now)
    delivery.payload_digest, delivery.language = digest, language
    delivery.attempts += 1
    delivery.state, delivery.outcome = "sending", "started"
    delivery.lease_until = now + timedelta(seconds=60)
    delivery.save(
        update_fields=["payload_digest", "language", "attempts", "state", "outcome", "lease_until"]
    )
    attempt = DeliveryAttempt.objects.create(
        delivery=delivery,
        number=delivery.attempts,
        started_at=now,
        lease_until=delivery.lease_until,
    )
    return delivery, attempt, message


def apply_result(delivery, attempt, result, now):
    if attempt.outcome not in ("started", "unknown"):
        return
    attempt.outcome = result.outcome
    attempt.provider_ref = result.reference
    attempt.resolved_at = now if result.outcome != "unknown" else None
    attempt.save(update_fields=["outcome", "provider_ref", "resolved_at"])
    delivery.lease_until = None
    delivery.outcome = result.outcome
    if result.outcome == "accepted":
        delivery.state, delivery.accepted_at = "accepted", now
        if delivery.notification.event.kind == "security.account_closed":
            from .security import forget_closed_address

            forget_closed_address(delivery.notification.event.resource_ref)
    elif result.outcome == "temporary" and delivery.attempts < delivery.attempt_limit:
        delivery.state = "pending"
        tried = delivery.attempts - (delivery.attempt_limit - ROUND_ATTEMPTS)
        delivery.available_at = now + timedelta(seconds=RETRY_GAPS[tried - 1])
    elif result.outcome == "unknown":
        delivery.state = "unknown"
    else:
        delivery.state = "needs_review"
    delivery.save(update_fields=["state", "outcome", "lease_until", "available_at", "accepted_at"])


@transaction.atomic
def finish_send(identifier, attempt_id, result):
    delivery = Delivery.objects.select_for_update().get(pk=identifier)
    attempt = DeliveryAttempt.objects.select_for_update().get(pk=attempt_id, delivery=delivery)
    # A late worker may resolve its own unknown attempt, never a newer attempt.
    if delivery.attempts != attempt.number:
        return
    apply_result(delivery, attempt, result, timezone.now())


def dispatch_delivery(identifier, token=None):
    if not enabled(identifier):
        return
    work = begin_send(identifier, token)
    if not work:
        return
    delivery, attempt, message = work
    try:
        result = send_message(delivery, attempt, message)
    except Exception:
        # Arbitrary I/O exceptions do not establish non-acceptance. Never log the message.
        result = ChannelResult("unknown")
        logger.warning("Delivery attempt %s has an unknown channel result.", attempt.pk)
    finish_send(identifier, attempt.pk, result)


def reconcile_delivery(identifier):
    if not enabled(identifier):
        return
    delivery = delivery_row(identifier)
    attempt = delivery.history.filter(outcome="unknown").last()
    if not attempt or delivery.state not in ("unknown", "needs_review"):
        return
    try:
        result = match_attempt(delivery, attempt)
    except Exception:
        result = ChannelResult("unknown")
    with transaction.atomic():
        lock_context(delivery_row(identifier))
        delivery = Delivery.objects.select_for_update().get(pk=identifier)
        attempt = DeliveryAttempt.objects.select_for_update().get(pk=attempt.pk)
        if attempt.outcome != "unknown" or delivery.attempts != attempt.number:
            return
        # SMTP never answers about the past. Record that once, not every minute.
        if result.outcome != "unknown" or not attempt.matches.filter(source="provider").exists():
            DeliveryReconciliation.objects.create(
                attempt=attempt,
                source="provider",
                outcome=result.outcome,
                evidence=result.reference,
            )
        delivery.reconciled_at = timezone.now()
        delivery.save(update_fields=["reconciled_at"])
        apply_result(delivery, attempt, result, timezone.now())
        if result.outcome in ("temporary", "permanent") and not eligible(delivery_row(identifier)):
            suppress(delivery)
        if result.outcome == "unknown":
            delivery.state = "needs_review"
            delivery.save(update_fields=["state"])


@transaction.atomic
def claim_queue(identifier):
    delivery = Delivery.objects.select_for_update(skip_locked=True).filter(pk=identifier).first()
    now = timezone.now()
    if (
        not delivery
        or delivery.due_at > now
        or (delivery.available_at and delivery.available_at > now)
    ):
        return
    if delivery.state == "queued" and delivery.lease_until <= now:
        delivery.state = "pending"
    if delivery.state != "pending":
        return
    delivery.state, delivery.queue_token = "queued", uuid4()
    delivery.lease_until = now + timedelta(seconds=120)
    delivery.save(update_fields=["state", "queue_token", "lease_until"])
    return str(delivery.queue_token)


def wake_delivery(identifier):
    if not enabled(identifier):
        return False
    token = claim_queue(identifier)
    if token is None:
        return False
    try:
        publish_delivery(identifier, token)
    except (OperationalError, OSError):
        Delivery.objects.filter(pk=identifier, state="queued", queue_token=token).update(
            state="pending",
            queue_token=None,
            lease_until=None,
        )
        logger.warning("Delivery %s remains pending after broker failure.", identifier)
        return False
    return True


def publish_delivery(identifier, token):
    from .tasks import deliver

    # A broker outage must not hold a committed domain response through publish retries.
    with current_app.connection_for_write(
        connect_timeout=1,
        transport_options={"socket_connect_timeout": 1, "socket_timeout": 1},
    ) as broker:
        deliver.apply_async(args=[identifier, token], connection=broker, retry=False)


def publish_reconciliation(identifier):
    from .tasks import reconcile

    with current_app.connection_for_write(
        connect_timeout=1,
        transport_options={"socket_connect_timeout": 1, "socket_timeout": 1},
    ) as broker:
        reconcile.apply_async(args=[identifier], connection=broker, retry=False)


@transaction.atomic
def expire_attempt(identifier, now):
    delivery = (
        Delivery.objects.select_for_update(skip_locked=True)
        .filter(
            pk=identifier,
            state="sending",
            lease_until__lte=now,
        )
        .first()
    )
    if not delivery:
        return
    attempt = delivery.history.select_for_update().get(number=delivery.attempts)
    apply_result(delivery, attempt, ChannelResult("unknown"), now)


def scan_deliveries():
    from .reminders import emit_due_reminders
    from .staff import scan_failed_mail

    if reminders_enabled():
        emit_due_reminders()
    try:
        scan_failed_mail()
    except Exception:
        # An alert about mail must never stop the mail.
        logger.exception("Failed mail was not announced.")
    scope = dispatchable_deliveries()
    now = timezone.now()
    expired = list(
        scope.filter(state="sending", lease_until__lte=now)
        .order_by("lease_until", "pk")
        .values_list("pk", flat=True)[:100]
    )
    for identifier in expired:
        expire_attempt(identifier, now)
    candidates = list(
        scope.filter(
            Q(state="pending") | Q(state="queued", lease_until__lte=now),
            due_at__lte=now,
        )
        .filter(Q(available_at__isnull=True) | Q(available_at__lte=now))
        .order_by("due_at", "pk")
        .values_list("pk", flat=True)[:100]
    )
    published = 0
    for identifier in candidates:
        if wake_delivery(identifier):
            published += 1
    unknown = list(
        scope.filter(
            state__in=["unknown", "needs_review"],
            outcome="unknown",
        )
        .filter(Q(reconciled_at__isnull=True) | Q(reconciled_at__lte=now - timedelta(seconds=60)))
        .order_by(F("reconciled_at").asc(nulls_first=True), "pk")
        .values_list("pk", flat=True)[:100]
    )
    reconciliation_published = 0
    for identifier in unknown:
        try:
            publish_reconciliation(identifier)
            reconciliation_published += 1
        except (OperationalError, OSError):
            logger.warning("Delivery %s awaits reconciliation after broker failure.", identifier)
    return {"published": published, "reconciliation_published": reconciliation_published}
