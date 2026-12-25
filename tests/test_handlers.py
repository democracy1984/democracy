import asyncio
import io
import os
from datetime import datetime, timezone

from PIL import Image

import handlers.commands as cmd
import handlers.custom_bg as custom_bg
from handlers.commands import parse, stats, top
from core import state
from services import backgrounds
from tests.fakes import FakeEvent, FakeMsg, make_user


A = -1001737370533
B = -1002338569737
C = -1003542986112
UID = 100


async def _no_entities(user_ids):
    return {}


async def _send_file(*args, **kwargs):
    return None


def test_help_lists_new_commands():
    ev = FakeEvent("/help")
    asyncio.run(cmd.handle_commands(ev))
    text = ev.replies[-1]
    assert "/setbg" in text
    assert "/globaltop" in text
    assert "/myactions" in text
    assert "/parse" in text


def test_command_for_other_bot_is_ignored(monkeypatch):
    # Issue #8: /top@чужой_бот адресован другому боту — молчим
    monkeypatch.setattr(state, "MY_USERNAME", "democracy1984")
    ev = FakeEvent("/top@чужой_бот", private=False, chat_id=A, chat_title="Chat A")
    asyncio.run(cmd.handle_commands(ev))
    assert ev.replies == []


def test_command_for_this_bot_with_mention_works(monkeypatch, db):
    monkeypatch.setattr(state, "MY_USERNAME", "democracy1984")
    monkeypatch.setattr(top, "resolve_current_names", _no_entities)
    ev = FakeEvent("/top@democracy1984", sender=make_user(UID, "Me"))
    asyncio.run(cmd.handle_commands(ev))
    assert "Наказаний не найдено" in ev.replies[-1]


def test_plain_command_without_mention_still_works(db):
    ev = FakeEvent("/top", sender=make_user(UID, "Me"))
    asyncio.run(cmd.handle_commands(ev))
    assert "Наказаний не найдено" in ev.replies[-1]


def test_setbg_for_other_bot_is_ignored(monkeypatch):
    monkeypatch.setattr(state, "MY_USERNAME", "democracy1984")
    ev = FakeEvent("/setbg@чужой_бот", message=FakeMsg())
    asyncio.run(custom_bg.handle_setbg(ev))
    assert ev.replies == []


BOT = 900


class HistoryMessage:
    def __init__(self, mid, text, sender_id=BOT, date=None):
        self.id = mid
        self.message = text
        self.entities = []
        self.sender_id = sender_id
        self.date = date or datetime(2026, 11, 28, 19, 15, tzinfo=timezone.utc)


def test_parse_private_requires_chat():
    ev = FakeEvent("/parse")
    asyncio.run(cmd.handle_commands(ev))
    assert "Использование" in ev.replies[-1]


def test_parse_group_imports_and_skips_duplicates(monkeypatch, db):
    text = "Пользователь Иван (id 12345) был забанен. Причина: спам"
    history = [HistoryMessage(42, text)]
    monkeypatch.setattr(parse, "ALLOWED_MODS", [BOT])
    monkeypatch.setattr(cmd, "check_and_update_cooldown", lambda key: False)

    async def fake_iter_messages(entity, from_user=None, limit=None):
        for msg in history:
            if from_user is None or msg.sender_id == from_user:
                yield msg

    monkeypatch.setattr(cmd.client, "iter_messages", fake_iter_messages)

    ev = FakeEvent("/parse", private=False, chat_id=A, chat_title="Chat A")
    asyncio.run(cmd.handle_commands(ev))
    assert "Парсинг истории" in ev.replies[0]
    assert "Добавлено новых: <code>1</code>" in ev.replies[-1]

    row = db.get_conn().execute(
        "SELECT chat_id, message_id, user_id, action_type, reason, timestamp FROM actions"
    ).fetchone()
    assert row == (A, 42, 12345, "ban", "спам", "2026-11-28 19:15:00")

    ev2 = FakeEvent("/parse", private=False, chat_id=A, chat_title="Chat A")
    asyncio.run(cmd.handle_commands(ev2))
    assert "Добавлено новых: <code>0</code>" in ev2.replies[-1]
    assert "Пропущено дублей: <code>1</code>" in ev2.replies[-1]
    assert db.get_conn().execute("SELECT COUNT(*) FROM actions").fetchone()[0] == 1


def test_parse_backfills_legacy_rows(monkeypatch, db):
    text = "Пользователь Иван (id 12345) был забанен. Причина: спам"
    db.save_action(A, "Chat A", 12345, None, "Иван", "ban", "permanent", "спам")
    history = [HistoryMessage(42, text)]
    monkeypatch.setattr(parse, "ALLOWED_MODS", [BOT])
    monkeypatch.setattr(cmd, "check_and_update_cooldown", lambda key: False)

    async def fake_iter_messages(entity, from_user=None, limit=None):
        for msg in history:
            if from_user is None or msg.sender_id == from_user:
                yield msg

    monkeypatch.setattr(cmd.client, "iter_messages", fake_iter_messages)

    ev = FakeEvent("/parse", private=False, chat_id=A, chat_title="Chat A")
    asyncio.run(cmd.handle_commands(ev))
    assert "Добавлено новых: <code>0</code>" in ev.replies[-1]
    assert "Пропущено дублей: <code>1</code>" in ev.replies[-1]

    row = db.get_conn().execute("SELECT message_id FROM actions").fetchone()
    assert row[0] == 42
    assert db.get_conn().execute("SELECT COUNT(*) FROM actions").fetchone()[0] == 1


def test_parse_private_by_chat_name(monkeypatch, db):
    text = "Пользователь Иван (id 12345) был забанен. Причина: спам"
    history = [HistoryMessage(42, text)]
    monkeypatch.setattr(parse, "ALLOWED_MODS", [BOT])

    async def fake_chats():
        return [{"id": A, "title": "Chat A", "username": None}]

    async def fake_get_entity(chat_id):
        return object()

    async def fake_iter_messages(entity, from_user=None, limit=None):
        for msg in history:
            if from_user is None or msg.sender_id == from_user:
                yield msg

    monkeypatch.setattr(parse, "get_account_chats", fake_chats)
    monkeypatch.setattr(parse, "get_chats_summary", lambda: [])
    monkeypatch.setattr(cmd.client, "get_entity", fake_get_entity)
    monkeypatch.setattr(cmd.client, "iter_messages", fake_iter_messages)

    ev = FakeEvent("/parse Chat A")
    asyncio.run(cmd.handle_commands(ev))
    assert "Добавлено новых: <code>1</code>" in ev.replies[-1]
    assert db.get_conn().execute("SELECT COUNT(*) FROM actions").fetchone()[0] == 1


def test_parse_group_is_owner_only(monkeypatch, db):
    called = []

    async def fake_iter_messages(*args, **kwargs):
        called.append(1)
        yield

    monkeypatch.setattr(cmd.client, "iter_messages", fake_iter_messages)
    ev = FakeEvent(
        "/parse", private=False, chat_id=A, chat_title="Chat A",
        sender=make_user(UID, "Other", is_self=False),
    )
    asyncio.run(cmd.handle_commands(ev))
    assert ev.replies == []
    assert called == []


def test_myactions_private_lists_all_reasons(db):
    db.save_batch_actions([
        (A, "Chat A", UID, None, "Me", "mute", "1h", "flood"),
        (A, "Chat A", UID, None, "Me", "ban", "permanent", "spam"),
        (B, "Chat B", UID, None, "Me", "ban", "permanent", "ads"),
        (B, "Chat B", UID, None, "Me", "ban", "permanent", "flood"),
        (C, "Chat C", UID, None, "Me", "ban", "permanent", "rude"),
    ])
    ev = FakeEvent("/myactions", sender=make_user(UID, "Me"))
    asyncio.run(cmd.handle_commands(ev))

    text = ev.replies[-1]
    assert "Ваши наказания: <code>5</code>" in text
    assert "Мутов: <code>1</code>" in text
    assert "Банов: <code>4</code>" in text
    for reason in ("flood", "spam", "ads", "rude"):
        assert reason in text
    assert "Все причины" in text
    assert "мут (1h)" in text
    assert "Chat C" in text


def test_myactions_without_punishments(db):
    ev = FakeEvent("/myactions", sender=make_user(UID, "Me"))
    asyncio.run(cmd.handle_commands(ev))
    assert "Наказаний нет" in ev.replies[-1]


def test_myactions_group_is_silent():
    ev = FakeEvent("/myactions", private=False, chat_id=A, chat_title="Chat A")
    asyncio.run(cmd.handle_commands(ev))
    assert ev.replies == []


def test_top_private_uses_groups_where_user_was_punished(monkeypatch, db):
    db.save_batch_actions([
        (A, "Chat A", UID, None, "Me", "mute", "1h", "x"),
        (B, "Chat B", UID, None, "Me", "ban", "permanent", "x"),
        (C, "Chat C", 101, None, "Other", "mute", "1h", "x"),
    ])
    monkeypatch.setattr(top, "resolve_current_names", _no_entities)
    ev = FakeEvent("/top", sender=make_user(UID, "Me"))
    asyncio.run(cmd.handle_commands(ev))

    text = ev.replies[-1]
    assert "по 2 группам" in text
    assert "Chat C" not in text


def test_top_group_renders_chat_card(monkeypatch, db):
    db.save_action(A, "Chat A", 1, None, "User", "mute", "1h", "spam")
    captured = {}

    def fake_render(title, sections, **kwargs):
        captured["title"] = title
        captured["sections"] = sections
        captured.update(kwargs)
        return io.BytesIO(b"GIF89a")

    monkeypatch.setattr(top, "resolve_current_names", _no_entities)
    monkeypatch.setattr(top, "render_telegram_bubble", fake_render)
    monkeypatch.setattr(cmd.client, "send_file", _send_file)

    ev = FakeEvent("/top", private=False, chat_id=A, chat_title="Chat A")
    asyncio.run(cmd.handle_commands(ev))
    assert captured["title"] == "ТОП чата"
    assert captured.get("strip_gif_path") is None
    assert any("Chat A" in str(section) for section in captured["sections"])


def test_top_by_query(monkeypatch, db):
    db.save_action(A, "Chat A", 1, None, "User", "mute", "1h", "spam")
    monkeypatch.setattr(top, "resolve_current_names", _no_entities)

    async def fake_chats():
        return [{"id": A, "title": "Chat A", "username": None}]

    monkeypatch.setattr(top, "get_account_chats", fake_chats)
    ev = FakeEvent("/top Chat A")
    asyncio.run(cmd.handle_commands(ev))
    text = ev.replies[-1]
    assert "Chat A" in text
    assert "Всего наказаний" in text


def test_stats_uses_custom_background(monkeypatch, tmp_path, db):
    db.save_action(A, "Chat A", UID, None, "Me", "mute", "1h", "spam")
    monkeypatch.setattr(backgrounds, "STATS_BG_DIR", str(tmp_path / "bg"))

    src = tmp_path / "src.gif"
    frames = [Image.new("RGB", (80, 50), (i * 40, 20, 100)) for i in range(3)]
    frames[0].save(src, save_all=True, append_images=frames[1:], duration=80, loop=0)
    path, _ = backgrounds.save_user_bg(UID, str(src))

    captured = {}

    def fake_render(title, sections, **kwargs):
        captured["title"] = title
        captured["strip_gif_path"] = kwargs.get("strip_gif_path")
        return io.BytesIO(b"GIF89a")

    monkeypatch.setattr(stats, "render_telegram_bubble", fake_render)
    monkeypatch.setattr(cmd.client, "send_file", _send_file)

    ev = FakeEvent("/stats", private=False, chat_id=A, chat_title="Chat A",
                   sender=make_user(UID, "Me"))
    asyncio.run(cmd.handle_commands(ev))
    assert captured["strip_gif_path"] == path


def test_stats_reply_falls_back_to_sender_bg(monkeypatch, tmp_path, db):
    """Ответ на чужое сообщение: у цели нет фона — берётся фон отправителя."""
    monkeypatch.setattr(backgrounds, "STATS_BG_DIR", str(tmp_path / "bg"))

    src = tmp_path / "src.gif"
    frames = [Image.new("RGB", (80, 50), (30, 20, 100)) for _ in range(2)]
    frames[0].save(src, save_all=True, append_images=frames[1:], duration=80, loop=0)
    path, _ = backgrounds.save_user_bg(UID, str(src))

    other = make_user(200, "Other")

    class FakeReply:
        sender_id = other.id

        async def get_sender(self):
            return other

    captured = {}

    def fake_render(title, sections, **kwargs):
        captured["strip_gif_path"] = kwargs.get("strip_gif_path")
        return io.BytesIO(b"GIF89a")

    monkeypatch.setattr(stats, "render_telegram_bubble", fake_render)
    monkeypatch.setattr(cmd.client, "send_file", _send_file)

    ev = FakeEvent("/stats", private=False, chat_id=A, chat_title="Chat A",
                   sender=make_user(UID, "Me"), reply=FakeReply())
    asyncio.run(cmd.handle_commands(ev))
    assert captured["strip_gif_path"] == path


def test_setbg_group_is_silent():
    ev = FakeEvent("/setbg", private=False, message=FakeMsg())
    asyncio.run(custom_bg.handle_setbg(ev))
    assert ev.replies == []


def test_setbg_below_threshold(monkeypatch):
    monkeypatch.setattr(custom_bg, "get_actions_count", lambda uid: 99)
    ev = FakeEvent("/setbg", message=FakeMsg())
    asyncio.run(custom_bg.handle_setbg(ev))
    assert "осталось 1" in ev.replies[-1]


def test_setbg_success(monkeypatch, tmp_path, db):
    src = tmp_path / "src.gif"
    frames = [Image.new("RGB", (80, 50), (i * 40, 20, 100)) for i in range(3)]
    frames[0].save(src, save_all=True, append_images=frames[1:], duration=80, loop=0)

    bg_dir = tmp_path / "bg"
    monkeypatch.setattr(backgrounds, "STATS_BG_DIR", str(bg_dir))
    monkeypatch.setattr(custom_bg, "STATS_BG_DIR", str(bg_dir))
    monkeypatch.setattr(custom_bg, "get_actions_count", lambda uid: 100)

    ev = FakeEvent("/setbg", message=FakeMsg(path=str(src)))
    asyncio.run(custom_bg.handle_setbg(ev))

    assert "Фон принят" in ev.replies[-1]
    assert any("обрабатываю" in r for r in ev.replies)  # промежуточный статус
    path = db.get_user_background(UID)
    assert path and os.path.exists(path)
    assert Image.open(path).size == backgrounds.CARD_STRIP_SIZE
