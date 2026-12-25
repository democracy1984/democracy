"""Команды /top и /globaltop: топы нарушителей и причин наказаний.

В чате топ отправляется картинкой, в ЛС — текстом.
Помощники имён (resolve_current_names, refresh_top_names) используются
всеми топовыми командами этого модуля.
"""

import html

from core.client import client
from core.database import (
    get_chat_stats,
    get_chats_summary,
    get_chats_top,
    get_global_top,
    get_user_chat_ids,
)
from core.helpers import get_time_str, merge_chat_stats
from services.identity import build_display_name, sync_target_identity
from services.rendering import render_telegram_bubble

from handlers.commands.parse import get_account_chats, match_chat


async def resolve_current_names(user_ids):
    """Свежие сущности пользователей из Telegram: {user_id: entity}.

    Ошибка резолва отдельного ID (нет в кэше сессии, удалённый аккаунт,
    FloodWait) не роняет команду — для него останется сохранённое имя.
    """
    entities = {}
    for uid in {uid for uid in user_ids if uid}:
        try:
            entities[uid] = await client.get_entity(uid)
        except Exception:
            continue
    return entities


async def refresh_top_names(top_users):
    """Подставляет актуальные имена из Telegram и синхронизирует их в БД."""
    fresh = await resolve_current_names([row[0] for row in top_users])
    for entity in fresh.values():
        sync_target_identity(entity)
    return [
        (row[0], build_display_name(fresh[row[0]]) if row[0] in fresh else row[1]) + tuple(row[2:])
        for row in top_users
    ]


def format_top_user_lines(top_users):
    """Строки топа нарушителей для текста и картинки."""
    return [
        f"{idx}. {name} — Всего: {total} (🔇 {mutes} | 🚫 {bans})"
        for idx, (_, name, mutes, bans, total) in enumerate(top_users, 1)
    ] or ["Нет данных о нарушителях"]


def format_reason_lines(top_reasons):
    """Строки топа причин для текста и картинки."""
    return [
        f"{idx}. {reason} — {cnt} раз(а)"
        for idx, (reason, cnt) in enumerate(top_reasons, 1)
    ] or ["Нет данных о причинах"]


async def send_rank(event, top_users, top_reasons, header, image_title):
    """Отправляет топ нарушителей: текстом в ЛС, картинкой в чате."""
    top_users = await refresh_top_names(top_users)

    if event.is_private:
        users_lines = [
            f"{idx}. <b>{html.escape(name)}</b> — Всего: <code>{total}</code> (🔇 {mutes} | 🚫 {bans})"
            for idx, (_, name, mutes, bans, total) in enumerate(top_users, 1)
        ] or ["• Нет данных о нарушителях"]
        reasons_lines = [
            f"{idx}. <i>{html.escape(reason)}</i> — <code>{cnt}</code> раз(а)"
            for idx, (reason, cnt) in enumerate(top_reasons, 1)
        ] or ["• Нет данных о причинах"]
        response = (
            f"<b>{header}</b>\n"
            f"<blockquote expandable>{chr(10).join(users_lines)}</blockquote>\n\n"
            f"<b>📋 ТОП-5 причин наказаний:</b>\n"
            f"<blockquote>{chr(10).join(reasons_lines)}</blockquote>"
        )
        await event.reply(response, parse_mode='html')
    else:
        img_bio = render_telegram_bubble(image_title, [
            ('ТОП-15 нарушителей', format_top_user_lines(top_users)),
            ('ТОП-5 причин наказаний', format_reason_lines(top_reasons)),
        ])
        await client.send_file(event.chat_id, img_bio, reply_to=event.id)
        print(f"[+] {get_time_str()} Отправлена картинка «{image_title}» в чат {event.chat_id}")


async def send_global_top(event):
    """Глобальный топ по всем чатам."""
    top_users, top_reasons = get_global_top()
    await send_rank(
        event, top_users, top_reasons,
        header="🌍 ГЛОБАЛЬНЫЙ ТОП-15 нарушителей:",
        image_title="Глобальный ТОП",
    )


async def send_personal_top(event, user_id, username=None):
    """Сводный топ по группам, где этот пользователь получал муты/баны."""
    chat_ids = get_user_chat_ids(user_id, username)
    if not chat_ids:
        await event.reply(
            "<b>📊 Наказаний не найдено.</b>\n\n"
            "Вы ещё не получали муты или баны ни в одном чате — "
            "значит, и топа по вашим группам пока нет.",
            parse_mode='html',
        )
        return

    top_users, top_reasons = get_chats_top(chat_ids)
    groups_word = "группе" if len(chat_ids) % 10 == 1 and len(chat_ids) % 100 != 11 else "группам"
    await send_rank(
        event, top_users, top_reasons,
        header=f"🏆 ТОП-15 нарушителей по {len(chat_ids)} {groups_word}, где вас наказывали:",
        image_title="ТОП по вашим группам",
    )


async def send_chat_top(event, chat_id, fallback_title=None):
    """Топ одного чата."""
    title, total, mutes, bans, top_users, top_reasons = get_chat_stats(chat_id)
    title = fallback_title or title or f"Чат {chat_id}"
    top_users = await refresh_top_names(top_users)

    if event.is_private:
        users_lines = [
            f"{idx}. <b>{html.escape(name)}</b> — Всего: <code>{total}</code> (🔇 {mutes} | 🚫 {bans})"
            for idx, (_, name, mutes, bans, total) in enumerate(top_users, 1)
        ] or ["• Нет данных о нарушителях"]
        reasons_lines = [
            f"{idx}. <i>{html.escape(reason)}</i> — <code>{cnt}</code> раз(а)"
            for idx, (reason, cnt) in enumerate(top_reasons, 1)
        ] or ["• Нет данных о причинах"]
        response = (
            f"<b>🗂 {html.escape(title)}</b>\n"
            f"🆔 <code>{chat_id}</code>\n\n"
            f"Всего наказаний: <code>{total}</code>\n"
            f"🔇 Мутов: <code>{mutes}</code> | 🚫 Банов: <code>{bans}</code>\n\n"
            f"<b>🏆 ТОП-15 нарушителей:</b>\n"
            f"<blockquote expandable>{chr(10).join(users_lines)}</blockquote>\n\n"
            f"<b>📋 ТОП-5 причин:</b>\n"
            f"<blockquote>{chr(10).join(reasons_lines)}</blockquote>"
        )
        await event.reply(response, parse_mode='html')
    else:
        img_bio = render_telegram_bubble('ТОП чата', [
            ('Чат', [title, f'ID {chat_id}']),
            ('Статистика', [f'Всего: {total}', f'Мутов: {mutes}', f'Банов: {bans}']),
            ('ТОП-15 нарушителей', format_top_user_lines(top_users)),
            ('ТОП-5 причин', format_reason_lines(top_reasons)),
        ])
        await client.send_file(event.chat_id, img_bio, reply_to=event.id)
        print(f"[+] {get_time_str()} Отправлена картинка /top по чату {chat_id} в чат {event.chat_id}")


async def send_chat_by_query(event, query):
    """Детали чата по названию или ID."""
    chats = merge_chat_stats(await get_account_chats(), get_chats_summary())
    matches = match_chat(chats, query)

    if not matches:
        await event.reply(f"❌ Чат «{html.escape(query)}» не найден.", parse_mode='html')
        return

    if len(matches) > 1:
        lines = [
            f"• <b>{html.escape(chat['title'])}</b> — <code>{chat['id']}</code>"
            for chat in matches[:10]
        ]
        await event.reply(
            "🔎 Найдено несколько чатов, уточни название или ID:\n\n" + "\n".join(lines),
            parse_mode='html',
        )
        return

    chat = matches[0]
    await send_chat_top(event, chat['id'], fallback_title=chat['title'])


async def globaltop_command(event, sender, arg):
    """Команда /globaltop: общий топ-15 нарушителей по всем чатам."""
    await send_global_top(event)


async def top_command(event, sender, arg):
    """Команда /top: топ чата, сводный топ по группам или чат по запросу."""
    if arg:
        await send_chat_by_query(event, arg)
    elif event.is_private:
        await send_personal_top(event, sender.id, getattr(sender, 'username', None))
    else:
        await send_chat_top(
            event, event.chat_id,
            fallback_title=getattr(event.chat, 'title', None),
        )
