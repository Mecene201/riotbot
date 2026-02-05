import sqlite3
from pathlib import Path
from typing import Optional

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

DB_PATH = Path("data/status.db")


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS status (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                activity TEXT,
                state TEXT,
                stream_url TEXT,
                avatar_url TEXT
            )
            """
        )
        conn.commit()


def save_status(activity: str, state: str, stream_url: Optional[str], avatar_url: Optional[str]) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO status (id, activity, state, stream_url, avatar_url)
            VALUES (1, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                activity=excluded.activity,
                state=excluded.state,
                stream_url=excluded.stream_url,
                avatar_url=excluded.avatar_url
            """,
            (activity, state, stream_url, avatar_url),
        )
        conn.commit()


def load_status() -> Optional[tuple[str, str, Optional[str], Optional[str]]]:
    if not DB_PATH.exists():
        return None
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute("SELECT activity, state, stream_url, avatar_url FROM status WHERE id = 1")
        row = cur.fetchone()
        if not row:
            return None
        return row[0], row[1], row[2], row[3]


class StatusModal(discord.ui.Modal, title="Update Bot Presence"):
    state = discord.ui.TextInput(
        label="Status text",
        placeholder="Streaming Minecraft",
        max_length=128,
    )
    activity = discord.ui.TextInput(
        label="Activity (play/listen/watch/stream)",
        placeholder="streaming",
        max_length=20,
    )
    stream_url = discord.ui.TextInput(
        label="Stream URL (if streaming)",
        required=False,
        placeholder="https://twitch.tv/yourchannel",
    )
    avatar_url = discord.ui.TextInput(
        label="Avatar URL (optional)",
        required=False,
        placeholder="https://example.com/avatar.png",
    )

    def __init__(self, bot: commands.Bot):
        super().__init__(timeout=180)
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction) -> None:
        # Admin gate (redundant but defensive)
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Admins only.", ephemeral=True)
            return

        state = str(self.state.value).strip()
        activity_raw = str(self.activity.value).strip().lower()
        stream_url = str(self.stream_url.value).strip() or None
        avatar_url = str(self.avatar_url.value).strip() or None

        # Validate activity
        if activity_raw not in {"playing", "listening", "watching", "streaming"}:
            await interaction.response.send_message(
                "Activity must be one of: playing, listening, watching, streaming.",
                ephemeral=True,
            )
            return

        act_obj: Optional[discord.BaseActivity] = None
        if activity_raw == "playing":
            act_obj = discord.Game(name=state)
        elif activity_raw == "listening":
            act_obj = discord.Activity(type=discord.ActivityType.listening, name=state)
        elif activity_raw == "watching":
            act_obj = discord.Activity(type=discord.ActivityType.watching, name=state)
        elif activity_raw == "streaming":
            if not stream_url:
                await interaction.response.send_message(
                    "Provide a stream URL when activity is streaming.", ephemeral=True
                )
                return
            act_obj = discord.Streaming(name=state, url=stream_url)

        await self.bot.change_presence(activity=act_obj, status=discord.Status.online)

        avatar_changed = False
        if avatar_url:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(avatar_url) as resp:
                        if resp.status != 200:
                            raise RuntimeError(f"Failed to fetch avatar (HTTP {resp.status})")
                        data = await resp.read()
                        await self.bot.user.edit(avatar=data)
                        avatar_changed = True
            except Exception as exc:  # noqa: BLE001
                await interaction.response.send_message(
                    f"Presence updated, but avatar change failed: {exc}", ephemeral=True
                )
                return

        summary = ["Presence updated."]
        if activity_raw == "streaming":
            summary.append(f"Streaming: {stream_url}")
        if avatar_changed:
            summary.append("Avatar changed (Discord limits to ~2/hour).")

        save_status(activity_raw, state, stream_url, avatar_url)

        await interaction.response.send_message(" ".join(summary), ephemeral=True)


class StatusCog(commands.Cog):
    """Admin-only tools to set the bot's status, activity, and avatar via modal."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        init_db()
        # apply saved status after the bot is ready
        bot.loop.create_task(self._apply_saved())

    async def _apply_saved(self):
        await self.bot.wait_until_ready()
        data = load_status()
        if not data:
            return
        activity_raw, state, stream_url, avatar_url = data

        act_obj: Optional[discord.BaseActivity] = None
        if activity_raw == "playing":
            act_obj = discord.Game(name=state)
        elif activity_raw == "listening":
            act_obj = discord.Activity(type=discord.ActivityType.listening, name=state)
        elif activity_raw == "watching":
            act_obj = discord.Activity(type=discord.ActivityType.watching, name=state)
        elif activity_raw == "streaming" and stream_url:
            act_obj = discord.Streaming(name=state, url=stream_url)

        if act_obj:
            await self.bot.change_presence(activity=act_obj, status=discord.Status.online)

        if avatar_url:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(avatar_url) as resp:
                        if resp.status == 200:
                            data = await resp.read()
                            await self.bot.user.edit(avatar=data)
            except Exception:
                # silent fail to avoid startup crash if avatar fetch fails
                pass

    @app_commands.command(
        name="status",
        description="Open a modal to set the bot's presence/activity (admin only).",
    )
    async def status(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Admins only.", ephemeral=True)
            return

        await interaction.response.send_modal(StatusModal(self.bot))


async def setup(bot: commands.Bot):
    await bot.add_cog(StatusCog(bot))
