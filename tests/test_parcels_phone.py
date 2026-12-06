"""Parcels, the third round: news on the phone, one message in the morning, coming home, parcels added by hand,
several parcels of one order. Names and addresses are examples."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.friedafetch_mail.activity import ActivityLog
from custom_components.friedafetch_mail.const import CONF_DIGEST_NOTIFY, CONF_PARCEL_MORNING, CONF_PARCEL_NOTIFY
from custom_components.friedafetch_mail.insights import PANEL_PARCELS, Insights
from custom_components.friedafetch_mail.packages import carriers_for_number, clean_number, parse

PHONE = {CONF_DIGEST_NOTIFY: "mobile_app_beispiel"}


async def _insights(hass: HomeAssistant, opts: dict[str, Any] | None = None) -> tuple[Insights, AsyncMock]:
    hass.services.async_register("notify", "mobile_app_beispiel", lambda _call: None)
    log = ActivityLog(hass, "parcels-phone")
    await log.async_load()
    notify = AsyncMock()
    insights = Insights(
        hass,
        "parcels-phone",
        SimpleNamespace(guard=None),
        MagicMock(),
        log,
        {**PHONE, CONF_PARCEL_MORNING: "", **(opts or {})},
        notify=notify,
        language="de",
    )
    await insights.async_load()
    return insights, notify


def _merge(insights: Insights, sender: str, subject: str, text: str, when: datetime, mid: str, name: str = "") -> None:
    info = parse({"from": [{"name": name, "email": sender}], "subject": subject, "message_id": mid}, text, when)
    assert info is not None
    insights._merge_parcel(info, fire=True, text=text)  # noqa: SLF001


def _sent(notify: AsyncMock) -> list[tuple[str, str, dict[str, Any]]]:
    return [(c.args[0], c.args[1], c.kwargs) for c in notify.await_args_list]


async def test_arrived_where_and_to_pick_up_with_code(hass: HomeAssistant) -> None:
    insights, notify = await _insights(hass)
    now = dt_util.now()
    _merge(
        insights,
        "zustellung@dhl.de",
        "Ihre Beispielshop Sendung wurde im Briefkasten zugestellt",
        "Sendungsnummer JJD000390007810227171",
        now - timedelta(hours=1),
        "<b1>",
    )
    until = (now + timedelta(days=3)).date()
    insights._merge_parcel(  # noqa: SLF001
        {
            "message_id": "<p1>",
            "numbers": ["JJD000390007810227999"],
            "carrier": "dhl",
            "status": "pickup",
            "subject": "Ihre Sendung liegt in der Filiale",
            "date": now.isoformat(),
            "domain": "dhl.de",
            "shop_hint": "Beispiel Zigarren",
            "place": {
                "kind": "pickup",
                "name": "Filiale 617",
                "address": "Musterstraße 1, 12345 Musterstadt",
                "code": "4711",
                "until": until.isoformat(),
            },
        },
        fire=True,
    )
    await hass.async_block_till_done()
    sent = _sent(notify)
    assert [s[0] for s in sent] == ["Paket angekommen", "Paket zum Abholen"]
    assert sent[0][1] == "Beispielshop\nLiegt im Briefkasten"
    assert "Abholcode: 4711" in sent[1][1] and "Filiale 617, Musterstraße 1" in sent[1][1]
    assert sent[1][2]["actions"] == [(f"parcel_{insights.packages[1]['id']}", "Abgeholt")]
    assert sent[1][2]["url"] == PANEL_PARCELS and sent[1][2]["tag"] == f"frieda_parcel_{insights.packages[1]['id']}"


async def test_nothing_without_a_notify_service_or_when_switched_off(hass: HomeAssistant) -> None:
    for opts in ({CONF_DIGEST_NOTIFY: ""}, {CONF_PARCEL_NOTIFY: False}, {CONF_DIGEST_NOTIFY: "nicht_da"}):
        insights, notify = await _insights(hass, opts)
        _merge(
            insights,
            "zustellung@dhl.de",
            "Ihre Sendung wurde im Briefkasten zugestellt",
            "Sendungsnummer JJD000390007810227171",
            dt_util.now(),
            "<n1>",
        )
        await hass.async_block_till_done()
        assert notify.await_count == 0, opts


async def test_one_morning_message_and_no_second_one_for_the_same_parcel(hass: HomeAssistant, freezer: Any) -> None:
    morning = dt_util.now().replace(hour=7, minute=45, second=0, microsecond=0)
    freezer.move_to(morning)
    insights, notify = await _insights(hass, {CONF_PARCEL_MORNING: "07:30"})
    today = morning.date().isoformat()
    for n, (status, window) in enumerate((("out_for_delivery", "12:30–15:30"), ("in_transit", None))):
        insights.packages.append(
            {
                "id": f"p{n}",
                "kind": "parcel",
                "keys": [f"n:{n}"],
                "status": status,
                "eta": today,
                "window": window,
                "shop": f"Shop {n}",
                "updated": morning.isoformat(),
                "sources": [],
            }
        )
    insights.packages.append(
        {
            "id": "p9",
            "kind": "parcel",
            "keys": ["n:9"],
            "status": "pickup",
            "shop": "Buchladen",
            "place": {
                "kind": "pickup",
                "name": "Packstation 101",
                "until": (morning + timedelta(days=1)).date().isoformat(),
            },
            "updated": morning.isoformat(),
            "sources": [],
        }
    )
    assert insights._morning() is True and insights._morning() is False  # noqa: SLF001 - once a day
    await hass.async_block_till_done()
    [(title, text, _kw)] = _sent(notify)
    assert title == "Heute kommen 2 Pakete"
    assert text == "• Shop 0 (12:30–15:30)\n• Shop 1\n• Abholen: Buchladen (Packstation 101, bis morgen)"
    # the parcel the morning named: no "Coming today" when its carrier writes later
    insights._tell(insights.packages[1], "out_for_delivery", "in_transit", None)  # noqa: SLF001
    await hass.async_block_till_done()
    assert notify.await_count == 1


async def test_late_in_the_day_no_morning_message(hass: HomeAssistant, freezer: Any) -> None:
    freezer.move_to(dt_util.now().replace(hour=15, minute=0))
    insights, notify = await _insights(hass, {CONF_PARCEL_MORNING: "07:30"})
    assert insights._morning() is False  # noqa: SLF001
    insights.packages.append(
        {"id": "p1", "kind": "parcel", "keys": ["n:1"], "status": "in_transit", "shop": "Beispielshop", "sources": []}
    )
    insights.morning_sent = dt_util.now().date().isoformat()
    insights._tell(insights.packages[0], "out_for_delivery", "in_transit", None)  # noqa: SLF001
    await hass.async_block_till_done()
    assert _sent(notify)[0][:2] == ("Kommt heute", "Beispielshop")


async def test_coming_home_names_the_neighbour_once(hass: HomeAssistant) -> None:
    insights, notify = await _insights(hass)
    now = dt_util.now().isoformat()
    insights.packages += [
        {
            "id": "a",
            "kind": "parcel",
            "keys": ["n:a"],
            "status": "delivered",
            "place": {"kind": "neighbor"},
            "shop": "Beispielshop",
            "updated": now,
            "sources": [],
        },
        {
            "id": "b",
            "kind": "parcel",
            "keys": ["n:b"],
            "status": "delivered",
            "place": {"kind": "mailbox"},
            "shop": "Anderer Shop",
            "updated": now,
            "sources": [],
        },
    ]
    await insights.async_parcels_home()
    await insights.async_parcels_home()
    await hass.async_block_till_done()
    assert _sent(notify) == [
        (
            "Wartet auf dich",
            "• Beispielshop: beim Nachbarn",
            {"actions": None, "tag": "frieda_parcels_home", "url": PANEL_PARCELS},
        )
    ]


@pytest.mark.parametrize(
    ("typed", "clean", "carriers"),
    [
        ("jjd 0003 9000 7810 2271 71", "JJD000390007810227171", ["dhl", "post_at"]),
        ("1Z999AA10123456784", "1Z999AA10123456784", ["ups"]),
        ("H1234567890123456789", "H1234567890123456789", ["hermes"]),
        ("99.60.123456.12345678", "99.60.123456.12345678", ["post_ch"]),
        ("123456789012", "123456789012", ["dhl", "gls", "fedex", "go"]),
        ("ab", None, None),
        ("<script>", None, None),
    ],
)
def test_numbers_typed_by_hand(typed: str, clean: str | None, carriers: list[str] | None) -> None:
    assert clean_number(typed) == clean
    if clean:
        assert carriers_for_number(clean) == carriers


async def test_a_parcel_added_by_hand_joins_its_mails_and_survives_new_patterns(hass: HomeAssistant) -> None:
    insights, _notify = await _insights(hass)
    parcel = await insights.async_parcel_add("jjd000390007810227171", name="Von Oma")
    assert (parcel["carrier"], parcel["status"], parcel["manual"] is not None) == ("dhl", "in_transit", True)
    with pytest.raises(ValueError, match="schon"):
        await insights.async_parcel_add("JJD000390007810227171")
    with pytest.raises(ValueError, match="keine Sendungsnummer"):
        await insights.async_parcel_add("hallo welt")
    _merge(
        insights,
        "zustellung@dhl.de",
        "Ihre Sendung wurde bei Ihrem Nachbarn abgegeben",
        "Sendungsnummer JJD000390007810227171",
        dt_util.now(),
        "<h1>",
    )
    [view] = insights.parcels()
    assert (view["status"], view["shop"], view["manual"]) == ("delivered", "Von Oma", True)
    # new patterns read all mails again; the parcel typed by hand stays
    insights._loaded = False  # noqa: SLF001
    await insights._save()  # noqa: SLF001
    data = insights._data()  # noqa: SLF001
    data["parser"] = -1
    await insights._store.async_save(data)  # noqa: SLF001
    await insights.async_load()
    assert [p["number"] for p in insights.packages] == ["JJD000390007810227171"]


async def test_parts_of_one_order_and_the_live_offer(hass: HomeAssistant) -> None:
    insights, _notify = await _insights(hass)
    now = dt_util.now()
    for n, (number, status) in enumerate((("01234567890123", "delivered"), ("01234567890124", "in_transit"))):
        _merge(
            insights,
            "versand@shop.example",
            "Ihre Bestellung 4711-2026 ist unterwegs"
            if status != "delivered"
            else "Ihre Bestellung 4711-2026 wurde zugestellt",
            f"Bestellnummer: 4711-2026\nIhr Paket wurde an DPD übergeben.\nPaketnummer: {number}",
            now - timedelta(hours=5 - n),
            f"<o{n}>",
            "Beispielshop",
        )
    parts = sorted((p["part"]["n"], p["part"]["of"], p["part"]["done"]) for p in insights.parcels())
    assert parts == [(1, 2, 1), (2, 2, 1)]
    got = await insights.async_get()
    assert got["parcel_live_offer"] is False and got["parcel_phone"] is True  # no DHL parcel
    await insights.async_parcel_add("JJD000390007810227171")
    assert (await insights.async_get())["parcel_live_offer"] is True
    await insights.async_live_offer_off()
    assert (await insights.async_get())["parcel_live_offer"] is False
