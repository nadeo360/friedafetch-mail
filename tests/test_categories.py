"""The AI sorting's categories in Frieda's mail tools (Frieda issue #25)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util

from custom_components.friedafetch.const import LLM_API_ID
from custom_components.friedafetch.mail import SearchResult
from custom_components.friedafetch_mail.categories import MailCategories, describe

from .conftest import setup_core, setup_postfach

AI_ENTITY = "ai_task.test_ai"
MAIL = "custom_components.friedafetch.mail.ICloudMail"


async def _setup(hass: HomeAssistant, **options: Any):
    core = await setup_core(hass)
    hass.config.components.add("ai_task")
    hass.states.async_set(AI_ENTITY, "unknown")
    return await setup_postfach(hass, core, rules_auto=False, **options)


async def _api(hass: HomeAssistant) -> llm.APIInstance:
    ctx = llm.LLMContext(platform="test", context=Context(), language="de", assistant=None, device_id=None)
    return await llm.async_get_api(hass, LLM_API_ID, ctx)


async def _call(api: llm.APIInstance, name: str, **args):
    return await api.async_call_tool(llm.ToolInput(tool_name=name, tool_args=args))


def _line(uid: int, **extra: Any) -> dict[str, Any]:
    return {
        "subject": f"Mail {uid}",
        "from": f"sender{uid}@example.com",
        "name": f"Sender {uid}",
        "mailbox": "INBOX",
        "uid": uid,
        "message_id": f"<{uid}@example.com>",
        "date": None,
        "rules": [],
        "move_to": None,
        "delete": False,
        "seen": None,
        "flag": None,
        **extra,
    }


def _rating(uid: int, category: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": f"r{uid}",
        "time": dt_util.now().isoformat(timespec="seconds"),
        "mailbox": "INBOX",
        "uid": uid,
        "message_id": f"<{uid}@example.com>",
        "subject": f"Mail {uid}",
        "from": f"Sender {uid}",
        "email": f"sender{uid}@example.com",
        "category": category,
        "importance": 3,
        "confidence": "high",
        "corrected": None,
        "applied": [],
        **extra,
    }


async def _filled(hass: HomeAssistant):
    entry = await _setup(hass, ai_enabled=True, ai_entity=AI_ENTITY)
    link = entry.runtime_data
    sorter = link.ai
    await sorter.async_set_categories(
        [
            {"name": "Versand", "description": "Versandmails", "move_to": "Versand", "flag": True},
            {"name": "Belege", "description": "Rechnungen"},
        ]
    )
    when = (dt_util.start_of_local_day() + timedelta(hours=8)).isoformat(timespec="seconds")
    link.activity.add_pass(
        "auto",
        when,
        [
            _line(1, ai={"category": "Versand", "importance": 3, "confidence": "high", "applied": []}),
            _line(2, ai={"category": "Belege", "importance": 3, "confidence": "low", "applied": []}),
            _line(3, ai={"category": "Versand", "importance": 2, "confidence": "high", "local": True}),
            _line(4, rules=["DHL"], move_to="Versand"),  # a rule moved it into the category's folder
            _line(5, ai={"held": ["term"]}),
            _line(6, ai={"category": "Versand", "importance": 3, "applied": ["moved:Versand"]}),
        ],
    )
    link.activity.set_location("<6@example.com>", "Versand", 60, when)  # found there by its Message-ID
    sorter.ratings = [
        _rating(1, "Versand"),
        _rating(2, "Belege", confidence="low", corrected="Versand"),  # the user corrected it
        _rating(3, "Versand", local=True),
        _rating(6, "Versand", applied=["moved:Versand"]),
    ]
    return entry


def test_describe() -> None:
    folders = {"versand": "Versand"}
    assert describe(_line(1), None, folders) is None
    assert describe(_line(1, rules=["X"], move_to="Archiv"), None, folders) is None  # not a category's folder
    assert describe(_line(1, ai={"held": ["term"]}), _rating(1, "Versand"), folders) is None
    confirmed = describe(_line(1), _rating(1, "Versand", corrected="Versand"), folders)
    assert confirmed == {"name": "Versand", "source": "ai", "confidence": "high", "importance": 3, "confirmed": True}
    assert describe(_line(1, ai={"category": "Belege", "local": True}), None, folders)["source"] == "known_sender"


async def test_offered_only_while_the_sorting_is_on(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    assert entry.runtime_data.extension.mail_categories is None
    assert isinstance(entry.runtime_data.extension.categories, MailCategories)
    api = await _api(hass)
    tool = next(t for t in api.tools if t.name == "mail_search")
    assert "category" not in {str(k) for k in tool.parameters.schema}
    listed = await _call(api, "mail_list_categories")
    assert listed.error is False and listed.data["active"] is False


async def test_categories_in_frieda_tools(hass: HomeAssistant) -> None:
    entry = await _filled(hass)
    api = await _api(hass)
    names = {t.name for t in api.tools}
    assert {"mail_list_categories", "mail_correct_category"} <= names
    tool = next(t for t in api.tools if t.name == "mail_search")
    assert "category" in {str(k) for k in tool.parameters.schema}

    def summary(uid: int, box: str = "INBOX", mid: int | None = None) -> dict[str, Any]:
        return {"uid": uid, "mailbox": box, "message_id": f"<{mid or uid}@example.com>", "date": None}

    # every search shows how each mail was sorted
    found = [summary(1), summary(2), summary(3), summary(4), summary(5), summary(7)]
    with patch(f"{MAIL}.async_search_page", AsyncMock(return_value=SearchResult(found))):
        result = await _call(api, "mail_search")
    cats = {m["uid"]: m.get("category") for m in result.data["messages"]}
    assert cats[1] == {"name": "Versand", "source": "ai", "confidence": "high", "importance": 3}
    assert cats[2]["name"] == "Versand" and cats[2]["source"] == "correction" and cats[2]["confidence"] is None
    assert cats[3]["source"] == "known_sender"
    assert cats[4] == {"name": "Versand", "source": "rule", "confidence": None, "rule": "DHL"}
    assert cats[5] is None and cats[7] is None

    # where the mails of a category are: the inbox, and the folder the AI moved one into
    located = entry.runtime_data.extension.categories.locate("versand")
    assert located["places"] == {"INBOX": [1, 2, 3], "Versand": [60]}
    assert located["unlocated"] == 1  # the rule's mail: moved, not looked up yet

    search = AsyncMock(
        side_effect=lambda box, **kw: SearchResult([summary(u, box, 6 if u == 60 else None) for u in kw["uids"]])
    )
    with patch(f"{MAIL}.async_search_page", search):
        result = await _call(api, "mail_search", category="Versand", since="2026-12-01")
    assert result.error is False, result.data
    assert sorted(m["uid"] for m in result.data["messages"]) == [1, 2, 3, 60]

    # the list: names, actions, figures
    listed = (await _call(api, "mail_list_categories")).data
    assert listed["active"] is True and listed["mode"] == "observe" and listed["actions_run"] is False
    versand = next(c for c in listed["categories"] if c["name"] == "Versand")
    assert versand["actions"] == {"move_to": "Versand", "mark_seen": False, "flag": True}
    assert versand["rated"] == 3 and versand["corrected_to"] == 1 and versand["accuracy"] == 100
    belege = next(c for c in listed["categories"] if c["name"] == "Belege")
    assert belege["corrected_away"] == 1 and belege["accuracy"] == 0 and belege["low_confidence"] == 1
    assert listed["accuracy"] == 75


async def test_correct_and_confirm(hass: HomeAssistant) -> None:
    entry = await _filled(hass)
    sorter = entry.runtime_data.ai
    api = await _api(hass)
    result = await _call(api, "mail_correct_category", uid=1, category="belege")
    assert result.error is False, result.data
    assert result.data == {
        "uid": 1,
        "mailbox": "INBOX",
        "category": "Belege",
        "before": "Versand",
        "ai_category": "Versand",
        "result": "corrected",
    }
    rating = next(r for r in sorter.ratings if r["id"] == "r1")
    assert rating["corrected"] == "Belege" and rating["corrected_by"] == "assistant"
    assert (await _call(api, "mail_list_categories")).data["accuracy"] == 50

    # confirming: the AI was right
    result = await _call(api, "mail_correct_category", uid=3, category="Versand")
    assert result.data["result"] == "confirmed"

    # moved since: found by its Message-ID
    summaries = AsyncMock(return_value=[{"uid": 60, "message_id": "<6@example.com>"}])
    entry.runtime_data.activity.set_location("<6@example.com>", None, None, dt_util.now().isoformat())
    with patch(f"{MAIL}.async_summaries", summaries):
        result = await _call(api, "mail_correct_category", uid=60, mailbox="Versand", category="Belege")
    assert result.error is False and result.data["before"] == "Versand"

    # no rating: a rule sorted it, or the message does not exist
    with patch(f"{MAIL}.async_summaries", AsyncMock(return_value=[{"uid": 4, "message_id": "<4@example.com>"}])):
        result = await _call(api, "mail_correct_category", uid=4, category="Belege")
    assert result.error is True
    with patch(f"{MAIL}.async_summaries", AsyncMock(return_value=[])):
        result = await _call(api, "mail_correct_category", uid=99, category="Belege")
    assert result.error is True
    result = await _call(api, "mail_correct_category", uid=1, category="Nope")
    assert result.error is True


async def test_overview_and_for_you(hass: HomeAssistant) -> None:
    entry = await _filled(hass)
    api = await _api(hass)
    unread = [{"uid": 1, "message_id": "<1@example.com>", "from": [{"name": "A", "email": "a@x.example"}]}]
    with patch(f"{MAIL}.async_search", AsyncMock(return_value=unread)):
        data = (await _call(api, "mail_daily_overview")).data
    assert data["unread"][0]["uid"] == 1 and data["unread"][0]["category"]["name"] == "Versand"

    insights = entry.runtime_data.insights
    item = entry.runtime_data.activity.items[0]
    item["state"] = {"seen": False, "mailbox": "INBOX", "uid": 1}
    item["ai"]["importance"] = 5
    important = insights.important_unread()
    assert important[0]["uid"] == 1 and important[0]["category"]["source"] == "ai"


async def test_overview_survives_broken_categories(hass: HomeAssistant) -> None:
    entry = await _filled(hass)
    api = await _api(hass)
    unread = [{"uid": 1, "message_id": "<1@example.com>", "from": [{"name": "A", "email": "a@x.example"}]}]
    with (
        patch.object(MailCategories, "annotate", side_effect=RuntimeError("boom")),
        patch(f"{MAIL}.async_search", AsyncMock(return_value=unread)),
    ):
        data = (await _call(api, "mail_daily_overview")).data
    assert data["unread"][0]["category"] is None and not [e for e in data["errors"] if e.startswith("mail")]
    assert entry.runtime_data.extension.categories.find("INBOX", 77) is None
