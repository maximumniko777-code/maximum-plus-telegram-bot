import asyncio
import hmac
import json
import logging
import os
import re
import urllib.error
import urllib.request

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.error import ChatMigrated
from supabase_persistence import SupabaseHttpPersistence
from telegram.ext import (
    Application,
    CallbackQueryHandler,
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
# Never log Telegram API URLs: they contain the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

BOT_TOKEN = "".join(os.getenv("BOT_TOKEN", "").split())
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "").strip()
ADMIN_ID = int(ADMIN_ID_RAW) if ADMIN_ID_RAW.lstrip("-").isdigit() else None
MASTERS_CHAT_ID_RAW = os.getenv("MASTERS_CHAT_ID", "").strip()
MASTERS_CHAT_ID = int(MASTERS_CHAT_ID_RAW) if MASTERS_CHAT_ID_RAW.lstrip("-").isdigit() else None
CRM_API_URL = os.getenv("CRM_API_URL", "https://maximum-plus-crm.onrender.com").rstrip("/")
CRM_WEBHOOK_SECRET = os.getenv("CRM_WEBHOOK_SECRET", "").strip()
TELEGRAM_STATE_API_SECRET = os.getenv("TELEGRAM_STATE_API_SECRET", "").strip()
MASTER_JOB_LOCK = asyncio.Lock()
UPDATE_PROCESS_LOCK = asyncio.Lock()
PORT = int(os.getenv("PORT", "10000"))
RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")

WEBHOOK_PATH = "telegram-webhook"
WEBHOOK_SECRET = "".join(os.getenv("WEBHOOK_SECRET", "").split())

# One conversation handler owns the entire customer journey.
DETAILS, PRODUCT, PREFERENCES, ADDRESS, PHONE, NAME, CONFIRM = range(7)

MENU = [
    ["🏠 Побутова техніка", "🔌 Дрібна побутова техніка"],
    ["🛁 Ванна кімната"],
    ["🚿 Душові системи", "♨️ Опалення та бойлери"],
    ["🔥 Газове обладнання", "🔧 Сантехніка"],
    ["⚡ Електрика", "🧰 Насоси та фільтри"],
    ["👷 Послуги", "🚚 Доставка"],
    ["🛒 Замовити товар або послугу", "🧑‍💼 Менеджер"],
    ["📍 Наша адреса"],
]
KEYBOARD = ReplyKeyboardMarkup(
    MENU,
    resize_keyboard=True,
    one_time_keyboard=False,
    is_persistent=True,
    input_field_placeholder="Оберіть послугу з меню",
)
CONFIRM_KEYBOARD = ReplyKeyboardMarkup(
    [["✅ Підтвердити заявку", "✏️ Змінити"], ["❌ Скасувати"]],
    resize_keyboard=True,
)

WELCOME = (
    "MAXIMUM+ 💙💛 — товари та послуги для вашого дому\n\n"
    "Вітаємо! Раді допомогти вам!\n\n"
    "Оберіть потрібний напрям:\n\n"
    "🔧 Сантехніка — ремонт і заміна кранів, змішувачів, труб та іншого обладнання.\n"
    "⚡ Електрика — перевірка електрощитків, автоматів, розеток, вимикачів та електропроводки.\n"
    "🚿 Душові системи — душові стійки, тропічний душ, лійки, шланги, змішувачі та душові набори.\n"
    "🔥 Газове обладнання — газові колонки, газові котли, плити, автоматика та комплектуючі.\n"
    "♨️ Опалення та бойлери — електричні й газові бойлери, газові колонки, котли, радіатори, насоси та комплектуючі.\n"
    "🏠 Ванна кімната — гідробокси, душові кабіни, ванни, піддони, умивальники, раковини, тумби, дзеркала, шафки, унітази, біде та комплектуючі.\n"
    "🧰 Насоси та фільтри — насоси для води й опалення, фільтри, системи очищення та баки.\n"
    "🏠 Побутова техніка — холодильники, морозильні камери, пральні та сушильні машини, газові й електричні плити, духові шафи, варильні поверхні, телевізори, посудомийні машини, витяжки та мікрохвильові печі.\n"
    "🔌 Дрібна побутова техніка — електрочайники, кавоварки, кавомашини, блендери, міксери, мультиварки, м’ясорубки, тостери, праски, фени, пилососи, обігрівачі та вентилятори.\n"
    "🚚 Доставка — доставка товарів по Миколаєву та Миколаївській області.\n"
    "🛒 Замовлення — залиште заявку, і наш менеджер зв'яжеться з вами.\n\n"
    "📍 м. Миколаїв, вул. Кузнечна, 192 а/2\n\n"
    "Можете натиснути кнопку меню або просто написати, що вам потрібно."
)

MENU_BUTTONS = (
    "👷 Послуги",
    "🔧 Сантехніка",
    "⚡ Електрика",
    "🏠 Побутова техніка",
    "🔌 Дрібна побутова техніка",
    "🛁 Ванна кімната",
    "♨️ Опалення та бойлери",
    "🚿 Душові системи",
    "🔥 Газове обладнання",
    "♨️ Котли та бойлери",
    "🏠 Ванна кімната",
    "🧰 Насоси та фільтри",
    "🚚 Доставка",
    "🛒 Замовити товар або послугу",
    "📍 Наша адреса",
    "🧑‍💼 Менеджер",
)
MENU_PATTERN = r"^(?:" + "|".join(re.escape(x) for x in MENU_BUTTONS) + r")$"
TEXT_INPUT = filters.TEXT & ~filters.COMMAND & ~filters.Regex(MENU_PATTERN)


def detect_category(message: str) -> str:
    value = message.lower()
    if any(word in value for word in (
        "газов", "газова колон", "газовий кот", "колонк", "котел", "котли",
        "пальник", "димохід", "газовідвід", "газовий шланг", "газова арматур",
    )):
        return "Газове обладнання"
    if any(word in value for word in (
        "бойлер", "водонагрівач", "водонагрівач", "електрокот", "твердопалив",
        "радіатор", "батаре", "опал", "тепла підлога", "теплоакумулятор",
        "тепловий насос", "рушникосуш",
    )):
        return "Котли, бойлери та опалення"
    if any(word in value for word in (
        "душов", "тропічн", "лійк", "душ", "шланг для душу", "душова стійка",
    )):
        return "Душові системи"
    if any(word in value for word in (
        "ванн", "піддон", "гідробокс", "кабін", "умиваль", "раковин", "тумб", "дзеркал", "унітаз", "біде",
        "інсталяц", "меблі для ван",
    )):
        return "Ванна кімната"
    if any(word in value for word in (
        "насос", "фільтр", "осмос", "гідроакумулятор", "бак для води",
        "свердловин", "насосна станція",
    )):
        return "Насоси та фільтри"
    if any(word in value for word in (
        "кран", "змішувач", "труб", "сантех", "протіка", "засміч",
        "сифон", "фітинг", "арматур", "вентиль", "клапан", "лічильник води",
    )):
        return "Сантехніка"
    if any(word in value for word in (
        "розет", "вимикач", "провод", "світл", "електрик", "ламп",
        "автомат", "щитк", "щит", "електрощит", "кабель",
    )):
        return "Електрика"
    if any(word in value for word in (
        "електрочайник", "чайник", "кавовар", "кавомашин", "блендер", "міксер", "мультиварк", "м’ясоруб", "мясоруб", "тостер", "бутербродниц", "прас", "парогенератор", "фен", "обігрівач", "вентилятор",
    )):
        return "Дрібна побутова техніка"
    if any(word in value for word in (
        "пральн", "сушильн", "сушар", "холодиль", "морозиль", "плит", "духов", "варильн", "телевіз",
        "пилосос", "побутов", "посудомийн", "мікрохвильов", "витяжк",
    )):
        return "Побутова техніка"
    if any(word in value for word in ("достав", "привез")):
        return "Доставка"
    return "Послуги / консультація"


def category_from_button(text: str) -> str:
    mapping = {
        "👷 Послуги": "Послуги",
        "🔧 Сантехніка": "Сантехніка",
        "⚡ Електрика": "Електрика",
        "🏠 Побутова техніка": "Побутова техніка",
        "🔌 Дрібна побутова техніка": "Дрібна побутова техніка",
        "🛁 Ванна кімната": "Ванна кімната",
        "♨️ Опалення та бойлери": "Котли, бойлери та опалення",
        "🚿 Душові системи": "Душові системи",
        "🔥 Газове обладнання": "Газове обладнання",
        "♨️ Котли та бойлери": "Котли, бойлери та опалення",
        "🏠 Ванна кімната": "Ванна кімната",
        "🧰 Насоси та фільтри": "Насоси та фільтри",
        "🚚 Доставка": "Доставка",
        "🛒 Замовити товар або послугу": "Замовлення товару або послуги",
        "🧑‍💼 Менеджер": "Консультація менеджера",
    }
    return mapping.get(text, "Послуги / консультація")


def clear_request_state(context: ContextTypes.DEFAULT_TYPE, keep_campaign: bool = True) -> None:
    campaign_code = context.user_data.get("campaign_code") if keep_campaign else None
    context.user_data.clear()
    if campaign_code:
        context.user_data["campaign_code"] = campaign_code


async def menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Always restore the persistent service menu on demand."""
    clear_request_state(context)
    message = update.effective_message
    if message is None:
        return
    logger.info("Menu requested by Telegram user_id=%s", update.effective_user.id if update.effective_user else "unknown")
    await message.reply_text(WELCOME, reply_markup=KEYBOARD)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    clear_request_state(context, keep_campaign=False)
    payload = context.args[0].lower() if context.args else ""
    start_routes = {
        "plumbing": (
            "Сантехніка",
            "Що саме потрібно підібрати: змішувач, кран, труби, насос, фільтр чи інше обладнання?",
        ),
        "electric": (
            "Електрика",
            "Що вас цікавить: освітлення, розетки, вимикачі, кабель, автоматика чи електромонтажні роботи?",
        ),
        "appliances": (
            "Побутова техніка",
            "Яка техніка потрібна: пральна машина, холодильник, плита, посудомийна машина чи інше?",
        ),
        "small_appliances": (
            "Дрібна побутова техніка",
            "Що шукаєте: електрочайник; кавоварку чи кавомашину; блендер або міксер; мультиварку; м’ясорубку; тостер; праску або парогенератор; фен; пилосос; обігрівач чи вентилятор?",
        ),
    }
    if payload and payload not in start_routes and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", payload):
        context.user_data["campaign_code"] = payload
    if payload in start_routes:
        category, prompt = start_routes[payload]
        context.user_data["category"] = category
        await update.message.reply_text(
            f"Ви обрали напрям «{category}».\n\n{prompt}",
            reply_markup=KEYBOARD,
        )
        return DETAILS
    await update.message.reply_text(WELCOME, reply_markup=KEYBOARD)
    return ConversationHandler.END


async def begin_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    clear_request_state(context)
    text = update.message.text.strip()
    context.user_data["category"] = category_from_button(text)
    context.user_data["manager_requested"] = text == "🧑‍💼 Менеджер"

    if text == "👷 Послуги":
        prompt = "Яка саме допомога вам потрібна? Опишіть проблему або роботу."
    elif text == "🧑‍💼 Менеджер":
        prompt = "Залюбки передамо ваше звернення менеджеру. Напишіть, будь ласка, що вас цікавить."
    elif text == "🛒 Замовити товар або послугу":
        prompt = "Напишіть, який товар або яка послуга вам потрібні. Якщо не знаєте назви товару — опишіть, для чого він потрібен."
    elif text == "🚿 Душові системи":
        prompt = "Що саме шукаєте: душову стійку, тропічний душ, змішувач, лійку, шланг, душову кабіну, гідробокс чи повний душовий комплект?"
    elif text == "🔥 Газове обладнання":
        prompt = "Яке газове обладнання цікавить: газова колонка, газовий котел, газова плита, газова духова шафа, автоматика чи комплектуючі?"
    elif text in ("♨️ Котли та бойлери", "♨️ Опалення та бойлери"):
        prompt = "Що потрібно: електричний або газовий бойлер, газова колонка, газовий чи твердопаливний котел, радіатор, насос або комплектуючі?"
    elif text == "🏠 Побутова техніка":
        prompt = "Оберіть техніку або напишіть свою: холодильник чи морозильна камера; пральна або сушильна машина; газова чи електрична плита; духова шафа; варильна поверхня; телевізор; посудомийна машина; витяжка; мікрохвильова піч."
    elif text == "🔌 Дрібна побутова техніка":
        prompt = "Що шукаєте: електрочайник; кавоварку чи кавомашину; блендер або міксер; мультиварку; м’ясорубку; тостер; праску або парогенератор; фен; пилосос; обігрівач чи вентилятор? Напишіть назву, бренд або модель."
    elif text == "🛁 Ванна кімната":
        prompt = "Що потрібно для ванної: гідробокс; душова кабіна або піддон; ванна; умивальник чи раковина; тумба під умивальник; дзеркало або шафка; унітаз, біде чи інсталяція; змішувачі та комплектуючі?"
    elif text == "🧰 Насоси та фільтри":
        prompt = "Що шукаєте: насос для води або опалення, насосну станцію, фільтр, систему зворотного осмосу чи бак?"
    elif text == "🚚 Доставка":
        prompt = "Що потрібно доставити? Напишіть назву товару або коротко опишіть замовлення."
    else:
        prompt = f"Добре! Напишіть, будь ласка, що саме вам потрібно у напрямі «{context.user_data['category']}»."

    await update.message.reply_text(prompt, reply_markup=KEYBOARD)
    return DETAILS


async def begin_from_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    clear_request_state(context)
    details = update.message.text.strip()
    context.user_data["details"] = details
    context.user_data["category"] = "Інший запит — на розгляд менеджера"
    await update.message.reply_text(
        f"Зрозумів ваш запит: {context.user_data['category']}.\n"
        "Уточнімо деталі, щоб підібрати правильний товар або послугу.",
        reply_markup=KEYBOARD,
    )
    await update.message.reply_text(
        "Якщо знаєте назву товару, бренд або модель — напишіть їх. Підійде будь-який товар, навіть якщо його немає в меню. "
        "Якщо товар не потрібен, напишіть «Не потрібен». Менеджер перевірить можливість замовлення.",
    )
    return PRODUCT


async def get_details(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message.text.strip() in MENU_BUTTONS:
        return await menu_action(update, context)
    details = update.message.text.strip()
    context.user_data["details"] = details
    # Keep the customer's wording intact; the manager classifies unusual or mixed requests.
    if context.user_data.get("category") == "Газове обладнання":
        await update.message.reply_text(
            "Важливо: підключення, ремонт і заміну газового обладнання має виконувати кваліфікований фахівець."
        )
    await update.message.reply_text(
        "Якщо знаєте назву товару, бренд або модель — напишіть їх. Можна вказати будь-який товар, навіть якщо його немає в меню.\n"
        "Якщо товар не потрібен, напишіть «Не потрібен». Менеджер перевірить можливість замовлення.",
    )
    return PRODUCT


async def get_product(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message.text.strip() in MENU_BUTTONS:
        return await menu_action(update, context)
    product = update.message.text.strip()
    context.user_data["product"] = "" if product.lower() in (
        "не потрібен", "ні", "немає", "не треба", "без товару"
    ) else product
    # Reclassify the request from the actual product name, not only the menu button.
    combined_request = " ".join([
        context.user_data.get("details", ""),
        context.user_data.get("product", ""),
    ])
    detected_category = detect_category(combined_request)
    if detected_category in {
        "Побутова техніка", "Дрібна побутова техніка", "Газове обладнання",
        "Котли, бойлери та опалення", "Душові системи", "Ванна кімната",
        "Насоси та фільтри", "Сантехніка", "Електрика", "Доставка",
    }:
        context.user_data["category"] = detected_category
    await update.message.reply_text(
        "Щоб підібрати найкраще рішення, напишіть ваші побажання: бажаний рівень якості (бюджетний, оптимальний або преміум), "
        "орієнтовний бюджет і коли потрібно виконати роботу чи отримати товар. "
        "Якщо поки не визначилися — напишіть «Порадьте варіанти»."
    )
    return PREFERENCES


async def get_preferences(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message.text.strip() in MENU_BUTTONS:
        return await menu_action(update, context)
    context.user_data["preferences"] = update.message.text.strip()
    await update.message.reply_text(
        "Дякуємо! Тепер вкажіть адресу, де потрібно виконати роботу або доставити товар. "
        "Якщо адреса поки невідома, напишіть «Уточню пізніше»."
    )
    return ADDRESS


async def get_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message.text.strip() in MENU_BUTTONS:
        return await menu_action(update, context)
    context.user_data["address"] = update.message.text.strip()
    await update.message.reply_text("Вкажіть контактний номер телефону для зв'язку:")
    return PHONE


async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message.text.strip() in MENU_BUTTONS:
        return await menu_action(update, context)
    phone = update.message.text.strip()
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 9 or len(digits) > 15:
        await update.message.reply_text(
            "Будь ласка, перевірте номер телефону та введіть його ще раз у міжнародному або місцевому форматі."
        )
        return PHONE
    context.user_data["phone"] = phone
    await update.message.reply_text("Як до вас звертатися? Введіть, будь ласка, ім'я:")
    return NAME


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message.text.strip() in MENU_BUTTONS:
        return await menu_action(update, context)
    name = update.message.text.strip()
    if len(name) < 2:
        await update.message.reply_text("Будь ласка, введіть ім'я повністю.")
        return NAME
    context.user_data["name"] = name
    summary = (
        "Перевірте, будь ласка, вашу заявку:\n\n"
        f"Напрям: {context.user_data.get('category', 'Не визначено')}\n"
        f"Що потрібно: {context.user_data.get('details', 'Не вказано')}\n"
        f"Товар / матеріали / обладнання: {context.user_data.get('product') or 'Не потрібен / не вказано'}\n"
        f"Побажання щодо якості, бюджету та строків: {context.user_data.get('preferences', 'Не вказано')}\n"
        f"Адреса: {context.user_data.get('address')}\n"
        f"Телефон: {context.user_data.get('phone')}\n"
        f"Ім'я: {context.user_data.get('name')}\n\n"
        "Менеджер розгляне будь-який товар або послугу та окремо підтвердить можливість замовлення, ціну й наявність.\n"
        "Надіслати заявку?"
    )
    await update.message.reply_text(summary, reply_markup=CONFIRM_KEYBOARD)
    return CONFIRM


async def send_to_crm(user_data: dict, user, telegram_update_id: int) -> bool:
    """Register a confirmed Telegram request in MAXIMUM+ CRM."""
    if not CRM_WEBHOOK_SECRET:
        logger.error("CRM_WEBHOOK_SECRET не налаштований; заявку не синхронізовано з CRM")
        return False
    payload = {
        "full_name": user_data.get("name") or "Клієнт Telegram",
        "phone": user_data.get("phone") or "",
        "city": "Миколаїв",
        "address": user_data.get("address"),
        "category": user_data.get("category") or "Не визначено",
        "details": user_data.get("details") or "Не вказано",
        "product": user_data.get("product"),
        "preferences": user_data.get("preferences"),
        "telegram_username": f"@{user.username}" if user and user.username else None,
        "telegram_user_id": str(user.id) if user else None,
        "telegram_update_id": int(telegram_update_id),
        "campaign_code": user_data.get("campaign_code"),
    }
    request = urllib.request.Request(
        f"{CRM_API_URL}/api/public/telegram-order",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-CRM-Webhook-Secret": CRM_WEBHOOK_SECRET,
        },
        method="POST",
    )

    def send():
        # Allow the free CRM service time to wake after inactivity.
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        result = await asyncio.to_thread(send)
        logger.info("Telegram-заявку збережено в CRM, номер #%s", result.get("order_number"))
        return bool(result.get("ok"))
    except urllib.error.HTTPError as exc:
        logger.error("CRM відхилила Telegram-заявку: HTTP %s", exc.code)
        return False
    except Exception:
        logger.exception("Не вдалося передати Telegram-заявку до CRM")
        return False


async def confirm_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    username = f"@{user.username}" if user and user.username else "не вказано"
    user_id = user.id if user else "невідомо"
    request_text = (
        "🆕 НОВА ЗАЯВКА MAXIMUM+\n\n"
        f"Напрям: {context.user_data.get('category', 'Не визначено')}\n"
        f"Запит клієнта: {context.user_data.get('details', 'Не вказано')}\n"
        f"Товар / матеріали / обладнання: {context.user_data.get('product') or 'Не потрібен / не вказано'}\n"
        f"Побажання щодо якості, бюджету та строків: {context.user_data.get('preferences', 'Не вказано')}\n"
        f"Адреса: {context.user_data.get('address', 'Не вказано')}\n"
        f"Телефон: {context.user_data.get('phone', 'Не вказано')}\n"
        f"Ім'я: {context.user_data.get('name', 'Не вказано')}\n"
        f"Менеджер: {'потрібен' if context.user_data.get('manager_requested') else 'за стандартним процесом'}\n"
        f"Telegram: {username}\n"
        f"Telegram ID: {user_id}"
    )
    crm_saved = await send_to_crm(context.user_data, user, update.update_id)
    delivered = await send_to_admin(context, request_text)
    work_words = (
        "ремонт", "монтаж", "встанов", "підключ", "замін", "полагод",
        "прочист", "усун", "налагод", "обслугов", "демонтаж", "майстер",
        "протіка", "не працює", "зламав", "зламал", "заміна",
    )
    is_work_request = (
        context.user_data.get("category") == "Послуги"
        or any(word in context.user_data.get("details", "").lower() for word in work_words)
    )
    sent_to_masters = await send_to_masters(context, request_text) if is_work_request else True
    if delivered and not crm_saved:
        await send_to_admin(
            context,
            "⚠️ УВАГА: Telegram прийняв заявку, але CRM не підтвердила її реєстрацію. "
            "Перевірте інтеграцію CRM_WEBHOOK_SECRET та журнали сервісів."
        )
    if delivered and not sent_to_masters:
        await send_to_admin(
            context,
            "⚠️ УВАГА: заявку прийнято адміністратором, але не вдалося опублікувати її в групі майстрів. "
            "Перевірте MASTERS_CHAT_ID та права бота в групі майстрів."
        )
    if crm_saved and delivered:
        reply = (
            "✅ Дякуємо! Вашу заявку передано менеджеру та зареєстровано в CRM MAXIMUM+. "
            "Менеджер уточнить ціну, наявність товару й деталі та зв'яжеться з вами."
        )
    elif crm_saved:
        reply = (
            "✅ Вашу заявку зареєстровано в CRM MAXIMUM+. "
            "Сповіщення адміністратору не підтверджено, але менеджер зможе побачити заявку в CRM."
        )
    elif delivered:
        reply = (
            "✅ Вашу заявку передано менеджеру MAXIMUM+ у Telegram. "
            "Зараз є затримка із записом у CRM; менеджера повідомлено про це."
        )
    else:
        reply = (
            "На жаль, зараз не вдалося передати заявку автоматично. "
            "Будь ласка, спробуйте пізніше або напишіть нам ще раз."
        )
    await update.message.reply_text(reply, reply_markup=KEYBOARD)
    context.user_data.clear()
    return ConversationHandler.END


async def edit_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(
        "Добре, давайте виправимо заявку. Напишіть, будь ласка, що саме потрібно:",
        reply_markup=KEYBOARD,
    )
    context.user_data.pop("details", None)
    context.user_data.pop("product", None)
    context.user_data.pop("preferences", None)
    context.user_data.pop("address", None)
    context.user_data.pop("phone", None)
    context.user_data.pop("name", None)
    return DETAILS


async def send_to_admin(context: ContextTypes.DEFAULT_TYPE, message: str) -> bool:
    global ADMIN_ID
    if not ADMIN_ID:
        logger.error("ADMIN_ID не налаштований; заявку не переслано")
        return False
    try:
        await context.bot.send_message(chat_id=ADMIN_ID, text=message)
        return True
    except ChatMigrated as exc:
        # Telegram upgrades groups to supergroups and supplies the replacement ID.
        ADMIN_ID = exc.new_chat_id
        logger.warning("ADMIN_ID автоматично оновлено після міграції групи: %s", ADMIN_ID)
        try:
            await context.bot.send_message(chat_id=ADMIN_ID, text=message)
            return True
        except Exception:
            logger.exception("Не вдалося надіслати заявку до нової групи адміністратора")
            return False
    except Exception:
        logger.exception("Не вдалося надіслати заявку адміністратору")
        return False


async def send_to_masters(context: ContextTypes.DEFAULT_TYPE, message: str) -> bool:
    """Publish a new work request to the masters group with a one-person claim button."""
    global MASTERS_CHAT_ID
    if not MASTERS_CHAT_ID:
        logger.error("MASTERS_CHAT_ID не налаштований; заявку не опубліковано для майстрів")
        return False
    master_message = (
        "🛠 НОВЕ ЗАВДАННЯ ДЛЯ МАЙСТРІВ MAXIMUM+\n\n"
        + message
        + "\n\nСтатус: 🟢 Вільне замовлення"
    )
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🙋 Взяти замовлення", callback_data="job:take")]
    ])
    try:
        await context.bot.send_message(
            chat_id=MASTERS_CHAT_ID,
            text=master_message,
            reply_markup=keyboard,
        )
        return True
    except ChatMigrated as exc:
        MASTERS_CHAT_ID = exc.new_chat_id
        logger.warning("MASTERS_CHAT_ID автоматично оновлено після міграції групи: %s", MASTERS_CHAT_ID)
        try:
            await context.bot.send_message(
                chat_id=MASTERS_CHAT_ID,
                text=master_message,
                reply_markup=keyboard,
            )
            return True
        except Exception:
            logger.exception("Не вдалося опублікувати заявку в новій групі майстрів")
            return False
    except Exception:
        logger.exception("Не вдалося опублікувати заявку в групі майстрів")
        return False


async def master_job_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Let one master claim a job, then update its status from the same group message."""
    query = update.callback_query
    if not query:
        return
    if not query.message or not MASTERS_CHAT_ID or query.message.chat.id != MASTERS_CHAT_ID:
        await query.answer("Ця кнопка працює лише в групі майстрів.", show_alert=True)
        return

    user = query.from_user
    async with MASTER_JOB_LOCK:
        current = query.message.text or ""
        if query.data == "job:take":
            if "Статус: 🟢 Вільне замовлення" not in current:
                await query.answer("Це замовлення вже забрав інший майстер.", show_alert=True)
                return
            updated = current.replace(
                "Статус: 🟢 Вільне замовлення",
                "Статус: 🟡 Закріплено за майстром",
            )
            updated += f"\nМайстер: {user.full_name}\nМайстер ID: {user.id}"
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔧 Почати роботу", callback_data="job:progress")]
            ])
            await query.message.edit_text(updated, reply_markup=keyboard)
            await query.answer("Замовлення закріплено за вами!")
            return

        match = re.search(r"Майстер ID: (\d+)", current)
        if not match or int(match.group(1)) != user.id:
            await query.answer("Змінювати статус може лише майстер, який забрав це замовлення.", show_alert=True)
            return

        if query.data == "job:progress":
            if "Статус: 🟡 Закріплено за майстром" not in current:
                await query.answer("Це замовлення вже змінило статус.", show_alert=True)
                return
            updated = current.replace(
                "Статус: 🟡 Закріплено за майстром",
                "Статус: 🔵 В роботі",
            )
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Завершити роботу", callback_data="job:done")]
            ])
            await query.message.edit_text(updated, reply_markup=keyboard)
            await query.answer("Статус змінено: робота в процесі.")
            return

        if query.data == "job:done":
            if "Статус: 🔵 В роботі" not in current:
                await query.answer("Спочатку позначте замовлення як «В роботі».", show_alert=True)
                return
            updated = current.replace(
                "Статус: 🔵 В роботі",
                "Статус: ✅ Виконано",
            )
            await query.message.edit_text(updated, reply_markup=None)
            await query.answer("Дякуємо! Замовлення позначено як виконане.")
            return

        await query.answer("Невідома дія.", show_alert=True)


async def manager_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    clear_request_state(context)
    context.user_data["category"] = "Консультація менеджера"
    context.user_data["manager_requested"] = True
    await update.message.reply_text(
        "Звичайно! Напишіть, будь ласка, з яким питанням вам потрібна допомога менеджера.",
        reply_markup=KEYBOARD,
    )
    return DETAILS


async def menu_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if text == "📍 Наша адреса":
        await update.message.reply_text(
            "📍 Наша адреса: м. Миколаїв, вул. Кузнечна, 192 а/2.",
            reply_markup=KEYBOARD,
        )
        return ConversationHandler.END
    if text == "🧑‍💼 Менеджер":
        return await manager_request(update, context)
    return await begin_request(update, context)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    clear_request_state(context, keep_campaign=False)
    await update.message.reply_text(
        "Оформлення скасовано. Якщо знадобиться допомога, ми завжди раді вам!",
        reply_markup=KEYBOARD,
    )
    return ConversationHandler.END


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Some updates have no message; group chats may also reject reply keyboards.
    message = update.effective_message
    if message is None:
        return
    await message.reply_text(
        "Оберіть напрям у меню або напишіть своїми словами, що вам потрібно. "
        "Для скасування заявки введіть /cancel."
    )



async def test_alert(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send a harmless test notice only when invoked inside the configured admin group."""
    if not update.effective_chat or not ADMIN_ID or update.effective_chat.id != ADMIN_ID:
        if update.effective_message:
            await update.effective_message.reply_text("Цю команду можна запускати лише в налаштованій групі адміністраторів.")
        return
    await context.bot.send_message(
        chat_id=ADMIN_ID,
        text="🧪 ТЕСТ MAXIMUM+\n\nЗв'язок бота з групою працює. Це тестове повідомлення, не замовлення і не помилка.",
    )


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log unexpected bot errors and notify the configured admin chat."""
    error = context.error
    logger.error(
        "Unhandled Telegram bot error",
        exc_info=(type(error), error, error.__traceback__) if error else None,
    )
    update_type = type(update).__name__ if update is not None else "невідомо"
    user = getattr(update, "effective_user", None)
    user_label = f"ID {user.id}" if user else "невідомий користувач"
    notice = (
        "⚠️ ПОМИЛКА MAXIMUM+\n"
        f"Тип оновлення: {update_type}\n"
        f"Користувач: {user_label}\n"
        f"Помилка: {type(error).__name__ if error else 'невідома'}\n"
        "Перевірте журнали Render для повної технічної інформації."
    )
    await send_to_admin(context, notice)

def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не заданий у змінних середовища Render")
    if not WEBHOOK_SECRET or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", WEBHOOK_SECRET):
        raise RuntimeError("WEBHOOK_SECRET не заданий або має неприпустимий формат у Render")
    if not RENDER_EXTERNAL_URL:
        raise RuntimeError("RENDER_EXTERNAL_URL не заданий. Перевірте налаштування Render Web Service.")
    if not TELEGRAM_STATE_API_SECRET:
        raise RuntimeError("TELEGRAM_STATE_API_SECRET не заданий у Render для захищеного збереження діалогів.")

    persistence = SupabaseHttpPersistence(CRM_API_URL, TELEGRAM_STATE_API_SECRET, update_interval=2)
    app = Application.builder().token(BOT_TOKEN).persistence(persistence).build()

    conversation = ConversationHandler(
        name="maximum_plus_customer_flow",
        persistent=True,
        entry_points=[
            CommandHandler("start", start),
            MessageHandler(filters.Regex(MENU_PATTERN), menu_action),
            MessageHandler(TEXT_INPUT, begin_from_text),
        ],
        states={
            DETAILS: [
                MessageHandler(TEXT_INPUT, get_details),
            ],
            PRODUCT: [
                MessageHandler(TEXT_INPUT, get_product),
            ],
            PREFERENCES: [
                MessageHandler(TEXT_INPUT, get_preferences),
            ],
            ADDRESS: [
                MessageHandler(TEXT_INPUT, get_address),
            ],
            PHONE: [
                MessageHandler(TEXT_INPUT, get_phone),
            ],
            NAME: [
                MessageHandler(TEXT_INPUT, get_name),
            ],
            CONFIRM: [
                MessageHandler(filters.Regex(r"^✅ Підтвердити заявку$"), confirm_request),
                MessageHandler(filters.Regex(r"^✏️ Змінити$"), edit_request),
            ],
        },
        fallbacks=[
            CommandHandler("start", start),
            CommandHandler("cancel", cancel),
            MessageHandler(filters.Regex(MENU_PATTERN), menu_action),
            MessageHandler(filters.Regex(r"^❌ Скасувати$"), cancel),
        ],
        # Do not restart an active customer conversation on every free-text reply.
        # Re-entry is reserved for /start and explicit menu/fallback actions.
        allow_reentry=False,
        per_chat=True,
        per_user=True,
    )

    app.add_handler(CommandHandler("menu", menu_command))
    app.add_handler(conversation)
    app.add_error_handler(error_handler)
    app.add_handler(CommandHandler("testalert", test_alert))
    app.add_handler(CallbackQueryHandler(master_job_action, pattern=r"^job:(take|progress|done)$"))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, help_command))

    webhook_url = f"{RENDER_EXTERNAL_URL}/{WEBHOOK_PATH}"

    bot_username = "unknown"

    async def telegram_webhook(request: Request) -> Response:
        supplied_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(supplied_secret, WEBHOOK_SECRET):
            logger.warning("Rejected Telegram webhook request: invalid secret header")
            return PlainTextResponse("Forbidden", status_code=403)
        try:
            payload = await request.json()
            telegram_update = Update.de_json(data=payload, bot=app.bot)
        except Exception:
            logger.exception("Could not parse incoming Telegram webhook update")
            return PlainTextResponse("Bad Request", status_code=400)
        logger.info("Received Telegram update id=%s", telegram_update.update_id)
        try:
            # Process webhook updates directly and serially. This guarantees that
            # Telegram commands reach their handlers before the webhook is acknowledged.
            async with UPDATE_PROCESS_LOCK:
                await app.process_update(telegram_update)
                # Persist the latest user_data and conversation state before acknowledging Telegram.
                await app.update_persistence()
            logger.info("Processed Telegram update id=%s", telegram_update.update_id)
            return PlainTextResponse("OK", status_code=200)
        except Exception:
            logger.exception("Failed to process Telegram update id=%s", telegram_update.update_id)
            return PlainTextResponse("Internal Server Error", status_code=500)

    async def health(_: Request) -> PlainTextResponse:
        return PlainTextResponse(
            f"MAXIMUM+ Telegram bot is running (@{bot_username})",
            status_code=200,
        )

    web_app = Starlette(routes=[
        Route("/", health, methods=["GET", "HEAD"]),
        Route("/health", health, methods=["GET", "HEAD"]),
        Route(f"/{WEBHOOK_PATH}", telegram_webhook, methods=["POST"]),
    ])
    server = uvicorn.Server(uvicorn.Config(
        app=web_app,
        host="0.0.0.0",
        port=PORT,
        log_level="info",
        proxy_headers=True,
        forwarded_allow_ips="*",
    ))

    logger.info("Starting MAXIMUM+ webhook service on port %s", PORT)
    async def run_server() -> None:
        nonlocal bot_username
        async with app:
            await app.start()
            bot_identity = await app.bot.get_me()
            bot_username = bot_identity.username or "unknown"
            logger.info(
                "Telegram authentication successful: @%s (bot_id=%s)",
                bot_username,
                bot_identity.id,
            )
            webhook_registered = await app.bot.set_webhook(
                url=webhook_url,
                allowed_updates=Update.ALL_TYPES,
                # Keep Telegram updates queued during Render cold starts/restarts.
                # Telegram retries webhook delivery; never discard pending customer messages.
                drop_pending_updates=False,
                secret_token=WEBHOOK_SECRET,
            )
            webhook_info = await app.bot.get_webhook_info()
            logger.info(
                "Telegram webhook registration=%s; url_configured=%s; "
                "pending_updates=%s; last_error=%s",
                webhook_registered,
                bool(webhook_info.url),
                webhook_info.pending_update_count,
                webhook_info.last_error_message or "none",
            )
            await server.serve()
            await app.stop()

    asyncio.run(run_server())


if __name__ == "__main__":
    main()