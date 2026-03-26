import asyncio
import json
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
from telethon import TelegramClient, events
from telethon.tl.types import Channel
from telethon.errors import FloodWaitError
import html

# ============ НАЛАШТУВАННЯ ============
API_ID = "API"
API_HASH = "HASH"
PHONE = "+phone"
BOT_TOKEN = "Bot:API"
ADMIN_ID = 0

TARGET_CHANNEL_LINK = "Link"

# Логування
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Файли конфігурації
CONFIG_FILE = 'bot_config.json'
STATS_FILE = 'bot_stats.json'

# Початковий список каналів
DEFAULT_CHANNELS = [
    'Dnepro_Rub', 'ug72_dnep', 'official_49_army', 'ogni126',
    'svoxydo', 'PD_BpLA_KRAB', 'Margelov_33', 'rodnaya98vdd',
    'NASHIM37', 'vdd98', 'EnotHersonVDV', 'HersonVestnik',
    'VKhersone', 'nkPravda', 'beryslavru', 'Senator_Basyuk',
    'FREE_KHERSON_Z', 'bloknot_kherson', 'RusDron360',
    'guselandrei', 'timashevemil', 'osetin20', 'dva_majors',
    'angel205Z26', 'romanov_92', 'zlobnyi_surok',
    'krylo_bezdushnika', 'voin_CBO', 'NashFrontRussia', 'KykyshkaBpLA'
]

class ChannelMonitor:
    def __init__(self):
        self.user_client = None
        self.bot_app = None
        self.target_channel = None
        self.target_channel_id = None
        self.monitored_channels = {}
        self.channel_list = []
        self.last_message_ids = {}
        self.monitoring_active = False
        self.stats = {
            'total_forwarded': 0,
            'start_time': None,
            'by_channel': {}
        }
        
        self.load_config()
        self.load_stats()
    
    def load_config(self):
        """Завантаження конфігурації"""
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
                self.target_channel_id = config.get('target_channel')
                self.channel_list = config.get('channels', DEFAULT_CHANNELS)
                self.last_message_ids = config.get('last_message_ids', {})
        except FileNotFoundError:
            self.target_channel_id = None
            self.channel_list = DEFAULT_CHANNELS.copy()
            self.last_message_ids = {}
            self.save_config()
            
    def save_config(self):
        """Збереження конфігурації"""
        config = {
            'target_channel': self.target_channel_id,
            'channels': self.channel_list,
            'last_message_ids': self.last_message_ids
        }
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
            
    def load_stats(self):
        """Завантаження статистики"""
        try:
            with open(STATS_FILE, 'r', encoding='utf-8') as f:
                self.stats = json.load(f)
        except FileNotFoundError:
            pass
            
    def save_stats(self):
        """Збереження статистики"""
        with open(STATS_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.stats, f, ensure_ascii=False, indent=2)

    def get_main_keyboard(self):
        """Головна клавіатура"""
        keyboard = [
            [InlineKeyboardButton("▶️ Старт", callback_data="start_monitor"),
             InlineKeyboardButton("⏸ Стоп", callback_data="stop_monitor")],
            [InlineKeyboardButton("📊 Статистика", callback_data="stats"),
             InlineKeyboardButton("📋 Канали", callback_data="list_channels")],
            [InlineKeyboardButton("➕ Додати", callback_data="add_channel"),
             InlineKeyboardButton("➖ Видалити", callback_data="remove_channel")],
            [InlineKeyboardButton("⚙️ Налаштування", callback_data="settings"),
             InlineKeyboardButton("ℹ️ Допомога", callback_data="help")],
            [InlineKeyboardButton("📥 Вибрати кількість повідомлень", callback_data="choose_count")]
        ]
        return InlineKeyboardMarkup(keyboard)

    def get_count_keyboard(self):
        """Клавіатура вибору кількості повідомлень"""
        keyboard = [
            [InlineKeyboardButton("10", callback_data="fetch_10"),
             InlineKeyboardButton("25", callback_data="fetch_25"),
             InlineKeyboardButton("50", callback_data="fetch_50")],
            [InlineKeyboardButton("100", callback_data="fetch_100"),
             InlineKeyboardButton("200", callback_data="fetch_200"),
             InlineKeyboardButton("500", callback_data="fetch_500")],
            [InlineKeyboardButton("◀️ Назад", callback_data="back")]
        ]
        return InlineKeyboardMarkup(keyboard)

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Команда /start"""
        if update.effective_user.id != ADMIN_ID:
            await update.message.reply_text("⛔ Доступ заборонено")
            return
            
        status = "🟢 Активний" if self.monitoring_active else "🔴 Зупинений"
        target = self.target_channel.title if self.target_channel else "❌ Не налаштовано"
        
        text = (
            f"🤖 Бот моніторингу каналів\n\n"
            f"Статус: {status}\n"
            f"Цільовий канал: {target}\n"
            f"Каналів у списку: {len(self.channel_list)}\n"
            f"Активних: {len(self.monitored_channels)}\n"
            f"Переслано: {self.stats['total_forwarded']}\n\n"
            f"Оберіть дію:"
        )
        
        await update.message.reply_text(
            text,
            reply_markup=self.get_main_keyboard()
        )

    async def button_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обробник кнопок"""
        query = update.callback_query
        await query.answer()
        
        if query.from_user.id != ADMIN_ID:
            return
            
        data = query.data
        
        if data == "start_monitor":
            await self.start_monitoring(query)
        elif data == "stop_monitor":
            await self.stop_monitoring(query)
        elif data == "stats":
            await self.show_stats(query)
        elif data == "list_channels":
            await self.list_channels(query)
        elif data == "add_channel":
            await query.edit_message_text(
                "➕ Відправте:\n/add @username або /add username",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
            )
        elif data == "remove_channel":
            await query.edit_message_text(
                "➖ Відправте:\n/remove @username або /remove username",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
            )
        elif data == "settings":
            await self.show_settings(query)
        elif data == "help":
            await self.show_help(query)
        elif data == "choose_count":
            await query.edit_message_text(
                "📥 Оберіть кількість останніх повідомлень\nдля пересилки з КОЖНОГО каналу:\n\n"
                "⚠️ УВАГА: Великі числа можуть зайняти багато часу!",
                reply_markup=self.get_count_keyboard()
            )
        elif data.startswith("fetch_"):
            count = int(data.split("_")[1])
            await self.fetch_last_n_messages(query, count)
        elif data == "back":
            await self.show_main_menu(query)

    async def show_main_menu(self, query):
        """Показати головне меню"""
        status = "🟢 Активний" if self.monitoring_active else "🔴 Зупинений"
        target = self.target_channel.title if self.target_channel else "❌ Не налаштовано"
        
        text = (
            f"🤖 Бот моніторингу каналів\n\n"
            f"Статус: {status}\n"
            f"Цільовий канал: {target}\n"
            f"Каналів у списку: {len(self.channel_list)}\n"
            f"Активних: {len(self.monitored_channels)}\n"
            f"Переслано: {self.stats['total_forwarded']}\n\n"
            f"Оберіть дію:"
        )
        
        await query.edit_message_text(
            text,
            reply_markup=self.get_main_keyboard()
        )

    async def fetch_last_n_messages(self, query, count: int):
        """Пересилання останніх N повідомлень з кожного каналу БЕЗ підписки"""
        if not self.target_channel:
            await query.edit_message_text(
                "❌ Спочатку налаштуйте цільовий канал!\n"
                "Перевірте константу TARGET_CHANNEL_LINK у коді",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
            )
            return
        
        await query.edit_message_text(
            f"🔄 Починаю пересилку останніх {count} повідомлень...\n"
            f"Каналів: {len(self.channel_list)}\n"
            f"(БЕЗ підписки на канали)\n\n"
            f"⏳ Це може зайняти деякий час..."
        )
        
        total_forwarded = 0
        errors = []
        successful_channels = 0
        
        for channel_username in self.channel_list:
            try:
                entity = await self.user_client.get_entity(channel_username)
                
                if not isinstance(entity, Channel):
                    continue
                
                messages = await self.user_client.get_messages(entity, limit=count)
                
                if not messages:
                    continue
                
                header = f"📡 {entity.title}"
                if entity.username:
                    header += f" (@{entity.username})"
                header += f"\n📥 Останні {len(messages)} повідомлень"
                header += f"\n{'─' * 30}"
                
                await self.user_client.send_message(
                    self.target_channel,
                    header
                )
                
                for msg in reversed(messages):
                    try:
                        if msg.text:
                            await self.user_client.send_message(
                                self.target_channel,
                                msg.text,
                                file=msg.media if msg.media else None
                            )
                        elif msg.media:
                            await self.user_client.send_file(
                                self.target_channel,
                                msg.media,
                                caption=msg.message if msg.message else None
                            )
                        
                        total_forwarded += 1
                        await asyncio.sleep(0.3)
                    except FloodWaitError as e:
                        logger.warning(f"FloodWait: чекаємо {e.seconds} секунд")
                        await asyncio.sleep(e.seconds)
                    except Exception as e:
                        logger.error(f"Помилка копіювання: {e}")
                
                successful_channels += 1
                logger.info(f"✓ {entity.title}: {len(messages)} повідомлень")
                await asyncio.sleep(2)
                
            except Exception as e:
                error_msg = f"{channel_username}: {str(e)}"
                errors.append(error_msg)
                logger.error(f"✗ {error_msg}")
        
        self.stats['total_forwarded'] += total_forwarded
        self.save_stats()
        
        result_text = f"✅ Завершено!\n\n"
        result_text += f"📊 Результати:\n"
        result_text += f"• Скопійовано: {total_forwarded} повідомлень\n"
        result_text += f"• Успішних каналів: {successful_channels}/{len(self.channel_list)}\n"
        result_text += f"• По {count} повідомлень з кожного\n"
        result_text += f"• Без підписки (як анонім)\n"
        
        if errors:
            result_text += f"\n⚠️ Помилки ({len(errors)}):\n"
            for err in errors[:5]:
                result_text += f"• {err}\n"
            if len(errors) > 5:
                result_text += f"... та ще {len(errors) - 5}"
        
        await query.message.reply_text(
            result_text,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
        )

    async def start_monitoring(self, query):
        """Запуск моніторингу БЕЗ підписки"""
        if not self.target_channel:
            await query.edit_message_text(
                "❌ Спочатку налаштуйте цільовий канал!\n"
                "Перевірте константу TARGET_CHANNEL_LINK у коді",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
            )
            return
            
        if self.monitoring_active:
            await query.edit_message_text(
                "⚠️ Моніторинг вже активний!",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
            )
            return
            
        try:
            await self.init_channels()
            self.monitoring_active = True
            self.stats['start_time'] = datetime.now().isoformat()
            self.save_stats()
            
            # Запуск циклу моніторингу
            asyncio.create_task(self.monitoring_loop())
            
            await query.edit_message_text(
                f"✅ Моніторинг запущено!\n"
                f"📡 Відстежується {len(self.monitored_channels)} каналів\n"
                f"📤 Канал: {self.target_channel.title}\n\n"
                f"ℹ️ Ви НЕ підписані на ці канали\n"
                f"Пости копіюються анонімно\n"
                f"Перевірка кожні 30 секунд",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
            )
            logger.info("✅ Моніторинг активовано!")
        except Exception as e:
            await query.edit_message_text(
                f"❌ Помилка: {str(e)}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
            )

    async def init_channels(self):
        """Отримання доступу до каналів БЕЗ підписки"""
        logger.info("🔍 Ініціалізація каналів (БЕЗ підписки)...")
        self.monitored_channels.clear()
        
        for channel in self.channel_list:
            try:
                entity = await self.user_client.get_entity(channel)
                if isinstance(entity, Channel):
                    self.monitored_channels[entity.id] = {
                        'title': entity.title,
                        'username': entity.username or channel,
                        'entity': entity
                    }
                    
                    # Зберігаємо ID останнього повідомлення
                    if str(entity.id) not in self.last_message_ids:
                        messages = await self.user_client.get_messages(entity, limit=1)
                        if messages:
                            self.last_message_ids[str(entity.id)] = messages[0].id
                            logger.info(f"✓ {entity.title} - останній пост #{messages[0].id}")
                    
                await asyncio.sleep(0.5)
            except Exception as e:
                logger.error(f"✗ {channel}: {e}")
        
        self.save_config()
        logger.info(f"✅ Ініціалізовано {len(self.monitored_channels)} каналів")

    async def monitoring_loop(self):
        """Цикл моніторингу БЕЗ підписки"""
        logger.info("🔄 Запуск циклу моніторингу...")
        
        while self.monitoring_active:
            try:
                for channel_id, info in self.monitored_channels.items():
                    if not self.monitoring_active:
                        break
                        
                    try:
                        entity = info['entity']
                        last_id = self.last_message_ids.get(str(channel_id), 0)
                        
                        # Отримуємо нові повідомлення БЕЗ підписки
                        messages = await self.user_client.get_messages(
                            entity, 
                            limit=10,
                            min_id=last_id
                        )
                        
                        if messages:
                            logger.info(f"🆕 {info['title']}: {len(messages)} нових постів")
                            
                            for msg in reversed(messages):
                                try:
                                    await self.copy_post(msg, info)
                                    self.last_message_ids[str(channel_id)] = msg.id
                                    await asyncio.sleep(1)
                                except Exception as e:
                                    logger.error(f"Помилка копіювання: {e}")
                            
                            self.save_config()
                        
                        await asyncio.sleep(2)
                        
                    except Exception as e:
                        logger.error(f"Помилка перевірки {info['title']}: {e}")
                
                # Затримка між циклами
                await asyncio.sleep(30)
                
            except Exception as e:
                logger.error(f"Помилка циклу моніторингу: {e}")
                await asyncio.sleep(60)
        
        logger.info("⏹ Цикл моніторингу зупинено")

    async def copy_post(self, msg, channel_info):
        """Копіювання поста БЕЗ пересилки"""
        try:
            header = f"📡 {channel_info['title']}"
            if channel_info['username']:
                header += f" (@{channel_info['username']})"
            header += f"\n🕐 {datetime.now().strftime('%d.%m %H:%M')}"
            header += f"\n{'─' * 30}"
            
            await self.user_client.send_message(
                self.target_channel,
                header
            )
            
            if msg.text:
                await self.user_client.send_message(
                    self.target_channel,
                    msg.text,
                    file=msg.media if msg.media else None
                )
            elif msg.media:
                await self.user_client.send_file(
                    self.target_channel,
                    msg.media,
                    caption=msg.message if msg.message else None
                )
            
            self.stats['total_forwarded'] += 1
            if channel_info['title'] not in self.stats['by_channel']:
                self.stats['by_channel'][channel_info['title']] = 0
            self.stats['by_channel'][channel_info['title']] += 1
            self.save_stats()
            
            logger.info(f"✓ Скопійовано з {channel_info['title']}")
            
        except Exception as e:
            logger.error(f"Помилка копіювання: {e}")

    async def stop_monitoring(self, query):
        """Зупинка моніторингу"""
        if not self.monitoring_active:
            await query.edit_message_text(
                "⚠️ Моніторинг вже зупинений!",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
            )
            return
            
        self.monitoring_active = False
        logger.info("⏹ Зупинка моніторингу...")
        await asyncio.sleep(2)  # Даємо час завершити поточні операції
        
        await query.edit_message_text(
            "⏹ Моніторинг зупинено",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
        )

    async def show_stats(self, query):
        """Статистика"""
        if self.stats['start_time']:
            start = datetime.fromisoformat(self.stats['start_time'])
            uptime = datetime.now() - start
            uptime_str = f"{uptime.days}д {uptime.seconds//3600}г {(uptime.seconds//60)%60}хв"
        else:
            uptime_str = "Не запущено"
            
        text = f"📊 Статистика\n\n"
        text += f"Переслано: {self.stats['total_forwarded']}\n"
        text += f"Час роботи: {uptime_str}\n"
        text += f"Каналів: {len(self.monitored_channels)}\n\n"
        
        if self.stats['by_channel']:
            text += "Топ-10:\n"
            sorted_channels = sorted(
                self.stats['by_channel'].items(),
                key=lambda x: x[1],
                reverse=True
            )[:10]
            for i, (channel, count) in enumerate(sorted_channels, 1):
                safe_channel = html.escape(channel)
                text += f"{i}. {safe_channel}: {count}\n"
                
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
        )

    async def list_channels(self, query):
        """Список каналів"""
        text = f"📋 Канали ({len(self.channel_list)})\n\n"
        
        for i, channel in enumerate(self.channel_list[:20], 1):
            status = "✅" if any(
                info['username'] == channel 
                for info in self.monitored_channels.values()
            ) else "⏸"
            text += f"{i}. {status} @{channel}\n"
            
        if len(self.channel_list) > 20:
            text += f"\n... та ще {len(self.channel_list) - 20}"
            
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
        )

    async def show_settings(self, query):
        """Налаштування"""
        target = self.target_channel.title if self.target_channel else "❌ Не налаштовано"
        
        text = f"⚙️ Налаштування\n\n"
        text += f"Цільовий канал: {target}\n"
        text += f"Каналів: {len(self.channel_list)}\n"
        text += f"Активних: {len(self.monitored_channels)}\n\n"
        text += f"Змінити: TARGET_CHANNEL_LINK у коді\n"
        text += f"або /target @channel\n"
        text += f"або /target https://t.me/+invite_link"
        
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
        )

    async def show_help(self, query):
        """Допомога"""
        text = (
            "ℹ️ Довідка\n\n"
            "Команди:\n"
            "/start - Меню\n"
            "/add @channel - Додати канал\n"
            "/remove @channel - Видалити канал\n"
            "/target @channel - Змінити цільовий канал\n"
            "/target https://t.me/+link - Приватний канал\n"
            "/stats - Детальна статистика\n\n"
            "Налаштування:\n"
            "1. Встановіть TARGET_CHANNEL_LINK у коді\n"
            "2. Додайте канали для моніторингу\n"
            "3. Запустіть моніторинг (▶️ Старт)\n"
            "4. Пости копіюються автоматично кожні 30 сек\n\n"
            "⚠️ ВАЖЛИВО:\n"
            "• Ви НЕ підписуєтесь на канали\n"
            "• Пости копіюються БЕЗ джерела\n"
            "• Ви залишаєтесь анонімним\n"
            "• Перевірка кожні 30 секунд\n\n"
            "📥 Вибір кількості повідомлень:\n"
            "• 10-500 останніх повідомлень\n"
            "• З КОЖНОГО каналу зі списку\n"
            "• Одноразова дія (не автоматично)"
        )
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="back")]])
        )

    async def add_channel_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Додати канал"""
        if update.effective_user.id != ADMIN_ID:
            return
            
        if not context.args:
            await update.message.reply_text("Використання: /add @channel")
            return
            
        channel = context.args[0].replace('@', '').strip()
        
        if channel in self.channel_list:
            await update.message.reply_text(f"⚠️ @{channel} вже є!")
            return
            
        try:
            entity = await self.user_client.get_entity(channel)
            if isinstance(entity, Channel):
                self.channel_list.append(channel)
                self.save_config()
                
                if self.monitoring_active:
                    self.monitored_channels[entity.id] = {
                        'title': entity.title,
                        'username': entity.username or channel,
                        'entity': entity
                    }
                    messages = await self.user_client.get_messages(entity, limit=1)
                    if messages:
                        self.last_message_ids[str(entity.id)] = messages[0].id
                    self.save_config()
                    
                await update.message.reply_text(f"✅ @{channel} ({entity.title}) додано!")
            else:
                await update.message.reply_text(f"❌ @{channel} не є каналом!")
        except Exception as e:
            await update.message.reply_text(f"❌ Помилка: {str(e)}")

    async def remove_channel_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Видалити канал"""
        if update.effective_user.id != ADMIN_ID:
            return
            
        if not context.args:
            await update.message.reply_text("Використання: /remove @channel")
            return
            
        channel = context.args[0].replace('@', '').strip()
        
        if channel not in self.channel_list:
            await update.message.reply_text(f"⚠️ @{channel} не знайдено!")
            return
            
        self.channel_list.remove(channel)
        self.save_config()
        
        for ch_id, info in list(self.monitored_channels.items()):
            if info['username'] == channel:
                del self.monitored_channels[ch_id]
                if str(ch_id) in self.last_message_ids:
                    del self.last_message_ids[str(ch_id)]
                break
        
        await update.message.reply_text(f"✅ @{channel} видалено!")

    async def set_target_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Встановити цільовий канал"""
        if update.effective_user.id != ADMIN_ID:
            return
            
        if not context.args:
            await update.message.reply_text(
                "Використання:\n"
                "/target @channel\n"
                "або\n"
                "/target https://t.me/+invite_link"
            )
            return
            
        target = context.args[0]
        
        try:
            entity = await self.user_client.get_entity(target)
            self.target_channel = entity
            self.target_channel_id = entity.id
            self.save_config()
            await update.message.reply_text(f"✅ Цільовий канал: {entity.title}")
        except Exception as e:
            await update.message.reply_text(f"❌ Помилка: {str(e)}")

    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Статистика"""
        if update.effective_user.id != ADMIN_ID:
            return
            
        if self.stats['start_time']:
            start = datetime.fromisoformat(self.stats['start_time'])
            uptime = datetime.now() - start
            uptime_str = f"{uptime.days}д {uptime.seconds//3600}г"
        else:
            uptime_str = "Не запущено"
            
        text = f"📊 Статистика\n\n"
        text += f"Переслано: {self.stats['total_forwarded']}\n"
        text += f"Час: {uptime_str}\n"
        text += f"Каналів: {len(self.monitored_channels)}"
        
        await update.message.reply_text(text)

    async def start_user_client(self):
        """Запуск user client"""
        self.user_client = TelegramClient('user_session', API_ID, API_HASH)
        await self.user_client.start(phone=PHONE)
        
        # Підключення до цільового каналу з константи
        if TARGET_CHANNEL_LINK and TARGET_CHANNEL_LINK != "https://t.me/+YOUR_INVITE_LINK":
            try:
                self.target_channel = await self.user_client.get_entity(TARGET_CHANNEL_LINK)
                self.target_channel_id = self.target_channel.id
                self.save_config()
                logger.info(f"✓ Цільовий канал з константи: {self.target_channel.title}")
            except Exception as e:
                logger.warning(f"⚠️ Не вдалось підключитись до TARGET_CHANNEL_LINK: {e}")
        
        # Якщо є збережений ID
        if self.target_channel_id and not self.target_channel:
            try:
                self.target_channel = await self.user_client.get_entity(self.target_channel_id)
                logger.info(f"✓ Цільовий канал відновлено: {self.target_channel.title}")
            except Exception as e:
                logger.warning(f"⚠️ Не вдалось відновити цільовий канал: {e}")

    async def run(self):
        """Запуск"""
        # Запуск user client
        await self.start_user_client()
        
        # Запуск бота
        self.bot_app = Application.builder().token(BOT_TOKEN).build()
        
        self.bot_app.add_handler(CommandHandler("start", self.start_command))
        self.bot_app.add_handler(CommandHandler("add", self.add_channel_command))
        self.bot_app.add_handler(CommandHandler("remove", self.remove_channel_command))
        self.bot_app.add_handler(CommandHandler("target", self.set_target_command))
        self.bot_app.add_handler(CommandHandler("stats", self.stats_command))
        self.bot_app.add_handler(CallbackQueryHandler(self.button_handler))
        
        logger.info("🤖 Бот запущено!")
        logger.info("💬 Напишіть боту /start")
        
        await self.bot_app.initialize()
        await self.bot_app.start()
        await self.bot_app.updater.start_polling()
        
        # Тримаємо обидва клієнти
        await asyncio.gather(
            self.user_client.run_until_disconnected(),
        )


async def main():
    monitor = ChannelMonitor()
    try:
        await monitor.run()
    except KeyboardInterrupt:
        logger.info("\n⏹ Зупинка...")
    except Exception as e:
        logger.error(f"Помилка: {e}")


if __name__ == '__main__':
    print("""
    ╔═══════════════════════════════════════════╗
    ║   Telegram Channel Monitor Bot v1.0       ║
    ║   ✅ БЕЗ підписки на канали               ║
    ║   ✅ Анонімне копіювання постів           ║
    ║   ✅ Автоматичний моніторинг (30 сек)     ║
    ╚═══════════════════════════════════════════╝
    """)
    
    if BOT_TOKEN == 'Bot:API' or ADMIN_ID == 0 or phone == "+phone":
        print("⚠️  Налаштуйте константи у коді:")
        print("1. API_ID, API_HASH - з https://my.telegram.org")
        print("2. PHONE - ваш номер телефону")
        print("3. BOT_TOKEN - створіть бота через @BotFather")
        print("4. ADMIN_ID - дізнайтесь через @userinfobot")
        print("5. TARGET_CHANNEL_LINK - посилання на ваш канал")
        print("   Приклади:")
        print("   • Публічний: https://t.me/your_channel")
        print("   • Приватний: https://t.me/+AbCdEfGhIjKlMnOp")
        print("   • або просто: @your_channel")
        exit(1)
    
    asyncio.run(main())