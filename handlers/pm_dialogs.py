"""Отслеживание личных диалогов и обновление профилей.

Любой входящий ЛС означает, что диалог с пользователем уже существует.
Заодно синхронизируем его актуальное имя/username в БД.
"""

from telethon import events

from core import state
from core.client import client
from services.identity import sync_sender_from_event


@client.on(events.NewMessage)
async def track_private_dialogs(event):
    """Любой входящий ЛС означает, что диалог с пользователем уже существует."""
    if event.is_private and event.sender_id:
        state.PM_DIALOG_USER_IDS.add(event.sender_id)
        # Обновление кеша входящих лс во время работы программы, кста я не ИИ, но кто поверит(
        if not getattr(event, 'out', False):
            state.PM_INBOUND_USER_IDS.add(event.sender_id)
            state.PM_NO_INBOUND_USER_IDS.discard(event.sender_id)
        await sync_sender_from_event(event)
    elif event.is_group:
        # В группах тоже обновляем профили: человек написал — видим актуальное имя
        await sync_sender_from_event(event)
