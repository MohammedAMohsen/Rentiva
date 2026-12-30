"""Demo staff and customers. Staff receive their grants through an invitation."""

from django.db import transaction

from apps.accounts.access import MANAGER_GRANTS
from apps.accounts.staff_services import accept_invitation, invitation_reference, invite_staff
from apps.files.services import update_profile

from .demo import current_logins, demo_account, ensure_account, save_logins, saved_logins

# Name, first name, last name, grants. One account for each job in the team.
STAFF = (
    ("manager", "منى", "الخطيب", MANAGER_GRANTS),
    ("catalog", "يوسف", "عبدو", ("catalog.manage",)),
    ("operations", "طارق", "شاهين", ("operations", "operations.emergency_close")),
    ("support", "دانا", "رمضان", ("support",)),
    ("support-lead", "كريم", "البنا", ("support", "support.assign")),
    ("delivery", "هبة", "زيدان", ("notifications.review",)),
)
# Name, first name, last name, language, phone, organization.
CUSTOMERS = (
    ("customer", "Demo", "Customer", "ar", "+970599000001", ""),
    ("lian", "ليان", "حداد", "ar", "+970599000002", ""),
    ("samer", "سامر", "النجار", "ar", "+970599000003", "ورشة النجار للديكور"),
    ("rana", "رنا", "أبو شمالة", "ar", "+970599000004", "جمعية الزيتون للثقافة"),
    ("daniel", "Daniel", "Weber", "en", "+4915200000005", ""),
    ("nour", "نور", "عيسى", "ar", "+970599000006", ""),
    ("hadi", "هادي", "منصور", "ar", "+970599000007", ""),
    ("maryam", "مريم", "قاسم", "ar", "+970599000008", ""),
)


@transaction.atomic
def seed_people():
    rows = saved_logins()
    created = {}
    for name, first, last, grants in STAFF:
        is_new = demo_account(name) is None
        created |= ensure_account(name, rows, first_name=first, last_name=last)
        # Only once: the owner may take the grants away to see what happens.
        if is_new:
            join_team(demo_account("owner"), demo_account(name), grants)
    for name, first, last, *_ in CUSTOMERS:
        created |= ensure_account(name, rows, first_name=first, last_name=last)
    for name, _, _, language, phone, organization in CUSTOMERS:
        profile = demo_account(name).profile
        if not profile.phone:
            update_profile(
                profile,
                {
                    "phone": phone,
                    "organization_name": organization,
                    "preferred_language": language,
                },
            )
    # Last, for the reason explained in prepare_demo.
    save_logins({**current_logins(rows), **created})


def join_team(owner, user, grants):
    invitation = invite_staff(owner, user.email, list(grants))
    accept_invitation(user, invitation_reference(invitation))
