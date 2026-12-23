"""Команда /setbg: свой GIF-фон для карточек /stats.

Работает только в ЛС (как /help). До STATS_BG_MIN_ACTIONS мутов+банов
команда отказывает и показывает, сколько осталось. После порога можно
прислать GIF вместе с командой или ответом на GIF; /setbg off убирает фон.
"""

import asyncio
import os
import tempfile

from telethon import events

from services.backgrounds import (
    BackgroundError,
    commit_user_bg,
    get_actions_count,
    prepare_user_bg,
    remove_user_bg,
)
from core.client import client
from core import state
from config import (
    STATS_BG_DIR,
    STATS_BG_MAX_FILE_MB,
    STATS_BG_MIN_ACTIONS,
    STATS_BG_UPLOAD_COOLDOWN_SECONDS,
)
from core.helpers import check_and_update_cooldown, get_time_str, parse_command

# Не больше двух одновременных обработок GIF (Pillow/ffmpeg)
_PROCESS_SEMAPHORE = asyncio.Semaphore(2)


def _media_document(message):
    """GIF/анимация из сообщения (текущего или reply)."""
    if not message:
        return None
    return getattr(message, 'gif', None) or getattr(message, 'document', None)


def _media_kind(doc):
    mime = (getattr(doc, 'mime_type', '') or '').lower()
    if mime == 'image/gif':
        return 'gif'
    if mime == 'image/webp':
        return 'webp'
    if mime == 'video/mp4':
        return 'video'
    return None


@client.on(events.NewMessage)
async def handle_setbg(event):
    command, arg, target = parse_command(event.text)
    if command != '/setbg':
        return

    # «/setbg@чужой_бот» адресован не нам — молчим
    if target is not None and target != state.MY_USERNAME:
        return

    # Как /help: в группах/каналах команда молчит
    if not event.is_private:
        return

    sender = await event.get_sender()
    if not sender:
        return

    total = get_actions_count(sender.id)
    if total < STATS_BG_MIN_ACTIONS:
        left = STATS_BG_MIN_ACTIONS - total
        await event.reply(
            f"📊 У тебя {total} наказаний (муты + баны). "
            f"До своего фона осталось {left}."
        )
        return

    if arg.lower() in ('off', 'remove', 'reset', 'убрать', 'удалить'):
        removed = remove_user_bg(sender.id)
        if removed:
            await event.reply("🗑 Фон удалён. На карточках снова стандартный вид.")
            print(f"[*] {get_time_str()} Пользователь {sender.id} удалил фон /stats")
        else:
            await event.reply("У тебя и так нет своего фона.")
        return

    message = event.message
    document = _media_document(message)
    if not document and event.is_reply:
        message = await event.get_reply_message()
        document = _media_document(message)

    if not document:
        await event.reply(
            "🎨 Пришли GIF вместе с /setbg или ответь /setbg на GIF.\n"
            "Убрать свой фон: /setbg off"
        )
        return

    kind = _media_kind(document)
    if not kind:
        await event.reply("🎨 Поддерживаются GIF, анимированный WEBP и MP4-анимации.")
        return

    size = getattr(document, 'size', 0) or 0
    print(f"[*] {get_time_str()} /setbg от {sender.id}: mime={getattr(document, 'mime_type', None)!r}, "
          f"kind={kind}, size={size}")
    if size > STATS_BG_MAX_FILE_MB * 1024 * 1024:
        await event.reply(f"📦 Файл слишком большой (макс. {STATS_BG_MAX_FILE_MB} МБ).")
        return

    if check_and_update_cooldown(f"setbg_{sender.id}", STATS_BG_UPLOAD_COOLDOWN_SECONDS):
        await event.reply("⏳ Подожди немного перед следующей загрузкой фона.")
        return

    os.makedirs(STATS_BG_DIR, mode=0o700, exist_ok=True)
    try:
        os.chmod(STATS_BG_DIR, 0o700)
    except OSError:
        pass
    fd, tmp_path = tempfile.mkstemp(prefix=f"setbg_{sender.id}_", suffix='.bin', dir=STATS_BG_DIR)
    os.close(fd)
    downloaded_path = None

    # Обработка (скачивание + ffmpeg/Pillow) занимает несколько секунд —
    # предупреждаем сразу, а по готовности убираем промежуточное сообщение
    status = await event.reply("⏳ Принял файл, обрабатываю фон…")

    async def finish(text):
        delete = getattr(status, 'delete', None)
        if delete:
            try:
                await delete()
            except Exception:
                pass
        await event.reply(text)

    try:
        downloaded_path = await message.download_media(file=tmp_path)
        if not downloaded_path:
            print(f"[-] /setbg {sender.id}: download_media вернул None")
            await finish("❌ Не удалось скачать файл. Попробуй ещё раз.")
            return

        try:
            async with _PROCESS_SEMAPHORE:
                dest_path, frames = await asyncio.to_thread(
                    prepare_user_bg, sender.id, downloaded_path, kind == 'video'
                )
            commit_user_bg(sender.id, dest_path)
        except BackgroundError as e:
            print(f"[-] /setbg {sender.id}: {e}")
            await finish(f"❌ {e}")
            return
        except Exception as e:
            print(f"[-] Ошибка сохранения фона {sender.id}: {e}")
            await finish("❌ Не удалось обработать GIF.")
            return

        await finish(
            f"✅ Фон принят! Он будет на твоих карточках /stats в чатах.\n"
            f"Кадров: {frames}. Убрать: /setbg off"
        )
        print(f"[+] {get_time_str()} Пользователь {sender.id} обновил фон /stats (кадров: {frames})")
    finally:
        for path in {tmp_path, downloaded_path}:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass
