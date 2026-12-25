"""Разбор сообщений ботов-модераторов (список ботов — в core/bots.py).

Единственная реализация парсера в проекте (копия из scraper.py удалена).
"""

import re

from telethon.tl.types import MessageEntityMentionName, MessageEntityMention


def parse_moderation_message(message):
    """Глубокий и гибкий разбор сообщений ботов-модераторов на любых языках.

    Поддерживаются MissRose, THM Chatbot, Iris, Sentinel Prime, OrgRobot
    и GroupHelp (@GroupHelpBot), включая итальянский формат
    «@user [123456789] bannato.» и формат Iris Chat Manager
    «… (t.me/user) получает бан/мут …».
    """
    text = message.message or ""
    text_lower = text.lower().replace('ё', 'е')
    action_type = None
    duration = "permanent"
    reason = "Не указана"

    # Размут — отдельное событие: его нельзя отбрасывать негационным фильтром
    is_unmute = (
        any(w in text_lower for w in [
            "размучен", "разбанен", "unbanned", "can speak again", "can talk again",
            "was unmuted", "has been unmuted", "unmuted",
            "мут снят", "снят мут",
        ])
        or bool(re.search(r'\bsmutato\b', text_lower))
    )

    if is_unmute:
        action_type = "unmute"
        duration = "—"
    else:
        # Негации и служебные ответы ботов («не забанен», «право слова вернули»,
        # «sbannato» = разбанен, «unbanned» = разбанен) — не наказания
        if any(w in text_lower for w in [
            "не забанен", "не заблокирован", "не заглушен", "вернули право слова", "снят бан",
            "unbanned", "sbannato", "non bannato", "non mutato",
        ]):
            return None

        # Негации с глаголом-связкой: «non è stato bannato», «was not banned»,
        # «не был забанен» — тоже не наказания
        if re.search(
            r'\bnon\s+(?:è\s+stato\s+)?(?:bannat[oaie]|mutat[oaie]|silenziato|silenziata)\b',
            text_lower,
        ):
            return None
        if re.search(r'\bnot\s+(?:been\s+)?(?:banned|muted)\b', text_lower):
            return None
        if re.search(
            r'\bне\s+(?:был[аи]?\s+)?(?:забанен[а]?|заглушен[а]?|замучен[а]?|заблокирован[а]?)\b',
            text_lower,
        ):
            return None

        # Информационные сообщения ботов (описания, инструкции) — не наказания
        if any(w in text_lower for w in [
            "how it works?", "privacy policy", "you add this bot", "this bot stops",
            "bot permissions:", "i help to moderate", "you can control bot",
            "you can not control bot", "you cannot control bot", "documentation:",
        ]):
            return None

        # Iris Chat Manager: «<имя> (...) получает бан/мут ...»
        iris_punish = re.search(
            r'\b(?:получа(?:ет|ют)|получил[аи]?)\s+(бан|мут)\b',
            text_lower,
        )
        # THM Chatbot: «Мут на 24 часа» / «Мут навсегда»
        thm_mute = re.search(r'\bмут\s+на\b|\bмут\s+навсегда\b', text_lower)
        # THM Chatbot (бан):
        # 🔨 Бан
        # Кому: username · id
        # Причина: reason
        thm_ban = re.search(
            r'^\s*[^\w\n]*\s*бан(?:\s+(?:навсегда|на\s+[^\n]+))?\s*$',
            text_lower,
            re.MULTILINE,
        )

        if (iris_punish and iris_punish.group(1) == "мут") or thm_mute or any(w in text_lower for w in ["shhh", "quiet now", "помолчи", "заглушен", "мутирован", "тссс", "лишается права слова", "узбагойся", "посиди немного в тишине"]):
            action_type = "mute"
        elif re.search(r'\b(?:mutat[oaie]|silenziato|silenziata)\b', text_lower):
            # GroupHelp (итальянский): «@user [id] mutato.»
            action_type = "mute"
        elif (iris_punish and iris_punish.group(1) == "бан") or thm_ban or any(w in text_lower for w in ["bites the dust", "укусил пыль", "забанен", "banned", "заблокирован"]):
            action_type = "ban"
        elif re.search(r'\b(?:bannat[oaie])\b', text_lower):
            # GroupHelp (итальянский): «@user [id] bannato.»
            action_type = "ban"
        else:
            return None

    reason_match = re.search(
        r'(?:Reason|Причина|Motivo|Causa):[ \t]*(.*?)[ \t]*(?:\n|$)',
        text,
        re.IGNORECASE,
    )
    if not reason_match:
        # Шуточный русский мут: «Флуд запрещён настройками группы.»
        reason_match = re.search(
            r'([^\s,.!?]+)\s+запрещ[её]н[оа]?\s+настройками группы',
            text,
            re.IGNORECASE,
        )
    if reason_match:
        reason = reason_match.group(1).strip().strip('"')

    victim_id = None
    victim_username = None
    victim_name = None

    # GroupHelp: "@user [1234567890] bannato."
    gh_mention = re.search(r'@([A-Za-z0-9_]{3,32})\s*\[(\d{4,})\]', text)

    # Iris Chat Manager:
    iris_cm_match = re.search(
        r'^(?:[^\w\n]*)\s*([^\n(]+?)\s*\((?:https?://)?t\.me/([A-Za-z0-9_]{3,32})\)'
        r'[^\n]*?\b(?:получа(?:ет|ют)|получил[аи]?)\s+(?:бан|мут)\b',
        text,
        re.IGNORECASE | re.MULTILINE,
    )

    thm_match = re.search(r'Пользователь\s+(.*?)\s+\(id\s+(\d+)\)', text, re.IGNORECASE)
    # Iris DP: «Пользователь <имя> (t.me/user) разбанен. Теперь его можно
    # добавить в чат» — имя и username до «разбанен»
    unban_match = re.search(
        r'(?:Пользователь|User)\s+(.+?)\s+\((?:https?://)?t\.me/([A-Za-z0-9_]{3,32})\)\s+'
        r'(?:разбанен|unbanned)\b',
        text,
        re.IGNORECASE,
    )
    # THM Chatbot: «Кому: Имя (t.me/user) · 1234567890»
    thm_mute_match = re.search(
        r'Кому:\s*([^\n]+?)\s*'
        r'(?:\((?:https?://)?t\.me/([A-Za-z0-9_]{3,32})\)\s*)?'
        r'[·•]\s*(\d+)\s*(?:\n|$)',
        text,
        re.IGNORECASE,
    )
    if iris_cm_match:
        victim_name = iris_cm_match.group(1).strip()
        victim_username = iris_cm_match.group(2)
        # ID — только если имя жертвы размечено упоминанием (не @бот в конце)
        name_start, name_end = iris_cm_match.span(1)
        for entity in message.entities or []:
            if (
                isinstance(entity, MessageEntityMentionName)
                and name_start <= entity.offset < name_end
            ):
                victim_id = entity.user_id
                victim_name = text[entity.offset:entity.offset + entity.length].strip()
                break
    elif thm_match:
        victim_name = thm_match.group(1).strip()
        try:
            victim_id = int(thm_match.group(2))
        except ValueError:
            pass
        # В имени может быть ссылка: «user (https://t.me/example_user)»
        url_match = re.search(r'https?://t\.me/([A-Za-z0-9_]{3,32})', victim_name)
        if url_match:
            victim_username = url_match.group(1)
        victim_name = re.sub(r'\s*\(https?://t\.me/[^)]+\)\s*', ' ', victim_name).strip()
    elif unban_match:
        victim_name = unban_match.group(1).strip()
        victim_username = unban_match.group(2)
    elif thm_mute_match:
        victim_name = thm_mute_match.group(1).strip()
        victim_username = thm_mute_match.group(2)
        victim_id = int(thm_mute_match.group(3))
    elif gh_mention:
        victim_username = gh_mention.group(1)
        victim_id = int(gh_mention.group(2))
        victim_name = f"@{victim_username}"
    else:
        if message.entities:
            for entity in message.entities:
                entity_text = text[entity.offset:entity.offset+entity.length]
                if isinstance(entity, MessageEntityMentionName):
                    victim_id = entity.user_id
                    victim_name = entity_text
                    break
                elif hasattr(entity, 'url') and entity.url and 'tg://user?id=' in entity.url:
                    try:
                        victim_id = int(entity.url.split('id=')[-1])
                        victim_name = entity_text
                    except ValueError:
                        pass
                    break
                elif isinstance(entity, MessageEntityMention):
                    victim_username = entity_text.replace('@', '').strip()
                    victim_name = entity_text
                    break

        # GroupHelp без @username: «User Name [1234567890] bannato.»
        if not victim_id:
            gh_bracket = re.search(r'\[(\d{4,})\]', text)
            if gh_bracket:
                victim_id = int(gh_bracket.group(1))
                line_start = text.rfind('\n', 0, gh_bracket.start()) + 1
                prefix = text[line_start:gh_bracket.start()].strip()
                prefix = re.sub(r'^[^\w@]+', '', prefix).strip()
                prefix = re.sub(r'^(?:utente|user|пользователь)\s+', '', prefix, flags=re.IGNORECASE).strip()
                if prefix and not victim_name:
                    victim_name = prefix

    # Шуточный русский мут: «<имя>, узбагойся! Флуд запрещён настройками группы.»
    if not victim_name:
        slang_mute = re.match(r'^\s*([^,\n]{1,64}?)\s*,\s*узбагойся\b', text, re.IGNORECASE)
        if slang_mute:
            victim_name = slang_mute.group(1).strip()

    # MissRose: «Fine, user <3 can speak again.»
    if not victim_name and action_type == "unmute":
        unmute_name = re.search(
            r'(?:^|[,.]\s*)(?:Fine,\s*)?(.+?)\s+'
            r'(?:can speak again|can talk again|was unmuted|has been unmuted)\b',
            text,
            re.IGNORECASE,
        )
        if unmute_name:
            victim_name = unmute_name.group(1).strip(' .,')

    if not victim_name:
        lines = text.split('\n')
        if len(lines) > 1:
            for line in lines:
                line_clean = line.lower().replace('ё', 'е')
                if any(w in line_clean for w in ["заглушен", "мутирован", "забанен", "muted", "banned"]):
                    victim_name = line.split()[0].strip()
                    break

    if not victim_name or not victim_name.strip('\u200b\u200c\u200d \ufe0f'):
        if victim_id:
            victim_name = f"ID {victim_id}"
        else:
            victim_name = "Неизвестный"

    if action_type == "mute":
        match_dur = re.search(
            r'(?:for|на|per)\s+(.*?)(?:\s+Причина|\s+Reason|\s+Motivo|\s+Causa|,|\.|\n|$)',
            text,
            re.IGNORECASE,
        )
        if match_dur:
            duration = match_dur.group(1).strip()
        else:
            slang_dur = re.search(
                r'посиди\s+(немного|недолго|чуть-чуть|чуть чуть)',
                text,
                re.IGNORECASE,
            )
            duration = slang_dur.group(1) if slang_dur else "indefinitely"

    return {
        'action_type': action_type,
        'user_id': victim_id,
        'username': victim_username,
        'victim_name': victim_name,
        'duration': duration,
        'reason': reason
    }
