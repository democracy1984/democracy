"""Мелкие общие хелперы: разбор команд, время и кулдаун пользователей."""

import time
from datetime import datetime, timezone

from config import USER_COOLDOWN_SECONDS

user_last_action_time = {}


def parse_command(text):
    """Разбор первого слова сообщения на команду, аргумент и @цель.

    '/top@чужой_бот арг' → ('/top', 'арг', 'чужой_бот');
    '/top арг' → ('/top', 'арг', None); пустой текст → (None, '', None).
    """
    text = (text or '').strip()
    if not text:
        return None, '', None
    parts = text.split(maxsplit=1)
    head = parts[0]
    target = None
    if '@' in head:
        head, _, tail = head.partition('@')
        target = tail.lower() or None
    arg = parts[1].strip() if len(parts) > 1 else ''
    return head.lower(), arg, target


def check_and_update_cooldown(user_key, cooldown=USER_COOLDOWN_SECONDS):
    """
    Проверяет, находится ли пользователь на кулдауне.
    Возвращает True, если с последнего действия пользователя прошло меньше `cooldown` секунд (нужно пропустить).
    Возвращает False, если кулдаун истек или действия еще не было (можно обрабатывать).
    """
    if not user_key:
        return False

    now = time.time()

    if len(user_last_action_time) > 1000:
        expired_keys = [k for k, t in user_last_action_time.items() if now - t > cooldown]
        for k in expired_keys:
            del user_last_action_time[k]

    last_time = user_last_action_time.get(user_key, 0)
    if now - last_time < cooldown:
        return True

    user_last_action_time[user_key] = now
    return False


def get_time_str():
    """Возвращает текущую метку времени в формате [ГГГГ-ММ-ДД ЧЧ:ММ:СС]."""
    return f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]"


def db_timestamp(moment):
    """Время сообщения Telegram → строка UTC для SQLite (или None)."""
    if not moment:
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc).replace(tzinfo=None)
    return moment.strftime('%Y-%m-%d %H:%M:%S')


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
