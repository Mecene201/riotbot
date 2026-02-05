import asyncio
from datetime import datetime, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands


class SnipeCog(commands.Cog):
    """Keeps the most recent deleted message per channel for a short window."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._snipes: dict[int, dict[str, object]] = {}
        self._edit_snipes: dict[int, dict[str, object]] = {}
        self._lock = asyncio.Lock()
        self._ttl_seconds = 10

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        # Ignore bot/system messages
        if message.author.bot:
            return

        payload = {
            "author": message.author,
            "content": message.content or "<no text>",
            "attachments": [attachment.url for attachment in message.attachments],
            "created_at": message.created_at or datetime.now(timezone.utc),
            "id": message.id,
        }

        async with self._lock:
            self._snipes[message.channel.id] = payload

        # Remove this snipe after TTL unless superseded by a newer delete in the same channel
        async def expire(expected_id: int, channel_id: int):
            await asyncio.sleep(self._ttl_seconds)
            async with self._lock:
                current = self._snipes.get(channel_id)
                if current and current.get("id") == expected_id:
                    self._snipes.pop(channel_id, None)

        asyncio.create_task(expire(message.id, message.channel.id))

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        # Ignore bot/system messages and messages without meaningful edit
        if after.author.bot or (before.content == after.content):
            return

        payload = {
            "author": after.author,
            "before": before.content or "<no text>",
            "after": after.content or "<no text>",
            "attachments": [attachment.url for attachment in after.attachments],
            "edited_at": after.edited_at or datetime.now(timezone.utc),
            "id": after.id,
        }

        async with self._lock:
            self._edit_snipes[after.channel.id] = payload

        async def expire(expected_id: int, channel_id: int):
            await asyncio.sleep(self._ttl_seconds)
            async with self._lock:
                current = self._edit_snipes.get(channel_id)
                if current and current.get("id") == expected_id:
                    self._edit_snipes.pop(channel_id, None)

        asyncio.create_task(expire(after.id, after.channel.id))

    @app_commands.command(
        name="snipe",
        description="Show the most recent deleted message in this channel (last 10 seconds)",
    )
    async def snipe(self, interaction: discord.Interaction):
        valid_channels = (discord.TextChannel, discord.Thread, discord.VoiceChannel)
        if not isinstance(interaction.channel, valid_channels):
            await interaction.response.send_message(
                "This command works only in guild text channels/threads.", ephemeral=True
            )
            return

        channel_id = interaction.channel.id  # type: ignore

        async with self._lock:
            data: Optional[dict[str, object]] = self._snipes.get(channel_id)

        if not data:
            await interaction.response.send_message(
                "There's nothing to snipe right now. Deleted messages expire after 10 seconds.",
                ephemeral=True,
            )
            return

        author: discord.User = data["author"]  # type: ignore
        content: str = data["content"]  # type: ignore
        attachments: list[str] = data["attachments"]  # type: ignore
        created_at: datetime = data["created_at"]  # type: ignore

        description_lines = [content]
        if attachments:
            description_lines.append("\n" + "\n".join(f"Attachment: {url}" for url in attachments))

        embed = discord.Embed(
            title="Sniped Deleted Message",
            description="\n".join(description_lines),
            color=discord.Color.blurple(),
            timestamp=created_at,
        )
        icon_url = author.display_avatar.url if author.display_avatar else None
        embed.set_footer(text=str(author), icon_url=icon_url)

        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name="esnipe",
        description="Show the most recent edited message in this channel (last 10 seconds)",
    )
    async def esnipe(self, interaction: discord.Interaction):
        valid_channels = (discord.TextChannel, discord.Thread, discord.VoiceChannel)
        if not isinstance(interaction.channel, valid_channels):
            await interaction.response.send_message(
                "This command works only in guild text channels/threads.", ephemeral=True
            )
            return

        channel_id = interaction.channel.id  # type: ignore

        async with self._lock:
            data: Optional[dict[str, object]] = self._edit_snipes.get(channel_id)

        if not data:
            await interaction.response.send_message(
                "There's no recent edit to snipe right now. Edited messages expire after 10 seconds.",
                ephemeral=True,
            )
            return

        author: discord.User = data["author"]  # type: ignore
        before_text: str = data["before"]  # type: ignore
        after_text: str = data["after"]  # type: ignore
        attachments: list[str] = data["attachments"]  # type: ignore
        edited_at: datetime = data["edited_at"]  # type: ignore

        description_parts = [
            "**Before:**",
            before_text,
            "\n**After:**",
            after_text,
        ]
        if attachments:
            description_parts.append("\n" + "\n".join(f"Attachment: {url}" for url in attachments))

        embed = discord.Embed(
            title="Sniped Edited Message",
            description="\n".join(description_parts),
            color=discord.Color.orange(),
            timestamp=edited_at,
        )
        icon_url = author.display_avatar.url if author.display_avatar else None
        embed.set_footer(text=str(author), icon_url=icon_url)

        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(SnipeCog(bot))
