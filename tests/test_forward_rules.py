"""Rules that forward mail: only new mail, never in a circle, under the account's send rules, set up by an assistant
only with the user's approval."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm

from custom_components.friedafetch.const import LLM_API_ID
from custom_components.friedafetch_mail.rules import (
    MAX_FORWARDS_PER_RUN,
    Rule,
    RuleEngine,
    RuleError,
    handled_mails,
)

from .conftest import setup_core, setup_postfach

MAIL = "custom_components.friedafetch.mail.ICloudMail"
INVOICE_RULE = {
    "name": "Rechnungen an Buchhaltung",
    "conditions": [{"field": "subject", "op": "contains", "value": "Rechnung"}],
    "actions": {"forward_to": ["buchhaltung@example.com"], "stop": False},
}


def _invoice(uid: int, sender: str = "shop@example.org") -> dict:
    return {
        "uid": uid,
        "subject": f"Rechnung {uid}",
        "from": [{"name": "", "email": sender}],
        "to": [],
        "cc": [],
        "message_id": f"<inv{uid}@example.org>",
    }


def _mail(summaries: list[dict]) -> MagicMock:
    mail = MagicMock()
    mail.async_mailboxes = AsyncMock(return_value=[{"name": "INBOX"}, {"name": "Archive"}])
    uids = [s["uid"] for s in summaries]
    mail.async_search_uids = AsyncMock(return_value=uids)
    mail.async_new_uids = AsyncMock(side_effect=lambda box, after: [u for u in uids if u > after])
    mail.async_last_uid = AsyncMock(return_value=0)
    mail.uidvalidity = MagicMock(return_value=None)
    mail.async_summaries = AsyncMock(side_effect=lambda box, wanted: [s for s in summaries if s["uid"] in wanted])
    mail.async_set_flags = AsyncMock()
    mail.async_move = AsyncMock()
    mail.async_delete = AsyncMock()
    return mail


async def _engine(hass: HomeAssistant, summaries: list[dict], rule: dict | None = None) -> tuple[RuleEngine, AsyncMock]:
    engine = RuleEngine(hass, "fwd", _mail(summaries))
    forwarder = AsyncMock(return_value={"message_id": "<f>"})
    engine.forwarder = forwarder
    engine.own_addresses = {"me@example.com"}
    await engine.async_create(rule or dict(INVOICE_RULE))
    await engine.async_run(scope="new")  # baseline (last uid 0)
    return engine, forwarder


def test_forward_addresses_are_checked() -> None:
    def rule(to):
        return Rule.from_dict(
            {
                "name": "x",
                "conditions": [{"field": "any", "op": "contains", "value": "a"}],
                "actions": {"forward_to": to},
            }
        )

    rule(["a@example.com", "A@example.com", "b@example.com"]).validate()
    assert rule("a@example.com; b@example.com").actions.forward_to == ["a@example.com", "b@example.com"]
    assert rule(["a@example.com", "A@EXAMPLE.com"]).actions.forward_to == ["a@example.com"]
    with pytest.raises(RuleError, match="not an e-mail"):
        rule(["nobody"]).validate()
    with pytest.raises(RuleError, match="at most"):
        rule([f"p{i}@example.com" for i in range(6)]).validate()


async def test_new_mail_is_forwarded_with_the_rule_named(hass: HomeAssistant) -> None:
    engine, forwarder = await _engine(hass, [_invoice(1)])
    report = await engine.async_run(scope="new", trigger="push")
    forwarder.assert_awaited_once()
    args, kwargs = forwarder.await_args
    assert args == ("INBOX", 1, ["buchhaltung@example.com"]) and "Rechnungen an Buchhaltung" in kwargs["note"]
    assert report["forwarded"] == 1 and report["actions"][0]["forward_to"] == ["buchhaltung@example.com"]


async def test_unattended_runs_over_the_mailbox_leave_the_mail_alone(hass: HomeAssistant) -> None:
    rule = {**INVOICE_RULE, "actions": {"forward_to": ["buchhaltung@example.com"], "delete": True}}
    engine, forwarder = await _engine(hass, [_invoice(1), _invoice(2)], rule)
    for trigger in ("assistant", "auto"):
        report = await engine.async_run(scope="all", trigger=trigger)
        forwarder.assert_not_awaited()
        assert {s["code"] for s in report["skipped"]} == {"forward_new_only"}
        assert all(a["forward_status"] == "forward_new_only" and not a["delete"] for a in report["actions"])
    engine._mail.async_delete.assert_not_awaited()  # noqa: SLF001 - deleting now would lose the forward
    dry = await engine.async_run(scope="new", dry_run=True)
    assert dry["matched"] == 2
    forwarder.assert_not_awaited()  # a preview sends nothing


async def test_a_run_from_the_panel_forwards_each_mail_once(hass: HomeAssistant) -> None:
    rule = {**INVOICE_RULE, "actions": {"forward_to": ["buchhaltung@example.com"], "mark_seen": True}}
    engine, forwarder = await _engine(hass, [_invoice(1), _invoice(2)], rule)
    report = await engine.async_run(scope="all", trigger="manual")
    assert forwarder.await_count == 2 and report["forwarded"] == 2
    assert {a["forward_status"] for a in report["actions"]} == {"sent"}
    forwarder.reset_mock()
    again = await engine.async_run(scope="all", trigger="manual")
    forwarder.assert_not_awaited()
    assert {s["code"] for s in again["skipped"]} == {"forward_done"}
    # remembered across restarts
    engine2 = RuleEngine(hass, "fwd", engine._mail)  # noqa: SLF001
    await engine2.async_load()
    assert "<inv1@example.org>" in engine2._forwarded  # noqa: SLF001
    # the history and the activity say what happened
    mails = handled_mails(report["actions"])
    assert mails[0]["forward_status"] == "sent" and mails[0]["forward_to"] == ["buchhaltung@example.com"]


async def test_no_forwarding_in_circles(hass: HomeAssistant) -> None:
    engine, forwarder = await _engine(
        hass, [_invoice(1, "buchhaltung@example.com"), _invoice(2, "ME@example.com"), _invoice(3)]
    )
    forwarder.side_effect = [type("ForwardLoopError", (Exception,), {})("already forwarded")]
    report = await engine.async_run(scope="new")
    assert forwarder.await_count == 1  # only the third; it was a forward of Frieda's itself
    assert [s["code"] for s in report["skipped"]] == ["forward_loop", "forward_loop", "forward_loop"]
    assert not report["errors"] and "forwarded" not in report


async def test_failures_are_reported_and_the_rest_goes_on(hass: HomeAssistant) -> None:
    engine, forwarder = await _engine(
        hass,
        [_invoice(1), _invoice(2)],
        {**INVOICE_RULE, "actions": {"forward_to": ["buchhaltung@example.com"], "move_to": "Archive"}},
    )
    forwarder.side_effect = [ValueError("Recipients not permitted by the send policy"), {"message_id": "<x>"}]
    report = await engine.async_run(scope="new")
    assert report["forwarded"] == 1 and "send policy" in report["errors"][0]["error"]
    # the one that did not go out stays in the inbox
    engine._mail.async_move.assert_awaited_once_with("INBOX", [2], "Archive")  # noqa: SLF001


async def test_a_mail_that_was_not_forwarded_is_left_alone(hass: HomeAssistant) -> None:
    actions = {"forward_to": ["buchhaltung@example.com"], "delete": True, "mark_seen": True, "flag": True}
    engine, forwarder = await _engine(hass, [_invoice(1)], {**INVOICE_RULE, "actions": actions})
    mail = engine._mail  # noqa: SLF001

    def untouched(report: dict, status: str) -> None:
        mail.async_delete.assert_not_awaited()
        mail.async_set_flags.assert_not_awaited()
        act = report["actions"][0]
        assert act["forward_status"] == status
        assert (act["delete"], act["mark_seen"], act["flag"]) == (False, None, None)  # the history says so too

    forwarder.side_effect = OSError("SMTP server not reachable")
    untouched(await engine.async_run(scope="new", trigger="push"), "failed")
    engine.forwarder = None  # sending is not available
    untouched(await engine.async_run(scope="all", trigger="manual"), "forward_unavailable")

    # once sending works again, "Run now" forwards it and then does the rest
    engine.forwarder = forwarder
    forwarder.side_effect = None
    report = await engine.async_run(scope="all", trigger="manual")
    assert report["forwarded"] == 1
    mail.async_delete.assert_awaited_once_with("INBOX", [1])

    # already forwarded: nothing to wait for, also without sending
    mail.async_delete.reset_mock()
    engine.forwarder = None
    await engine.async_run(scope="all", trigger="manual")
    mail.async_delete.assert_awaited_once_with("INBOX", [1])


async def test_forwards_per_run_are_capped(hass: HomeAssistant) -> None:
    many = [_invoice(u) for u in range(1, MAX_FORWARDS_PER_RUN + 6)]
    engine, forwarder = await _engine(hass, many)
    report = await engine.async_run(scope="new", trigger="manual")
    assert forwarder.await_count == MAX_FORWARDS_PER_RUN and report["deferred"] == 5
    forwarder.reset_mock()
    await engine.async_run(scope="new", trigger="manual")
    assert forwarder.await_count == 5  # the rest comes with the next run


async def test_without_sending_nothing_is_forwarded(hass: HomeAssistant) -> None:
    engine, forwarder = await _engine(hass, [_invoice(1)])
    engine.forwarder = None
    report = await engine.async_run(scope="new")
    forwarder.assert_not_awaited()
    assert report["skipped"][0]["code"] == "forward_unavailable"


async def _api(hass: HomeAssistant) -> llm.APIInstance:
    ctx = llm.LLMContext(
        platform="claude", context=Context(user_id="u1"), language="de", assistant=None, device_id=None
    )
    return await llm.async_get_api(hass, LLM_API_ID, ctx)


async def test_an_assistant_needs_approval_for_a_forwarding_rule(hass: HomeAssistant) -> None:
    with patch(f"{MAIL}.async_mailboxes", AsyncMock(return_value=[{"name": "INBOX"}])):
        core = await setup_core(hass, approval_delete=True)
        entry = await setup_postfach(hass, core, rules_auto=False)
        rules = entry.runtime_data.rules
        assert rules.forwarder is not None
        api = await _api(hass)
        parked = await api.async_call_tool(llm.ToolInput(tool_name="mail_create_rule", tool_args=dict(INVOICE_RULE)))
        assert parked.data["code"] == "approval_required"
        pending = core.runtime_data.approvals.list()
        assert "forward to buchhaltung@example.com" in pending[0]["summary"]
        assert await rules.async_list() == []

        # an existing rule that gets a forward address: the same
        flag = await rules.async_create({**INVOICE_RULE, "actions": {"flag": True}})
        change = await api.async_call_tool(
            llm.ToolInput(
                tool_name="mail_update_rule",
                tool_args={"rule_id": flag["id"], "actions": {"forward_to": ["x@example.net"]}},
            )
        )
        assert change.data["code"] == "approval_required"


async def test_without_approvals_an_assistant_cannot_set_up_forwarding(hass: HomeAssistant) -> None:
    with patch(f"{MAIL}.async_mailboxes", AsyncMock(return_value=[{"name": "INBOX"}])):
        core = await setup_core(hass)
        entry = await setup_postfach(hass, core, rules_auto=False)
        api = await _api(hass)
        refused = await api.async_call_tool(llm.ToolInput(tool_name="mail_create_rule", tool_args=dict(INVOICE_RULE)))
        assert refused.error and "Postfach panel" in str(refused.data)
        assert await entry.runtime_data.rules.async_list() == []
        # the panel (a person) may
        assert (await entry.runtime_data.rules.async_create(dict(INVOICE_RULE)))["actions"]["forward_to"]


async def test_several_recipients_and_rules_make_one_forward(hass: HomeAssistant) -> None:
    engine, forwarder = await _engine(
        hass,
        [_invoice(1)],
        {**INVOICE_RULE, "actions": {"forward_to": "anna@example.com, Max@example.com", "stop": False}},
    )
    await engine.async_create(
        {
            "name": "Alles von Shops",
            "conditions": [{"field": "from", "op": "domain", "value": "example.org"}],
            "actions": {"forward_to": ["max@example.com", "steuer@example.net"]},
        }
    )
    await engine.async_run(scope="new")
    forwarder.assert_awaited_once()  # one mail to everyone, not one per rule
    args, kwargs = forwarder.await_args
    assert args[2] == ["anna@example.com", "Max@example.com", "steuer@example.net"]
    assert "Rechnungen an Buchhaltung, Alles von Shops" in kwargs["note"]
