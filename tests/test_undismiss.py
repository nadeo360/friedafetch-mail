"""Undo of one "Done" or "Hide": exactly that item comes back – also after other changes and a restart, where the
undo of the whole list no longer fits. Names and numbers are examples."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .test_parcels_phone import _insights, _merge


async def test_done_comes_back_after_other_changes_and_a_restart(hass: HomeAssistant) -> None:
    insights, _ = await _insights(hass)
    now = dt_util.now()
    _merge(
        insights, "zustellung@dhl.de", "Ihr Paket ist unterwegs", "Sendungsnummer JJD000390007810227171", now, "<a1>"
    )
    insights.followups = [{"id": "f1", "subject": "Angebot Küche", "to": "anna@example.com"}]
    insights.subscriptions = [{"id": "s1", "sender": "news@tee.example", "name": "Teeversand"}]
    parcel = insights.parcels()[0]["id"]

    await insights.async_dismiss("followup", "f1")
    await insights.async_dismiss("subscription", "s1")
    await insights.async_dismiss("package", parcel)
    assert insights.followups == [] and insights.subscriptions == [] and insights.parcels() == []
    # something else changes meanwhile: the old undo of the whole list is gone …
    _merge(
        insights, "zustellung@dhl.de", "Ihr Paket ist unterwegs", "Sendungsnummer JJD000390007810227188", now, "<a2>"
    )
    await insights._save()  # noqa: SLF001
    insights._loaded = False  # noqa: SLF001 - and a restart
    await insights.async_load()

    # … but each item comes back on its own
    assert await insights.async_undismiss("followup", "f1")
    assert [f["id"] for f in insights.followups] == ["f1"] and "f1" not in insights.dismissed["followup"]
    assert await insights.async_undismiss("subscription", "s1")
    assert [x["id"] for x in insights.subscriptions] == ["s1"]
    assert await insights.async_undismiss("package", parcel)
    assert sorted(p["id"] for p in insights.parcels()) == sorted([parcel, insights.packages[0]["id"]])
    assert not await insights.async_undismiss("followup", "f1")  # nothing left to bring back
    assert insights.hidden == []


async def test_a_rule_idea_and_a_date_come_back(hass: HomeAssistant) -> None:
    insights, _ = await _insights(hass)
    await insights.async_dismiss("rule", "r-idee")
    assert await insights.async_undismiss("rule", "r-idee")
    assert "r-idee" not in insights.dismissed["rule"]
    insights.proposals = [{"id": "p1", "status": "open", "title": "Zahnarzt", "start": dt_util.now().isoformat()}]
    await insights.async_dismiss("proposal", "p1")
    assert insights.proposals[0]["status"] == "dismissed"
    assert await insights.async_undismiss("proposal", "p1")
    assert insights.proposals[0]["status"] == "open"


async def test_only_the_last_ones_are_kept_whole(hass: HomeAssistant) -> None:
    insights, _ = await _insights(hass)
    insights.followups = [{"id": f"f{n}", "subject": f"Mail {n}"} for n in range(50)]
    for n in range(50):
        await insights.async_dismiss("followup", f"f{n}")
    assert len(insights.hidden) == 40 and insights.hidden[0]["id"] == "f10"


async def test_show_all_again_brings_them_back_at_once(hass: HomeAssistant) -> None:
    """Regression: "show N hidden ones again" only forgot the dismissal; the replies came back with the next look,
    hours later – it looked as if nothing happened."""
    insights, _ = await _insights(hass)
    insights.followups = [{"id": "f1", "subject": "Angebot Küche"}, {"id": "f2", "subject": "Termin"}]
    await insights.async_dismiss("followup", "f1")
    await insights.async_dismiss("followup", "f2")
    await insights.async_restore("followup")
    assert sorted(f["id"] for f in insights.followups) == ["f1", "f2"] and insights.hidden == []


async def test_a_state_left_by_1_0_59_heals_on_load(hass: HomeAssistant) -> None:
    insights, _ = await _insights(hass)
    insights.followups = [{"id": "f1", "subject": "Angebot Küche"}]
    await insights.async_dismiss("followup", "f1")
    insights.dismissed.pop("followup")  # what "show all again" left: kept whole, not dismissed, not listed
    await insights._save()  # noqa: SLF001
    insights._loaded = False  # noqa: SLF001
    await insights.async_load()
    assert [f["id"] for f in insights.followups] == ["f1"] and insights.hidden == []
