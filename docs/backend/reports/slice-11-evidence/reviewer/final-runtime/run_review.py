"""Independent slice-11 runtime plus real support-channel suppression/grouping."""

import json
import os
import sys
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
sys.path.insert(0, str(ROOT / 'backend/scripts'))
import verify_slice11 as verifier

original_postman = verifier.verify_postman


def support_worker_flow(port, owner, other, check, report):
    from datetime import timedelta

    from apps.accounts.models import StaffAccess, User
    from apps.notifications.content import resource_path
    from apps.notifications.local_provider import acceptance_count
    from apps.notifications.models import Delivery, DeliveryAttempt, Notification
    from apps.support.services import (
        acknowledge_messages,
        assign_conversation,
        create_conversation,
        send_message,
        update_preference,
    )
    from django.conf import settings
    from django.db import connection
    from django.utils import timezone
    from rest_framework_simplejwt.tokens import AccessToken

    report['reviewer_database'] = connection.settings_dict['NAME']
    agent = User.objects.get(username='fixture21')
    assigner = User.objects.get(username='fixture23')
    StaffAccess.objects.filter(user=agent).update(grants=['support'])
    StaffAccess.objects.filter(user=assigner).update(grants=['support.assign'])
    private = 'REVIEW-SUPPORT-PRIVATE-SENTINEL-20261116'
    update_preference(owner, True)

    def reply(label, count=1):
        conversation = create_conversation(owner)
        assign_conversation(assigner, conversation.pk, agent.pk)
        messages = [
            send_message(agent, conversation.pk, f'{label}-{i}', f'{private}-{i}')[0]
            for i in range(count)
        ]
        deliveries = list(
            Delivery.objects.filter(notification__event__occurrence_ref__in=[m.pk for m in messages])
            .select_related('notification__event').order_by('pk')
        )
        for message, delivery in zip(messages, deliveries, strict=True):
            check(f'reviewer support {label}: saved ordinary gap',
                  (delivery.due_at - message.created_at).total_seconds(), 900)
            check(f'reviewer support {label}: pending before eligibility', delivery.state, 'pending')
        return conversation, messages, deliveries

    def make_due(deliveries):
        Delivery.objects.filter(pk__in=[d.pk for d in deliveries]).update(
            due_at=timezone.now() - timedelta(seconds=1)
        )
        verifier.scanner(report)

    _, _, opted_out = reply('preference')
    update_preference(owner, False)
    make_due(opted_out)
    verifier.wait_until(lambda: verifier.state(opted_out[0].pk) == 'suppressed')
    check('reviewer support current opt-out suppresses worker delivery', opted_out[0].history.count(), 0)
    update_preference(owner, True)

    conversation, messages, displayed = reply('display')
    acknowledge_messages(owner, conversation.pk, [message.pk for message in messages])
    check('reviewer support actual display does not mark the site notice read',
          Notification.objects.get(pk=displayed[0].notification_id).read_at, None)
    make_due(displayed)
    verifier.wait_until(lambda: verifier.state(displayed[0].pk) == 'suppressed')
    check('reviewer support displayed reply starts no channel attempt', displayed[0].history.count(), 0)

    conversation, _, grouped = reply('grouped', count=2)
    make_due(grouped)
    identifiers = [d.pk for d in grouped]
    verifier.wait_until(lambda: set(Delivery.objects.filter(pk__in=identifiers).values_list('state', flat=True)) == {'accepted', 'grouped'})
    accepted = Delivery.objects.select_related('notification__event').get(pk__in=identifiers, state='accepted')
    folded = Delivery.objects.get(pk__in=identifiers, state='grouped')
    check('reviewer support grouped replies have one accepted provider record',
          sum(acceptance_count(d.logical_key) for d in grouped), 1)
    check('reviewer support grouped replies have one channel attempt',
          DeliveryAttempt.objects.filter(delivery_id__in=identifiers).count(), 1)
    check('reviewer support grouping retains two independent site notices',
          Notification.objects.filter(event__resource_ref=conversation.pk).count(), 2)
    check('reviewer support grouped pointer refers to the accepted logical send',
          folded.grouped_into_id, accepted.pk)
    owner_client = verifier.Client(f'http://127.0.0.1:{port}', str(AccessToken.for_user(owner)))
    other_client = verifier.Client(owner_client.base_url, str(AccessToken.for_user(other)))
    path = resource_path(accepted.notification.event)
    check('reviewer support email target is owner-readable over real HTTP', owner_client.request('GET', path)[0], 200)
    check('reviewer support email target rejects another customer', other_client.request('GET', path)[0], 404)

    sent = []
    for path in (Path(settings.NOTIFICATION_FAKE_ROOT) / 'mailbox').iterdir():
        message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        if str(message.get('Message-ID', '')).strip() == f'<{accepted.logical_key}@notifications.rentiva.invalid>':
            sent.append(message)
    check('reviewer support accepted logical send has one private mailbox message', len(sent), 1)
    texts = [part.get_content() for part in sent[0].walk() if part.get_content_type() in ('text/plain', 'text/html')]
    check('reviewer support mailbox has text and HTML alternatives', len(texts), 2)
    check('reviewer support private text is absent after MIME decoding', any(private in text for text in texts), False)
    report['reviewer_support_clock_staging'] = (
        'Asserted original 900-second ordinary-email gaps; staged due_at only in the disposable fixture. '
        'A real scanner and worker processed opt-out, actual-display suppression and two-reply grouping.'
    )


def postman_and_support(port, owner, other, reviewer, staff, check, report):
    original_postman(port, owner, other, reviewer, staff, check, report)
    before = len(report['checks'])
    try:
        support_worker_flow(port, owner, other, check, report)
    finally:
        report['reviewer_support_checks'] = len(report['checks']) - before


if __name__ == '__main__':
    output = Path(sys.argv[1]).resolve()
    verifier.verify_postman = postman_and_support
    with TemporaryDirectory(prefix='rentiva-review11-provider-') as provider:
        os.environ.update(
            ISOLATED_NOTIFICATIONS='true', ISOLATED_TOPUPS='true', ISOLATED_SUPPORT='true',
            NOTIFICATION_FAKE_ROOT=provider, SLICE11_EVIDENCE_DIR=str(output.parent),
        )
        verifier.run(output, functional_only=False, catalog_scenario=verifier.scenario, scenario_name='slice11')
    report = json.loads(output.read_text())
    report['base_verifier_checks'] = len(report['checks']) - report['reviewer_support_checks']
    output.write_text(json.dumps(report, indent=2) + '\n')
