import asyncio
import logging
import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN is missing. Set it in the .env file.")

# Enable privileged intents for content access (required to read deleted message content)
intents = discord.Intents.default()
intents.message_content = True

# Configure basic logging
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
)


class RiotBot(commands.Bot):
    def __init__(self) -> None:
        # Slash-only: keep a mention prefix to satisfy discord.py without matching normal text
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)

    async def setup_hook(self) -> None:
        await self.load_extension("cogs.snipe")
        await self.load_extension("cogs.status")
        await self.load_extension("cogs.economy")
        await self.load_extension("cogs.games")
        await self.load_extension("cogs.store")
        await self.load_extension("cogs.robbery")
        await self.load_extension("cogs.econ_channel")
        await self.load_extension("cogs.marriage")
        await self.load_extension("cogs.pay")
        await self.load_extension("cogs.bank")
        await self.load_extension("cogs.help_economy")
        await self.tree.sync()
        logging.info("Slash commands synced")


bot = RiotBot()


@bot.event
async def on_ready():
    logging.info("Logged in as %s (ID: %s)", bot.user, bot.user.id)
    logging.info("------")


@bot.event
async def on_guild_join(guild: discord.Guild):
    # pick a channel we can talk in
    channel = None
    # Prefer a specific channel ID if it exists in this guild
    preferred_id = 1426965298015240356
    preferred = guild.get_channel(preferred_id)
    if preferred and preferred.permissions_for(guild.me).send_messages:
        channel = preferred
    elif guild.system_channel and guild.system_channel.permissions_for(guild.me).send_messages:
        channel = guild.system_channel
    else:
        for ch in guild.text_channels:
            if ch.permissions_for(guild.me).send_messages:
                channel = ch
                break
    if channel is None:
        return

    embed = discord.Embed(
        title="Your prayers were answered 🙏 — Riot Bot is here!",
        color=discord.Color.blurple(),
        description="I heard you begging for a custom bot, so I showed up.",
    )
    try:
        await channel.send(embed=embed)
    except discord.Forbidden:
        pass


async def main():
    async with bot:
        try:
            await bot.start(TOKEN)
        except discord.errors.PrivilegedIntentsRequired:
            logging.error(
                "Message Content Intent is disabled for this bot token. "
                "Enable it in the Discord Developer Portal (Bot > Privileged Gateway Intents) "
                "or set intents.message_content = False if you only need metadata."
            )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Bot shutdown requested. Exiting...")
