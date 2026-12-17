import asyncio
import json
import logging
import os
import re
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
GROUP_CONFIG = Path(__file__).with_name("group_config.json")


def load_group_id() -> int | None:
    try:
        value = json.loads(GROUP_CONFIG.read_text(encoding="utf-8"))
        chat_id = value.get("chat_id")
        return int(chat_id) if chat_id is not None else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def save_group_id(chat_id: int | None) -> None:
    if chat_id is None:
        GROUP_CONFIG.unlink(missing_ok=True)
    else:
        GROUP_CONFIG.write_text(json.dumps({"chat_id": chat_id}), encoding="utf-8")


TARGET_GROUP_ID = load_group_id()

if not BOT_TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN. Заполните файл .env по образцу .env.example.")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

dp = Dispatcher()


class Booking(StatesGroup):
    name = State()
    car = State()
    phone = State()


main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Записаться на услугу")],
        [KeyboardButton(text="Прайс-лист"), KeyboardButton(text="Наши контакты")],
    ],
    resize_keyboard=True,
)


@dp.message(CommandStart())
async def start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Здравствуйте! Добро пожаловать в студию детейлинга Crystal Auto ✨\n\n"
        "Поможем вернуть автомобилю безупречный вид. Выберите, что вас интересует:",
        reply_markup=main_keyboard,
    )


@dp.message(Command("cancel"))
async def cancel_booking(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Запись отменена. Если понадобится помощь — выберите действие в меню.", reply_markup=main_keyboard)


async def is_group_admin(message: Message, bot: Bot) -> bool:
    user = message.from_user
    if message.chat.type not in ("group", "supergroup") or user is None:
        return False
    try:
        member = await bot.get_chat_member(message.chat.id, user.id)
        return member.status in ("administrator", "creator")
    except Exception:
        logger.exception("Could not check group administrator status")
        return False


@dp.message(Command("setgroup"))
async def set_group(message: Message, bot: Bot) -> None:
    global TARGET_GROUP_ID
    if message.chat.type not in ("group", "supergroup"):
        await message.answer("Добавьте бота в закрытую группу, затем отправьте там /setgroup от имени администратора.")
        return
    if not await is_group_admin(message, bot):
        await message.answer("Настроить группу может только её администратор.")
        return
    TARGET_GROUP_ID = message.chat.id
    save_group_id(TARGET_GROUP_ID)
    await message.answer("✅ Группа подключена. Новые заявки будут приходить сюда.")
    logger.info("Booking destination configured (chat_id=%s)", TARGET_GROUP_ID)


@dp.message(Command("groupstatus"))
async def group_status(message: Message, bot: Bot) -> None:
    if not await is_group_admin(message, bot):
        await message.answer("Статус может проверить только администратор группы.")
        return
    if TARGET_GROUP_ID == message.chat.id:
        await message.answer("✅ Эта группа получает заявки.")
    elif TARGET_GROUP_ID is None:
        await message.answer("Группа для заявок ещё не настроена. Отправьте /setgroup.")
    else:
        await message.answer("Заявки сейчас настроены в другой группе. Чтобы переключить их сюда, отправьте /setgroup.")


@dp.message(F.text == "Прайс-лист")
async def price_list(message: Message) -> None:
    await message.answer(
        "✨ <b>Crystal Auto — прайс-лист</b>\n\n"
        "🌀 <b>Полировка кузова</b> — от 15 000 ₽\n"
        "🧼 <b>Химчистка салона</b> — от 12 000 ₽\n"
        "💎 <b>Керамическое покрытие</b> — от 20 000 ₽\n\n"
        "Итоговая стоимость зависит от размера и состояния автомобиля. "
        "Точную цену менеджер рассчитает после консультации.",
        parse_mode="HTML",
    )


@dp.message(F.text == "Наши контакты")
async def contacts(message: Message) -> None:
    await message.answer(
        "📍 <b>Crystal Auto</b>\n"
        "Санкт-Петербург, Невский пр., 10\n\n"
        "🕒 Ежедневно: 10:00–21:00\n"
        "Для записи нажмите «Записаться на услугу».",
        parse_mode="HTML",
    )


@dp.message(F.text == "Записаться на услугу")
async def booking_start(message: Message, state: FSMContext) -> None:
    await state.set_state(Booking.name)
    await message.answer("Как вас зовут?", reply_markup=ReplyKeyboardRemove())


@dp.message(Booking.name)
async def booking_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if len(name) < 2 or len(name) > 100:
        await message.answer("Напишите, пожалуйста, имя (от 2 до 100 символов).")
        return
    await state.update_data(name=name)
    await state.set_state(Booking.car)
    await message.answer("Какая у вас марка и модель автомобиля?")


@dp.message(Booking.car)
async def booking_car(message: Message, state: FSMContext) -> None:
    car = (message.text or "").strip()
    if len(car) < 2 or len(car) > 100:
        await message.answer("Укажите марку и модель автомобиля (от 2 до 100 символов).")
        return
    await state.update_data(car=car)
    await state.set_state(Booking.phone)
    await message.answer("Оставьте номер телефона для связи, например +7 900 123-45-67.")


@dp.message(Booking.phone)
async def booking_phone(message: Message, state: FSMContext, bot: Bot) -> None:
    phone = (message.text or "").strip()
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 10 or len(digits) > 15:
        await message.answer("Проверьте номер: в нём должно быть от 10 до 15 цифр.")
        return

    data = await state.get_data()
    user = message.from_user
    username = f"@{user.username}" if user and user.username else "не указан"
    application = (
        "🚘 <b>Новая заявка — Crystal Auto</b>\n\n"
        f"👤 <b>Имя:</b> {data['name']}\n"
        f"🚗 <b>Автомобиль:</b> {data['car']}\n"
        f"📞 <b>Телефон:</b> {phone}\n"
        f"💬 <b>Telegram:</b> {username}\n"
        f"🆔 <b>ID клиента:</b> <code>{user.id if user else 'неизвестен'}</code>"
    )

    if TARGET_GROUP_ID is None:
        logger.warning("Booking destination group is not configured")
        await message.answer(
            "Спасибо! Заявка записана, но менеджер ещё не подключил группу для заявок. "
            "Пожалуйста, попробуйте позже или свяжитесь со студией напрямую.",
            reply_markup=main_keyboard,
        )
    else:
        try:
            await bot.send_message(TARGET_GROUP_ID, application, parse_mode="HTML")
            await message.answer("Спасибо! Менеджер скоро свяжется с вами 🙌", reply_markup=main_keyboard)
        except Exception:
            logger.exception("Could not forward booking to the group")
            await message.answer(
                "Заявка заполнена, но не удалось отправить её менеджеру. "
                "Пожалуйста, попробуйте позже или свяжитесь со студией напрямую.",
                reply_markup=main_keyboard,
            )
    await state.clear()


@dp.message()
async def fallback(message: Message) -> None:
    await message.answer("Выберите действие в меню ниже 👇", reply_markup=main_keyboard)


async def main() -> None:
    bot = Bot(token=BOT_TOKEN)
    logger.info("Crystal Auto bot starting")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
