import asyncio
import logging
import sys

# Configure standard streams to UTF-8 to prevent encoding errors on Windows
if sys.platform.startswith('win'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        # Fallback for python versions where reconfigure is not available (though it is since 3.7)
        pass

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

from core import config, database
from services.parser import parser_loop, check_feeds

# Logger setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("bot.log", encoding="utf-8")
    ]
)
logger = logging.getLogger(__name__)

router = Router()

@router.message(F.text == "/start", F.from_user.id == config.ADMIN_ID)
async def cmd_start(message: Message) -> None:
    """
    Greets the administrator and outlines commands.
    """
    await message.reply(
        "👋 Привет! Я бот авто-постинга и модерации.\n\n"
        "Я буду парсить RSS ленты, переводить их через OpenRouter AI и присылать тебе на проверку.\n\n"
        "🔧 <b>Доступные команды:</b>\n"
        "/check - Запустить проверку RSS лент вручную прямо сейчас.\n"
        "/admin - Открыть панель управления (Mini App) прямо в Telegram."
    )

@router.message(F.text == "/admin", F.from_user.id == config.ADMIN_ID)
async def cmd_admin(message: Message) -> None:
    """
    Sends WebApp button to open the admin panel.
    """
    webapp_url = config.WEBAPP_URL
    if not webapp_url:
        await message.reply(
            "❌ <b>WEBAPP_URL не настроен!</b>\n\n"
            "Пожалуйста, задайте переменную <code>WEBAPP_URL</code> в вашем файле <code>.env</code> "
            "(например, <code>WEBAPP_URL=https://yourdomain.com</code> или адрес вашего ngrok-туннеля) "
            "и перезапустите бота."
        )
        return

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="📱 Открыть панель управления", 
                web_app=WebAppInfo(url=webapp_url)
            )
        ]
    ])
    await message.reply("⚙️ Нажмите кнопку ниже для перехода в админ-панель:", reply_markup=keyboard)

@router.message(F.text == "/check", F.from_user.id == config.ADMIN_ID)
async def cmd_check(message: Message) -> None:
    """
    Triggers RSS feeds check manually.
    """
    bot_instance = message.bot
    await message.reply("🔄 Запускаю ручную проверку RSS-лент...")
    try:
        await check_feeds(bot_instance)
        await message.answer("✅ Ручная проверка завершена.")
    except Exception as e:
        logger.error(f"Error during manual feed check: {e}", exc_info=True)
        await message.answer(f"❌ Ошибка при проверке лент: {e}")

async def publish_post(bot_instance: Bot, post_id: int) -> bool:
    """
    Publishes a post to the channel and updates its status in the DB.
    Returns True if successful, raises/returns False otherwise.
    """
    post = await database.get_post_by_id(post_id)
    if not post:
        logger.error(f"Post {post_id} not found in database for publishing.")
        return False

    if post["status"] == "published":
        logger.warning(f"Post {post_id} is already published.")
        return True

    # Publish content to channel
    if post.get("image_url"):
        image_url = post["image_url"]
        rewritten_text = post["rewritten_text"]
        if len(rewritten_text) <= 1024:
            try:
                await bot_instance.send_photo(
                    chat_id=config.CHANNEL_ID,
                    photo=image_url,
                    caption=rewritten_text,
                    parse_mode="HTML"
                )
                logger.info(f"Published post {post_id} as photo to channel.")
            except Exception as photo_err:
                logger.error(f"Failed to publish as photo (falling back to text with preview): {photo_err}")
                text_with_preview = f'<a href="{image_url}">&#8203;</a>{rewritten_text}'
                await bot_instance.send_message(
                    chat_id=config.CHANNEL_ID,
                    text=text_with_preview,
                    parse_mode="HTML"
                )
                logger.info(f"Published post {post_id} as text fallback with preview.")
        else:
            logger.info(f"Post {post_id} is too long ({len(rewritten_text)} chars) for photo caption. Publishing as text with preview.")
            text_with_preview = f'<a href="{image_url}">&#8203;</a>{rewritten_text}'
            await bot_instance.send_message(
                chat_id=config.CHANNEL_ID,
                text=text_with_preview,
                parse_mode="HTML"
            )
            logger.info(f"Published post {post_id} as text with preview.")
    else:
        await bot_instance.send_message(
            chat_id=config.CHANNEL_ID,
            text=post["rewritten_text"],
            parse_mode="HTML"
        )
        logger.info(f"Published post {post_id} as text without image.")

    # Update database status
    await database.update_post_status(post_id, "published")
    return True

async def send_broadcast(bot_instance: Bot, text: str, image_url: str = None) -> None:
    """
    Sends a manual broadcast message to the channel.
    """
    if image_url:
        if len(text) <= 1024:
            try:
                await bot_instance.send_photo(
                    chat_id=config.CHANNEL_ID,
                    photo=image_url,
                    caption=text,
                    parse_mode="HTML"
                )
                logger.info("Sent manual broadcast with photo.")
            except Exception as photo_err:
                logger.error(f"Failed to send broadcast as photo: {photo_err}")
                text_with_preview = f'<a href="{image_url}">&#8203;</a>{text}'
                await bot_instance.send_message(
                    chat_id=config.CHANNEL_ID,
                    text=text_with_preview,
                    parse_mode="HTML"
                )
                logger.info("Sent manual broadcast fallback text with preview.")
        else:
            text_with_preview = f'<a href="{image_url}">&#8203;</a>{text}'
            await bot_instance.send_message(
                chat_id=config.CHANNEL_ID,
                text=text_with_preview,
                parse_mode="HTML"
            )
            logger.info("Sent manual broadcast as text with preview because caption was too long.")
    else:
        await bot_instance.send_message(
            chat_id=config.CHANNEL_ID,
            text=text,
            parse_mode="HTML"
        )
        logger.info("Sent manual broadcast as plain text.")

@router.callback_query(F.data.startswith("approve:"))
async def handle_approve(callback: CallbackQuery) -> None:
    """
    Approves the post and publishes it to the target Telegram channel.
    Supports both text posts and posts with images.
    """
    bot_instance = callback.bot
    post_id = int(callback.data.split(":")[1])
    post = await database.get_post_by_id(post_id)

    if not post:
        await callback.answer("❌ Пост не найден в базе данных.", show_alert=True)
        return

    if post["status"] == "published":
        await callback.answer("⚠️ Этот пост уже опубликован.", show_alert=True)
        await callback.message.edit_reply_markup(reply_markup=None)
        return

    try:
        success = await publish_post(bot_instance, post_id)
        if not success:
            await callback.answer("❌ Ошибка при публикации.", show_alert=True)
            return

        # Edit admin draft message (remove inline keyboard, add success status)
        updated_content = callback.message.html_text + "\n\n🟢 <b>Опубликовано в канал</b>"
        if callback.message.photo:
            await callback.message.edit_caption(
                caption=updated_content,
                reply_markup=None,
                parse_mode="HTML"
            )
        else:
            await callback.message.edit_text(
                text=updated_content,
                reply_markup=None,
                parse_mode="HTML",
                disable_web_page_preview=True
            )
        await callback.answer("✅ Успешно опубликовано!")

    except Exception as e:
        logger.error(f"Failed to publish post {post_id} to channel: {e}", exc_info=True)
        await callback.answer(f"❌ Ошибка публикации: {e}", show_alert=True)

@router.callback_query(F.data.startswith("reject:"))
async def handle_reject(callback: CallbackQuery) -> None:
    """
    Rejects the post, preventing its publication.
    """
    post_id = int(callback.data.split(":")[1])
    post = await database.get_post_by_id(post_id)

    if not post:
        await callback.answer("❌ Пост не найден в базе данных.", show_alert=True)
        return

    try:
        # Update database status
        await database.update_post_status(post_id, "rejected")

        # Edit admin draft message (remove inline keyboard, add deleted status)
        updated_content = callback.message.html_text + "\n\n🔴 <b>Удалено</b>"
        if callback.message.photo:
            await callback.message.edit_caption(
                caption=updated_content,
                reply_markup=None,
                parse_mode="HTML"
            )
        else:
            await callback.message.edit_text(
                text=updated_content,
                reply_markup=None,
                parse_mode="HTML",
                disable_web_page_preview=True
            )
        await callback.answer("🔴 Пост удален.")

    except Exception as e:
        logger.error(f"Failed to reject post {post_id}: {e}", exc_info=True)
        await callback.answer(f"❌ Ошибка при удалении: {e}", show_alert=True)

# Bot and dispatcher initialization
if config.PROXY_URL:
    session = AiohttpSession(proxy=config.PROXY_URL)
    bot = Bot(
        token=config.BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode="HTML")
    )
else:
    bot = Bot(
        token=config.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode="HTML")
    )

dp = Dispatcher()
dp.include_router(router)
