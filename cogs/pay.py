import discord
from discord import app_commands
from discord.ext import commands

from .economy_store import EconomyStore

store = EconomyStore()


async def _check_channel(interaction: discord.Interaction) -> bool:
    """Ensure this command runs only in the configured economy channel, if set."""
    if interaction.guild is None:
        return True
    allowed = await store.get_econ_channel(interaction.guild.id)
    if allowed and interaction.channel.id != allowed:
        await interaction.response.send_message(
            f"Economy commands are locked to <#{allowed}>. Please use them there.",
            ephemeral=True,
        )
        return False
    return True


class PayCog(commands.Cog):
    """Send money to another user."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="pay", description="Give some of your money to another user.")
    @app_commands.describe(target="Who to pay", amount="Amount of cash to send (whole number)")
    async def pay(self, interaction: discord.Interaction, target: discord.Member, amount: int):
        if not await _check_channel(interaction):
            return

        sender = interaction.user
        if target.id == sender.id:
            await interaction.response.send_message("You can't pay yourself.", ephemeral=True)
            return
        if target.bot:
            await interaction.response.send_message("You can't pay bots.", ephemeral=True)
            return
        if amount <= 0:
            await interaction.response.send_message("Amount must be positive.", ephemeral=True)
            return

        balance = await store.get_balance(sender.id)
        if balance < amount:
            await interaction.response.send_message("You don't have enough cash for that.", ephemeral=True)
            return

        await store.transfer(sender.id, target.id, amount)

        embed = discord.Embed(
            title="Payment Sent",
            description=f"{sender.mention} sent 💵${amount} to {target.mention}.",
            color=discord.Color.green(),
        )
        new_bal = await store.get_balance(sender.id)
        embed.set_footer(text=f"Your new balance: ${new_bal}")
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(PayCog(bot))
