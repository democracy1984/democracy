"""Команда /parse: перепарсинг истории чата силами аккаунта.

/parse тяжёлая команда и меняет БД — вызывается только владельцем
аккаунта (проверка в диспетчере handlers/commands/__init__.py).
Помощники поиска чатов (get_account_chats, merge_chat_stats, match_chat)
используются также командой /top в handlers/commands/top.py.
"""

import asyncio
import html

from telethon import errors

from config import ALLOWED_MODS
from core.client import client
from core.database import claim_legacy_action, get_chats_summary, save_batch_actions
from core.helpers import db_timestamp, get_time_str
from services.parsing import parse_moderation_message


async def get_account_chats():
    """Группы и каналы аккаунта: [{'id', 'title', 'username'}]."""
    chats = []
    try:
        async for dialog in client.iter_dialogs():
            if dialog.is_group or dialog.is_channel:
                chats.append({
                    'id': dialog.id,
                    'title': dialog.name or '—',
                    'username': getattr(dialog.entity, 'username', None),
                })
    except Exception as e:
        print(f"[-] Не удалось получить список чатов аккаунта: {e}")
    return chats


def merge_chat_stats(chats, summary):
    """Добавляет к чатам аккаунта счётчики из БД и добирает чаты, которых нет в диалогах."""
    stats = {row[0]: row for row in summary}
    merged = []
    for chat in chats:
        row = stats.pop(chat['id'], None)
        merged.append({
            'id': chat['id'],
            'title': chat['title'] or (row[1] if row else '—'),
            'username': chat.get('username'),
            'total': row[2] if row else 0,
            'mutes': row[3] if row else 0,
            'bans': row[4] if row else 0,
        })
    for chat_id, title, total, mutes, bans in stats.values():
        merged.append({
            'id': chat_id,
            'title': title or '—',
            'username': None,
            'total': total,
            'mutes': mutes,
            'bans': bans,
        })
    merged.sort(key=lambda chat: chat['total'], reverse=True)
    return merged


def match_chat(chats, query):
    """Поиск чата по ID, названию или @username."""
    query = query.strip()
    if not query:
        return []

    try:
        value = int(query)
    except ValueError:
        value = None
    if value is not None:
        candidates = {value}
        if value > 0:
            candidates.add(-(1000000000000 + value))
            candidates.add(-value)
        by_id = [chat for chat in chats if chat['id'] in candidates]
        if by_id:
            return by_id

    needle = query.casefold().lstrip('@')
    return [
        chat for chat in chats
        if needle in (chat['title'] or '').casefold()
        or (chat.get('username') and needle == chat['username'].casefold())
    ]


async def resolve_parse_chat(event, arg):
    """Чат для /parse: текущий в группе или найденный по названию/ID в ЛС."""
    if not event.is_private:
        entity = getattr(event, 'chat', None)
        if entity is None:
            entity = await event.get_chat()
        title = getattr(entity, 'title', None) or f"Чат {event.chat_id}"
        return entity, event.chat_id, title

    if not arg:
        await event.reply(
            "🔁 <b>Использование:</b> <code>/parse &lt;название|ID&gt;</code>\n"
            "В группе команда перечитывает историю этого чата.",
            parse_mode='html',
        )
        return None

    chats = merge_chat_stats(await get_account_chats(), get_chats_summary())
    matches = match_chat(chats, arg)
    if not matches:
        await event.reply(f"❌ Чат «{html.escape(arg)}» не найден.", parse_mode='html')
        return None
    if len(matches) > 1:
        lines = [
            f"• <b>{html.escape(chat['title'])}</b> — <code>{chat['id']}</code>"
            for chat in matches[:10]
        ]
        await event.reply(
            "🔎 Найдено несколько чатов, уточни название или ID:\n\n" + "\n".join(lines),
            parse_mode='html',
        )
        return None

    chat = matches[0]
    try:
        entity = await client.get_entity(chat['id'])
    except Exception as e:
        print(f"[-] /parse: не удалось получить чат {chat['id']}: {e}")
        await event.reply(
            f"❌ Не удалось получить доступ к чату «{html.escape(chat['title'])}».",
            parse_mode='html',
        )
        return None
    return entity, chat['id'], chat['title']


async def parse_chat_history(event, entity, chat_id, chat_title):
    """Перечитывает историю чата от ботов-модераторов и добавляет новое в БД."""
    await event.reply(
        f"🔎 <b>Парсинг истории чата</b> «{html.escape(chat_title)}»…\n"
        "Это может занять время.",
        parse_mode='html',
    )

    found = 0
    added = 0
    errors_count = 0
    batch = []

    for mod_id in ALLOWED_MODS:
        try:
            async for message in client.iter_messages(entity, from_user=mod_id, limit=None):
                parsed = parse_moderation_message(message)
                if not parsed or parsed['action_type'] not in ('mute', 'ban'):
                    continue
                found += 1
                if claim_legacy_action(
                    chat_id, parsed['action_type'],
                    parsed['user_id'], parsed['username'], parsed['victim_name'],
                    parsed['duration'], parsed['reason'], message.id,
                ):
                    continue
                batch.append((
                    chat_id, chat_title,
                    parsed['user_id'], parsed['username'], parsed['victim_name'],
                    parsed['action_type'], parsed['duration'], parsed['reason'],
                    message.id, db_timestamp(getattr(message, 'date', None)),
                ))
                if len(batch) >= 100:
                    added += save_batch_actions(batch)
                    batch = []
        except errors.FloodWaitError as e:
            errors_count += 1
            print(f"[-] /parse: FloodWait {e.seconds} сек. (чат {chat_id}, бот {mod_id})")
            await asyncio.sleep(e.seconds)
        except Exception as e:
            errors_count += 1
            print(f"[-] /parse: ошибка в чате {chat_id} (бот {mod_id}): {e}")

    if batch:
        added += save_batch_actions(batch)

    response = (
        f"✅ <b>Парсинг завершён:</b> «{html.escape(chat_title)}»\n"
        f"Найдено наказаний: <code>{found}</code>\n"
        f"Добавлено новых: <code>{added}</code>\n"
        f"Пропущено дублей: <code>{found - added}</code>"
    )
    if errors_count:
        response += f"\n⚠️ Ошибок/FloodWait: <code>{errors_count}</code>"
    await event.reply(response, parse_mode='html')
    print(f"[+] {get_time_str()} /parse в чате {chat_id}: найдено {found}, добавлено {added}")


async def parse_command(event, sender, arg):
    """Команда /parse: перечитать историю текущего или найденного чата."""
    resolved = await resolve_parse_chat(event, arg)
    if resolved is not None:
        await parse_chat_history(event, *resolved)
