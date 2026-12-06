import logging
import os

from telegram import ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "").strip()
ADMIN_ID = int(ADMIN_ID_RAW) if ADMIN_ID_RAW.isdigit() else None

MENU = [
    ["👷 Послуги", "🔧 Сантехніка"],
    ["⚡ Електрика", "🏠 Побутова техніка"],
    ["🚚 Доставка", "🛒 Зробити замовлення"],
    ["📍 Наша адреса", "📞 Контакти"],
]
KEYBOARD = ReplyKeyboardMarkup(MENU, resize_keyboard=True)

NAME, PHONE, CATEGORY, DETAILS = range(4)

WELCOME = (
    "Вітаємо у MAXIMUM+! 💙💛\n"
    "Товари для дому та послуги: сантехніка, електрика й побутова техніка.\n"
    "Оберіть потрібний розділ у меню."
)
ADDRESS = "📍 м. Миколаїв, вул. Кузнечна, 192 а/2"
DELIVERY = "🚚 Доставка по місту Миколаїв та Миколаївській області. Умови й терміни уточнюйте під час замовлення."


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(WELCOME, reply_markup=KEYBOARD)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Натисніть кнопку меню або команду /start.", reply_markup=KEYBOARD)


async def menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text
    answers = {
        "👷 Послуги": "Допомагаємо з товарами та послугами у напрямах сантехніки, електрики й побутової техніки. Напишіть, що саме потрібно.",
        "🔧 Сантехніка": "🔧 Сантехніка: підбір товарів та консультація. Щоб уточнити наявність, оформіть замовлення.",
        "⚡ Електрика": "⚡ Електрика: підбір електротоварів та консультація. Опишіть потрібний товар у замовленні.",
        "🏠 Побутова техніка": "🏠 Побутова техніка: допоможемо підібрати потрібний товар. Наявність уточнюється під час замовлення.",
        "🚚 Доставка": DELIVERY,
        "📍 Наша адреса": ADDRESS,
        "📞 Контакти": f"📞 Напишіть нам через «🛒 Зробити замовлення» — ми отримаємо ваш запит.\n{ADDRESS}",
    }
    await update.message.reply_text(answers.get(text, "Оберіть розділ у меню."), reply_markup=KEYBOARD)


async def order_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text("Як до вас звертатися? Введіть ім’я:", reply_markup=ReplyKeyboardRemove())
    return NAME


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["name"] = update.message.text.strip()
    await update.message.reply_text("Вкажіть номер телефону для зв’язку:")
    return PHONE


async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["phone"] = update.message.text.strip()
    await update.message.reply_text("Що вас цікавить? Напишіть: сантехніка, електрика, побутова техніка або послуга.")
    return CATEGORY


async def get_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["category"] = update.message.text.strip()
    await update.message.reply_text("Опишіть товар або послугу, кількість та інші побажання:")
    return DETAILS


async def get_details(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["details"] = update.message.text.strip()
    user = update.effective_user
    username = f"@{user.username}" if user and user.username else "не вказано"
    order_text = (
        "🆕 НОВЕ ЗАМОВЛЕННЯ MAXIMUM+\n"
        f"Ім’я: {context.user_data.get('name')}\n"
        f"Телефон: {context.user_data.get('phone')}\n"
        f"Напрям: {context.user_data.get('category')}\n"
        f"Деталі: {context.user_data.get('details')}\n"
        f"Telegram: {username}"
    )
    if ADMIN_ID:
        try:
            await context.bot.send_message(chat_id=ADMIN_ID, text=order_text)
            confirmation = "Дякуємо! Ваше замовлення передано адміністратору. Ми зв’яжемося з вами."
        except Exception:
            logger.exception("Не вдалося надіслати замовлення адміністратору")
            confirmation = "Дякуємо! Заявку записано в чаті, але повідомлення адміністратору не доставлено. Спробуйте пізніше."
    else:
        logger.warning("ADMIN_ID не налаштований; замовлення не переслано адміністратору")
        confirmation = "Дякуємо! Заявку прийнято в боті. Для передачі адміністратору ще потрібно налаштувати ADMIN_ID."
    await update.message.reply_text(confirmation, reply_markup=KEYBOARD)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text("Оформлення скасовано. Повертаємося до меню.", reply_markup=KEYBOARD)
    return ConversationHandler.END


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не заданий у змінних середовища Render")
    app = Application.builder().token(BOT_TOKEN).build()
    order_handler = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^🛒 Зробити замовлення$"), order_start)],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)],
            CATEGORY: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_category)],
            DETAILS: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_details)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(order_handler)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, menu_router))
    logger.info("MAXIMUM+ bot is starting")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
