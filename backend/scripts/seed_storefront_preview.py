"""Seed the persistent, loopback-only storefront review database."""

import os
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe

from django.conf import settings
from django.contrib.auth.models import Permission
from django.db import connection, transaction
from django.utils.timezone import now

from apps.accounts.models import StaffAccess, User
from apps.accounts.operating import current_operating_version, publish_operating_version
from apps.catalog.models import Brand, Category, EquipmentModel, ModelImage, Package, Sector
from apps.catalog.validation import search_key
from apps.files.models import FileObject
from apps.rentals.management.commands.publish_demo_calendar import DEMO_CALENDAR, DEMO_CURRENCY
from apps.rentals.models import Unit


def labels(ar, en):
    return {"ar": ar, "en": en}


def require_isolated_preview():
    root = settings.BASE_DIR / ".storefront-preview"
    db = connection.settings_dict
    accounts = db["NAME"] == "rentiva_accounts_preview"
    finance = db["NAME"] == "rentiva_finance_preview"
    suffix = "accounts" if accounts else "finance" if finance else ""
    lab = root / suffix
    if (
        not settings.TESTING
        or not settings.DEBUG
        or db["NAME"] not in {
            "rentiva_storefront_preview", "rentiva_accounts_preview", "rentiva_finance_preview",
        }
        or Path(db["HOST"]) != lab
        or Path(settings.PRIVATE_MEDIA_ROOT) != lab / "private"
    ):
        raise RuntimeError("Run this seed only through scripts/preview_storefront.sh.")
    return lab, accounts


def preview_admin(root, accounts):
    email = "rentiva-preview-admin@example.invalid"
    address = "127.0.0.2:8032" if accounts else "127.0.0.1:8031"
    if root.name == "finance":
        address = "127.0.0.1:8033"
    credentials = root / "admin-login.txt"
    if not credentials.exists():
        password = token_urlsafe(32)
        descriptor = os.open(
            credentials, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(descriptor, "w") as stream:
            stream.write(
                f"URL: http://{address}/admin/\nEmail: {email}\nPassword: {password}\n"
            )
    admin = User.objects.filter(email=email).first()
    if admin is None:
        password = credentials.read_text().split("Password: ", 1)[1].strip()
        admin = User.objects.create_user(
            email=email,
            username="preview-admin",
            password=password,
            first_name="Rentiva",
            last_name="Preview",
            is_staff=True,
        )
        StaffAccess.objects.update_or_create(user=admin, defaults={"grants": ["catalog.manage"]})
        admin.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="catalog", codename__startswith="view_"
            )
        )


def preview_customer(root):
    email = "rentiva-preview-customer@example.invalid"
    credentials = root / "customer-login.txt"
    if not credentials.exists():
        descriptor = os.open(
            credentials, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(descriptor, "w") as stream:
            stream.write(f"Email: {email}\nPassword: {token_urlsafe(24)}\n")
    if not User.objects.filter(email=email).exists():
        password = credentials.read_text().split("Password: ", 1)[1].strip()
        User.objects.create_user(
            email=email, username="preview-customer", password=password,
            first_name="ريم", last_name="نصار",
        )


def preview_owner(root):
    email = "rentiva-preview-owner@example.invalid"
    credentials = root / "owner-login.txt"
    if User.objects.filter(email=email).exists():
        return

    if not credentials.exists():
        descriptor = os.open(
            credentials, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(descriptor, "w") as stream:
            stream.write(
                f"URL: http://127.0.0.2:8032/admin/\n"
                f"Email: {email}\nPassword: {token_urlsafe(32)}\n"
            )
    with os.fdopen(os.open(credentials, os.O_RDONLY | os.O_NOFOLLOW)) as stream:
        password = stream.read().split("Password: ", 1)[1].strip()
    User.objects.create_superuser(
        email=email, username="preview-owner", password=password,
        first_name="Rentiva", last_name="Owner",
    )


def seed_operating_version():
    if current_operating_version() is not None:
        return
    actor = User.objects.create_user(
        email="rentiva-fixtures@example.invalid",
        username="preview-fixtures",
        first_name="Rentiva",
        last_name="Fixtures",
    )
    StaffAccess.objects.update_or_create(user=actor, defaults={"grants": ["settings.manage"]})
    publish_operating_version(
        actor,
        {
            "calendar": {**DEMO_CALENDAR, "holidays": []},
            "currency": DEMO_CURRENCY,
            "pickup_address": "Rentiva Test Studio, 12 Sample Street",
            "pickup_directions": "Sample entrance for preview only.",
            "contact_email": "pickup@example.invalid",
            "public_pages": [
                {
                    "slug": "privacy",
                    "title": labels("الخصوصية", "Privacy"),
                    "body": labels("صفحة اختبار للمعاينة المحلية.", "Sample privacy notice."),
                    "published": True,
                },
            ],
        },
        terms=labels("شروط اختبار للمعاينة المحلية.", "Sample rental terms for the local review."),
    )


def link_image(model, actor, name):
    data = (
        settings.BASE_DIR.parent / "frontend" / "prototype" / "imagery" / f"{name}.webp"
    ).read_bytes()
    key = f"storefront/{model.slug}.webp"
    target = Path(settings.PRIVATE_MEDIA_ROOT) / key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    file = FileObject.objects.create(
        owner=actor,
        purpose=FileObject.Purpose.CATALOG_IMAGE,
        state=FileObject.State.READY,
        storage_key=key,
        source_key=f"{key}.source",
        verified_type="image/webp",
        bytes=len(data),
        checksum=sha256(data).hexdigest(),
        expires_at=now() + timedelta(days=365),
    )
    ModelImage.objects.create(model=model, file=file, position=1, labels=model.names)


def seed_catalog(actor):
    if EquipmentModel.objects.exists():
        return
    sectors = {}
    for slug, title in {
        "photo": labels("التصوير والإنتاج", "Photo & video"),
        "tools": labels("الأعمال والصيانة", "Tools & DIY"),
        "events": labels("الصوت والفعاليات", "Sound & events"),
        "outdoors": labels("الرحلات والتخييم", "Outdoor gear"),
    }.items():
        sectors[slug] = Sector.objects.create(slug=slug, labels=title, published=True)

    brand = Brand.objects.create(
        slug="preview-gear",
        labels=labels("معدات المعاينة", "Preview gear"),
        label_key="preview gear",
    )
    # Slug, sector, category, bilingual names, daily minor rate, deposit, image, stock.
    samples = [
        (
            "frame-c4",
            "photo",
            "cameras",
            "كاميرا سينمائية",
            "Cinema camera",
            4200,
            18000,
            "camera",
            2,
        ),
        ("beam-l60", "photo", "lighting", "لوحة إضاءة", "LED panel", 1800, 7000, "light", 2),
        ("forge-18", "tools", "drills", "مثقاب لاسلكي", "Cordless drill", 1200, 4500, "drill", 2),
        ("cutline-165", "tools", "saws", "منشار دائري", "Circular saw", 1700, 6500, "saw", 1),
        (
            "field-pa10",
            "events",
            "speakers",
            "سماعة فعاليات",
            "PA speaker",
            2400,
            8500,
            "speaker",
            1,
        ),
        ("ridge-2", "outdoors", "tents", "خيمة لشخصين", "Two-person tent", 1500, 5500, "tent", 2),
        (
            "zz-preview-unavailable",
            "photo",
            "cameras",
            "كاميرا إضافية",
            "Spare camera",
            None,
            0,
            None,
            0,
        ),
    ]
    category_titles = {
        "cameras": labels("كاميرات", "Cameras"),
        "lighting": labels("إضاءة", "Lighting"),
        "drills": labels("مثاقب", "Drills"),
        "saws": labels("مناشير", "Saws"),
        "speakers": labels("سماعات", "Speakers"),
        "tents": labels("خيام", "Tents"),
    }
    equipment = {}
    for slug, sector, category, ar, en, daily, deposit, image, units in samples:
        category_title = category_titles[category]
        category, _ = Category.objects.get_or_create(
            sector=sectors[sector],
            slug=category,
            defaults={
                "labels": category_title,
                "label_key": search_key(" ".join(category_title.values())),
            },
        )
        model = EquipmentModel.objects.create(
            slug=slug,
            category=category,
            brand=brand,
            sku=slug.upper(),
            sku_key=search_key(slug),
            names=labels(ar, en),
            name_ar_key=search_key(ar),
            name_en_key=search_key(en),
            status="published",
            description=labels("معدّة للمعاينة المحلية.", "Local review equipment."),
            guide=labels("تحقق من الملحقات عند الاستلام.", "Check the accessories at pickup."),
        )
        if daily is not None:
            model.prices.create(version=1, daily_minor=daily, deposit_minor=deposit)
        if image:
            link_image(model, actor, image)
        for index in range(units):
            Unit.objects.create(model=model, asset_no=f"PREVIEW-{slug}-{index + 1}")
        equipment[slug] = model

    package = Package.objects.create(slug="interview-kit", status="published")
    version = package.versions.create(
        version=1,
        labels=labels("حزمة تصوير مقابلة", "Interview kit"),
        description=labels("كاميرا ولوحة إضاءة.", "A camera and an LED panel."),
    )
    version.components.create(model=equipment["frame-c4"], quantity=1, essential=True)
    version.components.create(model=equipment["beam-l60"], quantity=1, essential=False)
    package.current_version = version
    package.save(update_fields=["current_version"])


preview_root, accounts_preview = require_isolated_preview()
with transaction.atomic():
    preview_admin(preview_root, accounts_preview)
    if accounts_preview:
        preview_owner(preview_root)
    if accounts_preview or preview_root.name == "finance" or settings.GROQ_ASSISTANT_ENABLED:
        preview_customer(preview_root)
    seed_operating_version()
    seed_catalog(current_operating_version().created_by)
