"""Хендлер команд: диспетчер и мелкие ЛС-команды.

Тела команд разнесены по модулям пакета: stats (/stats /myactions /progress),
top (/top /globaltop), parse (/parse). Здесь — разбор текста
сообщения, таблица маршрутов COMMANDS (единственный источник whitelist),
кулдаун и команды /help /chats /stopspamming.
"""

import html

from telethon import events

from config import STATS_BG_MIN_ACTIONS, USER_COOLDOWN_SECONDS
from core import state
from core.client import client
from core.database import remove_pm_opt_out, save_pm_opt_out
from core.helpers import check_and_update_cooldown, parse_command

from . import parse, stats, top


async def help_command(event, sender, arg):
    """Команда /help: список всех доступных команд (только в ЛС)."""
    response = (
        f"<b>ℹ️ Доступные команды:</b>\n\n"
        f"📊 <code>/stats</code> — Посмотреть свою статистику нарушений\n"
        f"🚫 <code>/myactions</code> — Все ваши наказания (муты и баны) и их причины (только в ЛС)\n"
        f"🏆 <code>/top</code> — В чате: топ этого чата. В ЛС: топ по группам, где вас наказывали\n"
        f"🔎 <code>/top &lt;название|ID&gt;</code> — Статистика конкретного чата\n"
        f"🌍 <code>/globaltop</code> — Общий топ-15 нарушителей по всем чатам\n"
        f"🔁 <code>/parse</code> — В чате: перечитать историю этого чата. В ЛС: <code>/parse &lt;название|ID&gt;</code>\n"
        f"⭐ <code>/progress</code> — Ваши достижения\n"
        f"🎨 <code>/setbg</code> — Свой GIF-фон для /stats (после {STATS_BG_MIN_ACTIONS} мутов+банов, только в ЛС)\n"
        f"🗑 <code>/setbg off</code> — Убрать свой фон\n"
        f"❓ <code>/help</code> — Список всех доступных команд\n"
        f"🗂 <code>/chats</code> — Список чатов, в которых состоит бот\n"
        f"🔕 <code>/stopspamming</code> — Больше не получать уведомления в ЛС\n"
    )
    await event.reply(response, parse_mode='html')


async def chats_command(event, sender, arg):
    """Команда /chats: список чатов, в которых состоит бот (только в ЛС)."""
    chats_lines = []
    async for dialog in client.iter_dialogs():
        if dialog.is_group or dialog.is_channel:
            title = getattr(dialog.entity, 'title', '—')
            chats_lines.append(f"• {html.escape(title)}")

    if chats_lines:
        response = f"<b>🗂 Чаты бота ({len(chats_lines)}):</b>\n\n" + "\n".join(chats_lines)
    else:
        response = "<i>Бот не состоит ни в одном чате.</i>"

    await event.reply(response, parse_mode='html')


async def stopspamming_command(event, sender, arg):
    """Команда /stopspamming: вкл/выкл уведомлений в ЛС (только в ЛС)."""
    uid = sender.id

    if uid in state.PM_OPT_OUT:
        state.PM_OPT_OUT.discard(uid)
        remove_pm_opt_out(uid)
        await event.reply(
            "🔔 <b>Ладно, я продолжу вас уведомлять.</b>",
            parse_mode='html'
        )
        return

    state.PM_OPT_OUT.add(uid)
    save_pm_opt_out(uid)
    await event.reply(
        "🔕 <b>Готово!</b> Теперь я больше не буду писать вам в ЛС.\n",
        parse_mode='html'
    )
    print(f"[*] Пользователь {uid} отписался от ЛС через /stopspamming")


# command → (функция, только_ЛС, только_владелец_аккаунта);
# таблица — единственный источник whitelist: в ЛС доступны все команды,
# в группах — только те, у которых только_ЛС = False
COMMANDS = {
    '/stats': (stats.stats_command, False, False),
    '/myactions': (stats.myactions_command, True, False),
    '/progress': (stats.progress_command, True, False),
    '/parse': (parse.parse_command, False, True),
    '/top': (top.top_command, False, False),
    '/globaltop': (top.globaltop_command, False, False),
    '/help': (help_command, True, False),
    '/chats': (chats_command, True, False),
    '/stopspamming': (stopspamming_command, True, False),
}


@client.on(events.NewMessage)
async def handle_commands(event):
    """Разбор текста сообщения и маршрут команды в её модуль."""
    if not event.text:
        return

    command, arg, target = parse_command(event.text)
    if command is None:
        return
    # «/top@mercuryu_bot» адресован другому боту — молчим
    if target is not None and target != state.MY_USERNAME:
        return
    entry = COMMANDS.get(command)
    if entry is None:
        return
    handler, private_only, owner_only = entry

    if private_only and not event.is_private:
        return

    sender = await event.get_sender()
    if not sender:
        return

    if owner_only and not getattr(sender, 'is_self', False):
        return

    user_key = f"id_{sender.id}"
    if not event.is_private and check_and_update_cooldown(user_key):
        print(f"[*] Пропуск команды от пользователя {user_key} (кулдаун {USER_COOLDOWN_SECONDS} сек)")
        return

    await handler(event, sender, arg)
