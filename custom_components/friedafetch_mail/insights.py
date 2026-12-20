"""For you: what Frieda notices in the mailbox and offers – never done without a click.

- Important senders: people from chosen contact groups (or any address and domain the user names) are announced
  right away, also when no AI rates the mail or the AI was unsure.
- Appointments from mails: the AI names a date it read in a mail (an appointment, a deadline); Frieda proposes a
  calendar entry, which the user adds with one click in the panel or from the notification.
- Waiting for a reply: mails the user sent to people that got no answer after a few days.
- Rule suggestions: a sender whose mails the user always moves to the same folder (or deletes).
- Subscriptions: newsletters of the last weeks, how many of them stayed unread, and unsubscribing from the panel.
- The week: what arrived, what the rules and the AI did, how often the AI was right, what is still open.
- Parcels on their way: carrier, tracking number, status and the expected day, read from shipping mails
  (packages.py); an event for automations when one is out for delivery, waiting for pick-up or delivered.

Everything is worked out locally from the activity, the mailbox and the contacts. Nothing of it goes to an AI.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import json
import logging
import re
import time
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from custom_components.friedafetch.mail import MailboxNotFound, MailError

from . import packages as shipping
from . import tracking
from .activity import TRASH, TRASH_NAMES, _ts
from .const import (
    CONF_DHL_API_KEY,
    CONF_DIGEST_NOTIFY,
    CONF_EVENTS_CALENDAR,
    CONF_FOLLOWUP_DAYS,
    CONF_PARCEL_MORNING,
    CONF_PARCEL_NOTIFY,
    CONF_VIP_GROUPS,
    CONF_VIP_NOTIFY,
    CONF_VIP_SENDERS,
    CONF_WEEKLY_DAY,
    DEFAULT_FOLLOWUP_DAYS,
    DEFAULT_PARCEL_MORNING,
    DEFAULT_PARCEL_NOTIFY,
    DEFAULT_VIP_NOTIFY,
    DOMAIN,
    EVENT_PACKAGE,
    VIP_ALL_CONTACTS,
)
from .live import async_notify

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
TREND_WEEKS = 8  # points of the trend lines in "Your week": the weeks before and these seven days
KEEP_WEEKS = 12  # completed weeks kept (the activity itself keeps 30 days)
UNDO_FIELDS = (
    "packages",
    "proposals",
    "followups",
    "subscriptions",
    "dismissed",
    "parcel_ignored",
    "parcel_silent",
    "parcel_fixes",
    "parcel_learn",
)
UNSUB_GRACE = timedelta(days=3)  # a sender may still send for a few days after unsubscribing
SECOND_LEVEL = {
    "co.uk",
    "org.uk",
    "com.au",
    "co.at",
    "or.at",
    "co.jp",
    "com.br",
    "co.nz",
    "com.tr",
}  # what a dismissal may change
SUGGEST_DAYS = 30  # rule suggestions look at the activity of these days
SUGGEST_MIN = 3  # mails of a sender moved to the same folder
SUGGEST_SHARE = 0.8  # of all mails of that sender
FOLLOWUP_LOOKBACK = 14  # days of sent mail that may wait for a reply
FOLLOWUP_SCAN = 40  # newest sent mails looked at
FOLLOWUP_EVERY = 3 * 3600  # seconds between looks at the sent mail
MAX_PROPOSALS = 30
SUBS_DAYS = 30
SUBS_SCAN = 400  # newest mails per folder for the subscriptions
SUBS_EVERY = 6 * 3600
VIP_EVERY = 6 * 3600  # the contact groups are read again after this
MAX_DISMISSED = 300
MAX_HIDDEN = 40  # dismissed items kept whole, so that "Undo" brings back exactly that one, also later
PACKAGE_DAYS = 21  # shipping mails of these days are read; a parcel without news for so long is forgotten
PACKAGE_DELIVERED_DAYS = 1  # a delivered parcel (or a refunded return) stays on the list this long
# Some shops (and carriers without an account) write when a parcel leaves, never when it arrives. A parcel on its way
# goes quiet when nothing came for so long: 4 days without an expected day, 2 days after the day it was due, the day
# after "arrives today". Frieda then asks; for a shop the user confirmed once, it takes the parcel as delivered.
PACKAGE_QUIET_DAYS = 4
PACKAGE_QUIET_AFTER_ETA = 2
PACKAGE_WAIT_DAYS = 3  # "still missing": asked again after these days
PACKAGE_REFUND_DAYS = 14  # a return the shop received: Frieda asks whether the money came after these days
PACKAGE_GUESS_DAYS = 14  # an order this many days before a carrier's mail may be the parcel's shop
LEARN_SAMPLES = 30  # delivery times kept per carrier and per shop (the newest)
LEARN_KEYS = 80
LIVE_EVERY = 1800  # seconds between two looks at DHL's live status (with the user's own API key)
LIVE_PER_LOOK = 8  # DHL parcels asked per look (the free key allows 250 requests a day)
MORNING_HOURS = 4  # the morning message is sent this long after its time (Home Assistant may start late)
PANEL_PARCELS = "/frieda-postfach?view=parcels"  # a tap on a parcel notification opens the list
PACKAGE_READS = 40  # shipping mails read per look (each once)
MAX_PARSED = 1000
MAX_FIXES = 200  # corrections of parcels by hand, kept by their mails' Message-IDs
SOURCE_FIELDS = (
    "message_id", "subject", "date", "status", "carrier", "numbers", "order", "eta", "window", "shop", "shop_hint",
    "domain", "items", "more", "mailbox", "uid", "matched", "place", "kind", "sender",
)  # fmt: skip
PACKAGE_ORDER = {
    "out_for_delivery": 0, "pickup": 1, "problem": 2, "in_transit": 3, "return_started": 4, "return_received": 5,
    "ordered": 6, "refunded": 7, "delivered": 8,
}  # fmt: skip
# not counted as parcels on their way
NOT_ON_THE_WAY = ("delivered", "ordered", *shipping.RETURN_STATUSES)
DONE = ("delivered", "refunded")  # finished: they leave the list after a day
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
AUTOMATED = re.compile(
    r"(^|[._+-])(no-?reply|do-?not-?reply|donotreply|noreply|notifications?|notify|mailer-daemon|postmaster|bounces?|"
    r"newsletter|info|news|support|service|billing|alerts?)([._+-]|@)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
_IMAP_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

Notify = Callable[..., Awaitable[None]]  # (title, message, *, actions=[(id, title)], tag=None)


def _now_iso() -> str:
    return dt_util.now().isoformat(timespec="seconds")


def _imap_date(day: date) -> str:
    return f"{day.day:02d}-{_IMAP_MONTHS[day.month - 1]}-{day.year}"


def _number_keys(numbers: list[str]) -> list[str]:
    """A tracking number is the same parcel whatever carrier names it (Post AT hands JJATA… to DHL)."""
    return [f"n:{str(n).upper()}" for n in numbers]


def _order_key(info: dict[str, Any]) -> str:
    """An order and its return are two things: a return's mails join the return, not the delivered parcel."""
    prefix = "return" if info.get("kind") == "return" else "order"
    return f"{prefix}:{info.get('domain')}:{info.get('order')}"


def _same_shop(hint: str, p: dict[str, Any]) -> bool:
    for name in (p.get("shop_set"), p.get("shop"), p.get("shop_hint")):
        key = shipping.shop_key(name)
        if key and (hint in key or key in hint):
            return True
    return False


def _learn_keys(p: dict[str, Any]) -> list[str]:
    keys = []
    shop = p.get("shop_domain") or shipping.shop_key(p.get("shop_set") or p.get("shop_hint"))
    if shop:
        keys.append(f"shop:{shop}")
    if p.get("carrier"):
        keys.append(f"carrier:{p['carrier']}")
    return keys


def _late_days(p: dict[str, Any], today: date) -> int | None:
    """Days after the expected day for a parcel still on its way; None when it is not late."""
    if p.get("status") not in ("in_transit", "out_for_delivery", "problem") or not p.get("eta"):
        return None
    try:
        due = date.fromisoformat(str(p["eta"]))
    except ValueError:
        return None
    return (today - due).days if today > due else None


def _done_for(p: dict[str, Any]) -> str:
    return "refunded" if p.get("kind") == "return" else "delivered"


def _id(*parts: Any) -> str:
    return hashlib.sha1("\x1f".join(str(p) for p in parts).encode(), usedforsecurity=False).hexdigest()[:12]


def _words(text: str) -> str:
    """Text as plain words: non-breaking spaces, line breaks and punctuation in a mail do not hide a name."""
    return " ".join(re.findall(r"\w+", str(text).casefold()))


def _names_in(items: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """The ordered items a shipping mail names (by the beginning of their names)."""
    words = f" {_words(text)} "
    return [
        {**i, "from_order": True}
        for i in items
        if (key := _words(i.get("name") or "")[:28].strip()) and f" {key}" in words
    ]


def _site(address: str) -> str:
    """The sender's site: shop@nudient.com and support@nudient.com are one newsletter, mails.x.example.com is x.example.com."""
    labels = shipping.domain_of(address).split(".")
    keep = 3 if ".".join(labels[-2:]) in SECOND_LEVEL else 2
    return ".".join(labels[-keep:]) if len(labels) >= 2 else address.lower()


def email_of(value: Any) -> str:
    """The address in a sender as the activity keeps it ("anna@example.com" or "Anna <anna@example.com>")."""
    found = _EMAIL_RE.search(str(value or ""))
    return found.group(0).lower() if found else ""


def parse_list(value: Any) -> list[str]:
    """Addresses and domains, one per line or separated by commas (as typed in the options)."""
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        items = re.split(r"[\n,;]+", str(value or ""))
    cleaned = (i.strip().lower().lstrip("@").strip() for i in items)
    return [i for i in cleaned if i and not i.startswith("@")]  # "@" alone or "@ @x" name nothing


def parse_when(value: Any, tz: Any) -> datetime | date | None:
    """'2026-10-24' (a whole day) or '2026-10-24T15:30' (local time) as the AI names it; None if it is no date."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if len(text) == 10:
            return date.fromisoformat(text)
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.replace(tzinfo=tz) if moment.tzinfo is None else moment.astimezone(tz)


def _day_of(value: datetime | date) -> date:
    return value.date() if isinstance(value, datetime) else value


class Insights:
    """What Frieda offers on the tab "For you" of one account."""

    def __init__(
        self,
        hass: HomeAssistant,
        core_entry_id: str,
        clients: Any,
        mail: Any,
        activity: Any,
        opts: dict[str, Any],
        *,
        notify: Notify | None = None,
        language: str = "en",
    ) -> None:
        self._hass = hass
        self._entry_id = core_entry_id
        self._clients = clients
        self._mail = mail
        self._activity = activity
        self.opts = dict(opts)
        self._notify = notify
        self._de = language.lower().startswith("de")
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.insights.{core_entry_id}")
        self._loaded = False
        self._lock = asyncio.Lock()
        self.sorter: Any | None = None  # ai.AiSorter (ratings for the week, corrections, notified mails)
        self.categories: Any | None = None  # categories.MailCategories: the category of a line, for the tools
        self.rules: Any | None = None  # rules.RuleEngine (rule suggestions skip covered senders)
        self.dismissed: dict[str, list[str]] = {}
        self.hidden: list[dict[str, Any]] = []  # dismissed items kept whole for their own "Undo"
        self.proposals: list[dict[str, Any]] = []
        self.followups: list[dict[str, Any]] = []
        self.followups_checked: str | None = None
        self._followup_at = 0.0
        self.replied: list[str] = []  # Message-IDs of sent mails that got an answer (not looked at again)
        self.subscriptions: list[dict[str, Any]] = []
        self.subscriptions_checked: str | None = None
        self._subs_at = 0.0
        self.unsubscribed: dict[str, str] = {}  # sender -> when
        self.weekly_sent: str | None = None  # ISO week of the last weekly review
        self.packages: list[dict[str, Any]] = []
        self.parsed: list[str] = []  # Message-IDs of shipping mails read already (each is read once)
        self.parcel_ignored: list[str] = []  # sender domains the user said send no parcels
        self.parcel_silent: list[str] = []  # shop domains that never write when a parcel arrived
        # corrections by hand (merge, split, not a parcel, arrived, not yet) by Message-ID: they hold when the
        # shipping mails are read again (when the patterns learned more), not only for the parcels of today
        self.parcel_fixes: list[dict[str, Any]] = []
        # learned delivery times: "carrier:dhl" / "shop:zotter.at" -> {first Message-ID of a parcel: days}
        self.parcel_learn: dict[str, dict[str, int]] = {}
        self._live_at = 0.0
        self.morning_sent: str | None = None  # the day of the last morning message about parcels
        self.live_offer_off = False  # the user does not want DHL's live status offered in the panel
        self.live_error: str | None = None  # "auth": DHL refused the key; "limited": too many requests today
        self.live_checked: str | None = None  # when DHL last answered (the key works)
        self.weeks: dict[str, dict[str, Any]] = {}  # ISO week -> its numbers (for the trend lines)
        self._undo: dict[str, Any] | None = None  # the last dismissal or parcel correction, for "Undo" (memory only)
        self._last_uid: int | None = None
        self._validity: int | None = None
        self._vips: set[str] = set()
        self._vips_at = 0.0
        self.error: str | None = None
        self.account = ""  # label of the account, part of the events

    # ------------------------------------------------------------ storage
    async def async_load(self) -> None:
        if self._loaded:
            return
        data = await self._store.async_load() or {}
        self.dismissed = {k: list(v) for k, v in (data.get("dismissed") or {}).items()}
        self.hidden = [h for h in data.get("hidden") or [] if isinstance(h, dict)]
        self.proposals = list(data.get("proposals") or [])
        self.followups = list(data.get("followups") or [])
        self.followups_checked = data.get("followups_checked")
        self.replied = list(data.get("replied") or [])
        self.unsubscribed = dict(data.get("unsubscribed") or {})
        self.weekly_sent = data.get("weekly_sent")
        self.packages = list(data.get("packages") or [])
        self.parsed = list(data.get("parsed") or [])
        self.parcel_ignored = list(data.get("parcel_ignored") or [])
        # a relay or a mail provider learned before 1.0.56 is no shop: it is dropped
        self.parcel_silent = [d for d in data.get("parcel_silent") or [] if shipping.is_shop_domain(d)]
        self.parcel_fixes = list(data.get("parcel_fixes") or [])
        self.parcel_learn = {str(k): dict(v) for k, v in (data.get("parcel_learn") or {}).items()}
        self.weeks = dict(data.get("weeks") or {})
        self.morning_sent = data.get("morning_sent")
        self.live_offer_off = bool(data.get("live_offer_off"))
        if data.get("parser") != shipping.PARSER:
            # the patterns learned more: the shipping mails of the last weeks are read again with them (a parcel
            # added by hand stays: its mails, if any come, join it again by its number)
            self.packages = [p for p in self.packages if p.get("manual")]
            self.parsed = []
            self._subs_at = 0.0
        self._last_uid = data.get("last_uid")
        self._validity = data.get("validity")
        self._bring_back()
        self._loaded = True

    def _data(self) -> dict[str, Any]:
        return {
            "dismissed": {k: v[-MAX_DISMISSED:] for k, v in self.dismissed.items()},
            "hidden": self.hidden[-MAX_HIDDEN:],
            "proposals": self.proposals[-MAX_PROPOSALS:],
            "followups": self.followups,
            "followups_checked": self.followups_checked,
            "replied": self.replied[-MAX_DISMISSED:],
            "unsubscribed": dict(list(self.unsubscribed.items())[-MAX_DISMISSED:]),
            "weekly_sent": self.weekly_sent,
            "packages": self.packages,
            "parsed": self.parsed[-MAX_PARSED:],
            "weeks": dict(sorted(self.weeks.items())[-KEEP_WEEKS:]),
            "parser": shipping.PARSER,
            "parcel_ignored": self.parcel_ignored,
            "parcel_silent": self.parcel_silent,
            "parcel_fixes": self.parcel_fixes[-MAX_FIXES:],
            "parcel_learn": dict(list(self.parcel_learn.items())[-LEARN_KEYS:]),
            "morning_sent": self.morning_sent,
            "live_offer_off": self.live_offer_off,
            "last_uid": self._last_uid,
            "validity": self._validity,
        }

    async def _save(self) -> None:
        await self._store.async_save(self._data())
        async_notify(self._hass, self._entry_id, "insights")

    # ---------------------------------------------------- undo
    def _snapshot(self) -> dict[str, Any]:
        self._prune_parcels()  # old parcels go first, so that showing the list later does not count as a change
        return copy.deepcopy({f: getattr(self, f) for f in UNDO_FIELDS})

    def _remember(self, before: dict[str, Any]) -> None:
        """The state before a dismissal or a correction; "Undo" brings it back while nothing else changed it."""
        after = json.dumps(self._snapshot(), sort_keys=True, default=str)
        self._undo = {"token": uuid.uuid4().hex[:12], "before": before, "after": after}

    async def async_undo(self, token: str) -> None:
        from .actions import ActionError  # noqa: PLC0415

        await self.async_load()
        undo = self._undo
        if undo is None or undo["token"] != token:
            raise ActionError("This can no longer be undone")
        if json.dumps(self._snapshot(), sort_keys=True, default=str) != undo["after"]:
            self._undo = None
            raise ActionError("This can no longer be undone: the list has changed since")
        now_open = {p["id"] for p in undo["before"]["proposals"] if p.get("status") == "open"}
        for proposal in self.proposals:
            if proposal["id"] in now_open and proposal.get("status") == "dismissed":
                self._step(proposal, "event_restored")  # the timeline says it is back
        for field, value in undo["before"].items():
            setattr(self, field, value)
        self._undo = None
        await self._save()

    async def async_dismiss(self, kind: str, item_id: str) -> None:
        """Not shown again: a rule suggestion, a reply that is not expected, a subscription, a proposal."""
        await self.async_load()
        before = self._snapshot()
        listed = {"package": self.packages, "followup": self.followups, "subscription": self.subscriptions}.get(kind)
        item = next((x for x in listed or [] if x.get("id") == item_id), None)
        if item is not None:
            self.hidden = [h for h in self.hidden if (h.get("kind"), h.get("id")) != (kind, item_id)]
            self.hidden.append({"kind": kind, "id": item_id, "item": copy.deepcopy(item)})
            self.hidden = self.hidden[-MAX_HIDDEN:]
        if kind == "package":
            self.packages = [p for p in self.packages if p["id"] != item_id]
        elif kind == "proposal":
            for p in self.proposals:
                if p["id"] == item_id and p["status"] == "open":
                    p["status"] = "dismissed"
                    self._step(p, "event_dismissed")
        else:
            ids = self.dismissed.setdefault(kind, [])
            if item_id not in ids:
                ids.append(item_id)
            if kind == "followup":
                self.followups = [f for f in self.followups if f["id"] != item_id]
            if kind == "subscription":
                self.subscriptions = [x for x in self.subscriptions if x["id"] != item_id]
        self._remember(before)
        await self._save()

    async def async_undismiss(self, kind: str, item_id: str) -> bool:
        """Undo one "Done" or "Hide": exactly that item comes back, whatever changed since (also after a restart).
        False when there is nothing to bring back."""
        await self.async_load()
        found = False
        async with self._lock:
            if kind == "proposal":
                for p in self.proposals:
                    if p["id"] == item_id and p.get("status") == "dismissed":
                        p["status"] = "open"
                        self._step(p, "event_restored")
                        found = True
            else:
                ids = self.dismissed.get(kind) or []
                if item_id in ids:
                    ids.remove(item_id)
                    found = True
                hidden = next((h for h in self.hidden if (h.get("kind"), h.get("id")) == (kind, item_id)), None)
                if hidden is not None:
                    self.hidden.remove(hidden)
                    listed = {"package": self.packages, "followup": self.followups, "subscription": self.subscriptions}
                    target = listed.get(kind)
                    if target is not None and not any(x.get("id") == item_id for x in target):
                        target.append(copy.deepcopy(hidden["item"]))
                    found = True
            if found:
                self._undo = None  # the older "Undo" of the whole list would not fit any more
                await self._save()
        return found

    async def async_restore(self, kind: str, item: str | None = None) -> None:
        """Show everything of a kind again (the user dismissed too much), or one shop of the parcel lists."""
        await self.async_load()
        if item is not None and kind in ("parcel", "silent"):
            listed = self.parcel_ignored if kind == "parcel" else self.parcel_silent
            if item in listed:
                listed.remove(item)
                if kind == "parcel":
                    self._subs_at = 0.0
            await self._save()
            return
        if kind == "parcel":
            self.parcel_ignored = []  # their shipping mails are read again from the next look on
            self._subs_at = 0.0
        if kind == "silent":
            self.parcel_silent = []  # quiet parcels of every shop are asked about again
        self.dismissed.pop(kind, None)
        self._bring_back()  # the kept ones show at once, not only after the next look
        await self._save()

    def _bring_back(self) -> bool:
        """Replies and newsletters kept whole that are no longer dismissed go back into their list (after "show all
        again", or a state of 1.0.59 where that left them out until the next look)."""
        lists = {"followup": self.followups, "subscription": self.subscriptions}
        back = [
            h
            for h in self.hidden
            if h.get("kind") in lists and h.get("id") not in (self.dismissed.get(str(h.get("kind"))) or [])
        ]
        for h in back:
            target = lists[str(h["kind"])]
            if not any(x.get("id") == h.get("id") for x in target):
                target.append(copy.deepcopy(h.get("item") or {}))
            self.hidden.remove(h)
        return bool(back)

    def _step(self, proposal: dict[str, Any], kind: str, **extra: Any) -> None:
        if self._activity is not None and proposal.get("message_id"):
            self._activity.add_event(
                {"message_id": proposal["message_id"]}, {"time": _now_iso(), "kind": kind, **extra}
            )

    # ---------------------------------------------------- important senders
    async def async_vips(self, *, force: bool = False) -> set[str]:
        """Addresses and domains that count as important: typed in the options, and the chosen contact groups."""
        groups = [g.lower() for g in self.opts.get(CONF_VIP_GROUPS) or []]
        manual = set(parse_list(self.opts.get(CONF_VIP_SENDERS)))
        if not groups:
            return manual
        if force or not self._vips_at or time.monotonic() - self._vips_at > VIP_EVERY:
            try:
                self._vips = await self._group_addresses(groups)
                self._vips_at = time.monotonic()
            except Exception as err:  # noqa: BLE001 - the contacts may be off or unreachable: the last list stays
                _LOGGER.debug("Important senders: reading the contacts failed: %s", err)
        return manual | self._vips

    async def _group_addresses(self, groups: list[str]) -> set[str]:
        carddav = getattr(self._clients, "carddav", None)
        if carddav is None:
            return set()
        records = await carddav.async_sync()
        everyone = VIP_ALL_CONTACTS in groups
        members: set[str] = set()
        if not everyone:
            for rec in records:
                card = rec.vcard
                kind = card.get("X-ADDRESSBOOKSERVER-KIND")
                if kind is None or kind.text.lower() != "group" or (card.full_name or "").lower() not in groups:
                    continue
                members.update(
                    p.text.removeprefix("urn:uuid:").lower() for p in card.get_all("X-ADDRESSBOOKSERVER-MEMBER")
                )
        out: set[str] = set()
        for rec in records:
            if not everyone and (rec.uid or "").lower() not in members:
                continue
            out.update(str(e.get("value") or "").lower() for e in rec.to_dict().get("emails") or [] if e.get("value"))
        return out

    async def async_groups(self) -> list[str]:
        """The contact groups of the account (options)."""
        carddav = getattr(self._clients, "carddav", None)
        if carddav is None:
            return []
        names = set()
        for rec in await carddav.async_sync():
            card = rec.vcard
            kind = card.get("X-ADDRESSBOOKSERVER-KIND")
            if kind is not None and kind.text.lower() == "group" and card.full_name:
                names.add(card.full_name)
        return sorted(names, key=str.lower)

    def is_vip(self, sender: Any, vips: set[str]) -> bool:
        email = email_of(sender)
        return bool(email) and (email in vips or email.rsplit("@", 1)[-1] in vips)

    def vip_now(self, sender: Any) -> bool:
        """With the list as last read (for the AI sorting, which must not wait for the contacts)."""
        manual = set(parse_list(self.opts.get(CONF_VIP_SENDERS)))
        return self.is_vip(sender, manual | self._vips)

    async def async_new_mail(self) -> list[dict[str, Any]]:
        """After a pass: mail from important senders that arrived since the last look is announced.

        Mail the AI sorting already announced is left out. The first look only notes where the inbox stands.
        """
        vips = await self.async_vips()
        if not vips and not self._last_uid:
            return []
        await self.async_load()
        async with self._lock:
            new = sorted(await self._mail.async_new_uids("INBOX", self._last_uid)) if self._last_uid is not None else []
            # known once the inbox was opened: a renumbered inbox starts again from its newest message
            if self._last_uid is None or self._validity != self._mail.uidvalidity("INBOX"):
                self._last_uid = await self._mail.async_last_uid("INBOX")
                self._validity = self._mail.uidvalidity("INBOX")
                await self._save()
                return []
            if not new:
                return []
            self._last_uid = max(new)
            await self._save()
            if not vips:
                return []
            summaries = await self._mail.async_summaries("INBOX", new[-50:])
        found = []
        for s in summaries:
            sender = (s.get("from") or [{}])[0]
            if not self.is_vip(sender.get("email"), vips):
                continue
            line = self._activity.find({"message_id": s.get("message_id")}) if s.get("message_id") else None
            if line is not None:
                line["vip"] = True
            found.append(s)
            if self._notified_by_ai(s.get("message_id")) or not self.opts.get(CONF_VIP_NOTIFY, DEFAULT_VIP_NOTIFY):
                continue
            if self._notify is not None:
                name = sender.get("name") or sender.get("email") or ""
                await self._notify(
                    ("Wichtiger Absender: " if self._de else "Important sender: ") + name,
                    str(s.get("subject") or ""),
                    tag=f"frieda_postfach_vip_{_id(s.get('message_id'))}",
                )
                if s.get("message_id"):
                    self._activity.add_event(
                        {"message_id": s["message_id"]}, {"time": _now_iso(), "kind": "vip_notified"}
                    )
        return found

    def _notified_by_ai(self, message_id: Any) -> bool:
        if self.sorter is None or not message_id:
            return False
        return any(
            r.get("message_id") == message_id and "notified" in (r.get("applied") or []) for r in self.sorter.ratings
        )

    # ------------------------------------------------- appointments from mails
    def add_proposal(self, rating: dict[str, Any], event: dict[str, Any]) -> dict[str, Any] | None:
        """A date the AI read in a rated mail; kept as a proposal until added, dismissed or past."""
        tz = dt_util.get_default_time_zone()
        start = parse_when(event.get("start"), tz)
        if start is None or _day_of(start) < dt_util.now().date():
            return None
        end = parse_when(event.get("end"), tz)
        if end is not None and (type(end) is not type(start) or end < start):  # noqa: E721 - date and datetime
            end = None
        proposal_id = _id(rating.get("message_id") or rating.get("id"), event.get("start"))
        if any(p["id"] == proposal_id for p in self.proposals):
            return None
        proposal = {
            "id": proposal_id,
            "status": "open",
            "created": _now_iso(),
            "rating_id": rating.get("id"),
            "message_id": rating.get("message_id"),
            "subject": str(rating.get("subject") or "")[:200],
            "from": str(rating.get("from") or "")[:120],
            "kind": event.get("kind") if event.get("kind") in ("appointment", "deadline") else "appointment",
            "title": str(event.get("title") or rating.get("subject") or "")[:120],
            "start": start.isoformat(),
            "end": end.isoformat() if end is not None else None,
            "all_day": not isinstance(start, datetime),
            "location": str(event.get("location") or "")[:200] or None,
        }
        self.proposals.append(proposal)
        self.proposals = [p for p in self.proposals if p["status"] == "open" or p is proposal][-MAX_PROPOSALS:]
        self._step(proposal, "event_proposed", title=proposal["title"], start=proposal["start"])
        self._hass.async_create_task(self._save())
        return proposal

    def open_proposals(self) -> list[dict[str, Any]]:
        today = dt_util.now().date()
        tz = dt_util.get_default_time_zone()
        out = []
        for p in self.proposals:
            when = parse_when(p["start"], tz)
            if p["status"] == "open" and when is not None and _day_of(when) >= today:
                out.append(p)
        return sorted(out, key=lambda p: p["start"])

    async def async_calendars(self) -> list[dict[str, Any]]:
        """Calendars an entry may go to: those with events that Frieda does not protect."""
        caldav = getattr(self._clients, "caldav", None)
        if caldav is None:
            return []
        guard = self._clients.guard
        out = []
        for cal in await caldav.async_calendars():
            if not cal.supports_events:
                continue
            if guard is not None:
                try:
                    guard.check_calendar_writable(cal.id, cal.name)
                except Exception:  # noqa: BLE001, S112 - protected in Frieda's options
                    continue
            out.append({"id": cal.id, "name": cal.name, "color": cal.color})
        return out

    async def async_add_event(
        self,
        proposal_id: str,
        *,
        calendar_id: str | None = None,
        title: str | None = None,
        start: str | None = None,
        end: str | None = None,
        read_only: bool,
        calendar_on: bool,
        client: str = "Frieda Postfach (panel)",
        audit: bool = True,
    ) -> dict[str, Any]:
        """Put a proposal into the calendar (the user clicked): the calendar of the options or the one chosen."""
        from .actions import ActionError  # noqa: PLC0415

        await self.async_load()
        proposal = next((p for p in self.proposals if p["id"] == proposal_id), None)
        if proposal is None or proposal["status"] != "open":
            raise ActionError("This proposal is no longer open")
        if read_only:
            raise ActionError("Frieda is in read-only mode (options of Frieda)")
        if not calendar_on:
            raise ActionError("The calendar is switched off (options of Frieda)")
        calendars = await self.async_calendars()
        wanted = calendar_id or self.opts.get(CONF_EVENTS_CALENDAR) or ""
        cal = next((c for c in calendars if c["id"] == wanted or c["name"] == wanted), None) or (
            calendars[0] if calendars and not calendar_id else None
        )
        if cal is None:
            raise ActionError("No calendar to add it to (or it is protected in Frieda's options)")
        tz = dt_util.get_default_time_zone()
        begin = parse_when(start or proposal["start"], tz)
        finish = parse_when(end, tz) if end else parse_when(proposal.get("end"), tz)
        if begin is None:
            raise ActionError("Invalid start")
        if finish is not None and (type(finish) is not type(begin) or finish < begin):  # noqa: E721
            finish = None
        name = (title or proposal["title"] or proposal["subject"]).strip()[:120]
        note = ("Aus der Mail „{s}“ von {f}" if self._de else "From the e-mail “{s}” from {f}").format(
            s=proposal["subject"], f=proposal["from"]
        )
        created = await self._clients.caldav.async_create_event(
            cal["id"], name, begin, finish, description=note, location=proposal.get("location")
        )
        proposal.update(
            status="added",
            calendar=cal["name"],
            added=_now_iso(),
            event_uid=created.get("uid"),
            # as entered: the proposal shows what is in the calendar now
            title=name,
            start=begin.isoformat(),
            end=finish.isoformat() if finish is not None else None,
            all_day=not isinstance(begin, datetime),
        )
        self._step(proposal, "event_added", calendar=cal["name"], title=name, start=begin.isoformat())
        log = getattr(self._clients, "audit", None) if audit else None
        if log is not None:
            try:
                await log.async_record(
                    tool="calendar_create_event",
                    action="write",
                    params={"calendar": cal["name"], "summary": name},
                    result="ok",
                    client=client,
                    details={"mails": [{"message_id": proposal["message_id"], "subject": proposal["subject"][:120]}]},
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Audit logging of a calendar entry failed: %s", err)
        await self._save()
        return proposal

    # ----------------------------------------------------- waiting for a reply
    async def async_followups(self, *, force: bool = False) -> list[dict[str, Any]]:
        """Sent mails to people without an answer after the days of the options (0 = off)."""
        await self.async_load()
        days = int(self.opts.get(CONF_FOLLOWUP_DAYS, DEFAULT_FOLLOWUP_DAYS) or 0)
        if days <= 0:
            self.followups = []
            return []
        if not force and time.monotonic() - self._followup_at < FOLLOWUP_EVERY and self._followup_at:
            return self.followups
        async with self._lock:
            try:
                self.followups = await self._look_for_followups(days)
                self.error = None
            except (MailError, MailboxNotFound) as err:
                self.error = str(err)
                _LOGGER.debug("Waiting for a reply: looking at the sent mail failed: %s", err)
            self._followup_at = time.monotonic()
            self.followups_checked = _now_iso()
            await self._save()
        return self.followups

    async def _look_for_followups(self, days: int) -> list[dict[str, Any]]:
        mail = self._mail
        sent = await mail.async_special_mailbox("sent")
        if not sent:
            return []
        now = dt_util.now()
        since = (now - timedelta(days=FOLLOWUP_LOOKBACK)).date()
        uids = await mail.async_search_uids(sent, ["SINCE", _imap_date(since)])
        if not uids:
            return []
        me = {str(getattr(mail, "from_address", "") or "").lower()}
        dismissed = set(self.dismissed.get("followup") or [])
        folders = await self._reply_folders()
        out = []
        for s in reversed(await mail.async_summaries(sent, sorted(uids)[-FOLLOWUP_SCAN:])):
            mid = s.get("message_id")
            when = dt_util.parse_datetime(str(s.get("date") or ""))
            if not mid or when is None or mid in self.replied:
                continue
            item_id = _id(mid)
            if item_id in dismissed or now - when < timedelta(days=days):
                continue
            people = [
                a
                for a in [*(s.get("to") or []), *(s.get("cc") or [])]
                if a.get("email") and a["email"].lower() not in me and not AUTOMATED.search(a["email"])
            ]
            if not people:
                continue
            if await self._answered(folders, mid, people[0]["email"], when.date()):
                self.replied.append(mid)
                continue
            out.append(
                {
                    "id": item_id,
                    "message_id": mid,
                    "subject": str(s.get("subject") or "")[:200],
                    "to": [{"name": a.get("name") or "", "email": a["email"]} for a in people[:3]],
                    "more": max(0, len(people) - 3),
                    "sent": when.isoformat(),
                    "days": (now - when).days,
                }
            )
        return out

    async def _reply_folders(self) -> list[str]:
        """The inbox and where Frieda puts mail (archive, the folders of rules and categories)."""
        names = ["INBOX"]
        archive = await self._mail.async_special_mailbox("archive")
        if archive:
            names.append(archive)
        for rule in self.rules.enabled_rules() if self.rules is not None else []:
            target = getattr(rule.actions, "move_to", None)
            if target:
                names.append(target)
        for cat in self.sorter.categories if self.sorter is not None else []:
            if cat.get("move_to"):
                names.append(cat["move_to"])
        return list(dict.fromkeys(n for n in names if n.lower() not in TRASH_NAMES))

    async def _answered(self, folders: list[str], message_id: str, person: str, since: date) -> bool:
        quoted = '"' + message_id.replace("\\", "\\\\").replace('"', '\\"') + '"'
        for name in folders:
            try:
                if await self._mail.async_search_uids(
                    name, ["OR", "HEADER", "In-Reply-To", quoted, "HEADER", "References", quoted]
                ):
                    return True
                # an answer without threading headers: a mail from that person since then
                if await self._mail.async_search_uids(name, ["FROM", f'"{person}"', "SINCE", _imap_date(since)]):
                    return True
            except MailboxNotFound:
                continue
        return False

    # ------------------------------------------------------ rule suggestions
    def rule_suggestions(self) -> list[dict[str, Any]]:
        """Senders whose mails the user always moves to the same folder, and that no rule handles yet."""
        cutoff = dt_util.now().timestamp() - SUGGEST_DAYS * 86400
        per_sender: dict[str, list[tuple[str | None, dict[str, Any]]]] = {}
        for item in self._activity.items:
            if _ts(item.get("time")) < cutoff:
                continue
            sender = email_of(item.get("from"))
            if not sender:
                continue
            per_sender.setdefault(sender, []).append((self._destination(item), item))
        dismissed = set(self.dismissed.get("rule") or [])
        rules = self.rules.enabled_rules() if self.rules is not None else []
        out = []
        for sender, lines in per_sender.items():
            moved = Counter(dest for dest, _ in lines if dest)
            if not moved:
                continue
            folder, count = moved.most_common(1)[0]
            if count < SUGGEST_MIN or count / len(lines) < SUGGEST_SHARE:
                continue
            suggestion_id = _id(sender, folder)
            if suggestion_id in dismissed:
                continue
            newest = max((item for _, item in lines), key=lambda i: _ts(i.get("time")))
            summary = {
                "from": [{"email": sender, "name": newest.get("name") or ""}],
                "to": [],
                "cc": [],
                "subject": newest.get("subject") or "",
            }
            if any(r.matches(summary) for r in rules):
                continue
            out.append(
                {
                    "id": suggestion_id,
                    "sender": sender,
                    "name": newest.get("name") or "",
                    "folder": folder,  # a folder name, or TRASH
                    "count": count,
                    "total": len(lines),
                    "subjects": [str(i.get("subject") or "")[:80] for _, i in lines[-3:]],
                }
            )
        return sorted(out, key=lambda s: -s["count"])

    def _destination(self, item: dict[str, Any]) -> str | None:
        """Where the user took a mail: a folder, TRASH, or None (left where it was, or put there by Frieda)."""
        state = item.get("state") or {}
        if "mailbox" not in state:
            return None
        where = state.get("mailbox")
        if where is None:
            # gone for good (or not found yet): deleted when it was last seen in the trash
            last = str(state.get("last_mailbox") or "")
            return TRASH if state.get("gone") and state.get("searched") and last.lower() in TRASH_NAMES else None
        if where == (item.get("mailbox") or "INBOX"):
            return None
        if where == item.get("move_to"):  # a rule moved it
            return None
        applied = (item.get("ai") or {}).get("applied") or []
        if f"moved:{where}" in applied:  # the AI moved it
            return None
        return TRASH if where.lower() in TRASH_NAMES else where

    # --------------------------------------------------------- subscriptions
    async def async_subscriptions(self, *, force: bool = False) -> list[dict[str, Any]]:
        """Newsletters of the last weeks per sender: how many, how many stayed unread, where the newest is."""
        await self.async_load()
        if not force and self._subs_at and time.monotonic() - self._subs_at < SUBS_EVERY:
            return self.subscriptions
        async with self._lock:
            try:
                self.subscriptions = await self._look_for_subscriptions()
                self.error = None
            except (MailError, MailboxNotFound) as err:
                self.error = str(err)
                _LOGGER.debug("Subscriptions: looking at the mailbox failed: %s", err)
            self._subs_at = time.monotonic()
            self.subscriptions_checked = _now_iso()
        return self.subscriptions

    async def _look_for_subscriptions(self) -> list[dict[str, Any]]:
        since = (dt_util.now() - timedelta(days=SUBS_DAYS)).date()
        per_sender: dict[str, dict[str, Any]] = {}
        candidates: list[tuple[str, dict[str, Any]]] = []  # shipping mails, read below (the same look)
        for folder in await self._reply_folders():
            try:
                uids = await self._mail.async_search_uids(folder, ["SINCE", _imap_date(since)])
            except MailboxNotFound:
                continue
            for s in await self._mail.async_summaries(folder, sorted(uids)[-SUBS_SCAN:]) if uids else []:
                if self._parcel_candidate(s):
                    candidates.append((folder, s))
                if not s.get("newsletter"):
                    continue
                sender = (s.get("from") or [{}])[0]
                email = str(sender.get("email") or "").lower()
                if not email:
                    continue
                site = _site(email)
                sub = per_sender.setdefault(
                    site,
                    {
                        "id": _id("sub", site),
                        "site": site,
                        "sender": email,
                        "senders": [],
                        "name": "",
                        "count": 0,
                        "unread": 0,
                        "last": "",
                        "dates": [],
                    },
                )
                if email not in sub["senders"]:
                    sub["senders"].append(email)
                sub["count"] += 1
                sub["unread"] += not s.get("seen")
                when = str(s.get("date") or "")
                sub["dates"].append(when)
                if when >= sub["last"]:
                    # the newest mail is the one to unsubscribe with
                    sub.update(
                        last=when, sender=email, name=sender.get("name") or sub["name"], mailbox=folder, uid=s["uid"]
                    )
                    sub["subject"] = str(s.get("subject") or "")[:120]
        await self._read_parcels(candidates, fire=False)
        dismissed = set(self.dismissed.get("subscription") or [])
        out = []
        for sub in per_sender.values():
            sub["never_opened"] = sub["unread"] == sub["count"]
            marks = [self.unsubscribed.get(k) for k in (sub["site"], *sub["senders"])]
            sub["unsubscribed"] = max((m for m in marks if m), default=None)
            dates = sub.pop("dates")
            # still sending after unsubscribing (a few days are normal): shown, to unsubscribe again
            since = dt_util.parse_datetime(sub["unsubscribed"] or "")
            sub["after"] = (
                sum(1 for d in dates if (w := dt_util.parse_datetime(d)) is not None and w > since + UNSUB_GRACE)
                if since is not None
                else 0
            )
            old_ids = {_id("sub", e) for e in sub["senders"]}  # hidden before 1.0.38: by address
            if sub["id"] not in dismissed and not old_ids & dismissed:
                out.append(sub)
        return sorted(out, key=lambda s: (-(s["unread"] / s["count"]), -s["count"]))

    async def async_unsubscribe(
        self, sender: str, *, read_only: bool, allow_send: bool, done: bool = False
    ) -> dict[str, Any]:
        """Unsubscribe from a newsletter with the newest mail of its sender (as Frieda's mail_unsubscribe).

        done: the user unsubscribed on the newsletter's page (the "manual" way): only note it.
        """
        from homeassistant.util.ssl import client_context  # noqa: PLC0415

        from custom_components.friedafetch.guard import QUOTA_MAIL_SEND  # noqa: PLC0415
        from custom_components.friedafetch.mail import list_unsubscribe  # noqa: PLC0415
        from custom_components.friedafetch.unsubscribe import async_one_click, parse_mailto  # noqa: PLC0415

        from .actions import ActionError  # noqa: PLC0415

        await self.async_load()
        sub = next(
            (s for s in self.subscriptions if sender.lower() in (s["sender"], *s.get("senders", []), s.get("site"))),
            None,
        )
        if sub is None or "uid" not in sub:
            raise ActionError("This newsletter was not found (look again)")
        if done:
            self._mark_unsubscribed(sub)
            await self._save()
            return {"sender": sub["sender"], "method": "done"}
        if read_only:
            raise ActionError("Frieda is in read-only mode (options of Frieda)")
        guard = self._clients.guard
        if guard is not None:
            guard.check_quota(QUOTA_MAIL_SEND)
        _, msg = await self._mail.async_fetch_raw(sub["mailbox"], int(sub["uid"]))
        info = list_unsubscribe(msg)
        if not info:
            raise ActionError("This newsletter names no way to unsubscribe (List-Unsubscribe)")
        if info["one_click"]:
            result = await async_one_click(info["https"][0], ssl_context=client_context())
        elif info["mailto"] and allow_send:
            target = parse_mailto(info["mailto"][0])
            sent = await self._clients.mail.async_send(
                to=[target["address"]], subject=target["subject"], body=target["body"]
            )
            result = {"method": "mailto", "to": target["address"], "message_id": sent.get("message_id")}
        elif info["https"]:
            return {"method": "manual", "url": info["https"][0]}
        else:
            raise ActionError(
                "Unsubscribing needs an e-mail here, but sending e-mails is switched off (options of Frieda)"
            )
        if guard is not None:
            guard.consume(QUOTA_MAIL_SEND)
        self._mark_unsubscribed(sub)
        audit = getattr(self._clients, "audit", None)
        if audit is not None:
            try:
                await audit.async_record(
                    tool="mail_unsubscribe",
                    action="write",
                    params={"sender": sub["sender"], "method": result.get("method")},
                    result="ok",
                    client="Frieda Postfach (panel)",
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Audit logging of unsubscribing failed: %s", err)
        await self._save()
        return {"sender": sub["sender"], **result}

    def _mark_unsubscribed(self, sub: dict[str, Any]) -> None:
        now = _now_iso()
        for key in (sub.get("site"), sub["sender"]):
            if key:
                self.unsubscribed[key] = now
        sub["unsubscribed"] = now
        sub["after"] = 0

    # ---------------------------------------------------------------- parcels
    def _parcel_candidate(self, summary: dict[str, Any]) -> bool:
        mid = summary.get("message_id")
        when = dt_util.parse_datetime(str(summary.get("date") or ""))
        if not mid or mid in self.parsed or when is None:
            return False
        address = str(email_of(((summary.get("from") or [{}])[0]).get("email")) or "").lower()
        if address in self.parcel_ignored or shipping.domain_of(address) in self.parcel_ignored:
            return False  # the user said this sender sends no parcels
        return dt_util.now() - when < timedelta(days=PACKAGE_DAYS) and shipping.is_candidate(summary)

    async def async_parcels_after_pass(self) -> None:
        """New mail of the last pass: shipping mails are read at once (status changes are announced)."""
        await self.async_load()
        cutoff = dt_util.now().timestamp() - 86400
        found: list[tuple[str, dict[str, Any]]] = []
        for item in self._activity.items:
            if _ts(item.get("time")) < cutoff:
                continue
            summary = {
                "from": [{"email": email_of(item.get("from")), "name": item.get("name") or ""}],
                "subject": item.get("subject") or "",
                "message_id": item.get("message_id"),
                "date": item.get("date") or item.get("time"),
            }
            place = self._activity.where(item)
            if place is not None and self._parcel_candidate(summary):
                found.append((place[0], {**summary, "uid": place[1]}))
        async with self._lock:
            if found:
                await self._read_parcels(found, fire=True)
            if self._remind():
                await self._save()

    async def _read_parcels(self, candidates: list[tuple[str, dict[str, Any]]], *, fire: bool) -> None:
        """Read the shipping mails (newest last) and merge what they say into the parcels."""
        guard = self._clients.guard
        candidates.sort(key=lambda c: str(c[1].get("date") or ""))
        changed = False
        for folder, summary in candidates[-PACKAGE_READS:]:
            if guard is not None:
                try:
                    guard.check_mailbox_visible(folder)
                except Exception:  # noqa: BLE001, S112 - a hidden folder is not read
                    continue
            try:
                message = await self._mail.async_get_message(folder, int(summary["uid"]), max_chars=20000)
            except (MailError, MailboxNotFound) as err:
                _LOGGER.debug("Parcels: reading a shipping mail failed: %s", err)
                continue
            self.parsed.append(str(summary["message_id"]))
            sent = dt_util.parse_datetime(str(message.get("date") or summary.get("date") or "")) or dt_util.now()
            text = str(message.get("body") or "")
            info = shipping.parse({**summary, **message}, text, dt_util.as_local(sent))
            if info is not None:
                info.update(mailbox=folder, uid=int(summary["uid"]))  # to read it again when its order comes later
                changed |= self._merge_parcel(info, fire=fire, text=text)
        for parcel in self.packages:
            changed |= await self._items_from_order(parcel)
        changed |= self._apply_fixes()
        self.parsed = self.parsed[-MAX_PARSED:]
        self._prune_parcels()
        await self._save()
        if changed:
            async_notify(self._hass, self._entry_id, "insights")

    def _same_parcel(self, info: dict[str, Any], keys: list[str]) -> dict[str, Any] | None:
        """The parcel a mail is about: by number or order; else one a carrier's mail names the shop of; else, for a
        mail without number or order, the open parcel its sender wrote about in the last days (an update)."""
        found = next((p for p in self.packages if set(p.get("keys") or []) & set(keys)), None)
        if found is not None:
            return found
        sent = dt_util.parse_datetime(info["date"]) or dt_util.now()

        kind = info.get("kind") or "parcel"

        def recent(p: dict[str, Any], days: int) -> bool:
            updated = dt_util.parse_datetime(p.get("updated") or "")
            return (
                p.get("status") not in DONE
                and (p.get("kind") or "parcel") == kind
                and updated is not None
                and abs(sent - updated) < timedelta(days=days)
            )

        hint = shipping.shop_key(info.get("shop_hint"))
        if hint:
            named = [
                p
                for p in self.packages
                if recent(p, 10)
                and _same_shop(hint, p)
                and (not p.get("number") or p.get("carrier") == info["carrier"])
            ]
            if named:
                return max(named, key=lambda p: p.get("updated") or "")
        if not info["numbers"] and not info.get("order"):
            same_sender = [p for p in self.packages if recent(p, 7) and p.get("domain") == info["domain"]]
            if same_sender:
                return max(same_sender, key=lambda p: p.get("updated") or "")
        return None

    @staticmethod
    def _ordered_items(parcel: dict[str, Any] | None) -> list[dict[str, Any]]:
        """The items of the order confirmations among a parcel's mails."""
        out: dict[str, dict[str, Any]] = {}
        for x in (parcel or {}).get("sources") or []:
            if x.get("status") == "ordered":
                for item in x.get("items") or []:
                    out.setdefault(str(item.get("name")).lower(), item)
        return list(out.values())

    async def _items_from_order(self, parcel: dict[str, Any]) -> bool:
        """An order read after its shipping mails: those are read again for the ordered items they name."""
        ordered = self._ordered_items(parcel)
        waiting = [
            x
            for x in parcel.get("sources") or []
            if x.get("status") != "ordered"
            and not x.get("items")
            and x.get("mailbox")
            and x.get("uid") is not None
            and not x.get("matched")
        ]
        if not ordered or not waiting:
            return False
        # mails merged before the order came: read again (the stored marks of an older try do not count)
        changed = False
        for source in waiting:
            source["matched"] = True  # once
            try:
                message = await self._mail.async_get_message(source["mailbox"], int(source["uid"]), max_chars=20000)
            except (MailError, MailboxNotFound) as err:
                _LOGGER.debug("Parcels: reading a shipping mail again failed: %s", err)
                continue
            named = _names_in(ordered, str(message.get("body") or ""))
            if named:
                source["items"] = named
                changed = True
        return changed

    def _merge_parcel(self, info: dict[str, Any], *, fire: bool, text: str = "") -> bool:
        info.setdefault("kind", "parcel")
        number_keys = _number_keys(info["numbers"])
        keys = list(number_keys)
        if info.get("order"):
            keys.append(_order_key(info))
        if not keys:
            keys = [f"mail:{info['message_id']}"]
        parcel = self._same_parcel(info, keys)
        ordered = self._ordered_items(parcel)
        if (
            parcel is not None
            and number_keys
            and parcel.get("number")
            and not set(parcel["keys"]) & set(number_keys)
            and info["status"] != "ordered"
        ):
            parcel = None  # another parcel of the same order (a different tracking number): a parcel of its own
        if info["status"] != "ordered" and not info.get("items") and ordered and text:
            # a shipping mail without a list of its own: the ordered items it names are the ones in this parcel
            named = _names_in(ordered, text)
            if named:
                info["items"] = named
        weak = not number_keys and not info.get("order") and not info.get("items") and not info.get("carrier")
        if parcel is None and weak:
            return False  # only a word like "versendet" (a request sent): it may update a parcel, not start one
        if parcel is None:
            parcel = {
                "id": _id(*keys),
                "kind": info["kind"],
                "keys": [],
                "carrier": None,
                "number": None,
                "shop": None,
                "order": None,
                "domain": info["domain"],
                "status": None,
                "eta": None,
                "window": None,
                "subject": "",
                "updated": "",
                "mails": [],
            }
            self.packages.append(parcel)
        parcel["keys"] = list(dict.fromkeys([*parcel["keys"], *keys]))
        parcel["mails"] = list(dict.fromkeys([*parcel["mails"], info["message_id"]]))[-10:]
        # what each mail said: "Where from?" in the panel, and the base for merging and splitting by hand
        sources = [x for x in parcel.get("sources") or [] if x.get("message_id") != info["message_id"]]
        sources.append({k: info.get(k) for k in SOURCE_FIELDS})
        parcel["sources"] = sorted(sources, key=lambda x: str(x.get("date") or ""))[-10:]
        for key in ("carrier", "shop", "order"):
            parcel[key] = parcel[key] or info.get(key)
        if info.get("shop") and not parcel.get("shop_domain"):
            parcel["shop_domain"] = info["domain"]  # the shop's address: its order page
        parcel["number"] = parcel["number"] or (info["numbers"][0] if info["numbers"] else None)
        parcel["shop_hint"] = parcel.get("shop_hint") or info.get("shop_hint")
        if info["date"] < parcel["updated"]:
            return False  # an older mail: it only adds what was missing
        if info.get("carrier") and set(number_keys) & set(parcel["keys"]):
            parcel["carrier"] = info["carrier"]  # handed over (Post AT → DHL): the newest carrier delivers it
        if info.get("shop_hint"):
            parcel["shop_hint"] = info["shop_hint"]
        before = parcel["status"]
        parcel.update(status=info["status"], subject=info["subject"], updated=info["date"])
        if info.get("place") or info["status"] != before:
            parcel["place"] = info.get("place")  # where it is (pick-up) or was left; a new status forgets the old one
        if info["status"] in DONE and before not in DONE:
            self._learn(parcel, info["date"])
        if info.get("eta"):
            parcel["eta"] = info["eta"]
        if info.get("window") or info.get("eta"):
            parcel["window"] = info.get("window")
        if info["status"] == "delivered":
            parcel["window"] = None
        if fire and info["status"] != before:
            self._fire(parcel, info["status"], before)
        return True

    async def async_parcels_tick(self, session: Any) -> None:
        """Every half hour: reminders (last day to pick up, overdue), and DHL's live status when a key is set."""
        await self.async_load()
        async with self._lock:
            changed = self._remind()
            changed |= self._morning()
            key = str(self.opts.get(CONF_DHL_API_KEY) or "").strip()
            if key and time.time() - self._live_at >= LIVE_EVERY:
                self._live_at = time.time()
                changed |= await self._live(session, key)
            if changed:
                await self._save()

    async def _live(self, session: Any, key: str) -> bool:
        """Ask DHL for its open parcels (the longest unasked first); a newer status than the mails' counts."""
        todo = [
            p
            for p in self.packages
            if p.get("carrier") == "dhl"
            and p.get("number")
            and p.get("status") not in DONE
            and p.get("kind") != "return"
        ]
        todo.sort(key=lambda p: str((p.get("live") or {}).get("checked") or ""))
        changed = False
        for p in todo[:LIVE_PER_LOOK]:
            try:
                found = await tracking.async_dhl(session, key, str(p["number"]), "de" if self._de else "en")
            except tracking.TrackingError as err:
                self.live_error = "auth" if err.auth else "limited" if err.limited else "failed"
                _LOGGER.debug("Parcels: DHL's live status failed: %s", err)
                if err.auth or err.limited:
                    break
                continue
            self.live_error = None
            checked = dt_util.now().isoformat(timespec="seconds")
            self.live_checked = checked
            p["live"] = {"checked": checked, **({k: found.get(k) for k in ("text", "at")} if found else {})}
            changed = True
            at = dt_util.parse_datetime(str((found or {}).get("at") or ""))
            updated = dt_util.parse_datetime(str(p.get("updated") or ""))
            if not found or not found.get("status") or at is None or (updated is not None and at <= updated):
                continue  # the mails know as much
            before = p.get("status")
            p.update(status=found["status"], updated=at.isoformat(timespec="seconds"))
            if found.get("eta"):
                p["eta"], p["window"] = found["eta"], found.get("window")
            if found["status"] in DONE:
                p["window"] = None
                if before not in DONE:
                    self._learn(p, p["updated"])
            if found["status"] != before:
                self._fire(p, found["status"], before)
        return changed

    def _fire(self, parcel: dict[str, Any], status: str, before: str | None, **extra: Any) -> None:
        self._hass.bus.async_fire(
            EVENT_PACKAGE,
            {
                "account": self.account,
                "entry_id": self._entry_id,
                "status": status,
                "previous": before,
                **{
                    k: v
                    for k, v in self.parcel_view(parcel).items()
                    if k not in ("id", "status", "sources", "senders", "place", "ask_to")
                },
                **extra,
            },
        )
        self._tell(parcel, status, before, extra.get("reminder"))

    def _remind(self) -> bool:
        """Once per parcel and occasion: the last day to pick a parcel up has come, a parcel is overdue. Fired as
        `friedafetch_mail_package` with `reminder` (for automations: a push, a light at the door)."""
        today = dt_util.now().date()
        changed = False
        for p in self.packages:
            told = list(p.get("told") or [])
            place = p.get("place") or {}
            tag = None
            if p.get("status") == "pickup" and place.get("until"):
                with contextlib.suppress(ValueError):
                    if date.fromisoformat(str(place["until"])) <= today + timedelta(days=1):
                        tag = f"pickup_due:{place['until']}"
            elif (late := _late_days(p, today)) is not None and late >= 1:
                tag = f"late:{p.get('eta')}"
            if tag and tag not in told:
                p["told"] = [*told, tag][-6:]
                self._fire(p, str(p.get("status")), p.get("status"), reminder=tag.split(":", 1)[0])
                changed = True
        return changed

    # ------------------------------------------------------ parcels on the phone
    def _phone(self) -> bool:
        """Parcel news go to the phone only with a notify service chosen (never as notifications in HA)."""
        service = str(self.opts.get(CONF_DIGEST_NOTIFY) or "").removeprefix("notify.")
        return (
            self._notify is not None
            and bool(service)
            and bool(self.opts.get(CONF_PARCEL_NOTIFY, DEFAULT_PARCEL_NOTIFY))
            and self._hass.services.has_service("notify", service)
        )

    def _send_soon(self, title: str, message: str, *, tag: str, actions: list[tuple[str, str]] | None = None) -> None:
        notify = self._notify
        if notify is None:
            return

        async def send() -> None:
            try:
                await notify(title, message, actions=actions, tag=tag, url=PANEL_PARCELS)
            except Exception as err:  # noqa: BLE001 - a failed push must not break reading the mails
                _LOGGER.debug("Parcels: the notification failed: %s", err)

        self._hass.async_create_task(send(), "frieda_postfach_parcel_notify")

    def _label(self, p: dict[str, Any]) -> str:
        """What a parcel is called in a message: the first thing in it, and its shop (or carrier)."""
        listed, _more, _kind = self.parcel_items(p)
        first = str(listed[0]["name"]) if listed else ""
        if len(first) > 40:
            first = first[:39].rstrip() + "…"
        shop = p.get("shop_set") or p.get("shop") or p.get("shop_hint") or shipping.carrier_name(p.get("carrier"))
        return " – ".join(x for x in (first, shop) if x) or ("Ein Paket" if self._de else "A parcel")

    def _weekday(self, iso: str) -> str:
        try:
            day = date.fromisoformat(iso)
        except ValueError:
            return iso
        today = dt_util.now().date()
        if day == today:
            return "heute" if self._de else "today"
        if day == today + timedelta(days=1):
            return "morgen" if self._de else "tomorrow"
        names = (
            ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
            if self._de
            else ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        )
        return (
            f"{names[day.weekday()]} {day.day}.{day.month}."
            if self._de
            else f"{names[day.weekday()]} {day.month}/{day.day}"
        )

    def _pickup_lines(self, p: dict[str, Any]) -> list[str]:
        place = p.get("place") or {}
        de = self._de
        return [
            x
            for x in (
                ", ".join(str(v) for v in (place.get("name"), place.get("address")) if v),
                (f"Abholcode: {place['code']}" if de else f"Pick-up code: {place['code']}")
                if place.get("code")
                else "",
                (
                    f"Abholen bis {self._weekday(str(place['until']))}"
                    if de
                    else f"Pick up by {self._weekday(str(place['until']))}"
                )
                if place.get("until")
                else "",
            )
            if x
        ]

    def _morning_due(self) -> bool:
        """The morning message of today is still to come (then a parcel out for delivery waits for it)."""
        clock = str(self.opts.get(CONF_PARCEL_MORNING, DEFAULT_PARCEL_MORNING) or "")
        return bool(clock) and self.morning_sent != dt_util.now().date().isoformat()

    def _tell(self, p: dict[str, Any], status: str, before: str | None, reminder: str | None) -> None:
        """One message per news that needs the user: arrived (and where), to pick up (with code and last day), a
        problem, overdue, the last day to pick up; "comes today" only when the morning message did not name it."""
        if not self._phone() or p.get("kind") == "return":
            return
        de = self._de
        label = self._label(p)
        told = list(p.get("told") or [])
        arrived = ("parcel", "Abgeholt" if de else "Picked up")
        came = ("parcel", "Ist angekommen" if de else "It came")
        tag = f"frieda_parcel_{p['id']}"
        if reminder == "pickup_due":
            self._send_soon(
                "Letzter Abholtag" if de else "Last day to pick up",
                "\n".join([label, *self._pickup_lines(p)]),
                tag=tag,
                actions=[(f"{arrived[0]}_{p['id']}", arrived[1])],
            )
        elif reminder == "late":
            self._send_soon(
                "Paket überfällig" if de else "Parcel overdue",
                f"{label}\n"
                + ("Es sollte schon da sein. Ist es angekommen?" if de else "It should be here by now. Did it come?"),
                tag=tag,
                actions=[(f"{came[0]}_{p['id']}", came[1])],
            )
        elif reminder:
            return
        elif status == "delivered":
            where = {
                "mailbox": ("Liegt im Briefkasten" if de else "In the mailbox"),
                "neighbor": ("Liegt beim Nachbarn" if de else "With a neighbour"),
                "doorstep": ("Liegt am Ablageort" if de else "Left at the agreed spot"),
            }.get(str((p.get("place") or {}).get("kind")), "Zugestellt" if de else "Delivered")
            self._send_soon("Paket angekommen" if de else "Parcel arrived", f"{label}\n{where}", tag=tag)
        elif status == "pickup":
            self._send_soon(
                "Paket zum Abholen" if de else "Parcel to pick up",
                "\n".join([label, *self._pickup_lines(p)]),
                tag=tag,
                actions=[(f"{arrived[0]}_{p['id']}", arrived[1])],
            )
        elif status == "problem":
            self._send_soon(
                "Problem mit einem Paket" if de else "A parcel has a problem",
                f"{label}\n" + ("Die Zustellung hat nicht geklappt." if de else "The delivery did not work out."),
                tag=tag,
            )
        elif status == "out_for_delivery" and before != status:
            today = f"today:{dt_util.now().date().isoformat()}"
            if today in told or self._morning_due():
                return  # named in the morning message (or it will be)
            p["told"] = [*told, today][-6:]
            window = f" ({p['window']})" if p.get("window") else ""
            self._send_soon("Kommt heute" if de else "Coming today", f"{label}{window}", tag=tag)

    def _morning(self) -> bool:
        """Once in the morning: the parcels that come today and those waiting to be picked up, in one message."""
        clock = str(self.opts.get(CONF_PARCEL_MORNING, DEFAULT_PARCEL_MORNING) or "")
        match = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", clock)
        now = dt_util.now()
        today = now.date().isoformat()
        if match is None or self.morning_sent == today:
            return False
        start = now.replace(hour=int(match[1]) % 24, minute=int(match[2]) % 60, second=0, microsecond=0)
        if not start <= now < start + timedelta(hours=MORNING_HOURS):
            return False
        self.morning_sent = today
        if not self._phone():
            return True
        de = self._de
        coming = [
            p
            for p in self.packages
            if p.get("kind") != "return"
            and (
                p.get("status") == "out_for_delivery"
                or (p.get("eta") == today and p.get("status") in ("in_transit", "ordered"))
            )
        ]
        waiting = [p for p in self.packages if p.get("status") == "pickup" and p.get("kind") != "return"]
        if not coming and not waiting:
            return True
        lines: list[str] = []
        for p in coming:
            lines.append(f"• {self._label(p)}" + (f" ({p['window']})" if p.get("window") else ""))
            p["told"] = [*(p.get("told") or []), f"today:{today}"][-6:]
        for p in waiting:
            place = p.get("place") or {}
            more = ", ".join(
                x
                for x in (
                    str(place.get("name") or ""),
                    (f"bis {self._weekday(str(place['until']))}" if de else f"by {self._weekday(str(place['until']))}")
                    if place.get("until")
                    else "",
                )
                if x
            )
            lines.append(f"• {'Abholen' if de else 'Pick up'}: {self._label(p)}" + (f" ({more})" if more else ""))
        if de:
            title = "Heute kommt 1 Paket" if len(coming) == 1 else f"Heute kommen {len(coming)} Pakete"
            if not coming:
                title = "1 Paket zum Abholen" if len(waiting) == 1 else f"{len(waiting)} Pakete zum Abholen"
        else:
            title = "1 parcel comes today" if len(coming) == 1 else f"{len(coming)} parcels come today"
            if not coming:
                title = "1 parcel to pick up" if len(waiting) == 1 else f"{len(waiting)} parcels to pick up"
        self._send_soon(title, "\n".join(lines), tag="frieda_parcels_morning")
        return True

    async def async_parcels_home(self) -> None:
        """The user came home: what waits at the neighbour's or at a pick-up place (once per parcel)."""
        await self.async_load()
        if not self._phone():
            return
        de = self._de
        lines: list[str] = []
        async with self._lock:
            self._prune_parcels()
            for p in self.packages:
                kind = (p.get("place") or {}).get("kind")
                if p.get("status") == "delivered" and kind == "neighbor":
                    what = "beim Nachbarn" if de else "at a neighbour's"
                elif p.get("status") == "pickup":
                    where = (p.get("place") or {}).get("name")
                    what = (
                        (f"zum Abholen{f' ({where})' if where else ''}")
                        if de
                        else f"to pick up{f' ({where})' if where else ''}"
                    )
                else:
                    continue
                tag = f"home:{p.get('status')}"
                if tag in (p.get("told") or []):
                    continue
                p["told"] = [*(p.get("told") or []), tag][-6:]
                lines.append(f"• {self._label(p)}: {what}")
            if not lines:
                return
            await self._save()
        self._send_soon("Wartet auf dich" if de else "Waiting for you", "\n".join(lines), tag="frieda_parcels_home")

    # ------------------------------------------------------ parcels added by hand
    async def async_parcel_add(self, number: str, *, carrier: str | None = None, name: str = "") -> dict[str, Any]:
        """A tracking number the user typed (a parcel without a mail: from a person, a marketplace). Its mails join
        it by the number if they come; DHL's live status follows it with a key."""
        await self.async_load()
        clean = shipping.clean_number(number)
        if clean is None:
            raise ValueError("Das ist keine Sendungsnummer" if self._de else "That is not a tracking number")
        if carrier and carrier not in shipping.CARRIERS:
            raise ValueError(f"Unknown carrier: {carrier}")
        carrier = carrier or next(iter(shipping.carriers_for_number(clean)), None)
        keys = _number_keys([clean])
        if any(set(keys) & set(p.get("keys") or []) for p in self.packages):
            raise ValueError(
                "Dieses Paket steht schon in der Liste" if self._de else "This parcel is on the list already"
            )
        before = self._snapshot()
        now = dt_util.now().isoformat(timespec="seconds")
        parcel = {
            "id": _id(*keys),
            "kind": "parcel",
            "keys": keys,
            "carrier": carrier,
            "number": clean,
            "shop": None,
            "shop_set": re.sub(r"\s+", " ", name).strip()[:60] or None,
            "order": None,
            "domain": "",
            "status": "in_transit",
            "eta": None,
            "window": None,
            "subject": "",
            "updated": now,
            "mails": [],
            "manual": now,
        }
        async with self._lock:
            self.packages.append(parcel)
            self._live_at = 0.0  # DHL is asked at the next look
            self._remember(before)
            await self._save()
        return parcel

    def live_key_changed(self, options: dict[str, Any]) -> bool:
        """The options changed only in DHL's key: taken over at once, without restarting the account (the panel
        stays where it is). False when anything else changed: then the account starts again."""
        old = {k: v for k, v in self.opts.items() if k != CONF_DHL_API_KEY}
        new = {k: v for k, v in options.items() if k != CONF_DHL_API_KEY}
        if old != new:
            return False
        if self.opts.get(CONF_DHL_API_KEY) != options.get(CONF_DHL_API_KEY):
            self.opts[CONF_DHL_API_KEY] = options.get(CONF_DHL_API_KEY)
            self.live_error = None
            self._live_at = 0.0  # DHL is asked at the next look
        return True

    async def async_live_now(self, session: Any, check: str) -> None:
        """Right after a key was saved: what the check said, and DHL asked for the open parcels now."""
        await self.async_load()
        now = dt_util.now().isoformat(timespec="seconds")
        self.live_error = None if check == "ok" else check
        if check == "ok":
            self.live_checked = now
        key = str(self.opts.get(CONF_DHL_API_KEY) or "").strip()
        if check == "ok" and key:
            async with self._lock:
                self._live_at = time.time()
                if await self._live(session, key):
                    await self._save()

    async def async_live_offer_off(self) -> None:
        await self.async_load()
        self.live_offer_off = True
        await self._save()

    def _learn(self, parcel: dict[str, Any], delivered: str) -> None:
        """How many days a parcel took from its first shipping mail to its delivery, per carrier and per shop."""
        sources = sorted(parcel.get("sources") or [], key=lambda x: str(x.get("date") or ""))
        shipped = next((x for x in sources if x.get("status") in ("in_transit", "out_for_delivery", "pickup")), None)
        start = dt_util.parse_datetime(str((shipped or {}).get("date") or ""))
        end = dt_util.parse_datetime(str(delivered or ""))
        if (parcel.get("kind") or "parcel") != "parcel" or start is None or end is None or not sources:
            return
        days = (dt_util.as_local(end).date() - dt_util.as_local(start).date()).days
        if not 0 <= days <= 30:
            return
        first = str(sources[0].get("message_id") or parcel["id"])
        for key in _learn_keys(parcel):
            seen = self.parcel_learn.pop(key, {})  # popped and put back: the newest keys come last
            seen[first] = days
            self.parcel_learn[key] = dict(list(seen.items())[-LEARN_SAMPLES:])

    def _guess_eta(self, parcel: dict[str, Any]) -> str | None:
        """The expected day of a parcel on its way without one: its first shipping mail plus the usual days of its
        shop (else its carrier), once Frieda saw at least two deliveries."""
        if parcel.get("status") != "in_transit" or parcel.get("eta") or (parcel.get("kind") or "parcel") != "parcel":
            return None
        sources = sorted(parcel.get("sources") or [], key=lambda x: str(x.get("date") or ""))
        shipped = next((x for x in sources if x.get("status") == "in_transit"), None)
        start = dt_util.parse_datetime(str((shipped or {}).get("date") or ""))
        if start is None:
            return None
        for key in _learn_keys(parcel):
            days = sorted((self.parcel_learn.get(key) or {}).values())
            if len(days) >= 2:
                guess = dt_util.as_local(start).date() + timedelta(days=days[len(days) // 2])
                return max(guess, dt_util.now().date()).isoformat()
        return None

    def _shop_guess(self, parcel: dict[str, Any]) -> dict[str, Any] | None:
        """A carrier's parcel without a shop: the one open order of the days before it (to join with a tap)."""
        if parcel.get("shop") or parcel.get("shop_set") or parcel.get("shop_hint") or parcel.get("kind") == "return":
            return None
        first = dt_util.parse_datetime(str(((parcel.get("sources") or [{}])[0]).get("date") or ""))
        if first is None:
            return None
        found = []
        for o in self.packages:
            when = dt_util.parse_datetime(str(o.get("updated") or ""))
            if (
                o is parcel
                or not o.get("shop")
                or o.get("number")
                or o.get("status") in DONE
                or (o.get("kind") or "parcel") != "parcel"
                or when is None
                or not timedelta(days=-2) < first - when < timedelta(days=PACKAGE_GUESS_DAYS)
            ):
                continue
            found.append(o)
        return {"id": found[0]["id"], "shop": found[0]["shop"]} if len(found) == 1 else None

    def _prune_parcels(self) -> None:
        now = dt_util.now()
        keep = []
        for p in self.packages:
            updated = dt_util.parse_datetime(p.get("updated") or "")
            age = now - updated if updated is not None else timedelta(days=999)
            if age > timedelta(days=PACKAGE_DAYS):
                continue
            if p.get("status") in DONE and age > timedelta(days=PACKAGE_DELIVERED_DAYS):
                continue
            quiet = self._quiet_from(p)
            if quiet is not None and self._silent(p) and now - quiet > timedelta(days=PACKAGE_DELIVERED_DAYS):
                continue  # taken as delivered, and that was two days ago
            keep.append(p)
        self.packages = keep

    @staticmethod
    def _quiet_from(p: dict[str, Any]) -> datetime | None:
        """From when a parcel on its way counts as quiet (no news for longer than expected); None: not on its way."""
        status = p.get("status")
        updated = dt_util.parse_datetime(p.get("updated") or "")
        if status == "return_received" and updated is not None:
            start = updated + timedelta(days=PACKAGE_REFUND_DAYS)  # the money should be there by now
            waiting = dt_util.parse_datetime(p.get("waiting") or "")
            return max(start, waiting + timedelta(days=PACKAGE_WAIT_DAYS)) if waiting is not None else start
        if status not in ("in_transit", "out_for_delivery") or updated is None:
            return None
        if status == "out_for_delivery":
            start = dt_util.start_of_local_day(dt_util.as_local(updated)) + timedelta(days=1)
        elif p.get("eta"):
            try:
                due = date.fromisoformat(str(p["eta"]))
            except ValueError:
                due = dt_util.as_local(updated).date()
            start = dt_util.start_of_local_day(due) + timedelta(days=PACKAGE_QUIET_AFTER_ETA)
        else:
            start = updated + timedelta(days=PACKAGE_QUIET_DAYS)
        waiting = dt_util.parse_datetime(p.get("waiting") or "")
        if waiting is not None:
            start = max(start, waiting + timedelta(days=PACKAGE_WAIT_DAYS))
        return start

    def _silent(self, p: dict[str, Any]) -> bool:
        return p.get("kind") != "return" and bool(p.get("shop_domain")) and p["shop_domain"] in self.parcel_silent

    def _quiet_view(self, p: dict[str, Any], view: dict[str, Any], now: datetime) -> dict[str, Any]:
        """A quiet parcel: from a shop that never writes on delivery it counts as delivered, else Frieda asks."""
        view["arrived"] = p.get("arrived")  # "you": the user said it came
        view["quiet"] = None  # days without news, when Frieda asks whether it came
        quiet = self._quiet_from(p)
        if quiet is None or now < quiet:
            return view
        if self._silent(p):
            view.update(status="delivered", window=None, arrived="assumed")
        else:
            updated = dt_util.parse_datetime(p.get("updated") or "")
            view["quiet"] = max(1, (now - updated).days) if updated is not None else PACKAGE_QUIET_DAYS
        return view

    # ----------------------------------------------- parcels, corrected by hand
    @staticmethod
    def _settle(parcel: dict[str, Any]) -> None:
        """A parcel from its mails again (after merging or splitting): the newest mail tells the status."""
        sources = sorted(parcel.get("sources") or [], key=lambda x: str(x.get("date") or ""))
        if not sources:
            return
        keys: list[str] = []
        for x in sources:
            keys += _number_keys(x.get("numbers") or [])
            if x.get("order"):
                keys.append(_order_key(x))
            keys.append(f"mail:{x.get('message_id')}")
        first = lambda key: next((x.get(key) for x in sources if x.get(key)), None)  # noqa: E731
        newest = sources[-1]
        with_eta = [x for x in sources if x.get("eta")]
        numbers = [n for x in sources for n in x.get("numbers") or []]
        shop_source = next((x for x in sources if x.get("shop")), None)
        with_carrier = [x for x in sources if x.get("carrier") and x.get("numbers")]
        hints = [x.get("shop_hint") for x in sources if x.get("shop_hint")]
        parcel.update(
            kind=newest.get("kind") or "parcel",
            place=newest.get("place"),
            shop_hint=hints[-1] if hints else None,
            keys=list(dict.fromkeys(keys)),
            mails=[x.get("message_id") for x in sources][-10:],
            carrier=with_carrier[-1].get("carrier") if with_carrier else first("carrier"),
            number=numbers[0] if numbers else None,
            shop=shop_source.get("shop") if shop_source else None,
            shop_domain=shop_source.get("domain") if shop_source else None,
            order=first("order"),
            status=newest.get("status"),
            subject=newest.get("subject") or "",
            updated=newest.get("date") or "",
            eta=with_eta[-1].get("eta") if with_eta else None,
            window=None if newest.get("status") == "delivered" else (with_eta[-1].get("window") if with_eta else None),
        )

    def _parcel(self, parcel_id: str) -> dict[str, Any]:
        from .actions import ActionError  # noqa: PLC0415

        parcel = next((p for p in self.packages if p["id"] == parcel_id), None)
        if parcel is None:
            raise ActionError("This parcel is no longer on the list")
        return parcel

    async def async_parcel_merge(self, parcel_id: str, into_id: str) -> None:
        """Two parcels are one (an update Frieda took for a new parcel)."""
        await self.async_load()
        before = self._snapshot()
        parcel, target = self._parcel(parcel_id), self._parcel(into_id)
        if parcel is not target:
            self._fix("merge", parcel, into=target)
            self._merge_into(parcel, target)
        self._remember(before)
        await self._save()

    def _merge_into(self, parcel: dict[str, Any], target: dict[str, Any]) -> None:
        merged = {x.get("message_id"): x for x in [*(target.get("sources") or []), *(parcel.get("sources") or [])]}
        target["sources"] = sorted(merged.values(), key=lambda x: str(x.get("date") or ""))[-10:]
        self._settle(target)
        target["keys"] = list(dict.fromkeys([*target["keys"], *(parcel.get("keys") or [])]))
        self.packages.remove(parcel)

    async def async_parcel_split(self, parcel_id: str, message_id: str) -> None:
        """One mail of a parcel is about another parcel: it becomes a parcel of its own."""
        from .actions import ActionError  # noqa: PLC0415

        await self.async_load()
        before = self._snapshot()
        parcel = self._parcel(parcel_id)
        sources = parcel.get("sources") or []
        moving = [x for x in sources if x.get("message_id") == message_id]
        if not moving or len(sources) < 2:
            raise ActionError("This mail cannot be split off")
        others = [x["message_id"] for x in sources if x.get("message_id") and x["message_id"] != message_id]
        self.parcel_fixes.append({"op": "split", "mails": [message_id], "from": others, "at": _now_iso()})
        self._split_off(parcel, message_id)
        self._remember(before)
        await self._save()

    def _split_off(self, parcel: dict[str, Any], message_id: str) -> None:
        sources = parcel.get("sources") or []
        moving = [x for x in sources if x.get("message_id") == message_id]
        parcel["sources"] = [x for x in sources if x.get("message_id") != message_id]
        self._settle(parcel)
        own = {"id": _id("split", message_id), "keys": [], "mails": [], "sources": moving}
        self._settle(own)
        own["keys"] = [k for k in own["keys"] if k not in parcel["keys"] or k.startswith("mail:")]
        parcel["keys"] = [k for k in parcel["keys"] if k not in own["keys"]]
        self.packages.append(own)

    def _fix(self, op: str, parcel: dict[str, Any], *, into: dict[str, Any] | None = None) -> None:
        """Remember a correction by the Message-IDs of the parcel's mails (and of the parcel it went into)."""
        mids = lambda p: [x["message_id"] for x in p.get("sources") or [] if x.get("message_id")]  # noqa: E731
        fix: dict[str, Any] = {"op": op, "mails": mids(parcel), "at": _now_iso()}
        if into is not None:
            fix["into"] = mids(into)
        if fix["mails"]:
            self.parcel_fixes.append(fix)
            self.parcel_fixes = self.parcel_fixes[-MAX_FIXES:]

    def _apply_fixes(self) -> bool:
        """The corrections by hand again, after mails were read (again): a parcel built anew from the same mails
        is merged, split, left out, delivered or waiting as the user said. Newer mails than a correction still count."""
        changed = False
        old = dt_util.now() - timedelta(days=3 * PACKAGE_DAYS)  # their mails are not read any more
        self.parcel_fixes = [
            f for f in self.parcel_fixes if (dt_util.parse_datetime(str(f.get("at") or "")) or dt_util.now()) > old
        ]

        def holding(mails: list[str]) -> list[dict[str, Any]]:
            wanted = set(mails)
            return [p for p in self.packages if wanted & {x.get("message_id") for x in p.get("sources") or []}]

        # per mail only its newest merge or split counts (a split after a merge takes the mail out again, and back)
        last = {m: i for i, f in enumerate(self.parcel_fixes) if f.get("op") in ("merge", "split") for m in f["mails"]}
        for i, fix in enumerate(self.parcel_fixes):
            op, mails = fix.get("op"), list(fix.get("mails") or [])
            if op in ("merge", "split"):
                mails = [m for m in mails if last.get(m) == i]
                if not mails:
                    continue
            if op == "merge":
                targets = holding(list(fix.get("into") or []))
                if not targets:
                    continue
                for parcel in holding(mails):
                    if parcel is not targets[0] and parcel in self.packages:
                        self._merge_into(parcel, targets[0])
                        changed = True
            elif op == "split":
                rest = set(fix.get("from") or [])
                for parcel in holding(mails):
                    # only from the parcel it was split from: the split-off one may get updates of its own
                    if rest & {x.get("message_id") for x in parcel.get("sources") or []}:
                        self._split_off(parcel, mails[0])
                        changed = True
            elif op == "none":
                for parcel in holding(mails):
                    if {x.get("message_id") for x in parcel.get("sources") or []} <= set(mails):
                        self.packages.remove(parcel)  # only the mails the user saw: a new mail may be a parcel
                        changed = True
            elif op == "shop":
                for parcel in holding(mails):
                    if parcel.get("shop_set") != fix.get("name"):
                        parcel["shop_set"] = fix.get("name") or None
                        changed = True
            elif op in ("arrived", "waiting"):
                at = dt_util.parse_datetime(str(fix.get("at") or ""))
                for parcel in holding(mails):
                    updated = dt_util.parse_datetime(str(parcel.get("updated") or ""))
                    if at is None or (updated is not None and updated > at):
                        continue  # a newer mail of the parcel tells more than the old answer
                    if op == "arrived" and parcel.get("status") not in DONE:
                        parcel.update(status=_done_for(parcel), window=None, arrived="you")
                        parcel.pop("waiting", None)
                        changed = True
                    elif op == "waiting" and parcel.get("status") not in DONE and not parcel.get("waiting"):
                        parcel["waiting"] = fix.get("at")
                        changed = True
        return changed

    async def async_parcel_ignore(self, parcel_id: str, *, sender: bool) -> None:
        """Not a parcel; sender: its sender never sends parcels (its shipping-like mails are not read any more)."""
        await self.async_load()
        before = self._snapshot()
        parcel = self._parcel(parcel_id)
        self._fix("none", parcel)
        if sender:
            for x in [*(parcel.get("sources") or []), parcel]:
                domain = x.get("domain")
                # a relay or a mail provider stands for many senders: only this one address is meant
                key = domain if shipping.is_shop_domain(domain) else str(x.get("sender") or "").lower()
                if key and key not in self.parcel_ignored:
                    self.parcel_ignored.append(key)
        self.packages.remove(parcel)
        self._remember(before)
        await self._save()

    async def async_parcel_arrived(self, parcel_id: str) -> None:
        """The user says a parcel came. Was it quiet, its shop never writes on delivery: the next ones are taken as
        delivered when they go quiet."""
        await self.async_load()
        before = self._snapshot()
        parcel = self._parcel(parcel_id)
        quiet = self._quiet_from(parcel)
        shop = parcel.get("shop_domain")
        carriers = [d for _name, domains, _numbers, _url in shipping.CARRIERS.values() for d in domains]
        carrier = bool(shop) and any(shop == d or shop.endswith(f".{d}") for d in carriers)
        returned = parcel.get("kind") == "return"
        if (
            quiet is not None
            and not returned
            and dt_util.now() >= quiet
            and shop
            and shipping.is_shop_domain(shop)
            and not carrier
            and shop not in self.parcel_silent
        ):
            self.parcel_silent.append(shop)  # a carrier is never "silent": it writes for other shops' parcels
        self._fix("arrived", parcel)
        now = dt_util.now().isoformat(timespec="seconds")
        if parcel.get("status") not in DONE:
            self._learn(parcel, now)
        parcel.update(status=_done_for(parcel), window=None, arrived="you", updated=now)
        parcel.pop("waiting", None)
        self._remember(before)
        await self._save()

    async def async_parcel_shop(self, parcel_id: str, name: str) -> None:
        """The shop of a parcel, named by the user (kept when the mails are read again); empty: Frieda's own."""
        await self.async_load()
        before = self._snapshot()
        parcel = self._parcel(parcel_id)
        name = re.sub(r"\s+", " ", name).strip()[:60]
        self._fix("shop", parcel)
        if self.parcel_fixes and self.parcel_fixes[-1].get("op") == "shop":
            self.parcel_fixes[-1]["name"] = name
        parcel["shop_set"] = name or None
        self._remember(before)
        await self._save()

    async def async_parcel_waiting(self, parcel_id: str) -> None:
        """Not there yet: the parcel stays on its way, and Frieda asks again in a few days."""
        await self.async_load()
        before = self._snapshot()
        parcel = self._parcel(parcel_id)
        self._fix("waiting", parcel)
        parcel["waiting"] = dt_util.now().isoformat(timespec="seconds")
        self._remember(before)
        await self._save()

    @staticmethod
    def parcel_items(p: dict[str, Any]) -> tuple[list[dict[str, Any]], int, str | None]:
        """What is in a parcel: the items its shipping mails list (or name from the order), else the order's items.

        Returns (items, how many more were only counted, "parcel" or "order")."""
        sources = sorted(p.get("sources") or [], key=lambda x: str(x.get("date") or ""))
        for kind, picked in (
            ("parcel", [x for x in sources if x.get("status") != "ordered" and x.get("items")]),
            ("order", [x for x in sources if x.get("status") == "ordered" and x.get("items")]),
        ):
            if not picked:
                continue
            out: dict[str, dict[str, Any]] = {}
            for x in picked:
                for item in x.get("items") or []:
                    key = str(item.get("name")).lower()
                    # a full name wins over the one cut off in a subject
                    if key not in out or (out[key].get("short") and not item.get("short")):
                        out[key] = item
            more = max((int(x.get("more") or 0) for x in picked), default=0)
            listed = [{k: i.get(k) for k in ("name", "qty", "price")} for i in out.values()]
            return listed[:12], more + max(0, len(out) - 12), kind
        return [], 0, None

    @staticmethod
    def parcel_view(p: dict[str, Any]) -> dict[str, Any]:
        """A parcel as the panel, the sensor and the tool show it.

        The link is the carrier's tracking page, else the shop's order page – both built from their own addresses.
        """
        track = shipping.tracking_url(p.get("carrier"), p.get("number"))
        shop = None if track else shipping.shop_url(p.get("shop_domain"), p.get("order"))
        listed, more, kind = Insights.parcel_items(p)
        senders = [str(x.get("sender") or "") for x in p.get("sources") or [] if x.get("shop")]
        return {
            "id": p["id"],
            "kind": p.get("kind") or "parcel",
            "carrier": shipping.carrier_name(p.get("carrier")),
            "number": p.get("number"),
            "url": track or shop,
            "link": "carrier" if track else "shop" if shop else None,
            "shop": p.get("shop_set") or p.get("shop") or p.get("shop_hint"),
            "shop_set": bool(p.get("shop_set")),
            "place": p.get("place"),  # pick-up: {kind, name, address, code, until}; delivered: {kind}
            "late": _late_days(p, dt_util.now().date()),
            "manual": bool(p.get("manual")),  # added by hand (a tracking number without a mail)
            "live": {k: (p.get("live") or {}).get(k) for k in ("text", "at")}
            if (p.get("live") or {}).get("text")
            else None,  # days after the expected day, still on its way
            # to ask the shop (a draft the user sends): its own address, not a no-reply one
            "ask_to": next((a for a in reversed(senders) if a and not AUTOMATED.search(a)), None),
            "order": p.get("order"),
            "status": p.get("status"),
            "eta": p.get("eta"),
            "window": p.get("window"),
            "subject": p.get("subject"),
            "updated": p.get("updated"),
            "senders": sorted({x.get("domain") for x in p.get("sources") or [] if x.get("domain")}),
            "items": listed,  # what is in it: [{name, qty, price}]
            "items_more": more,  # only counted ("and 2 more")
            "items_from": kind,  # "parcel": its shipping mails; "order": the order (which parcel is not known)
            "sources": [
                {
                    "message_id": x.get("message_id"),
                    "subject": x.get("subject"),
                    "date": x.get("date"),
                    "status": x.get("status"),
                    "number": (x.get("numbers") or [None])[0],
                    "order": x.get("order"),
                    "eta": x.get("eta"),
                    "shop_hint": x.get("shop_hint"),
                    "place": (x.get("place") or {}).get("kind"),
                    "items": [str(i.get("name")) for i in x.get("items") or []],
                }
                for x in p.get("sources") or []
            ],
        }

    def parcels(self) -> list[dict[str, Any]]:
        """The parcels to show: on their way first, the expected day next; delivered ones for two days."""
        self._prune_parcels()
        now = dt_util.now()
        listed = [
            self._quiet_view(
                p, {**self.parcel_view(p), "eta_guess": self._guess_eta(p), "shop_guess": self._shop_guess(p)}, now
            )
            for p in self.packages
        ]
        self._order_parts(listed)
        return sorted(listed, key=lambda p: (PACKAGE_ORDER.get(p["status"] or "", 9), p["eta"] or "9999", p["updated"]))

    @staticmethod
    def _order_parts(listed: list[dict[str, Any]]) -> None:
        """Several parcels of one order: "part 2 of 3", and how many of them came."""
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for v in listed:
            if v.get("order") and v.get("kind") != "return":
                groups.setdefault((shipping.shop_key(v.get("shop")), str(v["order"])), []).append(v)
        for group in groups.values():
            if len(group) < 2:
                continue
            group.sort(key=lambda v: min((str(x.get("date") or "") for x in v.get("sources") or []), default=""))
            done = sum(1 for v in group if v.get("status") in DONE)
            for n, v in enumerate(group, 1):
                v["part"] = {"n": n, "of": len(group), "done": done}

    # --------------------------------------------------------------- the week
    def _numbers(self, start: float, end: float) -> dict[str, Any]:
        """Mails, mails the rules acted on and the AI's accuracy between two times (for a week of the trend)."""
        lines = [i for i in self._activity.items if start <= _ts(i.get("time")) < end]
        ratings = [r for r in (self.sorter.ratings if self.sorter else []) if start <= _ts(r.get("time")) < end]
        corrected = sum(1 for r in ratings if r.get("corrected") and r.get("corrected") != r.get("category"))
        return {
            "mails": len(lines),
            "rules": sum(1 for i in lines if i.get("rules")),
            "accuracy": round(100 * (len(ratings) - corrected) / len(ratings)) if ratings else None,
        }

    def trend(self, now: datetime) -> list[dict[str, Any]]:
        """The completed calendar weeks before (kept, since the activity forgets after 30 days) and these 7 days.

        A completed week is noted once while the activity still holds all of it; a week before Frieda Postfach knew
        anything (the first one) is left out instead of being shown too low.
        """
        monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        oldest = min((_ts(i.get("time")) for i in self._activity.items), default=now.timestamp())
        changed = False
        for back in range(1, 5):  # the activity's 30 days hold up to four completed weeks
            start = monday - timedelta(weeks=back)
            key = "{}-W{:02d}".format(*start.isocalendar()[:2])
            if key in self.weeks or start.timestamp() < oldest - 86400 or now - start > timedelta(days=29):
                continue
            self.weeks[key] = self._numbers(start.timestamp(), (start + timedelta(weeks=1)).timestamp())
            changed = True
        if changed:
            self.weeks = dict(sorted(self.weeks.items())[-KEEP_WEEKS:])
            self._store.async_delay_save(self._data, 30)
        points = [{"week": k, **v} for k, v in sorted(self.weeks.items())[-(TREND_WEEKS - 1) :]]
        end = now.timestamp()
        return [*points, {"week": "now", **self._numbers(end - 7 * 86400, end + 1)}]

    def week(self, now: datetime | None = None) -> dict[str, Any]:
        """The last seven days, and the seven before for comparison."""
        now = now or dt_util.now()
        end = now.timestamp()
        start, before = end - 7 * 86400, end - 14 * 86400
        lines = [i for i in self._activity.items if start <= _ts(i.get("time")) <= end]
        earlier = sum(1 for i in self._activity.items if before <= _ts(i.get("time")) < start)
        ratings = [r for r in (self.sorter.ratings if self.sorter else []) if start <= _ts(r.get("time")) <= end]
        corrected = sum(1 for r in ratings if r.get("corrected") and r.get("corrected") != r.get("category"))
        senders = Counter(email_of(i.get("from")) for i in lines if email_of(i.get("from")))
        unread = sum(
            1
            for i in lines
            if (i.get("state") or {}).get("seen") is False and (i.get("state") or {}).get("mailbox") is not None
        )
        return {
            "from": datetime.fromtimestamp(start, now.tzinfo).isoformat(timespec="seconds"),
            "to": now.isoformat(timespec="seconds"),
            "mails": len(lines),
            "mails_before": earlier,
            "by_rules": sum(1 for i in lines if i.get("rules")),
            "by_ai": sum(
                1 for i in lines if (i.get("ai") or {}).get("category") and not (i.get("ai") or {}).get("held")
            ),
            "rated": len(ratings),
            "corrected": corrected,
            "accuracy": round(100 * (len(ratings) - corrected) / len(ratings)) if ratings else None,
            "unread": unread,
            "top_senders": [{"sender": s, "count": n} for s, n in senders.most_common(3)],
            "waiting": len(self.followups),
            "proposals": len(self.open_proposals()),
            "never_opened": sum(1 for s in self.subscriptions if s.get("never_opened") and not s.get("unsubscribed")),
            "parcels": sum(1 for p in self.packages if p.get("status") not in NOT_ON_THE_WAY),
            "trend": self.trend(now),
        }

    def week_text(self, week: dict[str, Any]) -> tuple[str, str]:
        de = self._de
        parts = [
            (f"{week['mails']} Mails angekommen" if de else f"{week['mails']} e-mails arrived")
            + (f" (Woche davor: {week['mails_before']})" if de else f" (week before: {week['mails_before']})"),
        ]
        if week["by_rules"]:
            parts.append(f"Regeln: {week['by_rules']}" if de else f"Rules: {week['by_rules']}")
        if week["rated"]:
            parts.append(
                f"KI: {week['rated']} sortiert, {week['accuracy']} % richtig"
                if de
                else f"AI: {week['rated']} sorted, {week['accuracy']} % right"
            )
        if week["unread"]:
            parts.append(f"Noch ungelesen: {week['unread']}" if de else f"Still unread: {week['unread']}")
        if week["waiting"]:
            parts.append(f"Warten auf Antwort: {week['waiting']}" if de else f"Waiting for a reply: {week['waiting']}")
        if week["proposals"]:
            parts.append(f"Terminvorschläge: {week['proposals']}" if de else f"Calendar proposals: {week['proposals']}")
        if week["never_opened"]:
            parts.append(
                f"Nie geöffnete Newsletter: {week['never_opened']}"
                if de
                else f"Newsletters never opened: {week['never_opened']}"
            )
        return ("Frieda – Wochenrückblick" if de else "Frieda – weekly review"), "\n".join(parts)

    async def async_weekly(self, now: datetime | None = None) -> bool:
        """Send the weekly review on the chosen day (once per week)."""
        now = now or dt_util.now()
        day = str(self.opts.get(CONF_WEEKLY_DAY) or "")
        if day not in WEEKDAYS or WEEKDAYS[now.weekday()] != day or self._notify is None:
            return False
        await self.async_load()
        year, number, _ = now.isocalendar()
        key = f"{year}-W{number:02d}"
        if self.weekly_sent == key:
            return False
        await self.async_followups()
        title, message = self.week_text(self.week(now))
        await self._notify(title, message, tag="frieda_postfach_week")
        self.weekly_sent = key
        await self._save()
        return True

    def important_unread(self, limit: int = 15) -> list[dict[str, Any]]:
        """Today's mail that is important (AI rating or an important sender) and still unread, newest first."""
        today = dt_util.now().date()
        threshold = self.sorter.important_from if self.sorter is not None else 4
        out = []
        for item in sorted(self._activity.items, key=lambda i: _ts(i.get("time")), reverse=True):
            when = dt_util.parse_datetime(str(item.get("time") or ""))
            if when is None or dt_util.as_local(when).date() != today:
                continue
            state = item.get("state") or {}
            if state.get("seen") is not False or state.get("mailbox") is None:
                continue  # read, or not in a folder any more
            ai = item.get("ai") or {}
            vip = bool(item.get("vip")) or self.vip_now(item.get("from"))
            if not vip and int(ai.get("importance") or 0) < threshold:
                continue
            category = self.categories.describe_item(item) if self.categories is not None else None
            out.append(
                {
                    "from": item.get("name") or item.get("from") or "",
                    "subject": item.get("subject") or "",
                    "time": item.get("time"),
                    "folder": state.get("mailbox"),
                    "uid": state.get("uid"),
                    # name, how it was set (ai, known_sender, rule, correction) and the AI's confidence
                    "category": category or ({"name": ai["category"]} if ai.get("category") else None),
                    "importance": ai.get("importance"),
                    "important_sender": vip,
                }
            )
            if len(out) >= limit:
                break
        return out

    def _shop_names(self, domains: list[str]) -> dict[str, str]:
        """How a shop calls itself in its mails, else a name from its address."""
        names: dict[str, str] = {}
        for p in self.packages:
            for x in p.get("sources") or []:
                for key in (x.get("domain"), str(x.get("sender") or "").lower()):
                    if key in domains and x.get("shop"):
                        names[key] = str(x["shop"])[:40]
        return {d: names.get(d) or (d if "@" in d else shipping.domain_label(d)) for d in domains}

    # ------------------------------------------------------------- overview
    async def async_get(self) -> dict[str, Any]:
        """Everything of the tab, with what is known now (the slow looks run in the background)."""
        await self.async_load()
        return {
            "week": self.week(),
            "proposals": self.open_proposals(),
            "followups": self.followups,
            "followups_checked": self.followups_checked,
            "followup_days": int(self.opts.get(CONF_FOLLOWUP_DAYS, DEFAULT_FOLLOWUP_DAYS) or 0),
            "suggestions": self.rule_suggestions(),
            "subscriptions": self.subscriptions,
            "subscriptions_checked": self.subscriptions_checked,
            "parcels": self.parcels(),
            "parcel_ignored": list(self.parcel_ignored),
            "parcel_silent": list(self.parcel_silent),
            "parcel_shop_names": self._shop_names([*self.parcel_ignored, *self.parcel_silent]),
            "parcel_live": "on" if self.opts.get(CONF_DHL_API_KEY) else None,
            # when DHL last answered: the panel shows that the key works
            "parcel_live_checked": self.live_checked
            or max((str((p.get("live") or {}).get("checked") or "") for p in self.packages), default="")
            or None,
            # offer DHL's live status where it helps: open DHL parcels, no key yet, and not declined
            "parcel_live_offer": not self.opts.get(CONF_DHL_API_KEY)
            and not self.live_offer_off
            and any(p.get("carrier") == "dhl" and p.get("status") not in DONE for p in self.packages),
            "parcel_phone": self._phone(),
            # to add a parcel by hand: the carriers whose numbers Frieda knows
            "parcel_carriers": [
                {"id": cid, "name": name} for cid, (name, _d, numbers, _u) in shipping.CARRIERS.items() if numbers
            ],
            "parcel_live_error": self.live_error,
            "vip": {
                "groups": list(self.opts.get(CONF_VIP_GROUPS) or []),
                "senders": len(parse_list(self.opts.get(CONF_VIP_SENDERS))),
                "known": len(self._vips),
                "notify": bool(self.opts.get(CONF_VIP_NOTIFY, DEFAULT_VIP_NOTIFY)),
            },
            "weekly_day": str(self.opts.get(CONF_WEEKLY_DAY) or "") or None,
            "events_calendar": self.opts.get(CONF_EVENTS_CALENDAR) or None,
            "dismissed": {k: len(v) for k, v in self.dismissed.items() if v},
            "undo": self._undo["token"] if self._undo else None,
            "error": self.error,
        }
