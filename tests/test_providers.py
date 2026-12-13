"""Other providers in Frieda Postfach: Gmail's views and trash name, push after a refused password."""

from typing import Any
from unittest.mock import AsyncMock

from custom_components.friedafetch_mail.activity import TRASH, _folder_name
from custom_components.friedafetch_mail.locate import async_locate

BOXES = [
    {"name": "INBOX", "special_use": None, "virtual": False},
    {"name": "[Gmail]/Alle Nachrichten", "special_use": "all", "virtual": True},
    {"name": "[Gmail]/Papierkorb", "special_use": "trash", "virtual": False},
    {"name": "Rechnungen", "special_use": None, "virtual": False},
]


def test_gmail_trash_is_the_trash() -> None:
    assert _folder_name("[Gmail]/Papierkorb") == TRASH
    assert _folder_name("[Gmail]/Trash") == TRASH
    assert _folder_name("Projekte/Papierkorb") == "Projekte/Papierkorb"  # an own folder of that name stays one


async def test_a_mail_is_found_in_its_label_before_all_mail() -> None:
    mail = AsyncMock()
    mail.async_mailboxes.return_value = BOXES
    asked: list[str] = []

    async def search(name: str, _criteria: Any) -> list[int]:
        asked.append(name)
        return [7] if name in ("Rechnungen", "[Gmail]/Alle Nachrichten") else []

    mail.async_search_uids.side_effect = search
    found = await async_locate(mail, None, "<1@example.com>")
    assert found["mailbox"] == "Rechnungen"
    assert asked == ["INBOX", "Rechnungen"]


async def test_an_archived_mail_is_found_in_all_mail() -> None:
    mail = AsyncMock()
    mail.async_mailboxes.return_value = BOXES

    async def search(name: str, _criteria: Any) -> list[int]:
        return [9] if name == "[Gmail]/Alle Nachrichten" else []

    mail.async_search_uids.side_effect = search
    found = await async_locate(mail, None, "<2@example.com>")
    assert (found["mailbox"], found["trash"]) == ("[Gmail]/Alle Nachrichten", False)


async def test_push_stops_after_a_refused_password() -> None:
    """No IMAP login from push while the account's password is refused (providers lock accounts)."""
    from unittest.mock import patch  # noqa: PLC0415

    from custom_components.friedafetch_mail.idle import MailWatcher  # noqa: PLC0415

    refused = {"now": True}
    marked: list[bool] = []
    watcher = MailWatcher(
        username="anna.beispiel@t-online.de",
        password="x",  # noqa: S106 - test value
        host="secureimap.t-online.de",
        port=993,
        on_new_mail=AsyncMock(),
        login_refused=lambda: refused["now"],
        on_refused=lambda: marked.append(True),
    )
    watcher._running = True  # noqa: SLF001
    with patch("custom_components.friedafetch_mail.idle.aioimaplib.IMAP4_SSL") as imap:
        await watcher._loop()  # noqa: SLF001
        assert imap.call_count == 0
        assert watcher.state == "error"
        refused["now"] = False
        client = imap.return_value
        client.wait_hello_from_server = AsyncMock()
        client.login = AsyncMock(return_value=type("R", (), {"result": "NO", "lines": []})())
        client.logout = AsyncMock()
        await watcher._loop()  # noqa: SLF001
    assert imap.call_count == 1
    assert marked == [True]
