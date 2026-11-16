"""Disposable provider evidence independent of the application's transactions."""

import os
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.mail import get_connection

from .channels import ChannelResult


def connect():
    if not settings.ISOLATED_NOTIFICATIONS or not settings.NOTIFICATION_FAKE_ROOT:
        raise RuntimeError("The local provider needs the isolated notification environment.")
    root = Path(settings.NOTIFICATION_FAKE_ROOT)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    database = root / "provider.sqlite3"
    connection = sqlite3.connect(database, timeout=10)
    database.chmod(0o600)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS controls "
        "(logical_key TEXT PRIMARY KEY, mode TEXT, matching INTEGER)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS outcomes "
        "(attempt_id TEXT PRIMARY KEY, logical_key TEXT, digest TEXT, outcome TEXT, reference TEXT)"
    )
    connection.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS one_acceptance ON outcomes(logical_key) "
        "WHERE outcome = 'accepted'"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS exits (attempt_id TEXT PRIMARY KEY, pid INTEGER, mode TEXT)"
    )
    return connection


def configure(key, mode, *, matching=True):
    if mode not in (
        "accept",
        "accept_lost",
        "temporary",
        "temporary_lost",
        "permanent",
        "unavailable",
        "die_before_accept",
        "die_after_accept",
    ):
        raise ValueError("Unknown isolated provider mode.")
    with connect() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO controls VALUES (?, ?, ?)", (str(key), mode, int(matching))
        )


def accept_message(delivery, attempt, message):
    key, identifier = str(delivery.logical_key), str(attempt.pk)
    with connect() as connection:
        control = connection.execute(
            "SELECT mode FROM controls WHERE logical_key = ?", (key,)
        ).fetchone()
        mode = control[0] if control else "accept"
        if mode == "die_before_accept":
            exit_worker(attempt.pk, mode)
        if mode == "unavailable":
            raise TimeoutError("Synthetic provider response unavailable.")
        previous = connection.execute(
            "SELECT digest, reference FROM outcomes WHERE logical_key = ? AND outcome = 'accepted'",
            (key,),
        ).fetchone()
        if previous:
            if previous[0] != delivery.payload_digest:
                return ChannelResult("permanent", "immutable-payload-mismatch")
            return ChannelResult("accepted", previous[1])
        outcome = (
            "temporary"
            if mode == "temporary_lost"
            else mode
            if mode in ("temporary", "permanent")
            else "accepted"
        )
        reference = f"local:{identifier}"
        connection.execute(
            "INSERT INTO outcomes VALUES (?, ?, ?, ?, ?)",
            (identifier, key, delivery.payload_digest, outcome, reference),
        )
    if outcome == "accepted":
        mailbox = Path(settings.NOTIFICATION_FAKE_ROOT) / "mailbox"
        mailbox.mkdir(mode=0o700, exist_ok=True)
        get_connection(
            "django.core.mail.backends.filebased.EmailBackend", file_path=mailbox
        ).send_messages([message])
        for path in mailbox.iterdir():
            path.chmod(0o600)
    if mode == "die_after_accept":
        exit_worker(attempt.pk, mode)
    if mode in ("accept_lost", "temporary_lost"):
        raise TimeoutError("Synthetic acceptance response lost.")
    return ChannelResult(outcome, reference)


def match_acceptance(delivery, attempt):
    with connect() as connection:
        control = connection.execute(
            "SELECT matching FROM controls WHERE logical_key = ?", (str(delivery.logical_key),)
        ).fetchone()
        if control and not control[0]:
            return ChannelResult("unknown")
        result = connection.execute(
            "SELECT outcome, reference FROM outcomes WHERE attempt_id = ? "
            "AND logical_key = ? AND digest = ?",
            (str(attempt.pk), str(delivery.logical_key), delivery.payload_digest),
        ).fetchone()
    # An absent row proves nothing about a started attempt.
    return ChannelResult(*result) if result else ChannelResult("unknown")


def acceptance_count(key):
    with connect() as connection:
        return connection.execute(
            "SELECT count(*) FROM outcomes WHERE logical_key = ? AND outcome = 'accepted'",
            (str(key),),
        ).fetchone()[0]


def exit_worker(attempt_id, mode):
    with connect() as connection:
        connection.execute(
            "INSERT INTO exits VALUES (?, ?, ?)", (str(attempt_id), os.getpid(), mode)
        )
    os._exit(71 if mode == "die_before_accept" else 72)


def exit_record(attempt_id):
    with connect() as connection:
        return connection.execute(
            "SELECT pid, mode FROM exits WHERE attempt_id = ?", (str(attempt_id),)
        ).fetchone()
