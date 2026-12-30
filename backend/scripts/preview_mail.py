"""Build one local page that shows every message in Arabic and English.

The messages are not drawn by hand: the message tests create real events in a
temporary test database and save the mail they made. Nothing is sent, and the
development database is not touched.

    .venv/bin/python scripts/preview_mail.py
"""

import json
import os
import shutil
import subprocess
import sys
from html import escape
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
OUTPUT = BACKEND / ".local" / "mail-preview"
LOGO_CID = "cid:rentiva-email-wordmark@notifications.rentiva.invalid"
LOGO = BACKEND / "apps/notifications/static/brand/rentiva-email-wordmark.png"
TESTS = ("apps.notifications.test_messages", "apps.notifications.test_staff_messages")
GROUPS = (
    ("security", "الحساب والأمان"),
    ("topup", "التعبئة"),
    ("refund", "الاسترداد"),
    ("booking", "الحجز والمعدات"),
    ("settlement", "المطالبات"),
    ("reminder", "التذكيرات"),
    ("support", "الدعم"),
    ("staff", "الفريق"),
)
PAGE = """<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>نماذج رسائل Rentiva</title><style>
body{{font-family:Tahoma,Arial,sans-serif;margin:0;background:#e4e9f2;color:#19243b}}
header,main{{max-width:1240px;margin:auto;padding:20px}}
nav a{{display:inline-block;margin:0 0 6px 12px;color:#324b73}}
article{{background:#fff;border-radius:12px;padding:16px;margin:0 0 24px}}
h3{{margin:0 0 12px;font-size:15px}} code{{direction:ltr;display:inline-block}}
.pair{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:16px}}
iframe{{width:100%;height:640px;border:1px solid #d8e1ee;border-radius:8px}}
summary{{cursor:pointer;margin-top:6px}} pre{{white-space:pre-wrap;font-family:inherit}}
</style></head><body><header><h1>نماذج رسائل Rentiva</h1>
<p>عدد الرسائل: {count}، كل واحدة بالعربية والإنجليزية. البيانات مخترعة.</p>
<nav>{links}</nav></header><main>{body}</main></body></html>
"""


def collect():
    shutil.rmtree(OUTPUT, ignore_errors=True)
    OUTPUT.mkdir(parents=True)
    environment = {
        **os.environ,
        "MAIL_SAMPLES_DIR": str(OUTPUT),
        "DB_NAME": "rentiva_mail_preview",
    }
    command = [sys.executable, "manage.py", "test", "--noinput", *TESTS]
    return subprocess.run(command, cwd=BACKEND, env=environment, check=False).returncode


def message(label, language):
    path = OUTPUT / f"{label}.{language}.html"
    details = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    html = path.read_text(encoding="utf-8").replace(LOGO_CID, LOGO.name)
    path.write_text(html, encoding="utf-8")
    direction = "rtl" if language == "ar" else "ltr"
    return (
        f'<div dir="{direction}"><p><strong>{escape(details["subject"])}</strong></p>'
        f'<iframe loading="lazy" title="{escape(label)} {language}" src="{path.name}"></iframe>'
        f"<details><summary>Text</summary><pre>{escape(details['text'])}</pre></details></div>"
    )


def build():
    shutil.copy(LOGO, OUTPUT / LOGO.name)
    labels = sorted(path.name[: -len(".ar.json")] for path in OUTPUT.glob("*.ar.json"))
    links, body = [], []
    for prefix, title in GROUPS:
        own = [label for label in labels if label.partition(".")[0] == prefix]
        links.append(f'<a href="#{prefix}">{title} ({len(own)})</a>')
        body.append(f'<h2 id="{prefix}">{title}</h2>')
        body += [
            f"<article><h3><code>{escape(label)}</code></h3>"
            f'<div class="pair">{message(label, "ar")}{message(label, "en")}</div></article>'
            for label in own
        ]
    page = PAGE.format(count=len(labels), links="".join(links), body="".join(body))
    (OUTPUT / "index.html").write_text(page, encoding="utf-8")
    print(f"{len(labels)} messages: {OUTPUT / 'index.html'}")


if __name__ == "__main__":
    failed = collect()
    build()
    sys.exit(failed)
