"""Parcels in the panel: the pick-up place with its code, an overdue parcel (and a draft to the shop), a return
waiting for its money, a carrier's parcel with a guessed shop, DHL's own words."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit


def _foryou(panel) -> None:
    panel.js("el._setTab('foryou'); await wait(600);")


def _row(panel, shop: str) -> str:
    return panel.js(
        "const rows = [...root.querySelectorAll('[data-widget=\"fy-parcels\"] .fy-row')];"
        f"return rows.find((r) => r.querySelector('strong').textContent === {shop!r})?.innerText.replace(/\\s+/g, ' ').trim() || null;"
    )


def test_pick_up_place_code_and_deadline(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    row = _row(panel, "BEISPIEL ZIGARREN")
    assert "liegt zur Abholung bereit · abholen bis" in row
    assert "Filiale 617" in row and "Postfiliale 617, Beispielstr. 1, 12345 Musterstadt" in row
    assert panel.text('.fy-place [data-action="fy-copy"]') == "Code 1745670098020000"
    assert _row(panel, "Gartenmarkt").startswith("Gartenmarkt zugestellt am Ablageort")


def test_an_overdue_parcel_asks_the_shop_with_a_draft(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    assert panel.text(".fy-quiet.late > span") == "3 Tage überfällig"
    # the draft opens in the mail app: catch the link instead of leaving the page
    panel.js("window.__href = null; HTMLAnchorElement.prototype.click = function () { window.__href = this.href; };")
    panel.click('.fy-quiet.late [data-action="fy-parcel-ask"]', 200)
    href = panel.js("return window.__href;")
    parts = urlsplit(href)
    query = parse_qs(parts.query)
    assert parts.scheme == "mailto" and parts.path == "service@lampen.example"
    assert query["subject"] == ["Bestellung L-20931: Paket noch nicht angekommen"]
    assert "Sendungsnummer: 01234567890999 · DPD" in query["body"][0] and "Bestellnummer: L-20931" in query["body"][0]
    assert panel.js("return root.querySelector('.fy-quiet.late .sr').textContent;").startswith("Öffnet einen Entwurf")


def test_a_return_waits_for_the_money(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    row = _row(panel, "Modehaus")
    assert "Rücksendung beim Shop" in row and "Seit 15 Tagen beim Shop – ist das Geld da?" in row
    assert (
        panel.js(
            "return [...root.querySelectorAll('[data-widget=\"fy-parcels\"] .fy-row')].find((r) => r.innerText.includes('Modehaus')).querySelector('.pstep').getAttribute('aria-label');"
        )
        == "Fortschritt: Beim Shop"
    )
    panel.js(
        "[...root.querySelectorAll('[data-widget=\"fy-parcels\"] .fy-row')].find((r) => r.innerText.includes('Modehaus'))"
        ".querySelector('[data-action=\"fy-parcel-arrived\"]').click(); await wait(500);"
    )
    assert panel.js("return el._s.insights.parcels.find((p) => p.id === 'k10').status;") == "refunded"


def test_a_guessed_shop_an_estimate_and_dhls_words(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    row = _row(panel, "DHL")
    assert "unterwegs · ca." in row and "geschätzt aus früheren Lieferungen" in row
    assert "DHL meldet: Die Sendung wurde im Start-Paketzentrum bearbeitet." in row
    assert panel.text(".fy-quiet.guess > span") == "Gehört wohl zur Bestellung bei Amazon.de"
    panel.click('.fy-quiet.guess [data-action="fy-parcel-join"]', 500)
    assert not panel.js("return el._s.insights.parcels.some((p) => p.id === 'k11');")


def test_naming_the_shop(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    panel.js(
        'root.querySelector(\'[data-action="fy-parcel-open"][data-id="k11"]\').click(); await wait(300);'
        "root.getElementById('fy-shop-k11').value = 'Teehaus';"
        'root.querySelector(\'[data-action="fy-parcel-shop"][data-id="k11"]\').click(); await wait(500);'
    )
    assert panel.js("return el._s.insights.parcels.find((p) => p.id === 'k11').shop;") == "Teehaus"
