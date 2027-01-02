"""Inbox rule engine."""

from datetime import date, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm

from custom_components.friedafetch.const import LLM_API_ID
from custom_components.friedafetch_mail.rules import Condition, Rule, RuleEngine, RuleError, RuleNotFound

from .conftest import setup_core, setup_postfach

NEWSLETTER = {
    "uid": 11,
    "subject": "Wochen-Newsletter: Angebote",
    "from": [{"name": "Shop News", "email": "news@shop.example.com"}],
    "to": [{"name": "", "email": "me@icloud.com"}],
    "cc": [],
}
BOSS = {
    "uid": 12,
    "subject": "Wichtig: Budget",
    "from": [{"name": "Chef", "email": "chef@firma.example"}],
    "to": [{"name": "", "email": "me@icloud.com"}],
    "cc": [],
}
SPAM = {
    "uid": 13,
    "subject": "You WON a prize!!!",
    "from": [{"name": "", "email": "x@spam.example.org"}],
    "to": [],
    "cc": [],
}


def test_conditions() -> None:
    assert Condition("from", "domain", "shop.example.com").matches(NEWSLETTER)
    assert Condition("from", "domain", "example.com").matches(NEWSLETTER)  # subdomain
    assert not Condition("from", "domain", "example.org").matches(NEWSLETTER)
    assert Condition("subject", "contains", "newsletter").matches(NEWSLETTER)
    assert Condition("any", "contains", "chef@").matches(BOSS)
    assert Condition("subject", "regex", r"won .* prize").matches(SPAM)
    assert Condition("subject", "starts_with", "wichtig").matches(BOSS)
    with pytest.raises(RuleError):
        Condition("body", "contains", "x").validate()
    with pytest.raises(RuleError):
        Condition("subject", "regex", "(").validate()


def test_rule_validation() -> None:
    rule = Rule.from_dict({"name": "", "conditions": [], "actions": {}})
    with pytest.raises(RuleError):
        rule.validate()
    rule = Rule.from_dict(
        {
            "name": "x",
            "conditions": [{"field": "subject", "op": "contains", "value": "a"}],
            "actions": {"move_to": "A", "delete": True},
        }
    )
    with pytest.raises(RuleError):
        rule.validate()
    rule = Rule.from_dict(
        {
            "name": "x",
            "conditions": [{"field": "subject", "op": "contains", "value": "a"}],
            "actions": {"mark_seen": True},
        }
    )
    rule.validate()
    assert rule.to_dict()["actions"]["stop"] is True


def _mail(uids: list[int], summaries: list[dict]) -> MagicMock:
    mail = MagicMock()
    mail.async_mailboxes = AsyncMock(
        return_value=[{"name": n, "special_use": None} for n in ("INBOX", "Archive", "Junk", "Deleted Messages")]
    )
    mail.async_search_uids = AsyncMock(return_value=list(uids))
    # incremental search: answers from the same uid list (tests change async_search_uids.return_value)
    mail.async_new_uids = AsyncMock(
        side_effect=lambda box, after: [u for u in mail.async_search_uids.return_value if u > after]
    )
    mail.async_last_uid = AsyncMock(side_effect=lambda box: max(mail.async_search_uids.return_value, default=0))
    mail.uidvalidity = MagicMock(return_value=None)
    mail.async_summaries = AsyncMock(side_effect=lambda box, wanted: [s for s in summaries if s["uid"] in wanted])
    mail.async_set_flags = AsyncMock(return_value={})
    mail.async_move = AsyncMock(return_value={})
    mail.async_delete = AsyncMock(return_value={})
    return mail


async def test_engine_crud_and_persistence(hass: HomeAssistant) -> None:
    mail = _mail([], [])
    engine = RuleEngine(hass, "entry1", mail)
    created = await engine.async_create(
        {
            "name": "Newsletter",
            "conditions": [{"field": "from", "op": "domain", "value": "shop.example.com"}],
            "actions": {"move_to": "Archive", "mark_seen": True},
        }
    )
    assert created["id"] and created["enabled"] is True
    with pytest.raises(RuleError):
        await engine.async_create(
            {
                "name": "bad",
                "conditions": [{"field": "subject", "op": "contains", "value": "x"}],
                "actions": {"move_to": "Nope"},
            }
        )
    updated = await engine.async_update(created["id"], {"name": "News", "actions": {"flag": True}})
    assert updated["name"] == "News"
    assert updated["actions"] == {
        "move_to": "Archive",
        "mark_seen": True,
        "flag": True,
        "delete": False,
        "stop": True,
        "save_attachments": False,
        "attachments_folder": None,
        "forward_to": [],
    }
    with pytest.raises(RuleNotFound):
        await engine.async_update("nope", {"name": "x"})
    await hass.async_block_till_done()

    # a fresh engine instance loads the stored rules
    engine2 = RuleEngine(hass, "entry1", mail)
    rules = await engine2.async_list()
    assert [r["name"] for r in rules] == ["News"]
    await engine2.async_delete(created["id"])
    assert await engine2.async_list() == []


async def test_engine_run_batches_actions(hass: HomeAssistant) -> None:
    mail = _mail([11, 12, 13], [NEWSLETTER, BOSS, SPAM])
    engine = RuleEngine(hass, "entry2", mail)
    await engine.async_create(
        {
            "name": "Newsletter",
            "conditions": [{"field": "from", "op": "domain", "value": "shop.example.com"}],
            "actions": {"move_to": "Archive", "mark_seen": True},
        }
    )
    await engine.async_create(
        {
            "name": "Spam",
            "conditions": [{"field": "subject", "op": "regex", "value": r"won .* prize"}],
            "actions": {"delete": True},
        }
    )
    await engine.async_create(
        {
            "name": "Chef",
            "conditions": [{"field": "from", "op": "contains", "value": "chef@firma"}],
            "actions": {"flag": True, "stop": False},
        }
    )

    # first "new" run only sets the baseline
    report = await engine.async_run(scope="new")
    assert report["checked"] == 0 and report["skipped"]
    mail.async_move.assert_not_awaited()

    # dry run over everything: plans but does not execute
    report = await engine.async_run(scope="all", dry_run=True)
    assert report["matched"] == 3
    assert {a["rule"] for a in report["actions"]} == {"Newsletter", "Spam", "Chef"}
    mail.async_move.assert_not_awaited()
    mail.async_delete.assert_not_awaited()

    # real run: batched calls
    report = await engine.async_run(scope="all")
    assert report["matched"] == 3 and not report["errors"]
    mail.async_set_flags.assert_any_await("INBOX", [11], seen=True)
    mail.async_set_flags.assert_any_await("INBOX", [12], flagged=True)
    mail.async_delete.assert_awaited_once_with("INBOX", [13])
    mail.async_move.assert_awaited_once_with("INBOX", [11], "Archive")
    rules = await engine.async_list()
    assert {r["name"]: r["hits"] for r in rules} == {"Newsletter": 1, "Spam": 1, "Chef": 1}
    today = datetime.now().astimezone().date().isoformat()
    assert all(r["daily"] == {today: 1} for r in rules)  # also per day: the rule's effect in the panel

    # new mail arrives: only uids above the baseline are inspected
    mail.async_search_uids.return_value = [11, 12, 13, 14]
    new_spam = dict(SPAM, uid=14)
    mail.async_summaries.side_effect = lambda box, wanted: [
        s for s in [NEWSLETTER, BOSS, SPAM, new_spam] if s["uid"] in wanted
    ]
    mail.async_delete.reset_mock()
    report = await engine.async_run(scope="new")
    assert report["checked"] == 1 and report["matched"] == 1
    mail.async_delete.assert_awaited_once_with("INBOX", [14])


async def test_engine_respects_allow_delete(hass: HomeAssistant) -> None:
    mail = _mail([13], [SPAM])
    engine = RuleEngine(hass, "entry3", mail, allow_delete=False)
    await engine.async_create(
        {
            "name": "Spam",
            "conditions": [{"field": "subject", "op": "contains", "value": "prize"}],
            "actions": {"delete": True},
        }
    )
    report = await engine.async_run(scope="all")
    mail.async_delete.assert_not_awaited()
    assert report["skipped"] and "disabled" in report["skipped"][0]["reason"]


async def test_rule_tools_via_api(hass: HomeAssistant) -> None:
    with patch(
        "custom_components.friedafetch.mail.ICloudMail.async_mailboxes",
        new_callable=AsyncMock,
        return_value=[{"name": "INBOX", "special_use": None}, {"name": "Archive", "special_use": None}],
    ):
        core = await setup_core(hass)
        await setup_postfach(hass, core)
        ctx = llm.LLMContext(platform="test", context=Context(), language="de", assistant=None, device_id=None)
        api = await llm.async_get_api(hass, LLM_API_ID, ctx)
        names = {t.name for t in api.tools}
        assert {
            "mail_list_rules",
            "mail_create_rule",
            "mail_update_rule",
            "mail_delete_rule",
            "mail_run_rules",
        } <= names

        result = await api.async_call_tool(
            llm.ToolInput(
                tool_name="mail_create_rule",
                tool_args={
                    "name": "Archiv",
                    "conditions": [{"field": "subject", "op": "contains", "value": "rechnung"}],
                    "actions": {"move_to": "Archive"},
                },
            )
        )
        assert result.error is False, result.data
        rule_id = result.data["id"]
        listed = await api.async_call_tool(llm.ToolInput(tool_name="mail_list_rules", tool_args={}))
        assert [r["id"] for r in listed.data["rules"]] == [rule_id]

        bad = await api.async_call_tool(
            llm.ToolInput(
                tool_name="mail_create_rule",
                tool_args={
                    "name": "x",
                    "conditions": [{"field": "subject", "op": "contains", "value": "a"}],
                    "actions": {},
                },
            )
        )
        assert bad.error is True and bad.data["code"] == "failed"

        missing = await api.async_call_tool(llm.ToolInput(tool_name="mail_delete_rule", tool_args={"rule_id": "zzz"}))
        assert missing.error is True and missing.data["code"] == "not_found"


async def test_last_run_persists_and_dry_run_does_not_count(hass: HomeAssistant) -> None:
    mail = _mail([11], [NEWSLETTER])
    engine = RuleEngine(hass, "entry-persist", mail)
    await engine.async_create(
        {
            "name": "News",
            "conditions": [{"field": "from", "op": "domain", "value": "shop.example.com"}],
            "actions": {"mark_seen": True},
        }
    )
    await engine.async_run(scope="all", dry_run=True)
    assert engine.last_run is None  # previews are not a "last run"
    await engine.async_run(scope="all", trigger="auto")
    assert engine.last_run["trigger"] == "auto" and engine.last_run["matched"] == 1
    assert "+" in engine.last_run["finished"] and ":" in engine.last_run["finished"][-6:]  # +02:00, Safari-safe
    engine.note_check("ran", None)
    await hass.async_block_till_done()

    reloaded = RuleEngine(hass, "entry-persist", mail)
    await reloaded.async_load()
    assert reloaded.last_run["trigger"] == "auto"
    assert reloaded.last_run["finished"] == engine.last_run["finished"]


async def test_automation_status(hass: HomeAssistant) -> None:
    from datetime import datetime, timedelta

    engine = RuleEngine(hass, "entry-auto", _mail([], []))
    await engine.async_load()
    assert engine.automation_status()["enabled"] is False
    nxt = datetime.now().astimezone() + timedelta(minutes=5)
    engine.set_automation(True, 5, nxt)
    status = engine.automation_status()
    assert status["enabled"] and status["interval"] == 5 and status["next_run"] == nxt.isoformat(timespec="seconds")
    assert status["idle_reason"] == "no_enabled_rules"
    engine.note_check("no_enabled_rules", nxt + timedelta(minutes=5))
    status = engine.automation_status()
    assert status["last_check"]["result"] == "no_enabled_rules"
    assert status["next_run"] == (nxt + timedelta(minutes=5)).isoformat(timespec="seconds")


async def test_timer_ticks_are_visible(hass: HomeAssistant, hass_ws_client) -> None:
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    core = await setup_core(hass)
    entry = await setup_postfach(hass, core, rules_interval=5)
    rules = entry.runtime_data.rules
    assert rules.auto_enabled and rules.next_run

    # no rules: the tick is recorded as "nothing to do"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5, seconds=1))
    await hass.async_block_till_done()
    assert rules.last_check["result"] == "no_enabled_rules"

    # with an enabled rule the tick runs the engine and is marked as automatic
    with (
        patch(
            "custom_components.friedafetch.mail.ICloudMail.async_mailboxes",
            new_callable=AsyncMock,
            return_value=[{"name": "INBOX", "special_use": None}, {"name": "Archive", "special_use": None}],
        ),
        patch(
            "custom_components.friedafetch.mail.ICloudMail.async_search_uids",
            new_callable=AsyncMock,
            return_value=[1, 2],
        ),
    ):
        await rules.async_create(
            {
                "name": "x",
                "conditions": [{"field": "subject", "op": "contains", "value": "a"}],
                "actions": {"move_to": "Archive"},
            }
        )
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=10, seconds=2))
        await hass.async_block_till_done()
    assert rules.last_check["result"] == "ran"
    assert rules.last_run["trigger"] == "auto"

    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "friedafetch_mail/rules/list"})
    msg = await ws.receive_json()
    automation = msg["result"]["automation"]
    assert automation["enabled"] and automation["interval"] == 5 and automation["next_run"]
    assert automation["last_check"]["result"] == "ran" and automation["idle_reason"] is None


async def test_run_history_merges_idle_auto_runs(hass: HomeAssistant) -> None:
    mail = _mail([11, 12], [NEWSLETTER, BOSS])
    audit = MagicMock()
    audit.async_record = AsyncMock()
    engine = RuleEngine(hass, "entry-history", mail, audit=audit)
    await engine.async_create(
        {
            "name": "News",
            "conditions": [{"field": "from", "op": "domain", "value": "shop.example.com"}],
            "actions": {"mark_seen": True},
        }
    )
    await engine.async_run(scope="new", trigger="auto")  # baseline
    await engine.async_run(scope="new", trigger="auto")  # idle
    await engine.async_run(scope="new", trigger="auto")  # idle, merged
    await engine.async_run(scope="all", dry_run=True)  # previews are not recorded
    history = engine.history()
    assert len(history) == 1 and history[0]["idle"] and history[0]["runs"] == 3

    # a run with hits starts a new entry and is written to the activity log with its trigger
    mail.async_search_uids.return_value = [11, 12, 13]
    mail.async_summaries.side_effect = lambda box, wanted: [
        s for s in [NEWSLETTER, BOSS, dict(NEWSLETTER, uid=13)] if s["uid"] in wanted
    ]
    await engine.async_run(scope="new", trigger="auto")
    await engine.async_run(scope="new", trigger="auto")  # idle again: new merged entry
    history = engine.history()
    assert [h["runs"] for h in history] == [1, 1, 3]
    assert history[1]["matched"] == 1 and history[1]["rules"] == {"News": 1} and history[1]["trigger"] == "auto"
    # the run remembers which message it handled (for the info popup in the panel)
    assert history[1]["mails"] == [
        {
            "subject": NEWSLETTER["subject"],
            "from": NEWSLETTER["from"][0]["email"],
            "mailbox": "INBOX",
            "uid": 13,
            "message_id": None,
            "date": None,
            "name": NEWSLETTER["from"][0]["name"],
            "in_reply_to": None,
            "rules": ["News"],
            "move_to": None,
            "delete": False,
            "seen": True,
            "flag": None,
            "forward_to": [],
            "forward_status": None,
            "ai": None,
        }
    ]
    assert history[1]["mails_more"] == 0 and history[2]["mails"] == []
    audit.async_record.assert_awaited_once()
    kwargs = audit.async_record.await_args.kwargs
    assert kwargs["client"] == "rules (auto)" and kwargs["details"]["trigger"] == "auto"

    # manual runs are never merged and the history survives a reload
    await engine.async_run(scope="new")
    await engine.async_run(scope="new")
    assert [h["trigger"] for h in engine.history()][:2] == ["manual", "manual"]
    await hass.async_block_till_done()
    reloaded = RuleEngine(hass, "entry-history", mail)
    await reloaded.async_load()
    assert len(reloaded.history(200)) == 5
    await reloaded.async_clear_history()
    assert reloaded.history() == []


async def test_run_history_records_errors(hass: HomeAssistant) -> None:
    from custom_components.friedafetch.mail import MailError

    mail = _mail([11], [NEWSLETTER])
    for method in (mail.async_search_uids, mail.async_new_uids, mail.async_last_uid):
        method.side_effect = MailError("IMAP timeout")
    audit = MagicMock()
    audit.async_record = AsyncMock()
    engine = RuleEngine(hass, "entry-history-err", mail, audit=audit)
    await engine.async_create(
        {
            "name": "News",
            "conditions": [{"field": "from", "op": "domain", "value": "shop.example.com"}],
            "actions": {"mark_seen": True},
        }
    )
    await engine.async_run(scope="new", trigger="auto")
    await engine.async_run(scope="new", trigger="auto")
    history = engine.history()
    assert len(history) == 2 and history[0]["errors"] == ["IMAP timeout"] and not history[0]["idle"]
    # failed automatic runs show up in the activity log even without hits
    assert audit.async_record.await_count == 2
    assert audit.async_record.await_args.kwargs["result"] == "error"


async def test_history_websocket(hass: HomeAssistant, hass_ws_client) -> None:
    core = await setup_core(hass)
    entry = await setup_postfach(hass, core, rules_auto=False)
    rules = entry.runtime_data.rules
    rules._history = [
        {"id": 1, "trigger": "auto", "matched": 0, "idle": True, "runs": 4},
        {"id": 2, "trigger": "manual", "matched": 2, "idle": False, "runs": 1},
    ]
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "friedafetch_mail/rules/history", "entry_id": entry.entry_id, "limit": 1})
    msg = await ws.receive_json()
    assert msg["success"] and msg["result"]["total"] == 2
    assert [r["id"] for r in msg["result"]["runs"]] == [2]
    await ws.send_json({"id": 2, "type": "friedafetch_mail/rules/history/clear", "entry_id": entry.entry_id})
    msg = await ws.receive_json()
    assert msg["success"] and rules.history() == []


async def test_new_scope_asks_only_for_new_uids_and_handles_renumbering(hass: HomeAssistant) -> None:
    mail = _mail([11, 12, 13], [NEWSLETTER, BOSS, SPAM])
    mail.uidvalidity.return_value = 777
    engine = RuleEngine(hass, "e1", mail)
    await engine.async_load()
    with patch(
        "custom_components.friedafetch.mail.ICloudMail.async_mailboxes",
        AsyncMock(return_value=[{"name": "INBOX"}, {"name": "Archive"}]),
    ):
        await engine.async_create(
            {
                "name": "Spam",
                "conditions": [{"field": "from", "op": "domain", "value": "spam.example"}],
                "actions": {"delete": True},
            }
        )
    report = await engine.async_run(scope="new", trigger="auto")
    assert report["skipped"][0]["code"] == "baseline"
    mail.async_last_uid.assert_awaited_once()
    mail.async_search_uids.assert_not_awaited()  # no full listing for the baseline

    mail.async_search_uids.return_value = [11, 12, 13, 14]
    await engine.async_run(scope="new", trigger="auto")
    mail.async_new_uids.assert_awaited_with("INBOX", 13)
    assert engine._last_uid["INBOX"] == 14  # noqa: SLF001

    # the server renumbers the mailbox: nothing is processed, the baseline is set again
    mail.uidvalidity.return_value = 900
    mail.async_search_uids.return_value = [1, 2, 3]
    mail.async_delete.reset_mock()
    report = await engine.async_run(scope="new", trigger="auto")
    assert report["skipped"][0]["code"] == "uidvalidity"
    mail.async_delete.assert_not_awaited()
    assert engine._last_uid["INBOX"] == 3 and engine._uidvalidity["INBOX"] == 900  # noqa: SLF001


def test_handled_mails_are_merged_and_capped() -> None:
    from custom_components.friedafetch_mail.rules import HISTORY_MAILS, handled_mails

    actions = [
        {"uid": 1, "mailbox": "INBOX", "rule": "A", "subject": "x" * 500, "from": ["a@b.c"], "delete": True},
        {"uid": 1, "mailbox": "INBOX", "rule": "B", "subject": "x" * 500, "from": ["a@b.c"], "delete": True},
        *[{"uid": n, "mailbox": "INBOX", "rule": "A", "subject": f"s{n}", "from": []} for n in range(2, 40)],
    ]
    mails = handled_mails(actions)
    assert len(mails) == 39 and mails[0]["rules"] == ["A", "B"] and len(mails[0]["subject"]) == 200
    assert mails[1]["from"] == "" and HISTORY_MAILS < len(mails)


async def test_pass_with_rules_and_ai_is_one_history_entry(hass: HomeAssistant) -> None:
    mail = _mail([11, 12], [NEWSLETTER, BOSS])
    engine = RuleEngine(hass, "entry-pass", mail)
    await engine.async_create(
        {
            "name": "News",
            "conditions": [{"field": "from", "op": "domain", "value": "shop.example.com"}],
            "actions": {"move_to": "Archive"},
        }
    )
    await engine.async_run(scope="new", trigger="push")  # baseline
    mail.async_search_uids.return_value = [11, 12, 13, 14]
    mail.async_summaries.side_effect = lambda box, wanted: [
        s for s in [dict(NEWSLETTER, uid=13), dict(BOSS, uid=14)] if s["uid"] in wanted
    ]
    report = await engine.async_run(scope="new", trigger="push", record=False)
    assert report["checked"] == 2 and len(engine.history()) == 1  # not written yet
    ai = {
        "started": "2026-10-18T10:00:00+02:00",
        "rated": 1,
        "applied": 1,
        "skipped": 0,
        "errors": [],
        "items": [
            {
                "mailbox": "INBOX",
                "uid": 14,
                "subject": BOSS["subject"],
                "from": "chef@firma.example",
                "category": "Persönlich & wichtig",
                "importance": 5,
                "applied": ["flagged"],
            }
        ],
    }
    await engine.async_record(report, ai)
    entry = engine.history()[0]
    assert entry["trigger"] == "push" and not entry["idle"]
    assert entry["ai"] == {"rated": 1, "applied": 1, "held": 0, "errors": []}
    by_uid = {m["subject"]: m for m in entry["mails"]}
    assert by_uid[NEWSLETTER["subject"]]["rules"] == ["News"] and by_uid[NEWSLETTER["subject"]]["move_to"] == "Archive"
    assert (
        by_uid[BOSS["subject"]]["rules"] == [] and by_uid[BOSS["subject"]]["ai"]["category"] == "Persönlich & wichtig"
    )


async def test_checked_mail_without_hit_is_not_merged_away(hass: HomeAssistant) -> None:
    mail = _mail([11], [NEWSLETTER])
    engine = RuleEngine(hass, "entry-checked", mail)
    await engine.async_create(
        {
            "name": "Never",
            "conditions": [{"field": "subject", "op": "contains", "value": "zzz"}],
            "actions": {"flag": True},
        }
    )
    await engine.async_run(scope="new", trigger="auto")  # baseline
    await engine.async_run(scope="new", trigger="auto")  # nothing new: idle
    mail.async_search_uids.return_value = [11, 12]
    mail.async_summaries.side_effect = lambda box, wanted: [dict(BOSS, uid=12)] if 12 in wanted else []
    await engine.async_run(scope="new", trigger="auto")  # one message checked, no rule matched
    newest = engine.history()[0]
    assert not newest["idle"] and newest["checked"] == 1 and newest["matched"] == 0
    assert [m["subject"] for m in newest["mails"]] == [BOSS["subject"]] and newest["mails"][0]["rules"] == []


async def test_ai_only_pass_is_recorded(hass: HomeAssistant) -> None:
    engine = RuleEngine(hass, "entry-ai-only", _mail([], []))
    await engine.async_record_ai("manual", None)
    await engine.async_record_ai("manual", {"rated": 0, "skipped": 0, "errors": [], "items": []})
    assert engine.history() == []  # nothing happened, nothing recorded
    await engine.async_record_ai(
        "manual",
        {
            "rated": 0,
            "applied": 0,
            "skipped": 1,
            "errors": [],
            "items": [
                {"mailbox": "INBOX", "uid": 7, "subject": "Diagnose", "from": "arzt@example.com", "held": ["term"]}
            ],
        },
    )
    entry = engine.history()[0]
    assert entry["trigger"] == "manual" and entry["checked"] == 0 and entry["ai"]["held"] == 1
    assert entry["mails"][0]["ai"]["held"] == ["term"]


async def test_subscribe_sends_live_updates(hass: HomeAssistant, hass_ws_client) -> None:
    """The open panel hears that rules or runs of its Frieda Postfach entry changed (not the Frieda account id)."""
    core = await setup_core(hass)
    entry = await setup_postfach(hass, core, rules_auto=False)
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "friedafetch_mail/subscribe"})
    assert (await ws.receive_json())["success"]

    await ws.send_json({"id": 2, "type": "friedafetch_mail/rules/history/clear", "entry_id": entry.entry_id})
    event = await ws.receive_json()
    assert event["id"] == 1 and event["event"] == {"entry_id": entry.entry_id, "topic": "rules"}
    assert (await ws.receive_json())["id"] == 2  # the result of the clear call follows


async def test_pass_in_progress_is_shown_and_announced(hass: HomeAssistant, hass_ws_client) -> None:
    """Push shows its pass at once; the history query carries it until the pass is recorded."""
    core = await setup_core(hass)
    entry = await setup_postfach(hass, core, rules_auto=False)
    rules = entry.runtime_data.rules
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "friedafetch_mail/subscribe"})
    assert (await ws.receive_json())["success"]

    rules.begin_pass("push", ai=True)
    assert (await ws.receive_json())["event"]["topic"] == "rules"
    await ws.send_json({"id": 2, "type": "friedafetch_mail/rules/history", "entry_id": entry.entry_id})
    current = (await ws.receive_json())["result"]["current"]
    assert current["trigger"] == "push" and current["ai"] is True and current["started"]

    rules.end_pass()
    assert (await ws.receive_json())["event"]["topic"] == "rules"
    await ws.send_json({"id": 3, "type": "friedafetch_mail/rules/history", "entry_id": entry.entry_id})
    assert (await ws.receive_json())["result"]["current"] is None

    await ws.send_json({"id": 4, "type": "friedafetch_mail/accounts"})
    assert (await ws.receive_json())["result"]["version"]


def test_a_rule_counts_its_hits_per_day_for_thirty_days() -> None:
    rule = Rule.from_dict(
        {
            "name": "x",
            "conditions": [{"field": "from", "op": "contains", "value": "a"}],
            "actions": {},
            "daily": {"2026-09-01": 4, "bad": "x"},
        }
    )
    assert rule.daily == {"2026-09-01": 4}
    rule.count_hit(date(2026, 9, 30))
    rule.count_hit(date(2026, 9, 30))
    assert rule.hits == 2 and rule.daily == {"2026-09-01": 4, "2026-09-30": 2}  # 30 days including today
    rule.count_hit(date(2026, 10, 1))
    assert rule.daily == {"2026-09-30": 2, "2026-10-01": 1}
    assert Rule.from_dict(rule.to_dict()).daily == rule.daily


async def test_hits_per_day_start_from_the_stored_runs(hass: HomeAssistant) -> None:
    engine = RuleEngine(hass, "entry-daily", MagicMock())
    today = datetime.now().astimezone().date()
    yesterday = date.fromordinal(today.toordinal() - 1).isoformat()
    old = date.fromordinal(today.toordinal() - 40).isoformat()
    rule = {"id": "a", "name": "News", "conditions": [{"field": "from", "op": "contains", "value": "n"}], "actions": {}}
    runs = [
        {"started": f"{old}T08:00:00+02:00", "rules": {"News": 5}},
        {"started": f"{yesterday}T08:00:00+02:00", "rules": {"News": 2, "Gone": 1}},
        {"started": f"{yesterday}T09:00:00+02:00", "rules": {"News": 1}},
    ]
    with patch.object(engine._store, "async_load", AsyncMock(return_value={"rules": [rule], "history": runs})):  # noqa: SLF001
        await engine.async_load()
    assert engine.daily_since == old  # the oldest stored run: before it nothing was counted
    assert (await engine.async_list())[0]["daily"] == {yesterday: 3}  # older than 30 days does not count
    assert engine._data()["daily_since"] == old  # noqa: SLF001


async def test_a_rule_takes_the_folder_name_as_the_account_lists_it(hass: HomeAssistant) -> None:
    """An assistant writes "ä" as one character; the account may list it as "a" plus dots (friedafetch#33)."""
    mail, listed = _mail([], []), "Auftra\u0308ge"
    mail.async_mailboxes = AsyncMock(return_value=[{"name": "INBOX"}, {"name": listed}])
    engine = RuleEngine(hass, "spelling", mail)
    rule = {"name": "Shop", "conditions": [{"field": "from", "op": "domain", "value": "shop.example.com"}]}
    created = await engine.async_create({**rule, "actions": {"move_to": "Auftr\u00e4ge"}})
    assert created["actions"]["move_to"] == listed
    with pytest.raises(RuleError, match="does not exist"):
        await engine.async_create({**rule, "actions": {"move_to": "Antr\u00e4ge"}})
