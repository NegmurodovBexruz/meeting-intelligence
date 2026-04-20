import asyncio
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from apps.api.core.config import settings
from apps.bot.handlers.audio import router as audio_router
from apps.bot.handlers.transcript import router as transcript_router

bot = Bot(
    token=settings.TELEGRAM_BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = Dispatcher()

dp.include_router(audio_router)
dp.include_router(transcript_router)


async def main():
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Show how to use the meeting assistant"),
            BotCommand(command="help", description="See supported flows"),
        ]
    )
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
