"""Live status of DHL parcels from DHL's own tracking API – only with the user's own API key (opt-in).

Frieda Postfach reads parcels from shipping mails. Some shops write only when a parcel leaves; DHL writes only for
parcels it knows the receiver of. With a free key from developer.dhl.com ("Shipment Tracking – Unified"), the
status of the open DHL parcels is asked from DHL now and then: the tracking number goes to DHL, nothing else.
"""

from __future__ import annotations

import re
from typing import Any

import aiohttp

DHL_URL = "https://api-eu.dhl.com/track/shipments"
TIMEOUT = aiohttp.ClientTimeout(total=15)
_NUMBER = re.compile(r"[0-9A-Z]{8,35}")


class TrackingError(Exception):
    """The carrier's API said no; `auth` when the key itself was refused (stop asking until it changes)."""

    def __init__(self, message: str, *, auth: bool = False, limited: bool = False) -> None:
        super().__init__(message)
        self.auth = auth
        self.limited = limited


# a number of DHL's shape that was never sent: to a valid key DHL answers "not found", to a refused one 401
PROBE = "00340434161094000000"


async def async_check_dhl_key(session: aiohttp.ClientSession, key: str) -> str:
    """Whether DHL takes the key: "ok", "auth" (refused), "limited" (taken, but no requests left now) or "failed"
    (DHL not reachable: the key is unknown yet)."""
    try:
        await async_dhl(session, key, PROBE)
    except TrackingError as err:
        return "auth" if err.auth else "limited" if err.limited else "failed"
    return "ok"


def status_of(code: str, words: str) -> str | None:
    """DHL's status code and words as a parcel status of Frieda's."""
    words = words.lower()
    if code == "delivered":
        return "delivered"
    if code == "failure":
        return "problem"
    if code not in ("transit", "pre-transit"):
        return None
    if re.search(r"abhol|filiale|packstation|paketshop|pick-?up|collect", words):
        return "pickup"
    if re.search(r"zustellfahrzeug|in zustellung|wird heute|out for delivery|loaded onto the delivery", words):
        return "out_for_delivery"
    return "in_transit"


async def async_dhl(
    session: aiohttp.ClientSession, key: str, number: str, language: str = "de"
) -> dict[str, Any] | None:
    """The newest status DHL knows for a tracking number, or None when DHL does not know it (yet)."""
    if not _NUMBER.fullmatch(number):
        return None
    params = {"trackingNumber": number, "language": "de" if language.startswith("de") else "en"}
    try:
        async with session.get(DHL_URL, params=params, headers={"DHL-API-Key": key}, timeout=TIMEOUT) as resp:
            if resp.status == 404:
                return None
            if resp.status in (401, 403):
                raise TrackingError("DHL refused the API key", auth=True)
            if resp.status == 429:
                raise TrackingError("DHL's limit of requests is reached for now", limited=True)
            if resp.status != 200:
                raise TrackingError(f"DHL answered {resp.status}")
            data = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise TrackingError(f"DHL could not be asked: {type(err).__name__}") from err
    shipments = data.get("shipments") if isinstance(data, dict) else None
    if not shipments or not isinstance(shipments[0], dict):
        return None
    shipment = shipments[0]
    status = shipment.get("status") if isinstance(shipment.get("status"), dict) else {}
    text = " ".join(str(status.get(k) or "") for k in ("status", "description")).strip()
    eta = str(shipment.get("estimatedTimeOfDelivery") or "")[:10] or None
    frame = (
        shipment.get("estimatedDeliveryTimeFrame")
        if isinstance(shipment.get("estimatedDeliveryTimeFrame"), dict)
        else {}
    )
    window = None
    start, end = str(frame.get("estimatedFrom") or ""), str(frame.get("estimatedThrough") or "")
    if len(start) >= 16 and len(end) >= 16:
        eta = eta or start[:10]
        window = f"{start[11:16]}–{end[11:16]}"
    return {
        "status": status_of(str(status.get("statusCode") or ""), text),
        "text": re.sub(r"\s+", " ", str(status.get("description") or status.get("status") or ""))[:200],
        "at": str(status.get("timestamp") or "") or None,
        "eta": eta if eta and re.fullmatch(r"\d{4}-\d{2}-\d{2}", eta) else None,
        "window": window,
    }
