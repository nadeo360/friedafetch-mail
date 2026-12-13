"""The calendar "Parcels": when parcels are expected (with the time window when the mails name one), and the last
day to pick one up. Read from the same list as the panel; nothing is written to iCloud."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import CONF_PARCEL_CALENDAR, DEFAULT_PARCEL_CALENDAR
from .live import SIGNAL_PANEL
from .sensor import _device

WORDS = {
    "de": {"parcel": "Paket", "guess": "Paket (geschätzt)", "pickup": "Abholen", "return": "Rücksendung"},
    "en": {"parcel": "Parcel", "guess": "Parcel (estimate)", "pickup": "Pick up", "return": "Return"},
}


async def async_setup_entry(
    hass: HomeAssistant, entry: Any, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    link = entry.runtime_data
    if getattr(link, "insights", None) is None or not entry.options.get(CONF_PARCEL_CALENDAR, DEFAULT_PARCEL_CALENDAR):
        return
    async_add_entities([ParcelCalendar(entry, link, hass.config.language or "en")])


def _window(day: date, window: str | None) -> tuple[datetime, datetime] | None:
    try:
        a, b = str(window or "").split("–")
        start = datetime.combine(day, time.fromisoformat(a), dt_util.get_default_time_zone())
        end = datetime.combine(day, time.fromisoformat(b), dt_util.get_default_time_zone())
    except ValueError:
        return None
    return (start, end) if end > start else None


def parcel_events(parcels: list[dict[str, Any]], language: str) -> list[CalendarEvent]:
    """The parcels as calendar events, the earliest first."""
    words = WORDS["de" if language.startswith("de") else "en"]
    today = dt_util.now().date()
    out: list[CalendarEvent] = []
    for p in parcels:
        name = p.get("shop") or p.get("carrier") or p.get("subject") or "–"
        carrier = f" ({p['carrier']})" if p.get("carrier") and p.get("shop") else ""
        items = ", ".join(i["name"] for i in (p.get("items") or [])[:3])
        place = p.get("place") or {}
        if p.get("status") == "pickup" and place.get("until"):
            try:
                until = date.fromisoformat(str(place["until"]))
            except ValueError:
                continue
            where = place.get("name") or ""
            out.append(
                CalendarEvent(
                    start=until,
                    end=until + timedelta(days=1),
                    summary=f"{words['pickup']}: {name}" + (f" – {where}" if where else ""),
                    description=items or None,
                    location=place.get("address") or None,
                    uid=f"{p['id']}-pickup",
                )
            )
            continue
        if p.get("status") not in ("in_transit", "out_for_delivery", "problem"):
            continue
        guess = not p.get("eta") and bool(p.get("eta_guess"))
        iso = (
            p.get("eta") or p.get("eta_guess") or (today.isoformat() if p.get("status") == "out_for_delivery" else None)
        )
        if not iso:
            continue
        try:
            day = date.fromisoformat(str(iso))
        except ValueError:
            continue
        if day < today:
            day = today  # late: it is still expected, today
        summary = f"{words['guess' if guess else 'parcel']}: {name}{carrier}"
        timed = _window(day, p.get("window")) if not guess else None
        start, end = timed or (day, day + timedelta(days=1))
        out.append(CalendarEvent(start=start, end=end, summary=summary, description=items or None, uid=p["id"]))
    return sorted(out, key=lambda e: (e.start_datetime_local, e.summary))


class ParcelCalendar(CalendarEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "parcels"
    _attr_icon = "mdi:package-variant-closed"

    def __init__(self, entry: Any, link: Any, language: str) -> None:
        self._link = link
        self._language = language
        self._attr_unique_id = f"{entry.entry_id}_parcel_calendar"
        self._attr_device_info = _device(entry, link.name or link.label)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_PANEL, self._panel_changed))

    @callback
    def _panel_changed(self, core_entry_id: str, topic: str) -> None:
        if core_entry_id == self._link.core_entry_id and topic == "insights":
            self.async_write_ha_state()

    def _events(self) -> list[CalendarEvent]:
        return parcel_events(self._link.insights.parcels(), self._language)

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        return next((e for e in self._events() if e.end_datetime_local > now), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [e for e in self._events() if e.end_datetime_local > start_date and e.start_datetime_local < end_date]
