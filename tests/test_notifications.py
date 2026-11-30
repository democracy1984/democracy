import asyncio

import services.notifications as notifications
from core import state
from tests.fakes import make_user


VICTIM = make_user(555000111, "Victim", None, is_self=False)


def test_first_message_has_ps_and_remembers(monkeypatch, db):
    sent = []

    async def fake_get_entity(value):
        return VICTIM

    async def fake_send_message(target, text, reply_to=None, parse_mode=None):
        sent.append(("message", getattr(target, "id", target), text, reply_to, parse_mode))

    async def fake_send_file(target, file, reply_to=None):
        sent.append(("file", getattr(target, "id", target), file))

    async def no_sleep(seconds):
        return None

    monkeypatch.setattr(notifications.client, "get_entity", fake_get_entity)
    monkeypatch.setattr(notifications.client, "send_message", fake_send_message)
    monkeypatch.setattr(notifications.client, "send_file", fake_send_file)
    monkeypatch.setattr(notifications.asyncio, "sleep", no_sleep)
    state.PM_DIALOG_USER_IDS.clear()
    state.PM_INTRO_SENT.clear()
    state.PM_OPT_OUT.clear()

    asyncio.run(notifications.try_send_pm(
        VICTIM.id, None, "promo", "sticker", chat_id=-100999, reply_to=42
    ))

    assert sent[0][0] == "message"
    assert "PS:" in sent[0][2]
    assert "/stopspamming" in sent[0][2]
    assert db.load_pm_intro_sent() == {VICTIM.id}
    assert sent[1][0] == "file"

    # Повторно — уже без PS
    sent.clear()
    asyncio.run(notifications.try_send_pm(VICTIM.id, None, "promo2", None))
    assert "PS:" not in sent[0][2]


def test_failed_dm_falls_back_to_chat(monkeypatch, db):
    sent = []
    fail_dm = {"value": True}

    async def fake_get_entity(value):
        return VICTIM

    async def fake_send_message(target, text, reply_to=None, parse_mode=None):
        if fail_dm["value"] and getattr(target, "id", target) == VICTIM.id:
            raise RuntimeError("privacy")
        sent.append(("message", getattr(target, "id", target), text, reply_to, parse_mode))

    async def fake_send_file(target, file, reply_to=None):
        sent.append(("file", getattr(target, "id", target), file))

    async def no_sleep(seconds):
        return None

    monkeypatch.setattr(notifications.client, "get_entity", fake_get_entity)
    monkeypatch.setattr(notifications.client, "send_message", fake_send_message)
    monkeypatch.setattr(notifications.client, "send_file", fake_send_file)
    monkeypatch.setattr(notifications.asyncio, "sleep", no_sleep)
    state.PM_DIALOG_USER_IDS.clear()
    state.PM_INTRO_SENT.clear()
    state.PM_OPT_OUT.clear()

    asyncio.run(notifications.try_send_pm(
        VICTIM.id, None, "promo", None, chat_id=-100999, reply_to=42
    ))

    assert sent
    assert sent[0][1] == -100999
    assert "tg://user?id=555000111" in sent[0][2]
    assert db.load_pm_intro_sent() == set()


def test_opt_out_blocks_message(monkeypatch, db):
    sent = []

    async def fake_get_entity(value):
        return VICTIM

    async def fake_send_message(*args, **kwargs):
        sent.append(args)

    monkeypatch.setattr(notifications.client, "get_entity", fake_get_entity)
    monkeypatch.setattr(notifications.client, "send_message", fake_send_message)
    state.PM_DIALOG_USER_IDS.clear()
    state.PM_INTRO_SENT.clear()
    state.PM_OPT_OUT.clear()
    state.PM_OPT_OUT.add(VICTIM.id)

    asyncio.run(notifications.try_send_pm(
        VICTIM.id, None, "promo", None, chat_id=-100999, reply_to=42
    ))
    assert sent == []


def test_nospam_skips_without_inbound_dm(monkeypatch):
    sent = []
    history = [type("Msg", (), {"out": True, "action": None})()]

    async def fake_get_entity(value):
        return VICTIM

    async def fake_send_message(*args, **kwargs):
        sent.append(args)

    async def fake_iter_messages(entity, limit=None):
        for msg in history:
            yield msg

    monkeypatch.setattr(notifications.client, "get_entity", fake_get_entity)
    monkeypatch.setattr(notifications.client, "send_message", fake_send_message)
    monkeypatch.setattr(notifications.client, "iter_messages", fake_iter_messages)
    state.NOSPAM = True
    state.PM_DIALOG_USER_IDS.add(VICTIM.id)

    asyncio.run(notifications.try_send_pm(
        VICTIM.id, None, "promo", None, chat_id=-100999, reply_to=42
    ))
    assert sent == []
    assert VICTIM.id in state.PM_NO_INBOUND_USER_IDS


def test_nospam_allows_when_inbound_dm_in_history(monkeypatch):
    sent = []
    history = [
        type("Msg", (), {"out": True, "action": None})(),
        type("Msg", (), {"out": False, "action": None})(),
    ]

    async def fake_get_entity(value):
        return VICTIM

    async def fake_send_message(target, text, reply_to=None, parse_mode=None):
        sent.append((getattr(target, "id", target), text))

    async def fake_iter_messages(entity, limit=None):
        for msg in history:
            yield msg

    async def no_sleep(seconds):
        return None

    monkeypatch.setattr(notifications.client, "get_entity", fake_get_entity)
    monkeypatch.setattr(notifications.client, "send_message", fake_send_message)
    monkeypatch.setattr(notifications.client, "iter_messages", fake_iter_messages)
    monkeypatch.setattr(notifications.asyncio, "sleep", no_sleep)
    state.NOSPAM = True
    state.PM_DIALOG_USER_IDS.add(VICTIM.id)

    asyncio.run(notifications.try_send_pm(
        VICTIM.id, None, "promo", None, chat_id=-100999, reply_to=42
    ))
    assert sent == [(VICTIM.id, "promo")]
    assert VICTIM.id in state.PM_INBOUND_USER_IDS


def test_nospam_tracks_live_inbound_dm(monkeypatch):
    import handlers.pm_dialogs as pm_dialogs
    from tests.fakes import FakeEvent

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(pm_dialogs, "sync_sender_from_event", noop)
    state.PM_NO_INBOUND_USER_IDS.add(VICTIM.id)

    ev = FakeEvent("привет", private=True, sender=VICTIM)
    asyncio.run(pm_dialogs.track_private_dialogs(ev))

    assert VICTIM.id in state.PM_INBOUND_USER_IDS
    assert VICTIM.id not in state.PM_NO_INBOUND_USER_IDS
