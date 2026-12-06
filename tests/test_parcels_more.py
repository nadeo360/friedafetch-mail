"""Parcels, the second round: from the real shipping mails of a household (names and addresses replaced).

Drop-off spot, mailbox, "nicht geklappt", a pick-up place with code and deadline, a number handed from Post AT to
DHL, Amazon's time window, returns and refunds, overdue parcels, learned delivery times, the shop of a carrier's
parcel, DHL's live status, the calendar and the assistant's tool.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.friedafetch_mail import tracking
from custom_components.friedafetch_mail.activity import ActivityLog
from custom_components.friedafetch_mail.calendar import parcel_events
from custom_components.friedafetch_mail.const import CONF_DHL_API_KEY, EVENT_PACKAGE
from custom_components.friedafetch_mail.insights import Insights
from custom_components.friedafetch_mail.packages import parse, readable, shop_key, tracking_url
from custom_components.friedafetch_mail.tools import parcel_answer

SENT = datetime(2026, 11, 28, 13, 39, tzinfo=dt_util.get_default_time_zone())
# a carrier's mail starts with a dozen language links before its first sentence
LANGUAGES = (
    "[Onlineversion](https://custcomm.dhl.de/go/7/x-o.html) | [Datenschutzhinweis](https://custcomm.dhl.de/go/7/y.html)\r\n"
    "[Image]\r\nDeutsch  ▾ [https://custcomm.dhl.de/go/7/x.html#chk]\r\n"
    + "English\r\n[https://custcomm.dhl.de/go/7/FW8I.html?u=https%3A%2F%2Fcustcomm]\r\nTürkçe\r\n[https://x.example/t]\r\n"
    * 6
)


def _mail(sender: str, subject: str, name: str = "", mid: str = "<m@x>") -> dict[str, Any]:
    return {"from": [{"name": name, "email": sender}], "subject": subject, "message_id": mid}


def test_the_drop_off_spot_is_delivered() -> None:
    """Regression: "liegt am gewünschten Ablageort" was no status, and the parcel stayed "on its way" for good."""
    text = (
        f"{LANGUAGES}Hallo,\r\n\r\nIhre **Beispiel Schokolade GmbH** Sendung ist angekommen.\r\n"
        "Wir haben sie am vereinbarten **Ablageort **hinterlegt.\r\n<td>Ihre Sendungsnummer</td><td>JJATA8224534003000001</td>"
        '<a href="\r\n\r\nhttps://custcomm.dhl.de/go/7/FW8I.html?piececode=JJATA8224534003000001\r\n">'
    )
    mail = _mail("zustellung@dhl.de", "Ihre Beispiel Schokolade GmbH Sendung liegt am gewünschten Ablageort")
    info = parse(mail, text, SENT)
    assert info is not None
    assert (info["status"], info["place"], info["carrier"]) == ("delivered", {"kind": "doorstep"}, "dhl")
    assert info["numbers"] == ["JJATA8224534003000001"] and info["shop_hint"] == "Beispiel Schokolade GmbH"


@pytest.mark.parametrize(
    ("subject", "text", "status", "place"),
    [
        (
            "Heute hat es leider nicht geklappt",
            "Ihre **DHL** Sendung konnte heute leider nicht zugestellt werden.",
            "problem",
            None,
        ),
        ("Ihre Beispiel Sendung wurde im Briefkasten zugestellt", "", "delivered", {"kind": "mailbox"}),
        ("Ihre Sendung wurde bei Ihrem Nachbarn abgegeben", "", "delivered", {"kind": "neighbor"}),
        ("Ihre Beispiel Sendung befindet sich auf dem Weg in eine Filiale", "", "in_transit", None),
        ("Ihre Sendung ist auf dem Weg zurück an den Absender", "", "problem", None),
    ],
)
def test_carrier_words(subject: str, text: str, status: str, place: dict[str, str] | None) -> None:
    info = parse(_mail("zustellung@dhl.de", subject), LANGUAGES + text, SENT)
    assert info is not None and (info["status"], info["place"]) == (status, place)


def test_a_pick_up_place_with_code_address_and_deadline() -> None:
    text = (
        f"{LANGUAGES}Hallo Max Mustermann,\r\nIhre **BEISPIEL ZIGARREN **Sendung liegt ab sofort für Sie in der "
        "[Filiale 617](https://custcomm.dhl.de/go/8/x.html?address=12345%3A617)\r\nfür 7 Werktage zur Abholung bereit.\r\n"
        "- die Benachrichtigungskarte aus ihrem Briefkasten oder diese E-Mail mit folgendem Benachrichtigungscode:\r\n\r\n"
        '\r\n1745670098020000\r\n\r\n <img src="https://x.example/c" alt="scanbarer Benachrichtigungscode" />\r\n'
        "**Adresse**\r\n\r\nPostfiliale 617\r\n\r\nBeispielstr. 1\r\n\r\n12345 Musterstadt\r\n\r\n[Kartenansicht](https://x.example)\r\n"
        "https://custcomm.dhl.de/go/8/x.html?piececode=00340434467009800000\r\n"
    )
    mail = _mail("noreply@dhl.de", "Ihre BEISPIEL ZIGARREN Sendung liegt zur Abholung in der Filiale bereit")
    info = parse(mail, text, datetime(2026, 6, 24, 10, 25, tzinfo=dt_util.get_default_time_zone()))
    assert info is not None and info["status"] == "pickup" and info["numbers"] == ["00340434467009800000"]
    assert info["place"] == {
        "kind": "pickup",
        "name": "Filiale 617",
        "address": "Postfiliale 617, Beispielstr. 1, 12345 Musterstadt",
        "code": "1745670098020000",
        "until": "2026-07-02",  # 7 working days from Wednesday, Saturdays count, Sundays do not
    }


def test_amazon_window_without_uhr_and_tomorrow() -> None:
    shipped = parse(
        _mail("versandbestaetigung@amazon.de", "Versendet: „Motoröl 5W-30...“", "Amazon.de"),
        "Dein Paket wurde versendet!\r\nBestellt\r\nVersendet\r\nIn Zustellung\r\nZugestellt\r\n\r\nAnkunft morgen\r\n"
        "Bestellnr.\r\n028-1111111-2222222\r\n",
        SENT,
    )
    assert shipped is not None and (shipped["status"], shipped["eta"]) == ("in_transit", "2026-11-29")
    today = parse(
        _mail("shipment-tracking@amazon.de", "In Zustellung: „Motoröl 5W-30...“", "Amazon.de"),
        "Paket befindet sich in Zustellung!\r\n\r\nZustellung heute 12:30 - 15:30\r\n\r\nBestellnr.\r\n028-1111111-2222222\r\n",
        SENT,
    )
    assert today is not None and (today["status"], today["eta"], today["window"]) == (
        "out_for_delivery",
        "2026-11-28",
        "12:30–15:30",
    )


def test_more_carriers() -> None:
    at = parse(
        _mail("meinesendung@post.at", "Ihre Beispiel Bestellung-Sendung ist in Verteilung", "Meine Sendung"),
        "wir haben Ihre Beispiel Bestellung-Sendung JJATA8224534003000001  zum Transport erhalten.",
        SENT,
    )
    assert at is not None and (at["carrier"], at["numbers"], at["status"]) == (
        "post_at",
        ["JJATA8224534003000001"],
        "in_transit",
    )
    assert tracking_url("post_at", "JJATA8224534003000001").startswith("https://www.post.at/")
    fedex = parse(
        _mail("shop@store.example", "Ihre Bestellung wurde versendet"),
        "Versand mit FedEx, Tracking-Nummer: 771234567890",
        SENT,
    )
    assert fedex is not None and (fedex["carrier"], fedex["numbers"]) == ("fedex", ["771234567890"])
    ch = parse(_mail("noreply@post.ch", "Ihre Sendung ist unterwegs"), "Sendungsnummer 99.60.123456.12345678", SENT)
    assert ch is not None and ch["carrier"] == "post_ch" and ch["numbers"] == ["99.60.123456.12345678"]


def test_returns_and_refunds_by_subject_only() -> None:
    received = parse(
        _mail("noreply@shop.example", "Wir haben Ihre Rücksendung erhalten", "Shop"), "Bestellnummer: 4711-22", SENT
    )
    refunded = parse(
        _mail("noreply@shop.example", "Ihre Erstattung wurde veranlasst", "Shop"), "Bestellnummer: 4711-22", SENT
    )
    assert received is not None and (received["status"], received["kind"]) == ("return_received", "return")
    assert refunded is not None and (refunded["status"], refunded["kind"]) == ("refunded", "return")
    # every Amazon shipping mail carries the right of withdrawal with "Erstattung": still a parcel
    shipped = parse(
        _mail("versandbestaetigung@amazon.de", "Versendet: „Tee...“", "Amazon.de"),
        "Dein Paket wurde versendet!\nAnkunft morgen\nBestellnr.\n028-1111111-3333333\n* Tee\n  Menge: 1\n"
        "Folgen des Widerrufs: Wenn du diesen Vertrag widerrufst, erstatten wir … Die Erstattung erfolgt unverzüglich",
        SENT,
    )
    assert shipped is not None and shipped["kind"] == "parcel" and shipped["status"] == "in_transit"


def test_readable_text_and_shop_names() -> None:
    assert readable("[Filiale 617](https://x.example/a)\r\n[https://x.example]\r\n**Hallo**") == "Filiale 617\nHallo"
    assert shop_key("Beispiel Schokolade GmbH") == shop_key("beispiel schokolade") == "beispiel schokolade"


# ------------------------------------------------------------------ the list of parcels
async def _insights(hass: HomeAssistant, opts: dict[str, Any] | None = None) -> Insights:
    log = ActivityLog(hass, "parcels-more")
    await log.async_load()
    insights = Insights(hass, "parcels-more", SimpleNamespace(guard=None), MagicMock(), log, opts or {}, language="de")
    await insights.async_load()
    return insights


def _merge(insights: Insights, sender: str, subject: str, text: str, when: datetime, mid: str, name: str = "") -> None:
    info = parse(_mail(sender, subject, name, mid), text, when)
    assert info is not None
    insights._merge_parcel(info, fire=True, text=text)  # noqa: SLF001


async def test_a_number_handed_from_post_at_to_dhl_is_one_parcel(hass: HomeAssistant) -> None:
    insights = await _insights(hass)
    events = async_capture_events(hass, EVENT_PACKAGE)
    now = dt_util.now()
    _merge(
        insights,
        "meinesendung@post.at",
        "Ihre Beispiel Schokolade Bestellung-Sendung ist in Verteilung",
        "Ihre Sendung JJATA8224534003000001 zum Transport erhalten.",
        now - timedelta(days=3),
        "<at1>",
    )
    _merge(
        insights,
        "zustellung@dhl.de",
        "Ihre Beispiel Schokolade GmbH Sendung liegt am gewünschten Ablageort",
        LANGUAGES + "Ihre Sendung ist angekommen. https://x.dhl.de/?piececode=JJATA8224534003000001",
        now - timedelta(hours=2),
        "<dhl1>",
    )
    [parcel] = insights.parcels()
    assert parcel["status"] == "delivered" and parcel["carrier"] == "DHL"  # the carrier that delivered it
    assert parcel["shop"] == "Beispiel Schokolade GmbH" and parcel["place"] == {"kind": "doorstep"}
    await hass.async_block_till_done()
    assert [e.data["status"] for e in events] == ["in_transit", "delivered"]
    assert insights.parcel_learn == {"carrier:dhl": {"<at1>": 3}, "shop:beispiel schokolade": {"<at1>": 3}}


async def test_overdue_pick_up_reminders_and_asking_the_shop(hass: HomeAssistant) -> None:
    insights = await _insights(hass)
    events = async_capture_events(hass, EVENT_PACKAGE)
    now = dt_util.now()
    _merge(
        insights,
        "versand@shop.example",
        "Ihre Bestellung 4711-2026 ist unterwegs",
        f"Ihr Paket wurde an DPD übergeben.\nPaketnummer: 01234567890123\nVoraussichtliche Zustellung: {(now - timedelta(days=3)).strftime('%d.%m.%Y')}",
        now - timedelta(days=5),
        "<late1>",
        "Beispielshop",
    )
    [late] = insights.parcels()
    assert late["late"] == 3 and late["ask_to"] == "versand@shop.example"
    assert insights._remind() is True and insights._remind() is False  # noqa: SLF001 - once
    await hass.async_block_till_done()
    assert [e.data.get("reminder") for e in events if e.data.get("reminder")] == ["late"]
    assert "place" not in events[-1].data  # the pick-up code never goes on the event bus

    until = (now + timedelta(days=1)).date()
    insights.packages[0].update(
        status="pickup", place={"kind": "pickup", "name": "Packstation 101", "until": until.isoformat()}
    )
    assert insights._remind() is True  # noqa: SLF001
    await hass.async_block_till_done()
    assert events[-1].data["reminder"] == "pickup_due"


async def test_returns_wait_for_the_money(hass: HomeAssistant) -> None:
    insights = await _insights(hass)
    now = dt_util.now()
    _merge(
        insights,
        "noreply@shop.example",
        "Wir haben Ihre Rücksendung erhalten",
        "Bestellnummer: 4711-22",
        now - timedelta(days=15),
        "<r1>",
        "Shop",
    )
    [ret] = insights.parcels()
    assert ret["kind"] == "return" and ret["status"] == "return_received" and ret["quiet"] == 15  # money there?
    await insights.async_parcel_arrived(ret["id"])
    assert insights.parcels()[0]["status"] == "refunded" and insights.parcel_silent == []  # nothing learned
    _merge(
        insights,
        "noreply@shop.example",
        "Ihre Erstattung wurde veranlasst",
        "Bestellnummer: 4711-22",
        now,
        "<r2>",
        "Shop",
    )
    assert [p["status"] for p in insights.parcels()] == ["refunded"]  # the refund joined the return


async def test_learned_days_give_an_estimate_and_a_shop_is_guessed(hass: HomeAssistant) -> None:
    insights = await _insights(hass)
    insights.parcel_learn = {"carrier:dhl": {"<a>": 2, "<b>": 3, "<c>": 3}}
    now = dt_util.now()
    _merge(
        insights,
        "shop@beispiel.example",
        "Bestellbestätigung 4711-99",
        "Bestellnummer 4711-99\n1 x Teekanne\n19,99 €",
        now - timedelta(days=1),
        "<o1>",
        "Beispiel",
    )
    _merge(
        insights,
        "noreply@dhl.de",
        "Ihr Paket ist unterwegs",
        LANGUAGES + "Sendungsnummer 00340434161094000077",
        now,
        "<d1>",
    )
    carrier = next(p for p in insights.parcels() if p["number"])
    assert carrier["eta_guess"] == (now.date() + timedelta(days=3)).isoformat()
    assert carrier["shop_guess"]["shop"] == "Beispiel"
    await insights.async_parcel_shop(carrier["id"], "Teehaus")
    assert next(p for p in insights.parcels() if p["number"])["shop"] == "Teehaus"
    insights._apply_fixes()  # noqa: SLF001 - kept when the mails are read again
    assert next(p for p in insights.packages if p["number"])["shop_set"] == "Teehaus"


async def test_dhl_live_status(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    insights = await _insights(hass, {CONF_DHL_API_KEY: "test-key"})
    now = dt_util.now()
    _merge(
        insights,
        "noreply@dhl.de",
        "Ihr Paket ist unterwegs",
        LANGUAGES + "Sendungsnummer 00340434161094000077",
        now - timedelta(days=1),
        "<d1>",
    )
    answer = {
        "status": "delivered",
        "text": "Die Sendung wurde zugestellt.",
        "at": now.isoformat(),
        "eta": None,
        "window": None,
    }
    asked = AsyncMock(return_value=answer)
    monkeypatch.setattr(tracking, "async_dhl", asked)
    await insights.async_parcels_tick(MagicMock())
    assert asked.await_args.args[1:3] == ("test-key", "00340434161094000077")
    [parcel] = insights.parcels()
    assert parcel["status"] == "delivered" and parcel["live"]["text"] == "Die Sendung wurde zugestellt."
    asked.side_effect = tracking.TrackingError("no", auth=True)
    insights._live_at = 0  # noqa: SLF001
    await insights.async_parcels_tick(MagicMock())
    assert insights.live_error is None  # nothing open to ask any more


def test_dhl_status_words() -> None:
    assert tracking.status_of("transit", "Die Sendung wurde in das Zustellfahrzeug geladen") == "out_for_delivery"
    assert tracking.status_of("transit", "Die Sendung liegt in der Packstation zur Abholung bereit") == "pickup"
    assert tracking.status_of("failure", "") == "problem" and tracking.status_of("unknown", "") is None


async def test_calendar_and_tool(hass: HomeAssistant) -> None:
    today = dt_util.now().date()
    parcels = [
        {
            "id": "a",
            "status": "out_for_delivery",
            "eta": today.isoformat(),
            "window": "12:30–15:30",
            "shop": "Beispiel",
            "carrier": "DHL",
            "items": [{"name": "Tee"}],
        },
        {
            "id": "b",
            "status": "in_transit",
            "eta": None,
            "eta_guess": (today + timedelta(days=2)).isoformat(),
            "shop": None,
            "carrier": "DPD",
            "items": [],
        },
        {
            "id": "c",
            "status": "pickup",
            "place": {
                "kind": "pickup",
                "name": "Filiale 617",
                "address": "12345 Musterstadt",
                "code": "1234",
                "until": (today + timedelta(days=5)).isoformat(),
            },
            "shop": "Zigarren",
            "items": [],
        },
        {"id": "d", "status": "delivered", "eta": today.isoformat(), "shop": "Alt", "items": []},
    ]
    events = parcel_events(parcels, "de")
    assert [e.summary for e in events] == [
        "Paket: Beispiel (DHL)",
        "Paket (geschätzt): DPD",
        "Abholen: Zigarren – Filiale 617",
    ]
    assert (
        events[0].start.hour == 12 and isinstance(events[1].start, date) and events[2].location == "12345 Musterstadt"
    )
    answer = parcel_answer({**parcels[2], "kind": "parcel", "late": None, "quiet": None})
    assert answer["place"] == {
        "kind": "pickup",
        "name": "Filiale 617",
        "address": "12345 Musterstadt",
        "until": parcels[2]["place"]["until"],
    }


def test_a_warning_in_an_order_confirmation_is_no_status() -> None:
    """Regression (a real chocolate shop): "falls Ihr Paket … nicht zugestellt werden kann" made the order a problem."""
    text = (
        "Bestätigung über den Erhalt Ihrer Bestellung (Bestellnr. 2160001)\n\nvielen Dank für Ihre Bestellung im "
        "Beispiel Schoko-Laden! \n\nBitte prüfen Sie Ihre Angaben auf deren Richtigkeit, falls Ihr Paket aufgrund eines "
        "Adressfehlers oder dessen Unvollständigkeit nicht zugestellt werden kann, kommt es als kostenpflichtige "
        "Rücksendung wieder zu uns.\n\nProdukte\n\n 9 Stk\n\n Pralinenbox\n\n 266,40 €\n"
    )
    info = parse(_mail("online-shop@schoko.example", "Ihre Bestellung im Beispiel Onlineshop"), text, SENT)
    assert info is None or info["status"] == "ordered"
