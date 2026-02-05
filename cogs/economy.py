import discord
from discord import app_commands
from discord.ext import commands

from .economy_store import EconomyStore

store = EconomyStore()


async def _safe_send(interaction: discord.Interaction, *args, **kwargs):
    """Send a response, falling back to followup if already responded."""
    try:
        if not interaction.response.is_done():
            await interaction.response.send_message(*args, **kwargs)
            return
    except discord.InteractionResponded:
        pass
    await interaction.followup.send(*args, **kwargs)


class EconomyCog(commands.Cog):
    """Basic economy: balances with a $500 starting amount."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="balance", description="Show your balance.")
    async def balance(self, interaction: discord.Interaction):
        wallet = await store.ensure_account(interaction.user.id)
        bank_bal = await store.get_bank_balance(interaction.user.id)
        if bank_bal > 0:
            desc = f"💵 {interaction.user.mention} has **${wallet}**\n🏦 Bank: **${bank_bal}**"
        else:
            desc = f"💵 {interaction.user.mention} has **${wallet}**"
        embed = discord.Embed(
            title="Balance",
            description=desc,
            color=discord.Color.green(),
        )
        await _safe_send(interaction, embed=embed, ephemeral=True)

    @app_commands.command(name="daily", description="Claim your daily $50.")
    async def daily(self, interaction: discord.Interaction):
        success, new_bal = await store.claim_daily(interaction.user.id, amount=50)
        if success:
            embed = discord.Embed(
                title="Daily Claimed",
                description=f"{interaction.user.mention} received **💵$50**.\nNew balance: **💵${new_bal}**",
                color=discord.Color.gold(),
            )
            await _safe_send(interaction, embed=embed, ephemeral=True)
        else:
            embed = discord.Embed(
                title="Daily Already Claimed",
                description="Come back in 24 hours to claim again.",
                color=discord.Color.red(),
            )
            await _safe_send(interaction, embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(EconomyCog(bot))
