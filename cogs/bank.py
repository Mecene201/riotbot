import discord
from discord import app_commands
from discord.ext import commands

from .economy_store import EconomyStore

store = EconomyStore()

WITHDRAW_FEE_RATE = 0.02  # 2% fee on withdrawals
DEPOSIT_COOLDOWN = 60 * 60  # one deposit per hour shared with spouse if married


async def _safe_send(interaction: discord.Interaction, *args, **kwargs):
    try:
        if not interaction.response.is_done():
            await interaction.response.send_message(*args, **kwargs)
            return
    except discord.InteractionResponded:
        pass
    await interaction.followup.send(*args, **kwargs)


async def _check_channel(interaction: discord.Interaction) -> bool:
    if interaction.guild is None:
        return True
    allowed = await store.get_econ_channel(interaction.guild.id)
    if allowed and interaction.channel.id != allowed:
        await _safe_send(
            interaction,
            f"Economy commands are locked to <#{allowed}>. Please use them there.",
            ephemeral=True,
        )
        return False
    return True


class BankCog(commands.Cog):
    """Simple bank with deposit/withdraw and robbery-safe funds."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="deposit", description="Deposit wallet cash into the bank (robbery-safe).")
    @app_commands.describe(amount="Amount to deposit")
    async def deposit(self, interaction: discord.Interaction, amount: int):
        if not await _check_channel(interaction):
            return
        if amount <= 0:
            await _safe_send(interaction, "Amount must be positive.", ephemeral=True)
            return
        ready, remaining = await store.can_deposit(interaction.user.id, DEPOSIT_COOLDOWN)
        if not ready:
            minutes = int(remaining // 60)
            seconds = int(remaining % 60)
            await _safe_send(
                interaction, f"Deposit cooldown: try again in **{minutes}m {seconds}s**.", ephemeral=True
            )
            return
        wallet = await store.get_balance(interaction.user.id)
        if wallet < amount:
            await _safe_send(interaction, "Not enough wallet cash to deposit that much.", ephemeral=True)
            return
        await store.change_balance(interaction.user.id, -amount)
        new_bank = await store.change_bank_balance(interaction.user.id, amount)
        await store.mark_deposit(interaction.user.id)
        embed = discord.Embed(
            title="Deposit Successful",
            description=f"Moved ${amount} from wallet to bank.",
            color=discord.Color.green(),
        )
        embed.set_footer(text=f"New bank balance: ${new_bank}")
        await _safe_send(interaction, embed=embed, ephemeral=True)

    @app_commands.command(name="withdraw", description="Withdraw from the bank to your wallet (fee applies).")
    @app_commands.describe(amount="Amount to withdraw before fee")
    async def withdraw(self, interaction: discord.Interaction, amount: int):
        if not await _check_channel(interaction):
            return
        if amount <= 0:
            await _safe_send(interaction, "Amount must be positive.", ephemeral=True)
            return
        bank_bal = await store.get_bank_balance(interaction.user.id)
        if bank_bal < amount:
            await _safe_send(interaction, "Not enough bank funds.", ephemeral=True)
            return

        fee = max(1, int(amount * WITHDRAW_FEE_RATE))
        to_wallet = amount - fee

        await store.change_bank_balance(interaction.user.id, -amount)
        await store.change_balance(interaction.user.id, to_wallet)

        embed = discord.Embed(
            title="Withdrawal Successful",
            description=(
                f"Withdrew ${amount} from bank.\n"
                f"Fee: ${fee}\n"
                f"Wallet credited: ${to_wallet}"
            ),
            color=discord.Color.orange(),
        )
        new_bank = await store.get_bank_balance(interaction.user.id)
        embed.set_footer(text=f"New bank balance: ${new_bank}")
        await _safe_send(interaction, embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(BankCog(bot))
