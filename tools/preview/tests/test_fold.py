"""A folding phone (iPhone Duo: 466×678 folded, 626×890 opened, 890×626 opened and turned) and parcels that never
report their delivery."""

from __future__ import annotations

STATE = """() => { const el = document.querySelector('friedafetch-mail-panel'); const r = el.shadowRoot;
  return { sheet: !!r.querySelector('.sheet.mailsheet'), reader: getComputedStyle(r.querySelector('.reader')).display,
    open: el._s.act.open, short: el.classList.contains('short'), inbar: !!r.querySelector('.toolbar .tabsbar.inbar'),
    toolbar: r.querySelector('.toolbar').getBoundingClientRect().height,
    first: r.querySelector('.mlist li.m').getBoundingClientRect().top }; }"""


def _until(page, check: str) -> dict:
    """Wait until the panel has followed the new size (slow runners need more than a fixed pause), then read it."""
    page.wait_for_function(f"(() => {{ const s = ({STATE})(); return {check}; }})()", timeout=5000)
    return page.evaluate(STATE)


def _phone(browser, site, width: int, height: int):
    ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    page.goto(f"{site}/postfach.html")
    page.wait_for_function("document.title === 'ready'", timeout=20000)
    page.wait_for_timeout(700)
    return ctx, page


def test_folding_open_and_shut_keeps_the_mail(browser, site) -> None:
    ctx, page = _phone(browser, site, 466, 678)
    folded = page.evaluate(STATE)
    assert folded["reader"] == "none" and folded["open"] is None  # the outer screen: the list only
    assert folded["toolbar"] <= 46 and folded["first"] < 260  # a slim head: the first mail in the upper third
    page.set_viewport_size({"width": 626, "height": 890})  # opened: list and mail side by side
    opened = _until(page, "s.reader !== 'none' && !!s.open && !s.sheet")
    assert opened["reader"] != "none" and opened["open"] and not opened["sheet"]
    page.set_viewport_size({"width": 466, "height": 678})  # shut again: the same mail as its own page
    shut = _until(page, "s.sheet")
    assert shut["sheet"] and shut["open"] == opened["open"]
    page.set_viewport_size({"width": 626, "height": 890})  # and back into the reading pane
    again = _until(page, "!s.sheet && s.reader !== 'none'")
    assert not again["sheet"] and again["reader"] != "none" and again["open"] == opened["open"]
    rtop = page.evaluate(
        "() => document.querySelector('friedafetch-mail-panel').shadowRoot.querySelector('.reader .rtop').getBoundingClientRect().height"
    )
    assert rtop < 60  # the mail's buttons in one row
    ctx.close()


def test_opened_and_turned_the_tabs_share_the_title_row(browser, site) -> None:
    ctx, page = _phone(browser, site, 890, 626)
    state = page.evaluate(STATE)
    assert state["short"] and state["inbar"] and state["toolbar"] <= 48
    page.evaluate(
        "() => document.querySelector('friedafetch-mail-panel').shadowRoot.querySelector('.toolbar #tab-foryou').click()"
    )
    page.wait_for_timeout(500)
    assert page.evaluate("() => document.querySelector('friedafetch-mail-panel')._s.tab") == "foryou"
    page.set_viewport_size({"width": 626, "height": 890})  # upright: the tabs below the title again
    page.wait_for_function(
        "() => { const r = document.querySelector('friedafetch-mail-panel').shadowRoot;"
        " return !!r.querySelector('.tabsbar') && !r.querySelector('.toolbar .tabsbar'); }",
        timeout=5000,
    )
    ctx.close()


def test_a_parcel_without_news_asks_and_learns(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    panel.js("el._setTab('foryou'); await wait(600);")
    asking = ".fy-quiet:not(.assumed):not(.late):not(.guess)"  # late, a guessed shop and a refund ask other things
    assert panel.text(f"{asking} > span") == "Seit 6 Tagen keine Neuigkeit – angekommen?"
    assert panel.text(".fy-quiet.assumed > span") == "Teeversand meldet keine Zustellung"
    assert panel.text('[data-widget="fy-parcels"] .fy-except-head') == "Ausnahmen1"
    panel.click(f'{asking} [data-action="fy-parcel-arrived"]', 600)  # it came: delivered, and the shop is learned
    assert panel.text(f"{asking} > span") == "Seit 15 Tagen beim Shop – ist das Geld da?"  # only the return asks now
    assert panel.js("return el._s.insights.parcel_silent;") == ["tee.example", "huellen.example"]
    assert panel.text(".undobar .ut") == "Als angekommen vermerkt"
    panel.click('.fy-quiet.assumed [data-action="fy-parcel-waiting"]', 600)  # "still missing": on its way again
    assert panel.js("return el._s.insights.parcels.find((p) => p.id === 'k7').status;") == "in_transit"
    # the exceptions fold away; each shop shows its own name and is taken back on its own
    panel.click('[data-widget="fy-parcels"] [data-action="fy-except-open"]', 300)
    assert panel.js(
        "return [...root.querySelectorAll('.fy-chip')].map((c) => [c.querySelector('.nm').textContent, c.querySelector('.dm').textContent]);"
    ) == [["Teeversand", "tee.example"], ["Hüllenwerk", "huellen.example"]]
    assert (
        panel.js("return root.querySelector('.fy-chip [data-item=\"huellen.example\"]').getAttribute('aria-label');")
        == "Hüllenwerk · huellen.example: wieder nachfragen"
    )
    panel.click('.fy-chip [data-action="fy-restore-one"][data-item="huellen.example"]', 600)
    assert panel.js("return el._s.insights.parcel_silent;") == ["tee.example"]
    panel.click('.fy-chip [data-action="fy-restore-one"][data-item="tee.example"]', 600)
    assert panel.js("return el._s.insights.parcel_silent;") == []
    assert panel.count(".fy-except") == 0  # nothing left to show


def test_done_can_be_undone_later_from_the_history(open_panel) -> None:
    """Regression: "Undo" of "Done" failed once anything else in the list had changed (or the bar was gone)."""
    panel = open_panel("postfach", "tab=foryou")
    panel.js("el._setTab('foryou'); await wait(600);")
    first = panel.js("return el._s.insights.followups[0].id;")
    panel.click(f'[data-action="fy-dismiss"][data-kind="followup"][data-id="{first}"]', 500)
    assert panel.text(".undobar .ut") == "Als erledigt markiert"
    assert first not in panel.js("return el._s.insights.followups.map((f) => f.id);")
    panel.js("root.querySelector('.undobar [data-undo-close]').click(); await wait(200);")  # the bar is gone
    # meanwhile something else changes (a parcel hidden): the list is no longer as it was
    panel.click('[data-widget="fy-parcels"] .fy-open', 400)
    panel.click('[data-widget="fy-parcels"] .fy-where [data-action="fy-dismiss"]', 500)
    # the history still brings the reply back
    panel.js("el._histOpen(); await wait(300);")
    panel.js(
        "[...root.querySelectorAll('.hist li')].find((li) => li.textContent.includes('Als erledigt markiert'))"
        ".querySelector('[data-action=\"hist-undo\"]').click(); await wait(600);"
    )
    assert panel.js("return el._s.error || null;") is None
    assert first in panel.js("return el._s.insights.followups.map((f) => f.id);")


def test_show_all_again_brings_the_replies_back_at_once(open_panel) -> None:
    panel = open_panel("postfach", "tab=foryou")
    panel.js("el._setTab('foryou'); await wait(600);")
    ids = panel.js("return el._s.insights.followups.map((f) => f.id);")
    for fid in ids:
        panel.click(f'[data-action="fy-dismiss"][data-kind="followup"][data-id="{fid}"]', 400)
    assert panel.js("return el._s.insights.followups.length;") == 0
    panel.click('[data-action="fy-restore"][data-kind="followup"]', 500)
    assert sorted(panel.js("return el._s.insights.followups.map((f) => f.id);")) == sorted(ids)
