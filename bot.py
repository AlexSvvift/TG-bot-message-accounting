import logging
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)
from datetime import datetime
import sqlite3
from config import TOKEN, ADMIN_ID, DATABASE_FILE, LOG_FILE
from typing import Dict, List, Tuple
import random
import os
import io

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO,
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Глобальный словарь для отслеживания счетчиков сообщений по чатам
message_counters = {}


# Инициализация базы данных
def init_db():
    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute('''
                   CREATE TABLE IF NOT EXISTS user_messages
                   (
                       user_id
                       INTEGER,
                       chat_id
                       INTEGER,
                       username
                       TEXT,
                       first_name
                       TEXT,
                       last_name
                       TEXT,
                       message_count
                       INTEGER
                       DEFAULT
                       0,
                       last_updated
                       TIMESTAMP,
                       PRIMARY
                       KEY
                   (
                       user_id,
                       chat_id
                   )
                       )
                   ''')

    cursor.execute('''
                   CREATE TABLE IF NOT EXISTS chat_settings
                   (
                       chat_id
                       INTEGER
                       PRIMARY
                       KEY,
                       show_interval
                       INTEGER
                       DEFAULT
                       5,
                       enabled
                       INTEGER
                       DEFAULT
                       1
                   )
                   ''')

    conn.commit()
    conn.close()


# Получение интервала показа топа для чата
def get_chat_interval(chat_id: int) -> int:
    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute(
        'SELECT show_interval FROM chat_settings WHERE chat_id = ?',
        (chat_id,)
    )

    result = cursor.fetchone()
    conn.close()

    return result[0] if result else 5


# Проверка, включен ли бот для чата
def is_bot_enabled(chat_id: int) -> bool:
    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute(
        'SELECT enabled FROM chat_settings WHERE chat_id = ?',
        (chat_id,)
    )

    result = cursor.fetchone()
    conn.close()

    return result[0] if result else True


# Инициализация настроек чата
def init_chat_settings(chat_id: int):
    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute(
        '''INSERT
        OR IGNORE INTO chat_settings (chat_id, show_interval, enabled)
           VALUES (?, 5, 1)''',
        (chat_id,)
    )

    conn.commit()
    conn.close()


# Функция для автоматического показа топа
async def show_auto_top(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    if not is_bot_enabled(chat_id):
        return

    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute(
        '''SELECT username, first_name, last_name, message_count
           FROM user_messages
           WHERE chat_id = ?
           ORDER BY message_count DESC LIMIT 5''',
        (chat_id,)
    )

    users = cursor.fetchall()
    conn.close()

    if not users or len(users) < 1:
        return

    message_lines = ["📢 **Автоматический отчет активности!**\n"]
    message_lines.append("🏆 **Топ пользователей:**\n")

    for i, (username, first_name, last_name, count) in enumerate(users, 1):
        display_name = ""
        if username:
            display_name = f"@{username}"
        else:
            display_name = f"{first_name or ''} {last_name or ''}".strip()

        if not display_name:
            display_name = f"Аноним #{i}"

        emoji = ""
        if i == 1:
            emoji = "👑"
        elif i == 2:
            emoji = "🥈"
        elif i == 3:
            emoji = "🥉"
        else:
            emoji = f"{i}."

        if count % 10 == 1 and count % 100 != 11:
            plural = "сообщение"
        elif count % 10 in [2, 3, 4] and count % 100 not in [12, 13, 14]:
            plural = "сообщения"
        else:
            plural = "сообщений"

        message_lines.append(f"{emoji} {display_name}: {count} {plural}")

    if users:
        first_place_display = ""
        if users[0][0]:
            first_place_display = f"@{users[0][0]}"
        else:
            first_place_display = f"{users[0][1] or ''} {users[0][2] or ''}".strip()

        if first_place_display:
            wishes = [
                f"\n🌟 {first_place_display}, отличная работа! Желаю прекрасного дня!",
                f"\n🎉 {first_place_display} лидирует! Пусть ваш день будет таким же успешным!",
                f"\n🚀 {first_place_display} впереди всех! Отличного дня и хорошего настроения!",
                f"\n💫 {first_place_display} на первом месте! Пусть день принесет много позитива!",
                f"\n🌈 {first_place_display} - чемпион чата! Желаю солнечного дня!",
                f"\n⭐ {first_place_display}, ты лучший! Пусть весь день будет хорошим!"
            ]
            message_lines.append(random.choice(wishes))

    interval = get_chat_interval(chat_id)
    message_lines.append(f"\n📈 Следующий отчет через {interval} сообщений")

    try:
        await context.bot.send_message(
            chat_id=chat_id,
            text="\n".join(message_lines)
        )
    except Exception as e:
        logger.error(f"Ошибка при отправке авто-топа: {e}")


# Функция для обновления счетчика сообщений
async def update_message_count(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.message.chat.type == 'private':
        return

    user = update.message.from_user
    chat_id = update.message.chat.id

    if chat_id not in message_counters:
        message_counters[chat_id] = 0
        init_chat_settings(chat_id)

    if not is_bot_enabled(chat_id):
        return

    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute(
        '''SELECT message_count
           FROM user_messages
           WHERE user_id = ?
             AND chat_id = ?''',
        (user.id, chat_id)
    )

    result = cursor.fetchone()

    if result:
        cursor.execute(
            '''UPDATE user_messages
               SET message_count = message_count + 1,
                   username      = ?,
                   first_name    = ?,
                   last_name     = ?,
                   last_updated  = ?
               WHERE user_id = ?
                 AND chat_id = ?''',
            (user.username, user.first_name, user.last_name,
             datetime.now(), user.id, chat_id)
        )
    else:
        cursor.execute(
            '''INSERT INTO user_messages
               (user_id, chat_id, username, first_name, last_name, message_count, last_updated)
               VALUES (?, ?, ?, ?, ?, 1, ?)''',
            (user.id, chat_id, user.username, user.first_name,
             user.last_name, datetime.now())
        )

    conn.commit()
    conn.close()

    message_counters[chat_id] += 1
    interval = get_chat_interval(chat_id)

    logger.info(f"Чат {chat_id}: сообщение #{message_counters[chat_id]}, интервал: {interval}")

    if message_counters[chat_id] >= interval:
        logger.info(f"Показываю авто-топ для чата {chat_id}")
        await show_auto_top(context, chat_id)
        message_counters[chat_id] = 0


# Команда /top (ручной показ топа)
async def show_top(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type == 'private':
        await update.message.reply_text("Эта команда работает только в группах!")
        return

    chat_id = update.message.chat.id

    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute(
        '''SELECT username, first_name, last_name, message_count
           FROM user_messages
           WHERE chat_id = ?
           ORDER BY message_count DESC LIMIT 10''',
        (chat_id,)
    )

    users = cursor.fetchall()
    conn.close()

    if not users:
        await update.message.reply_text("Пока нет статистики сообщений в этой группе.")
        return

    message_lines = ["🏆 **Топ активных пользователей:**\n"]

    for i, (username, first_name, last_name, count) in enumerate(users, 1):
        display_name = ""
        if username:
            display_name = f"@{username}"
        else:
            display_name = f"{first_name or ''} {last_name or ''}".strip()

        if not display_name:
            display_name = f"Пользователь #{i}"

        emoji = ""
        if i == 1:
            emoji = "👑"
        elif i == 2:
            emoji = "🥈"
        elif i == 3:
            emoji = "🥉"
        else:
            emoji = f"{i}."

        if count % 10 == 1 and count % 100 != 11:
            plural = "сообщение"
        elif count % 10 in [2, 3, 4] and count % 100 not in [12, 13, 14]:
            plural = "сообщения"
        else:
            plural = "сообщений"

        message_lines.append(f"{emoji} {display_name}: {count} {plural}")

    if users:
        first_place_display = ""
        if users[0][0]:
            first_place_display = f"@{users[0][0]}"
        else:
            first_place_display = f"{users[0][1] or ''} {users[0][2] or ''}".strip()

        if first_place_display:
            wishes = [
                f"\n🎉 {first_place_display}, желаю прекрасного дня! Пусть он будет таким же ярким, как твоя активность в чате! 🌟",
                f"\n🌈 {first_place_display}, ты молодец! Продолжай в том же духе!",
                f"\n⭐ {first_place_display} на вершине! Так держать!"
            ]
            message_lines.append(random.choice(wishes))

    await update.message.reply_text("\n".join(message_lines))


# Команда /mystats
async def show_my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    chat_id = update.message.chat.id

    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute(
        '''SELECT message_count
           FROM user_messages
           WHERE user_id = ?
             AND chat_id = ?''',
        (user.id, chat_id)
    )

    result = cursor.fetchone()

    cursor.execute(
        '''SELECT COUNT(*)
           FROM user_messages
           WHERE chat_id = ?
             AND message_count > (SELECT message_count
                                  FROM user_messages
                                  WHERE user_id = ?
                                    AND chat_id = ?)''',
        (chat_id, user.id, chat_id)
    )

    rank_result = cursor.fetchone()
    rank = (rank_result[0] + 1) if rank_result else 1

    cursor.execute(
        'SELECT COUNT(*) FROM user_messages WHERE chat_id = ?',
        (chat_id,)
    )

    total_users = cursor.fetchone()[0]
    conn.close()

    if result:
        message_count = result[0]
        interval = get_chat_interval(chat_id)
        current_counter = message_counters.get(chat_id, 0)
        messages_to_next = interval - current_counter

        response_text = (
            f"📊 **Ваша статистика:**\n"
            f"• Сообщений: {message_count}\n"
            f"• Место в рейтинге: {rank}/{total_users}\n"
            f"• До следующего отчета: {messages_to_next} сообщений\n"
            f"• Интервал отчетов: каждые {interval} сообщений"
        )
        await update.message.reply_text(response_text)
    else:
        await update.message.reply_text("Вы еще не отправляли сообщений в этой группе.")


# Команда /setinterval - установить интервал
async def set_interval(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type == 'private':
        await update.message.reply_text("Эта команда работает только в группах!")
        return

    user = update.message.from_user
    chat_id = update.message.chat.id

    try:
        member = await update.message.chat.get_member(user.id)
        if member.status not in ['creator', 'administrator'] and user.id != ADMIN_ID:
            await update.message.reply_text("Только администраторы могут изменять интервал!")
            return
    except Exception as e:
        logger.error(f"Ошибка при проверке прав: {e}")
        if user.id != ADMIN_ID:
            await update.message.reply_text("Только администраторы могут изменять интервал!")
            return

    if not context.args:
        current_interval = get_chat_interval(chat_id)
        await update.message.reply_text(
            f"Использование: /setinterval <число>\n"
            f"Например: /setinterval 10\n"
            f"Текущий интервал: каждые {current_interval} сообщений"
        )
        return

    try:
        interval = int(context.args[0])
        if interval < 1 or interval > 100:
            await update.message.reply_text("Интервал должен быть от 1 до 100 сообщений.")
            return

        conn = sqlite3.connect(DATABASE_FILE)
        cursor = conn.cursor()

        cursor.execute(
            '''INSERT OR REPLACE INTO chat_settings (chat_id, show_interval, enabled)
               VALUES (?, ?, 1)''',
            (chat_id, interval)
        )

        conn.commit()
        conn.close()

        if chat_id in message_counters:
            message_counters[chat_id] = 0

        await update.message.reply_text(
            f"✅ Интервал обновлен! Теперь топ будет показываться каждые {interval} сообщений."
        )

    except ValueError:
        await update.message.reply_text("Пожалуйста, укажите число!")


# Команда /enable - включить бота
async def enable_bot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type == 'private':
        await update.message.reply_text("Эта команда работает только в группах!")
        return

    user = update.message.from_user
    chat_id = update.message.chat.id

    try:
        member = await update.message.chat.get_member(user.id)
        if member.status not in ['creator', 'administrator'] and user.id != ADMIN_ID:
            await update.message.reply_text("Только администраторы могут включать/выключать бота!")
            return
    except Exception as e:
        logger.error(f"Ошибка при проверке прав: {e}")
        if user.id != ADMIN_ID:
            await update.message.reply_text("Только администраторы могут включать/выключать бота!")
            return

    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    current_interval = get_chat_interval(chat_id)
    cursor.execute(
        '''INSERT OR REPLACE INTO chat_settings (chat_id, show_interval, enabled)
           VALUES (?, ?, 1)''',
        (chat_id, current_interval)
    )

    conn.commit()
    conn.close()

    if chat_id in message_counters:
        message_counters[chat_id] = 0
    else:
        message_counters[chat_id] = 0

    await update.message.reply_text("✅ Бот включен! Теперь я буду считать сообщения и показывать топ.")


# Команда /disable - выключить бота
async def disable_bot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type == 'private':
        await update.message.reply_text("Эта команда работает только в группах!")
        return

    user = update.message.from_user
    chat_id = update.message.chat.id

    try:
        member = await update.message.chat.get_member(user.id)
        if member.status not in ['creator', 'administrator'] and user.id != ADMIN_ID:
            await update.message.reply_text("Только администраторы могут включать/выключать бота!")
            return
    except Exception as e:
        logger.error(f"Ошибка при проверке прав: {e}")
        if user.id != ADMIN_ID:
            await update.message.reply_text("Только администраторы могут включать/выключать бота!")
            return

    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    current_interval = get_chat_interval(chat_id)
    cursor.execute(
        '''INSERT OR REPLACE INTO chat_settings (chat_id, show_interval, enabled)
           VALUES (?, ?, 0)''',
        (chat_id, current_interval)
    )

    conn.commit()
    conn.close()

    if chat_id in message_counters:
        del message_counters[chat_id]

    await update.message.reply_text("❌ Бот выключен. Я больше не буду считать сообщения.")


# Команда /status - статус бота в чате
async def bot_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type == 'private':
        await update.message.reply_text("Эта команда работает только в группах!")
        return

    chat_id = update.message.chat.id
    enabled = is_bot_enabled(chat_id)
    interval = get_chat_interval(chat_id)
    counter = message_counters.get(chat_id, 0)

    status_text = f"📊 **Статус бота в этом чате:**\n"
    status_text += f"• Состояние: {'✅ Включен' if enabled else '❌ Выключен'}\n"
    status_text += f"• Интервал показа: каждые {interval} сообщений\n"
    status_text += f"• Сообщений до следующего отчета: {interval - counter}\n"
    status_text += f"• Всего сообщений после последнего отчета: {counter}"

    await update.message.reply_text(status_text)


# Команда /testauto - тест автоматического показа
async def test_auto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id != ADMIN_ID and ADMIN_ID != 0:
        await update.message.reply_text("У вас нет прав для этой команды.")
        return

    chat_id = update.message.chat.id
    await show_auto_top(context, chat_id)


# Команда /reset для админа
async def reset_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id != ADMIN_ID and ADMIN_ID != 0:
        await update.message.reply_text("У вас нет прав для этой команды.")
        return

    chat_id = update.message.chat.id

    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute(
        'DELETE FROM user_messages WHERE chat_id = ?',
        (chat_id,)
    )

    if chat_id in message_counters:
        message_counters[chat_id] = 0

    conn.commit()
    conn.close()

    await update.message.reply_text("✅ Статистика для этой группы сброшена! Счетчик обнулен.")


# Команда /debug - отладочная информация
async def debug_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id != ADMIN_ID and ADMIN_ID != 0:
        await update.message.reply_text("У вас нет прав для этой команды.")
        return

    chat_id = update.message.chat.id
    counter = message_counters.get(chat_id, 0)
    interval = get_chat_interval(chat_id)
    enabled = is_bot_enabled(chat_id)

    debug_text = (
        f"🔧 **Отладочная информация:**\n"
        f"• Chat ID: {chat_id}\n"
        f"• Сообщений после отчета: {counter}\n"
        f"• Интервал: {interval}\n"
        f"• Включен: {enabled}\n"
        f"• До отчета: {interval - counter}\n"
        f"• Всего чатов в памяти: {len(message_counters)}"
    )

    await update.message.reply_text(debug_text)


# Команда /logs - показать последние N строк логов
async def show_logs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id != ADMIN_ID and ADMIN_ID != 0:
        await update.message.reply_text("У вас нет прав для этой команды.")
        return

    lines = 50
    if context.args:
        try:
            lines = int(context.args[0])
            if lines < 1:
                lines = 1
            elif lines > 1000:
                lines = 1000
        except ValueError:
            await update.message.reply_text("Использование: /logs [количество_строк]\nПо умолчанию: 50 строк")
            return

    try:
        if not os.path.exists(LOG_FILE):
            await update.message.reply_text("Файл логов не найден.")
            return

        with open(LOG_FILE, 'r', encoding='utf-8') as f:
            log_lines = f.readlines()

        if not log_lines:
            await update.message.reply_text("Логи пусты.")
            return

        last_lines = log_lines[-lines:] if len(log_lines) > lines else log_lines
        logs_text = ''.join(last_lines)

        if len(logs_text) > 4000:
            log_file = io.BytesIO(logs_text.encode('utf-8'))
            log_file.name = f'logs_last_{lines}_lines.txt'
            await update.message.reply_document(
                document=log_file,
                caption=f"📋 Последние {len(last_lines)} строк логов:"
            )
        else:
            await update.message.reply_text(
                f"📋 **Последние {len(last_lines)} строк логов:**\n```\n{logs_text}\n```",
                parse_mode='Markdown'
            )

    except Exception as e:
        logger.error(f"Ошибка при чтении логов: {e}")
        await update.message.reply_text(f"❌ Ошибка при чтении логов: {e}")


# Команда /loginfo - информация о логах
async def log_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id != ADMIN_ID and ADMIN_ID != 0:
        await update.message.reply_text("У вас нет прав для этой команды.")
        return

    try:
        if not os.path.exists(LOG_FILE):
            await update.message.reply_text("Файл логов не найден.")
            return

        file_size = os.path.getsize(LOG_FILE)
        file_mtime = datetime.fromtimestamp(os.path.getmtime(LOG_FILE))

        with open(LOG_FILE, 'r', encoding='utf-8') as f:
            line_count = sum(1 for _ in f)

        if file_size < 1024:
            size_str = f"{file_size} байт"
        elif file_size < 1024 * 1024:
            size_str = f"{file_size / 1024:.1f} КБ"
        else:
            size_str = f"{file_size / (1024 * 1024):.1f} МБ"

        info_text = (
            "📊 **Информация о логах:**\n\n"
            f"• Файл: `{LOG_FILE}`\n"
            f"• Размер: {size_str}\n"
            f"• Количество строк: {line_count}\n"
            f"• Последнее изменение: {file_mtime.strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"• Путь: `{os.path.abspath(LOG_FILE)}`"
        )

        await update.message.reply_text(info_text, parse_mode='Markdown')

    except Exception as e:
        logger.error(f"Ошибка при получении информации о логах: {e}")
        await update.message.reply_text(f"❌ Ошибка: {e}")


# Команда /searchlogs - поиск по логам
async def search_logs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id != ADMIN_ID and ADMIN_ID != 0:
        await update.message.reply_text("У вас нет прав для этой команды.")
        return

    if not context.args:
        await update.message.reply_text(
            "Использование: /searchlogs <текст_для_поиска>\n"
            "Пример: /searchlogs ошибка"
        )
        return

    search_text = ' '.join(context.args)

    try:
        if not os.path.exists(LOG_FILE):
            await update.message.reply_text("Файл логов не найден.")
            return

        with open(LOG_FILE, 'r', encoding='utf-8') as f:
            log_lines = f.readlines()

        found_lines = [line for line in log_lines if search_text.lower() in line.lower()]

        if not found_lines:
            await update.message.reply_text(f"❌ Не найдено строк с текстом '{search_text}'")
            return

        result_text = f"🔍 **Найдено {len(found_lines)} строк с '{search_text}':**\n\n"

        max_lines = 20
        if len(found_lines) > max_lines:
            result_text += f"*Показано первые {max_lines} из {len(found_lines)} строк:*\n\n"
            found_lines = found_lines[:max_lines]

        result_text += ''.join(found_lines)

        if len(result_text) > 4000:
            result_file = io.BytesIO(result_text.encode('utf-8'))
            result_file.name = f'search_{search_text[:20]}.txt'
            await update.message.reply_document(
                document=result_file,
                caption=f"🔍 Результаты поиска '{search_text}': найдено {len(found_lines)} строк"
            )
        else:
            await update.message.reply_text(
                f"```\n{result_text}\n```",
                parse_mode='Markdown'
            )

    except Exception as e:
        logger.error(f"Ошибка при поиске в логах: {e}")
        await update.message.reply_text(f"❌ Ошибка при поиске: {e}")


# Команда /clearlogs - очистить логи
async def clear_logs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id != ADMIN_ID and ADMIN_ID != 0:
        await update.message.reply_text("У вас нет прав для этой команды.")
        return

    try:
        with open(LOG_FILE, 'w', encoding='utf-8') as f:
            f.write(f"Логи очищены {datetime.now()}\n")

        logger.info(f"Логи очищены администратором {user.username or user.id}")
        await update.message.reply_text("✅ Логи очищены.")

    except Exception as e:
        logger.error(f"Ошибка при очистке логов: {e}")
        await update.message.reply_text(f"❌ Ошибка при очистке логов: {e}")


# Команда /help - полный список команд
async def show_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = """
🤖 **Bot - ИНСТРУКЦИЯ**

📊 **Основные команды (для всех):**
`/start` - Запустить бота и показать приветствие
`/help` - Показать это сообщение со всеми командами
`/top` - Показать топ активных пользователей
`/mystats` - Показать вашу личную статистику
`/status` - Показать статус бота в этом чате

⚙️ **Команды для администраторов чата:**
`/enable` - Включить бота в этом чате
`/disable` - Выключить бота в этом чате
`/setinterval N` - Установить интервал показа топа (1-100 сообщений)
_Пример: `/setinterval 10` - показывать топ каждые 10 сообщений_

🔧 **Команды для глобального администратора (ID в .env):**
`/reset` - Сбросить всю статистику для этого чата
`/testauto` - Принудительно показать автоматический топ (для тестирования)
`/debug` - Показать отладочную информацию

📋 **Команды для работы с логами (только для админа):**
`/logs [N]` - Показать последние N строк логов (по умолчанию 50)
`/loginfo` - Показать информацию о файле логов
`/searchlogs <текст>` - Поиск текста в логах
`/clearlogs` - Очистить файл логов

📈 **Автоматическая работа:**
• Бот автоматически считает все сообщения в чате
• Каждые N сообщений (по умолчанию 5) показывается автоматический отчет
• В отчете отображается топ-5 самых активных пользователей
• Пользователь на первом месте получает пожелание хорошего дня

💡 **Примечания:**
• Бот работает только в группах/супергруппах
• Для корректной работы рекомендуется дать боту права администратора
• Статистика хранится локально в базе данных SQLite
• Бот может работать в нескольких группах одновременно
"""

    await update.message.reply_text(help_text)


# Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type == 'private':
        await show_help(update, context)
    else:
        chat_id = update.message.chat.id
        if chat_id not in message_counters:
            message_counters[chat_id] = 0
            init_chat_settings(chat_id)

        interval = get_chat_interval(chat_id)
        await update.message.reply_text(
            "🤖 **Message Counter Bot активирован!**\n\n"
            f"📊 Я буду показывать автоматический отчет каждые {interval} сообщений.\n"
            "📈 Используйте `/top` для ручного просмотра рейтинга.\n"
            "ℹ️ Используйте `/help` для полного списка команд."
        )


# Обработчик всех сообщений
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update_message_count(update, context)


# Основная функция
def main():
    if not TOKEN:
        logger.error("Токен бота не найден! Создайте файл .env с BOT_TOKEN=ваш_токен")
        return

    init_db()

    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", show_help))
    application.add_handler(CommandHandler("top", show_top))
    application.add_handler(CommandHandler("mystats", show_my_stats))
    application.add_handler(CommandHandler("status", bot_status))
    application.add_handler(CommandHandler("setinterval", set_interval))
    application.add_handler(CommandHandler("enable", enable_bot))
    application.add_handler(CommandHandler("disable", disable_bot))
    application.add_handler(CommandHandler("reset", reset_stats))
    application.add_handler(CommandHandler("testauto", test_auto))
    application.add_handler(CommandHandler("debug", debug_info))
    application.add_handler(CommandHandler("logs", show_logs))
    application.add_handler(CommandHandler("loginfo", log_info))
    application.add_handler(CommandHandler("searchlogs", search_logs))
    application.add_handler(CommandHandler("clearlogs", clear_logs))

    application.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND,
        handle_message
    ))

    logger.info("Бот запущен...")
    logger.info(f"Всего чатов в памяти: {len(message_counters)}")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == '__main__':
    main()