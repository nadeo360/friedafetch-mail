"""Parcels in the panel: grouped by when they come, one calm line each; the pick-up code for the counter, an overdue
parcel (and a draft to the shop), a return waiting for its money, a carrier's parcel with a guessed shop, DHL's own
words in the details, parcels of one order, a parcel added by hand, DHL's live status offered where it helps."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit


def _foryou(panel) -> None:
    panel.js("el._setTab('foryou'); await wait(600);")


def _row(panel, pid: str) -> str | None:
    """A parcel's line, with what it asks below it (the details closed)."""
    return panel.js(
        f"return root.querySelector('.fy-row[data-parcel=\"{pid}\"]')?.innerText.replace(/\\s+/g, ' ').trim() || null;"
    )


def _details(panel, pid: str) -> str:
    panel.js(f"root.querySelector('.fy-row[data-parcel=\"{pid}\"] .fy-open').click(); await wait(300);")
    return panel.js("return root.querySelector('.fy-where').innerText.replace(/\\s+/g, ' ').trim();")


def test_groups_by_when_they_come(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    groups = panel.js(
        "return [...root.querySelectorAll('[data-widget=\"fy-parcels\"] h3.fy-group')].map((h) => {"
        " const ids = [...h.nextElementSibling.querySelectorAll('.fy-row')].map((r) => r.dataset.parcel);"
        " return [h.firstElementChild.textContent, ids]; });"
    )
    assert groups == [
        ["Heute", ["k9", "k1"]],  # overdue is still expected today
        ["Abholen", ["k8"]],
        ["Diese Woche", ["k4", "k11", "k2", "k5"]],
        ["Noch ohne Termin", ["k13", "k6"]],
        ["Rücksendungen", ["k10"]],
        ["Angekommen", ["k12", "k3", "k7"]],  # the newest first
    ]
    assert panel.count(".pweek") == 0 and panel.count('[data-widget="fy-parcels"] .pstep') == 0  # steps: details


def test_one_line_names_what_is_in_it_and_when(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    assert (
        _row(panel, "k1")
        == "2 × Sofa-Kissen Leinen, Salbeigrün +1 weitere 10:00–14:00 · Shop Versand · Paket 2 von 2 (1 schon da)"
    )
    assert _row(panel, "k12") == "Shop Versand liegt im Briefkasten · Paket 1 von 2 (1 schon da)"
    assert _row(panel, "k3") == "Gartenmarkt liegt am Ablageort"
    assert _row(panel, "k13") == "Von Oma unterwegs"
    assert _row(panel, "k9").startswith("Stehleuchte Messing, 160 cm erwartet ")  # how late: the box below
    assert panel.text('[data-widget="fy-parcels"] .chead .badge') == "8"


def test_pick_up_code_for_the_counter(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    assert _row(panel, "k8").startswith("BEISPIEL ZIGARREN abholen bis ")
    assert panel.count(".fy-code") == 0
    panel.click('[data-action="fy-parcel-code"]', 300)
    assert panel.text(".fy-place.big .fy-code") == "1745670098020000"
    place = panel.js("return root.querySelector('.fy-place.big').innerText.replace(/\\s+/g, ' ');")
    assert "Filiale 617" in place and "Postfiliale 617, Beispielstr. 1, 12345 Musterstadt" in place
    assert (
        panel.js("return root.querySelector('[data-action=\"fy-parcel-code\"]').getAttribute('aria-expanded');")
        == "true"
    )


def test_details_hold_the_steps_number_and_dhls_words(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    assert "ca." in _row(panel, "k11")
    details = _details(panel, "k11")
    assert "DHL meldet: Die Sendung wurde im Start-Paketzentrum bearbeitet." in details
    assert "00340434161094000077" in details and "Verfolgen" in details
    assert (
        panel.js("return root.querySelector('.fy-where .pstep').getAttribute('aria-label');")
        == "Fortschritt: Unterwegs"
    )
    assert "von Hand hinzugefügt" in _details(panel, "k13")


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
    row = _row(panel, "k10")
    assert "Rücksendung beim Shop" in row and "Seit 15 Tagen beim Shop – ist das Geld da?" in row
    _details(panel, "k10")
    assert (
        panel.js("return root.querySelector('.fy-where .pstep').getAttribute('aria-label');")
        == "Fortschritt: Beim Shop"
    )
    panel.click('.fy-row[data-parcel="k10"] [data-action="fy-parcel-arrived"]', 500)
    assert panel.js("return el._s.insights.parcels.find((p) => p.id === 'k10').status;") == "refunded"


def test_a_guessed_shop_joins_its_order(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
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


def test_adding_a_parcel_by_hand_and_taking_it_back(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    panel.click('[data-action="fy-parcel-add-open"]', 300)
    assert panel.js("return root.activeElement?.id;") == "fy-add-number"
    panel.js(
        "root.getElementById('fy-add-number').value = 'hallo';"
        "root.querySelector('[data-action=\"fy-parcel-add\"]').click(); await wait(400);"
    )
    assert panel.count(".fy-add") == 1  # refused: the form stays, nothing added
    panel.js(
        "root.getElementById('fy-add-number').value = 'jjd 0003 9000 7810 2271 71';"
        "root.getElementById('fy-add-name').value = 'Kleinanzeige';"
        "root.querySelector('[data-action=\"fy-parcel-add\"]').click(); await wait(500);"
    )
    assert panel.count(".fy-add") == 0
    added = panel.js("return el._s.insights.parcels.find((p) => p.manual && p.shop === 'Kleinanzeige');")
    assert added["number"] == "JJD000390007810227171" and added["carrier"] == "DHL"
    assert "Paket hinzugefügt" in panel.js("return root.querySelector('.undobar')?.textContent || '';")


def test_dhl_live_status_is_offered_and_can_be_declined(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    assert panel.count("#fy-dhl-key") == 0  # short at first
    panel.click('[data-action="fy-live-setup"]', 300)
    assert panel.js("return root.getElementById('fy-dhl-key').type;") == "password"
    # a refused key: said right there, the field stays open, the tab stays
    panel.js(
        "root.getElementById('fy-dhl-key').value = 'falscher-key-123';"
        "root.querySelector('[data-action=\"fy-live-key\"]').click(); await wait(80);"
    )
    assert panel.text('[data-action="fy-live-key"]') == "Wird geprüft …"
    panel.page.wait_for_timeout(500)
    assert panel.text(".fy-key-error span").startswith("DHL hat diesen Schlüssel abgelehnt")
    assert panel.js("return root.getElementById('fy-dhl-key').getAttribute('aria-invalid');") == "true"
    assert panel.js("return el._s.insights.parcel_live;") is None
    # a good one: the offer goes, one line says the live status is on and when DHL last answered
    panel.js(
        "root.getElementById('fy-dhl-key').value = 'example-key-123';"
        "root.querySelector('[data-action=\"fy-live-key\"]').click(); await wait(600);"
    )
    assert panel.count(".fy-offer") == 0 and panel.js("return el._s.insights.parcel_live;") == "on"
    assert panel.js("return el._s.tab;") == "foryou"
    assert panel.text(".fy-live strong") == "DHL-Live-Status an"
    assert "zuletzt abgefragt" in panel.text(".fy-live > span")
    # the key can be changed (and the change cancelled)
    panel.click('.fy-live [data-action="fy-live-setup"]', 300)
    assert panel.count("#fy-dhl-key") == 1 and panel.count(".fy-live") == 0
    assert panel.text('[data-action="fy-live-key"]') == "Speichern"
    panel.click('[data-action="fy-live-cancel"]', 300)
    assert panel.count("#fy-dhl-key") == 0 and panel.count(".fy-live") == 1


def test_the_live_status_says_what_went_wrong(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    panel.js(
        "Object.assign(el._s.insights, { parcel_live: 'on', parcel_live_offer: false, parcel_live_error: 'auth' }); el._render(); await wait(200);"
    )
    assert panel.text(".fy-live.bad > span") == "DHL-Live-Status: DHL lehnt den Schlüssel ab."
    assert panel.count('.fy-live.bad [data-action="fy-live-setup"]') == 1


def test_declining_the_offer(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    _foryou(panel)
    panel.click('[data-action="fy-live-off"]', 400)
    assert panel.count(".fy-offer") == 0


def test_a_notification_opens_the_parcels(open_panel) -> None:
    panel = open_panel("postfach", "view=parcels")
    panel.page.wait_for_timeout(600)
    assert panel.js("return el._s.tab;") == "foryou"
    assert "view=" not in panel.page.url


def test_the_tile_says_it_in_one_line(open_panel) -> None:
    panel = open_panel("postfach", "card=1")
    line = panel.page.evaluate(
        "() => document.querySelector('friedafetch-mail-parcels-card').shadowRoot.querySelector('.tile-b').innerText.replace(/\\s+/g, ' ').trim()"
    )
    assert line.startswith("Pakete 1 heute · 1 überfällig · 1 abholen (bis ")
    assert line.endswith(" · 5 unterwegs")  # on its way: not ordered, not a return
    panel.page.evaluate(
        "() => document.querySelector('friedafetch-mail-parcels-card').shadowRoot.querySelector('.tile-b').click()"
    )
    assert panel.page.evaluate("() => location.search").startswith("?view=parcels")
    assert not panel.problems
