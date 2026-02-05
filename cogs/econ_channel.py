import discord
from discord import app_commands
from discord.ext import commands

from .economy_store import EconomyStore

store = EconomyStore()


def _guild_only(interaction: discord.Interaction) -> bool:
    return interaction.guild is not None


class EconomyChannelCog(commands.Cog):
    """Configure the channel where economy commands may be used."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="set-economy-channel", description="Restrict economy commands to a specific channel.")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def set_econ_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await store.set_econ_channel(interaction.guild.id, channel.id)
        await interaction.response.send_message(
            f"Economy commands are now locked to {channel.mention}.", ephemeral=True
        )

    @app_commands.command(name="clear-economy-channel", description="Allow economy commands in any channel.")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def clear_econ_channel(self, interaction: discord.Interaction):
        await store.clear_econ_channel(interaction.guild.id)
        await interaction.response.send_message("Economy commands can now be used in any channel.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(EconomyChannelCog(bot))
