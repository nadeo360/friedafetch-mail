"""The connection between a Frieda Postfach entry and the Frieda account it extends."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .rules import RuleEngine
from .tools import TOOL_CLASSES
from .undo import UndoBook


@dataclass
class MailExtension:
    """Registered in ``ICloudClients.extensions['mail']`` of the Frieda account."""

    rules: RuleEngine
    tool_classes: list = field(default_factory=lambda: list(TOOL_CLASSES))
    insights: Any | None = None  # insights.Insights ("For you"), read by its tools
    categories: Any | None = None  # categories.MailCategories (AI sorting), read by Frieda's mail tools

    @property
    def mail_categories(self) -> Any | None:
        """The AI categories for Frieda's mail_search and mail_get (Frieda 3.2): only while the AI sorting is on."""
        cats = self.categories
        return cats if cats is not None and cats.active else None

    def rule_matcher(self, mailbox: str) -> Callable[[dict[str, Any]], str | None]:
        """Name of the first enabled rule that matches a message summary (used by mail_stats)."""
        rules = self.rules.enabled_rules(mailbox)

        def covered(summary: dict[str, Any]) -> str | None:
            return next((r.name for r in rules if r.matches(summary)), None)

        return covered

    def status(self) -> dict[str, Any]:
        """Short state for the Frieda overview: rules and how new mail is picked up."""
        auto = self.rules.automation_status()
        push = auto.get("push") or {}
        return {
            "rules_total": self.rules.rule_count,
            "rules_enabled": auto.get("enabled_rules", 0),
            "auto": bool(auto.get("enabled")),
            "interval": auto.get("interval"),
            "push": push.get("state"),
            "last_run": self.rules.last_run,
        }


@dataclass
class AccountLink:
    """Runtime data of a Frieda Postfach entry."""

    core_entry_id: str
    clients: Any  # custom_components.friedafetch.llm_api.ICloudClients
    label: str
    apple_id: str
    rules: RuleEngine
    extension: MailExtension
    watcher: Any | None = None
    ai: Any | None = None  # ai.AiSorter (present also when switched off, then inactive)
    mail: Any | None = None  # background IMAP connection of rules and AI sorting
    activity: Any | None = None  # activity.ActivityLog: one line per checked message
    state: Any | None = None  # mailstate.MailState: read/flagged as the mailbox has it now
    insights: Any | None = None  # insights.Insights: the tab "For you"
    name: str = ""  # the display name from Frieda: devices are named after it
    throttle: Any | None = None  # throttle.Throttle: the provider asked to slow down
    health: Any | None = None  # health.Health: the problems of the account (problem sensor, repair)
    undo: UndoBook = field(default_factory=UndoBook)  # undo steps the panel refers to by token
