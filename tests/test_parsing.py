from telethon.tl.types import MessageEntityMention, MessageEntityMentionName

from services.parsing import parse_moderation_message


class Message:
    def __init__(self, text, entities=None):
        self.message = text
        self.entities = entities or []


def mention_entity(text, needle, user_id):
    offset = text.index(needle)
    return MessageEntityMentionName(offset=offset, length=len(needle), user_id=user_id)


def mention(text, needle="@orgrobot"):
    offset = text.index(needle)
    return MessageEntityMention(offset=offset, length=len(needle))


def test_miss_rose_mute_with_entity():
    text = "Shhh... quiet now. Muted Mark for 1 hour. Reason: spam"
    parsed = parse_moderation_message(Message(text, [mention_entity(text, "Mark", 123)]))
    assert parsed == {
        "action_type": "mute",
        "user_id": 123,
        "username": None,
        "victim_name": "Mark",
        "duration": "1 hour",
        "reason": "spam",
    }


def test_miss_rose_ban():
    text = "Mark bites the dust! Reason: flood"
    parsed = parse_moderation_message(Message(text, [mention_entity(text, "Mark", 456)]))
    assert parsed["action_type"] == "ban"
    assert parsed["user_id"] == 456
    assert parsed["reason"] == "flood"


def test_thm_chatbot_ban():
    text = "Пользователь Иван (id 12345) был забанен. Причина: спам"
    parsed = parse_moderation_message(Message(text))
    assert parsed["action_type"] == "ban"
    assert parsed["user_id"] == 12345
    assert parsed["victim_name"] == "Иван"
    assert parsed["reason"] == "спам"


def test_thm_chatbot_ban_hammer():
    text = (
        "🔨 Бан\n"
        "Кому: Morkov · 8429480444\n"
        "Причина: попросил себя забанить"
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed == {
        "action_type": "ban",
        "user_id": 8429480444,
        "username": None,
        "victim_name": "Morkov",
        "duration": "permanent",
        "reason": "попросил себя забанить",
    }


def test_thm_chatbot_ban_hammer_with_username():
    text = (
        "🔨 Бан навсегда\n"
        "Кому: Victim Name (https://t.me/victim_user) · 1234567890\n"
        "Причина: п2.6"
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed == {
        "action_type": "ban",
        "user_id": 1234567890,
        "username": "victim_user",
        "victim_name": "Victim Name",
        "duration": "permanent",
        "reason": "п2.6",
    }


def test_thm_chatbot_mute_with_expiry():
    text = (
        "🔇 Мут на 24 часа\n"
        "Кому: Victim Name Long (https://t.me/victim_user) · 1234567890\n"
        "Модератор: Moderator\n"
        "Причина: п2.6\n"
        "До: 09.12.2026 17:59:51 (UTC+0)"
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed == {
        "action_type": "mute",
        "user_id": 1234567890,
        "username": "victim_user",
        "victim_name": "Victim Name Long",
        "duration": "24 часа",
        "reason": "п2.6",
    }


def test_iris_mute():
    text = "🔇 Maxim [1234567891] лишается права слова на 1 час"
    parsed = parse_moderation_message(Message(text))
    assert parsed["action_type"] == "mute"
    assert parsed["user_id"] == 1234567891
    assert parsed["duration"] == "1 час"
    assert parsed["victim_name"] == "Maxim"


def test_sentinel_prime_ban():
    text = "Пользователь @orgrobot не справился и был забанен."
    parsed = parse_moderation_message(Message(text, [mention(text, "@orgrobot")]))
    assert parsed["action_type"] == "ban"
    assert parsed["username"] == "orgrobot"
    assert parsed["victim_name"] == "@orgrobot"
    assert parsed["duration"] == "permanent"


def test_grouphelp_ban_with_username():
    text = "@user123 [1234567890] bannato."
    parsed = parse_moderation_message(Message(text))
    assert parsed["action_type"] == "ban"
    assert parsed["user_id"] == 1234567890
    assert parsed["username"] == "user123"
    assert parsed["victim_name"] == "@user123"


def test_grouphelp_ban_without_username():
    text = "Victim Name [1234567890] bannato."
    parsed = parse_moderation_message(Message(text))
    assert parsed["action_type"] == "ban"
    assert parsed["user_id"] == 1234567890
    assert parsed["victim_name"] == "Victim Name"


def test_grouphelp_mute_with_duration_and_reason():
    text = "@user123 [1234567890] mutato per 1 ora. Motivo: spam"
    parsed = parse_moderation_message(Message(text))
    assert parsed["action_type"] == "mute"
    assert parsed["duration"] == "1 ora"
    assert parsed["reason"] == "spam"


def test_grouphelp_silenced():
    text = "@user123 [1234567890] silenziato per 30 minuti. Causa: flood"
    parsed = parse_moderation_message(Message(text))
    assert parsed["action_type"] == "mute"
    assert parsed["duration"] == "30 minuti"
    assert parsed["reason"] == "flood"


def test_thm_unmute():
    text = (
        "Пользователь user (https://t.me/example_user) (id 123456789) "
        "был размучен администратором Moderator (id 1000000001)"
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed["action_type"] == "unmute"
    assert parsed["user_id"] == 123456789
    assert parsed["username"] == "example_user"
    assert parsed["victim_name"] == "user"
    assert parsed["duration"] == "—"


def test_thm_chatbot_unmute_mute_lifted():
    text = (
        "🔊 Мут снят\n"
        "Кому: 🎀 (https://t.me/victim_user) · 1234567890"
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed == {
        "action_type": "unmute",
        "user_id": 1234567890,
        "username": "victim_user",
        "victim_name": "🎀",
        "duration": "—",
        "reason": "Не указана",
    }


def test_miss_rose_unmute():
    parsed = parse_moderation_message(Message("Fine, user <3 can speak again."))
    assert parsed["action_type"] == "unmute"
    assert parsed["victim_name"] == "user <3"


def test_grouphelp_unmute():
    parsed = parse_moderation_message(Message("@user123 [1234567890] smutato."))
    assert parsed["action_type"] == "unmute"
    assert parsed["user_id"] == 1234567890
    assert parsed["username"] == "user123"


def test_english_unmute():
    parsed = parse_moderation_message(Message("User was unmuted."))
    assert parsed["action_type"] == "unmute"
    assert parsed["victim_name"] == "User"


def test_slang_russian_mute():
    text = (
        "юзер, узбагойся! Флуд запрещён настройками группы.\n\n"
        "Посиди немного в тишине, подумай."
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed == {
        "action_type": "mute",
        "user_id": None,
        "username": None,
        "victim_name": "юзер",
        "duration": "немного",
        "reason": "Флуд",
    }


def test_slang_russian_mute_with_entity():
    text = (
        "юзер, узбагойся! Флуд запрещён настройками группы.\n\n"
        "Посиди немного в тишине, подумай."
    )
    parsed = parse_moderation_message(Message(text, [mention_entity(text, "юзер", 321)]))
    assert parsed["action_type"] == "mute"
    assert parsed["user_id"] == 321
    assert parsed["victim_name"] == "юзер"
    assert parsed["reason"] == "Флуд"


def test_iris_cm_ban_forever():
    text = (
        "🔴 Victim | status | name (https://t.me/victim_user)\u206c "
        "получает бан навсегда\n"
        "👮‍ Модератор: Moderator (https://t.me/moderator_user) от @iris_cm_bot"
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed == {
        "action_type": "ban",
        "user_id": None,
        "username": "victim_user",
        "victim_name": "Victim | status | name",
        "duration": "permanent",
        "reason": "Не указана",
    }


def test_iris_cm_mute_with_duration():
    text = (
        "🔇 Victim (https://t.me/victim_user) получает мут на 2 часа\n"
        "👮‍ Модератор: Moderator (https://t.me/moderator_user) от @iris_cm_bot"
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed["action_type"] == "mute"
    assert parsed["username"] == "victim_user"
    assert parsed["victim_name"] == "Victim"
    assert parsed["duration"] == "2 часа"


def test_iris_cm_ban_uses_mention_id():
    text = (
        "🔴 Victim (https://t.me/victim_user) получает бан навсегда\n"
        "👮‍ Модератор: Moderator от @iris_cm_bot"
    )
    parsed = parse_moderation_message(Message(text, [mention_entity(text, "Victim", 555)]))
    assert parsed["action_type"] == "ban"
    assert parsed["user_id"] == 555
    assert parsed["username"] == "victim_user"


def test_iris_cm_ignores_moderator_bot_mention():
    text = (
        "🔴 Victim (https://t.me/victim_user) получает бан навсегда\n"
        "👮‍ Модератор: Moderator от @iris_cm_bot"
    )
    parsed = parse_moderation_message(Message(text, [mention(text, "@iris_cm_bot")]))
    assert parsed["victim_name"] == "Victim"
    assert parsed["username"] == "victim_user"
    assert parsed["user_id"] is None


def test_iris_dp_unban():
    """Iris DP: «Пользователь … разбанен. Теперь его можно добавить в чат»."""
    text = (
        "✅ Пользователь RottenFruits (https://t.me/n3xtstep) разбанен. "
        "Теперь его можно добавить в чат от @iris_dp_bot (5226378684)"
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed == {
        "action_type": "unmute",
        "user_id": None,
        "username": "n3xtstep",
        "victim_name": "RottenFruits",
        "duration": "—",
        "reason": "Не указана",
    }


def test_iris_dp_ban_forever_with_invisible_char():
    """Iris DP: бан навсегда с невидимым U+206C после ссылки жертвы."""
    text = (
        "🔴 RottenFruits (https://t.me/n3xtstep)\u206c получает бан навсегда\n"
        "👺 Модератор: I'm Norton (https://t.me/nortonqq) от @iris_dp_bot"
    )
    parsed = parse_moderation_message(Message(text))
    assert parsed == {
        "action_type": "ban",
        "user_id": None,
        "username": "n3xtstep",
        "victim_name": "RottenFruits",
        "duration": "permanent",
        "reason": "Не указана",
    }


def test_unbanned_english():
    """Английский аналог: «User … unbanned» тоже размут-событие."""
    text = "✅ User SomeUser (https://t.me/some_user) unbanned. Now they can be added to the chat"
    parsed = parse_moderation_message(Message(text))
    assert parsed["action_type"] == "unmute"
    assert parsed["username"] == "some_user"


def test_negations_are_ignored():
    texts = [
        "@user [1234567890] sbannato.",
        "@user [1234567890] non bannato.",
        "@user [1234567890] non è stato bannato.",
        "User was not banned.",
        "User has not been muted.",
        "Пользователь не был забанен.",
        "Пользователь @x не забанен.",
    ]
    for text in texts:
        assert parse_moderation_message(Message(text)) is None, text


def test_info_messages_are_ignored():
    texts = [
        "This bot stops automatic spammers. How it works? Privacy policy.",
        "Hey, I am OrgRobot! I help to moderate new chatroom members. Documentation: tgdev.io",
        "You CAN control bot. Bot permissions: delete messages: OK",
        "@Pewpewus, добро пожаловать! Не забудьте ознакомиться с правилами.",
    ]
    for text in texts:
        assert parse_moderation_message(Message(text)) is None, text
