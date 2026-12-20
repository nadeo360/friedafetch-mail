"""The categories of the AI sorting for Frieda's mail tools (issue #25 of Frieda).

Frieda asks the extension for ``mail_categories`` (see Frieda's tools_mail.mail_categories): the configured
names, the category of the messages it lists (``annotate``) and where the mails of one category are now
(``locate``). The answers come from the activity (one line per checked message, linked by Message-ID, with the
folder and UID where the message was last seen) overlaid with the current rating (a correction, a re-rating):
the same view as the panel's activity list.

A category is set by the AI (``ai``), by the memory of known senders without asking the AI (``known_sender``), by
a correction of the user or their assistant (``correction``), or by an inbox rule that moved the mail into the
folder of a category (``rule``).
"""

from __future__ import annotations

from typing import Any

from .activity import ActivityLog

OTHER = "other"  # the AI's answer when no category fits (ai.OTHER)


class MailCategories:
    """Read-only view of the AI categories of one account, for Frieda's tools."""

    def __init__(self, activity: ActivityLog, sorter: Any) -> None:
        self._activity = activity
        self._sorter = sorter  # ai.AiSorter

    @property
    def active(self) -> bool:
        """Whether the AI sorting is switched on with an AI entity (only then Frieda offers the categories)."""
        return bool(self._sorter.settings.get("active"))

    def names(self) -> list[str]:
        return [str(c["name"]) for c in self._sorter.categories]

    def canonical(self, name: str) -> str:
        """The configured spelling of a category name (any case), or ValueError."""
        wanted = str(name or "").strip().casefold()
        for known in [*self.names(), OTHER]:
            if known.casefold() == wanted:
                return known
        raise ValueError(f"Unknown category '{name}'. Categories: {', '.join(self.names())}")

    # ------------------------------------------------------------ lookups
    def _ratings(self) -> tuple[dict[str, dict[str, Any]], dict[tuple[Any, Any], dict[str, Any]]]:
        ratings = list(self._sorter.ratings)
        by_mid = {r["message_id"]: r for r in ratings if r.get("message_id")}
        by_uid = {(r.get("mailbox"), r.get("uid")): r for r in ratings}
        return by_mid, by_uid

    def _folders(self) -> dict[str, str]:
        """Folder (case-insensitive) -> the category that moves its mails there."""
        out: dict[str, str] = {}
        for cat in self._sorter.categories:
            if cat.get("move_to"):
                out.setdefault(str(cat["move_to"]).casefold(), str(cat["name"]))
        return out

    def _rows(self) -> list[tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any]]]:
        """(activity line, its current rating, its category) for every line that has a category, newest last."""
        by_mid, by_uid = self._ratings()
        folders = self._folders()
        out = []
        for item in self._activity.items:
            rating = by_mid.get(str(item.get("message_id") or "")) or by_uid.get((item.get("mailbox"), item.get("uid")))
            cat = describe(item, rating, folders)
            if cat is not None:
                out.append((item, rating, cat))
        return out

    def describe_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        """The category of one activity line (For you lists them)."""
        by_mid, by_uid = self._ratings()
        rating = by_mid.get(str(item.get("message_id") or "")) or by_uid.get((item.get("mailbox"), item.get("uid")))
        return describe(item, rating, self._folders())

    def find(self, mailbox: str, uid: int) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any]] | None:
        """The line, rating and category of the message at this folder and UID (as last seen), or None."""
        wanted = (mailbox, int(uid))
        for row in reversed(self._rows()):
            if self._activity.where(row[0]) == wanted:
                return row
        return None

    def find_by_message_id(
        self, message_id: str
    ) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any]] | None:
        for row in reversed(self._rows()):
            if message_id and row[0].get("message_id") == message_id:
                return row
        return None

    # ------------------------------------------------------ Frieda's hook
    def annotate(self, messages: list[dict[str, Any]]) -> None:
        """Add ``category`` to the message summaries whose message the activity knows with a category."""
        by_mid: dict[str, dict[str, Any]] = {}
        by_place: dict[tuple[str, int], dict[str, Any]] = {}
        for item, _rating, cat in self._rows():
            if item.get("message_id"):
                by_mid[str(item["message_id"])] = cat
            if (place := self._activity.where(item)) is not None:
                by_place[place] = cat
        for msg in messages:
            cat = by_mid.get(str(msg.get("message_id") or "")) if msg.get("message_id") else None
            if cat is None and msg.get("uid") is not None:
                try:
                    cat = by_place.get((str(msg.get("mailbox") or "INBOX"), int(msg["uid"])))
                except (TypeError, ValueError):
                    cat = None
            if cat is not None:
                msg["category"] = dict(cat)

    def locate(self, name: str) -> dict[str, Any]:
        """Folder -> UIDs of the mails of a category where they were last seen; ``unlocated``: moved, not found yet."""
        wanted = self.canonical(name).casefold()
        places: dict[str, list[int]] = {}
        unlocated = 0
        for item, _rating, cat in self._rows():
            if str(cat["name"]).casefold() != wanted:
                continue
            place = self._activity.where(item)
            if place is None:
                unlocated += 0 if (item.get("state") or {}).get("searched") else 1  # looked for, found nowhere: gone
                continue
            places.setdefault(place[0], []).append(place[1])
        return {"places": places, "unlocated": unlocated}

    async def async_correct(self, rating_id: str, category: str) -> dict[str, Any]:
        """A correction (or confirmation) by the assistant: like one in the panel, without running any action."""
        return await self._sorter.async_correct(rating_id, category, by="assistant")

    # ------------------------------------------------------ the tool's list
    def overview(self) -> dict[str, Any]:
        """The categories with their actions and how often the AI was right about each (kept ratings)."""
        ratings = list(self._sorter.ratings)
        mode = self._sorter.settings.get("mode")

        def numbers(name: str) -> dict[str, Any]:
            mine = [r for r in ratings if r.get("category") == name]
            wrong = sum(1 for r in mine if r.get("corrected") and r["corrected"] != name)
            confirmed = sum(1 for r in mine if r.get("corrected") == name)
            moved_here = sum(1 for r in ratings if r.get("corrected") == name and r.get("category") != name)
            return {
                "rated": len(mine),
                "low_confidence": sum(1 for r in mine if r.get("confidence") == "low"),
                "known_sender": sum(1 for r in mine if r.get("local")),
                "corrected_away": wrong,
                "corrected_to": moved_here,
                "confirmed": confirmed,
                "accuracy": round(100 * (len(mine) - wrong) / len(mine)) if mine else None,
            }

        cats = [
            {
                "name": c["name"],
                "description": c.get("description") or "",
                "actions": {
                    "move_to": c.get("move_to"),
                    "mark_seen": bool(c.get("mark_seen")),
                    "flag": bool(c.get("flag")),
                },
                **numbers(str(c["name"])),
            }
            for c in self._sorter.categories
        ]
        wrong = sum(1 for r in ratings if r.get("corrected") and r["corrected"] != r.get("category"))
        status = self._sorter.status()
        return {
            "active": self.active,
            "mode": mode,  # observe: only rated; act: the actions of the category run
            "actions_run": mode == "act",
            "categories": cats,
            "other": {"name": OTHER, **numbers(OTHER)},  # the AI's answer when no category fits
            "rated": len(ratings),
            "corrected": wrong,
            "accuracy": round(100 * (len(ratings) - wrong) / len(ratings)) if ratings else None,
            "oldest_rating": ratings[0].get("time") if ratings else None,
            "known_senders": status.get("known_senders"),
            "last_run": status.get("last_run"),
        }


def describe(item: dict[str, Any], rating: dict[str, Any] | None, folders: dict[str, str]) -> dict[str, Any] | None:
    """The category of an activity line with its current rating (as the activity list shows it), or None."""
    ai = dict(item.get("ai") or {})
    if ai.get("held"):
        ai = {}  # held back from the AI: never rated
    elif rating is not None:
        corrected = rating.get("corrected")
        original = rating.get("category")
        cat: dict[str, Any] = {
            "name": corrected or original,
            "source": "correction"
            if corrected and corrected != original
            else ("known_sender" if rating.get("local") else "ai"),
            "confidence": None if corrected and corrected != original else rating.get("confidence"),
            "importance": rating.get("importance"),
        }
        if corrected and corrected == original:
            cat["confirmed"] = True  # checked by the user: the AI was right
        if cat["name"]:
            return cat
    if ai.get("category"):
        return {
            "name": ai["category"],
            "source": "known_sender" if ai.get("local") else "ai",
            "confidence": ai.get("confidence"),
            "importance": ai.get("importance"),
        }
    if item.get("rules") and item.get("move_to"):
        name = folders.get(str(item["move_to"]).casefold())
        if name:
            return {"name": name, "source": "rule", "confidence": None, "rule": ", ".join(item["rules"])}
    return None
