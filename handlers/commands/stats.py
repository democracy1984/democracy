"""Персональная статистика: /stats, /myactions, /progress.

Текстовые ответы — только в ЛС; /stats в публичном чате отправляется
картинкой (рендер — services/rendering.py, фон — services/backgrounds.py).
"""

import html
from collections import defaultdict
from datetime import datetime, timezone

from core.client import client
from core.database import get_user_punishments, get_user_stats
from core.helpers import get_time_str
from services.achievements import ACHIEVEMENTS
from services.backgrounds import resolve_stats_bg
from services.identity import build_display_name, sync_target_identity
from services.rendering import render_telegram_bubble


def format_punishment_date(timestamp):
    """Дата наказания из SQLite (UTC) в местном часовом поясе, ДД.ММ.ГГГГ."""
    if not timestamp:
        return "—"
    try:
        moment = datetime.fromisoformat(str(timestamp))
    except ValueError:
        return str(timestamp)[:10]
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().strftime('%d.%m.%Y')


async def stats_command(event, sender, arg):
    """Команда /stats: своя статистика или статистика автора ответа."""
    # Если /stats отправлен как ответ на чужое сообщение — статистика автора ответа
    target = sender
    if event.is_reply:
        try:
            reply = await event.get_reply_message()
            if reply is not None and getattr(reply, 'sender_id', None) and reply.sender_id != sender.id:
                reply_sender = await reply.get_sender()
                if reply_sender is not None and getattr(reply_sender, 'id', None):
                    target = reply_sender
        except Exception as e:
            print(f"[-] Не удалось получить автора сообщения для /stats: {e}")

    target_id = target.id
    target_username = getattr(target, 'username', None)

    # Актуальное имя из Telegram + синхронизация старых записей в БД
    display_name = build_display_name(target)
    sync_target_identity(target)

    mutes, bans, chats, reasons = get_user_stats(target_id, target_username)
    stats_bg = resolve_stats_bg(target) or resolve_stats_bg(sender)

    if event.is_private:
        display_name_esc = html.escape(display_name)

        if mutes == 0 and bans == 0:
            response = (
                f"<b>📊 Статистика для {display_name_esc}:</b>\n\n"
                f"<i>Нарушений в базе нет.</i>"
            )
        else:
            merged_chats = defaultdict(int)
            for chat_name, cnt in chats:
                normalized_chat_name = (chat_name or "Неизвестный чат").strip()
                merged_chats[normalized_chat_name] += cnt

            chats_list = ""
            for chat_name, cnt in sorted(merged_chats.items(), key=lambda item: item[1], reverse=True):
                chats_list += f"• {html.escape(chat_name)}: <code>{cnt}</code> раз(а)\n"

            reasons_list = ""
            for reason, cnt in reasons:
                reasons_list += f"• <i>{html.escape(reason)}</i>: <code>{cnt}</code> раз(а)\n"

            response = (
                f"<b>📊 Статистика нарушений для {display_name_esc}</b>\n\n"
                f"🔇 Мутов: <code>{mutes}</code>\n"
                f"🚫 Банов: <code>{bans}</code>\n\n"
                f"🏢 <b>Активность по чатам:</b>\n"
                f"<blockquote>{chats_list.strip()}</blockquote>\n\n"
                f"⚠️ <b>Основные причины:</b>\n"
                f"<blockquote expandable>{reasons_list.strip()}</blockquote>"
            )
        await event.reply(response, parse_mode='html')
    else:
        if mutes == 0 and bans == 0:
            img_bio = render_telegram_bubble('Статистика', [
                (f'Статистика для {display_name}', ['Нарушений в базе нет.']),
            ], strip_gif_path=stats_bg,
               strip_heading=f'Статистика для {display_name}')
        else:
            merged_chats = defaultdict(int)
            for chat_name, cnt in chats:
                normalized_chat_name = (chat_name or "Неизвестный чат").strip()
                merged_chats[normalized_chat_name] += cnt

            chat_lines = [
                f'{chat_name}: {cnt} раз(а)'
                for chat_name, cnt in sorted(merged_chats.items(), key=lambda item: item[1], reverse=True)
            ]
            reason_lines = [f'{reason}: {cnt} раз(а)' for reason, cnt in reasons]
            img_bio = render_telegram_bubble('Статистика', [
                (f'Нарушения: {display_name}', [f'Мутов: {mutes}', f'Банов: {bans}']),
                ('Активность по чатам', chat_lines),
                ('Основные причины', reason_lines),
            ], strip_gif_path=stats_bg,
               strip_heading=f'Нарушения: {display_name}')
        await client.send_file(event.chat_id, img_bio, reply_to=event.id)
        print(f"[+] {get_time_str()} Отправлена картинка /stats в публичный чат {event.chat_id}")


async def myactions_command(event, sender, arg):
    """Команда /myactions: все наказания и их причины (только в ЛС)."""
    target_id = sender.id
    target_username = getattr(sender, 'username', None)
    mutes, bans, reasons, recent = get_user_punishments(target_id, target_username)
    total = mutes + bans

    if total == 0:
        response = (
            "<b>✅ Наказаний нет.</b>\n\n"
            "В базе нет ни одного вашего мута или бана."
        )
    else:
        reasons_lines = [
            f"• <i>{html.escape(reason or 'Не указана')}</i> — <code>{cnt}</code> раз(а) "
            f"(🔇 {mute_cnt} | 🚫 {ban_cnt})"
            for reason, mute_cnt, ban_cnt, cnt in reasons
        ]
        recent_lines = []
        for action_type, chat_title, reason, duration, timestamp in recent:
            icon = "🔇" if action_type == "mute" else "🚫"
            kind = "мут" if action_type == "mute" else "бан"
            if action_type == "mute" and duration:
                kind += f" ({html.escape(duration)})"
            recent_lines.append(
                f"{format_punishment_date(timestamp)} — "
                f"{html.escape(chat_title or 'Неизвестный чат')}: "
                f"{icon} {kind} — <i>{html.escape(reason or 'Не указана')}</i>"
            )
        response = (
            f"<b>📊 Ваши наказания: <code>{total}</code></b>\n"
            f"🔇 Мутов: <code>{mutes}</code> | 🚫 Банов: <code>{bans}</code>\n\n"
            f"<b>📋 Все причины:</b>\n"
            f"<blockquote>{chr(10).join(reasons_lines)}</blockquote>"
        )
        if recent_lines:
            response += (
                f"\n\n<b>🕓 Последние наказания:</b>\n"
                f"<blockquote expandable>{chr(10).join(recent_lines)}</blockquote>"
            )
    await event.reply(response, parse_mode='html')


async def progress_command(event, sender, arg):
    """Команда /progress: шкала достижений (только в ЛС)."""
    target_id = sender.id
    target_username = getattr(sender, 'username', None)
    mutes, bans, _, _ = get_user_stats(target_id, target_username)

    ach_list = []
    for key, ach in ACHIEVEMENTS.items():
        unlocked = ach['check'](mutes, bans)
        status_icon = "🟢" if unlocked else "🔒"
        status_text = "<b>Разблокировано</b>" if unlocked else "<i>Заблокировано</i>"
        ach_list.append(f"{status_icon} {ach['title']}\n┗ {ach['desc']} — {status_text}")

    response = (
        f"<b>🏆 Ваша шкала достижений:</b>\n\n"
        + "\n\n".join(ach_list)
    )
    await event.reply(response, parse_mode='html')
