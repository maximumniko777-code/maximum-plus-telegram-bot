import logging
import os
import re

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
# httpx logs full Telegram API URLs, which contain the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "").strip()
ADMIN_ID = int(ADMIN_ID_RAW) if ADMIN_ID_RAW.lstrip("-").isdigit() else None
PORT = int(os.getenv("PORT", "10000"))
RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")

WEBHOOK_PATH = BOT_TOKEN.replace(":", "_")
WEBHOOK_SECRET = BOT_TOKEN.split(":", 1)[-1]

MENU = [
    ["👷 Послуги", "🔧 Сантехніка"],
    ["⚡ Електрика", "🏠 Побутова техніка"],
    ["🚚 Доставка", "🛒 Зробити замовлення"],
    ["📍 Наша адреса", "📞 Контакти"],
]
KEYBOARD = ReplyKeyboardMarkup(MENU, resize_keyboard=True)

NAME, PHONE, CATEGORY, DETAILS = range(4)
REQUEST_DETAILS, REQUEST_ADDRESS, REQUEST_PHONE, REQUEST_NAME = range(4, 8)

WELCOME = (
    "Вітаємо у MAXIMUM+! 💙💛\n"
    "Товари для дому та послуги: сантехніка, електрика й побутова техніка.\n"
    "Оберіть потрібний розділ у меню або просто напишіть, що вам потрібно."
)
ADDRESS = "📍 м. Миколаїв, вул. Кузнечна, 192 а/2"
DELIVERY = "🚚 Доставка по місту Миколаїв та Миколаївській області. Умови й терміни уточнюйте під час замовлення."

SERVICE_BUTTONS = {
    "👷 Послуги": "Послуги",
    "🔧 Сантехніка": "Сантехніка",
    "⚡ Електрика": "Електрика",
    "🏠 Побутова техніка": "Побутова техніка",
}


def detect_category(message: str) -> str:
    value = message.lower()
    if any(word in value for word in ("кран", "змішувач", "труба", "унітаз", "раковин", "сантех", "протіка", "засміч")):
        return "Сантехніка / сантехнічні роботи"
    if any(word in value for word in ("розет", "вимикач", "провод", "світл", "електрик", "ламп", "автомат")):
        return "Електрика / електромонтажні роботи"
    if any(word in value for word in ("пральн", "холодиль", "плит", "духов", "бойлер", "телевіз", "пилосос", "технік")):
        return "Побутова техніка"
    return "Послуги / консультація"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(WELCOME, reply_markup=KEYBOARD)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Натисніть кнопку меню або просто напишіть, що вам потрібно. Для скасування заявки введіть /cancel.", reply_markup=KEYBOARD)


async def menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text
    answers = {
        "🚚 Доставка": DELIVERY,
        "📍 Наша адреса": ADDRESS,
        "📞 Контакти": f"📞 Напишіть, що вам потрібно, і ми оформимо заявку.\n{ADDRESS}",
    }
    await update.message.reply_text(answers.get(text, "Напишіть своїми словами, яка допомога вам потрібна."), reply_markup=KEYBOARD)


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
    delivered = await send_to_admin(context, order_text)
    confirmation = (
        "Дякуємо! Ваше замовлення передано адміністратору. Ми зв’яжемося з вами."
        if delivered else
        "Дякуємо! Заявку отримано, але не вдалося передати її адміністратору. Будь ласка, зв’яжіться з нами ще раз."
    )
    await update.message.reply_text(confirmation, reply_markup=KEYBOARD)
    return ConversationHandler.END


async def send_to_admin(context: ContextTypes.DEFAULT_TYPE, message: str) -> bool:
    if not ADMIN_ID:
        logger.error("ADMIN_ID не налаштований; заявку не переслано")
        return False
    try:
        await context.bot.send_message(chat_id=ADMIN_ID, text=message)
        return True
    except Exception:
        logger.exception("Не вдалося надіслати заявку адміністратору")
        return False


async def request_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    text = update.message.text.strip()
    if text in SERVICE_BUTTONS:
        context.user_data["category"] = SERVICE_BUTTONS[text]
        context.user_data["details"] = ""
        await update.message.reply_text(f"Добре! Напишіть, будь ласка, що саме потрібно у напрямі «{SERVICE_BUTTONS[text]}»:", reply_markup=ReplyKeyboardRemove())
        return REQUEST_DETAILS

    context.user_data["details"] = text
    context.user_data["category"] = detect_category(text)
    await update.message.reply_text(
        f"Зрозумів ваш запит: {context.user_data['category']}.\n"
        "Напишіть адресу, де потрібно виконати роботу або доставити товар:"
    )
    return REQUEST_ADDRESS


async def request_details(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    details = update.message.text.strip()
    context.user_data["details"] = details
    context.user_data["category"] = detect_category(details)
    await update.message.reply_text("Напишіть адресу, де потрібно виконати роботу або доставити товар:")
    return REQUEST_ADDRESS


async def request_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["address"] = update.message.text.strip()
    await update.message.reply_text("Вкажіть номер телефону для зв’язку:")
    return REQUEST_PHONE


async def request_phone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["phone"] = update.message.text.strip()
    await update.message.reply_text("Як до вас звертатися? Введіть ім’я:")
    return REQUEST_NAME


async def request_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["name"] = update.message.text.strip()
    user = update.effective_user
    username = f"@{user.username}" if user and user.username else "не вказано"
    request_text = (
        "🆕 НОВА ЗАЯВКА MAXIMUM+\n"
        f"Напрям: {context.user_data.get('category')}\n"
        f"Запит клієнта: {context.user_data.get('details')}\n"
        f"Адреса: {context.user_data.get('address')}\n"
        f"Телефон: {context.user_data.get('phone')}\n"
        f"Ім’я: {context.user_data.get('name')}\n"
        f"Telegram: {username}"
    )
    delivered = await send_to_admin(context, request_text)
    confirmation = (
        "Дякуємо! Заявку передано MAXIMUM+. Ми зв’яжемося з вами найближчим часом."
        if delivered else
        "Дякуємо! Заявку заповнено, але зараз не вдалося передати її адміністратору. Будь ласка, напишіть нам пізніше."
    )
    await update.message.reply_text(confirmation, reply_markup=KEYBOARD)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text("Оформлення скасовано. Повертаємося до меню.", reply_markup=KEYBOARD)
    return ConversationHandler.END


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не заданий у змінних середовища Render")
    if not RENDER_EXTERNAL_URL:
        raise RuntimeError("RENDER_EXTERNAL_URL не заданий. Перевірте, що сервіс створено як Render Web Service.")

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
    service_buttons_pattern = r"^(?:👷 Послуги|🔧 Сантехніка|⚡ Електрика|🏠 Побутова техніка)$"
    service_handler = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex(service_buttons_pattern), request_start),
            MessageHandler(
                filters.TEXT & ~filters.COMMAND & ~filters.Regex(
                    r"^(?:👷 Послуги|🔧 Сантехніка|⚡ Електрика|🏠 Побутова техніка|🚚 Доставка|🛒 Зробити замовлення|📍 Наша адреса|📞 Контакти)$"
                ),
                request_start,
            ),
        ],
        states={
            REQUEST_DETAILS: [MessageHandler(filters.TEXT & ~filters.COMMAND, request_details)],
            REQUEST_ADDRESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, request_address)],
            REQUEST_PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, request_phone)],
            REQUEST_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, request_name)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(order_handler)
    app.add_handler(service_handler)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, menu_router))

    webhook_url = f"{RENDER_EXTERNAL_URL}/{WEBHOOK_PATH}"
    logger.info("Starting MAXIMUM+ webhook service on port %s", PORT)
    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path=WEBHOOK_PATH,
        webhook_url=webhook_url,
        secret_token=WEBHOOK_SECRET,
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
