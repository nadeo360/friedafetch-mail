"""Fuzzing with structure: conversations, the list's filters and what the AI answers, built like the real thing and
broken where odd senders and odd answers break it (test_fuzz.py throws flat text at rules and the kill switch)."""

from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from custom_components.friedafetch_mail.activity import (
    ActivityLog,
    folder_of,
    kind_of,
    matches,
    summarize,
    threads,
    topic,
)
from custom_components.friedafetch_mail.insights import email_of, parse_list, parse_when


def _ago(hours: int) -> str:
    """Recent times: the log keeps 30 days, older passes would be gone at once."""
    return (datetime.now(UTC) - timedelta(hours=hours)).isoformat(timespec="seconds")


FAST = settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])

MIDS = st.sampled_from(["<1@x>", "<2@x>", "<3@x>", "<4@x>", "", "<>", "<1@x> <2@x>"])
SUBJECTS = st.one_of(
    st.text(max_size=60),
    st.sampled_from(["Re: Re: AW: Angebot", "Fwd:", "re:" * 40 + " x", "Angebot", "AW:[3]: Angebot", " " * 50 + "re:"]),
)
TIMES = st.one_of(
    st.none(),
    st.sampled_from(["2026-10-20T10:00:00+02:00", "2026-10-21T10:00:00Z", "garbage", "", "9999-12-31T23:59:59+14:00"]),
    st.text(max_size=12),
)
ODD = st.one_of(
    st.none(), st.text(max_size=20), st.integers(), st.lists(st.text(max_size=5), max_size=3), st.booleans()
)

ITEMS = st.lists(
    st.fixed_dictionaries(
        {"key": st.text(min_size=1, max_size=6), "subject": SUBJECTS, "time": TIMES},
        optional={
            "message_id": MIDS,
            "in_reply_to": MIDS,
            "rules": st.one_of(st.none(), st.lists(st.text(max_size=8), max_size=2)),
            "ai": st.one_of(
                st.none(),
                st.fixed_dictionaries(
                    {}, optional={"held": ODD, "category": ODD, "applied": st.lists(st.text(max_size=12), max_size=3)}
                ),
            ),
            "move_to": ODD,
            "delete": ODD,
            "mailbox": ODD,
        },
    ),
    max_size=25,
    unique_by=lambda i: i["key"],
)


@FAST
@given(ITEMS)
def test_conversations_from_odd_lines_never_crash_or_loop(items: list[dict]) -> None:
    started = time.monotonic()
    found = threads(items)
    assert set(found) == {i["key"] for i in items}
    assert all(found[k] in found for k in found)  # every root is a line of the list
    assert time.monotonic() - started < 1


def _log(passes: list[tuple[str, list[dict]]]) -> ActivityLog:
    """A log filled the way the rules fill it (add_pass), without Home Assistant's storage."""
    log = ActivityLog.__new__(ActivityLog)
    log._items, log._loaded, log._pending, log._sync = [], True, {}, {}
    log._backfilled = log._events_filled = True
    log._store, log._hass, log._entry_id = MagicMock(), MagicMock(), "fuzz"
    for when, mails in passes:
        log.add_pass("push", when, mails)
    return log


MAILS = st.lists(
    st.builds(
        lambda uid, subject, sender, name, mid, reply, box, rules, move, delete: {
            "subject": subject,
            "from": sender,
            "name": name,
            "mailbox": box,
            "uid": uid,
            "message_id": mid,
            "in_reply_to": reply,
            "date": None,
            "rules": rules,
            "move_to": move,
            "delete": delete,
            "seen": None,
            "flag": None,
        },
        st.one_of(st.none(), st.integers(min_value=0, max_value=50)),
        SUBJECTS,
        st.text(max_size=40),
        st.one_of(st.none(), st.text(max_size=20)),
        MIDS,
        MIDS,
        st.sampled_from(["INBOX", "Archive", "Gelöschte Objekte", "", "../x"]),
        st.lists(st.text(max_size=8), max_size=2),
        st.one_of(st.none(), st.sampled_from(["Archive", "Trash", "", "Bank"])),
        st.booleans(),
    ),
    max_size=12,
)
PASSES = st.lists(st.tuples(st.sampled_from([_ago(1), _ago(50), _ago(24 * 29), "garbage", ""]), MAILS), max_size=4)


@FAST
@given(
    PASSES,
    st.sampled_from(["all", "unsure", "unread", "flagged", "k:rule", "k:ai", "f:Archive", "f:"]),
    st.text(max_size=20),
    st.booleans(),
)
def test_the_list_of_odd_mails_never_crashes(passes, view: str, query: str, grouped: bool) -> None:
    rows = _log(passes).view([], ai_active=False)
    assert len(rows) <= sum(len(m) for _, m in passes)
    page = summarize(rows, view, query, 0, 10, grouped=grouped)
    assert isinstance(page, dict)
    for row in rows:
        assert isinstance(kind_of(row), str) and isinstance(folder_of(row), str)
        matches(row, view, query)


# the test measures its own time (1 s); Hypothesis' 200 ms deadline failed when the machine was busy
@settings(deadline=None)
@given(st.text(max_size=3000))
def test_reply_prefixes_are_removed_quickly(subject: str) -> None:
    started = time.monotonic()
    topic(subject)
    topic(("Re: " * 500) + subject)
    topic(" " * 3000 + "re" + " " * 3000)
    assert time.monotonic() - started < 1


@given(st.one_of(ODD, st.text(max_size=300), st.lists(st.text(max_size=30), max_size=10)))
def test_addresses_from_what_the_ai_or_the_options_give(value) -> None:
    address = email_of(value)
    assert address == "" or ("@" in address and address == address.lower())
    for item in parse_list(value):
        assert item and item == item.strip().lower() and not item.startswith("@")


def test_an_at_sign_alone_names_nobody() -> None:
    """Found by the fuzz test: "@" alone in the options became an empty entry, "@ x" one with a space."""
    assert parse_list("@, @ x ,a@B.de;@@") == ["x", "a@b.de"]


@given(st.one_of(ODD, st.text(max_size=40), st.datetimes().map(str), st.dates().map(str)))
def test_dates_the_ai_names_are_a_date_or_nothing(value) -> None:
    when = parse_when(value, UTC)
    assert when is None or isinstance(when, date)
    if isinstance(when, datetime):
        assert when.tzinfo is not None
