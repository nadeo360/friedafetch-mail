"""DHL's key: tried once when it is saved, a refused one is not kept, and saving it does not restart the account
(the panel stays where it is). Keys and numbers are examples."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant

from custom_components.friedafetch_mail import tracking
from custom_components.friedafetch_mail.const import CONF_DHL_API_KEY

from .conftest import setup_core, setup_postfach


@pytest.mark.parametrize(
    ("answer", "check"),
    [
        (AsyncMock(return_value=None), "ok"),  # DHL does not know the test number: the key was taken
        (AsyncMock(side_effect=tracking.TrackingError("no", auth=True)), "auth"),
        (AsyncMock(side_effect=tracking.TrackingError("later", limited=True)), "limited"),
        (AsyncMock(side_effect=tracking.TrackingError("down")), "failed"),
    ],
)
async def test_the_key_is_tried_with_a_number_never_sent(
    monkeypatch: pytest.MonkeyPatch, answer: AsyncMock, check: str
) -> None:
    monkeypatch.setattr(tracking, "async_dhl", answer)
    assert await tracking.async_check_dhl_key(MagicMock(), "beispiel-key") == check
    assert answer.await_args.args[1:3] == ("beispiel-key", tracking.PROBE)


async def test_saving_the_key_in_the_panel(hass: HomeAssistant, hass_ws_client, monkeypatch) -> None:
    core = await setup_core(hass)
    entry = await setup_postfach(hass, core)
    ws = await hass_ws_client(hass)
    reloads = MagicMock()
    monkeypatch.setattr(hass.config_entries, "async_schedule_reload", reloads)

    monkeypatch.setattr(tracking, "async_dhl", AsyncMock(side_effect=tracking.TrackingError("no", auth=True)))
    await ws.send_json({"id": 1, "type": "friedafetch_mail/insights/parcel_live", "key": "falscher-key"})
    msg = await ws.receive_json()
    assert msg["success"] and msg["result"]["key_check"] == "auth"
    assert CONF_DHL_API_KEY not in entry.options  # a refused key is not kept

    monkeypatch.setattr(tracking, "async_dhl", AsyncMock(return_value=None))
    await ws.send_json({"id": 2, "type": "friedafetch_mail/insights/parcel_live", "key": "richtiger-key"})
    msg = await ws.receive_json()
    result = msg["result"]
    assert result["key_check"] == "ok" and result["parcel_live"] == "on" and result["parcel_live_error"] is None
    assert result["parcel_live_checked"]  # the panel shows that the key works
    assert entry.options[CONF_DHL_API_KEY] == "richtiger-key"
    await hass.async_block_till_done()
    reloads.assert_not_called()  # only the key changed: no restart
    assert entry.runtime_data.insights.opts[CONF_DHL_API_KEY] == "richtiger-key"

    # DHL not reachable: kept, and the reason is shown until DHL answers
    monkeypatch.setattr(tracking, "async_dhl", AsyncMock(side_effect=tracking.TrackingError("down")))
    await ws.send_json({"id": 3, "type": "friedafetch_mail/insights/parcel_live", "key": "noch-ein-key"})
    msg = await ws.receive_json()
    assert msg["result"]["key_check"] == "failed" and msg["result"]["parcel_live_error"] == "failed"
    assert entry.options[CONF_DHL_API_KEY] == "noch-ein-key"

    # anything else changing still restarts the account
    hass.config_entries.async_update_entry(entry, options={**entry.options, "parcel_notify": False})
    await hass.async_block_till_done()
    reloads.assert_called_once_with(entry.entry_id)


async def test_a_refused_key_in_the_options(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    core = await setup_core(hass)
    entry = await setup_postfach(hass, core)
    monkeypatch.setattr(tracking, "async_dhl", AsyncMock(side_effect=tracking.TrackingError("no", auth=True)))
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "parcels"})
    form = {"parcel_calendar": True, "parcel_notify": True, CONF_DHL_API_KEY: "falscher-key"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], form)
    assert result["type"] == "form" and result["errors"] == {CONF_DHL_API_KEY: "dhl_key_refused"}
    monkeypatch.setattr(tracking, "async_dhl", AsyncMock(return_value=None))
    result = await hass.config_entries.options.async_configure(result["flow_id"], form | {CONF_DHL_API_KEY: "gut"})
    assert result["type"] == "create_entry" and entry.options[CONF_DHL_API_KEY] == "gut"
