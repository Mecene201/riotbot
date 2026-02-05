import discord
from discord import app_commands
from discord.ext import commands
from typing import Optional

from .economy_store import EconomyStore

store = EconomyStore()

RING_IDS = {"301", "302", "303"}


async def _check_channel(interaction: discord.Interaction) -> bool:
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


class MarriageView(discord.ui.View):
    def __init__(self, proposer: int, target: int, ring_id: str):
        super().__init__(timeout=120)
        self.proposer = proposer
        self.target = target
        self.ring_id = ring_id

    async def _already_married(self, user_id: int) -> bool:
        return await store.get_marriage(user_id) is not None

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
        if interaction.user.id != self.target:
            await interaction.response.send_message("This proposal isn't for you.", ephemeral=True)
            return
        # Channel guard (reuse)
        if not await _check_channel(interaction):
            return
        # Marriage checks
        if await self._already_married(self.proposer) or await self._already_married(self.target):
            await interaction.response.send_message("One of you is already married.", ephemeral=True)
            self.stop()
            return
        # Ring check
        if await store.get_item_quantity(self.proposer, self.ring_id) < 1:
            await interaction.response.send_message("Proposer no longer has the ring.", ephemeral=True)
            self.stop()
            return
        await store.consume_item(self.proposer, self.ring_id)

        # Combine balances
        bal_a = await store.get_balance(self.proposer)
        bal_b = await store.get_balance(self.target)
        combined = bal_a + bal_b
        await store.create_marriage(self.proposer, self.target, combined)

        ring_names = {"301": "Ring Pop", "302": "Diamond Ring", "303": "Emerald Ring"}
        proposer_mention = (
            interaction.guild.get_member(self.proposer).mention if interaction.guild else f"<@{self.proposer}>"
        )
        embed = discord.Embed(
            title="💍 Marriage Confirmed",
            description=(
                f"{interaction.user.mention} accepted {proposer_mention}'s proposal!\n"
                f"Ring: **{ring_names.get(self.ring_id, 'Ring')}**\n"
                f"Combined wallet balance: 💵${combined}"
            ),
            color=discord.Color.gold(),
        )
        await interaction.response.edit_message(content=None, embed=embed, view=None)
        self.stop()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):  # type: ignore
        if interaction.user.id != self.target:
            await interaction.response.send_message("This proposal isn't for you.", ephemeral=True)
            return
        await interaction.response.edit_message(content="Proposal declined.", view=None)
        self.stop()


class MarriageCog(commands.Cog):
    """Marriage system with rings and shared balances."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="marry", description="Propose marriage using a ring (IDs 301/302/303).")
    @app_commands.describe(target="Person you want to marry", ring_id="Ring ID: 301, 302, 303")
    async def marry(self, interaction: discord.Interaction, target: discord.Member, ring_id: str):
        if not await _check_channel(interaction):
            return
        if ring_id not in RING_IDS:
            await interaction.response.send_message("Invalid ring ID. Use 301, 302, or 303.", ephemeral=True)
            return
        if target.id == interaction.user.id:
            await interaction.response.send_message("You can't marry yourself.", ephemeral=True)
            return
        if target.bot:
            await interaction.response.send_message("You can't marry bots.", ephemeral=True)
            return
        if await store.get_marriage(interaction.user.id):
            await interaction.response.send_message("You are already married.", ephemeral=True)
            return
        if await store.get_marriage(target.id):
            await interaction.response.send_message(f"{target.mention} is already married.", ephemeral=True)
            return
        if await store.get_item_quantity(interaction.user.id, ring_id) < 1:
            await interaction.response.send_message("You don't own that ring. Buy it first.", ephemeral=True)
            return

        view = MarriageView(interaction.user.id, target.id, ring_id)
        ring_emojis = {
            "301": "<:ringpop:1469001234017947891>",
            "302": "<:diamondring:1469001069173674015>",
            "303": "<:emeraldring:1469001438486200330>",
        }
        embed = discord.Embed(
            title="Marriage Proposal",
            description=(
                f"{interaction.user.mention} is proposing to {target.mention} with "
                f"{ring_emojis.get(ring_id, '💍')} (ID {ring_id}).\n"
                "Target must accept within 2 minutes."
            ),
            color=discord.Color.blurple(),
        )
        await interaction.response.send_message(content=target.mention, embed=embed, view=view)

    @app_commands.command(name="divorce", description="Divorce your partner and split the shared balance 50/50.")
    async def divorce(self, interaction: discord.Interaction):
        if not await _check_channel(interaction):
            return
        rec = await store.get_marriage(interaction.user.id)
        if not rec:
            await interaction.response.send_message("You are not married.", ephemeral=True)
            return
        partner_id, _ = rec
        split = await store.dissolve_marriage(interaction.user.id)
        if not split:
            await interaction.response.send_message("Could not process divorce.", ephemeral=True)
            return
        yours, partners = split
        partner_mention = interaction.guild.get_member(partner_id).mention if interaction.guild else f"<@{partner_id}>"
        embed = discord.Embed(
            title="Divorce Finalized",
            description=(
                f"Shared balance split 50/50.\n"
                f"You receive 💵${yours}.\n"
                f"{partner_mention} receives 💵${partners}."
            ),
            color=discord.Color.red(),
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="spouse", description="See who a user is married to and the shared balance.")
    @app_commands.describe(user="Leave empty to check yourself.")
    async def spouse(self, interaction: discord.Interaction, user: Optional[discord.Member] = None):
        if not await _check_channel(interaction):
            return
        target = user or interaction.user
        rec = await store.get_marriage(target.id)
        if not rec:
            await interaction.response.send_message(f"{target.mention} is not married.", ephemeral=True)
            return
        partner_id, mid = rec
        partner_mention = (
            interaction.guild.get_member(partner_id).mention if interaction.guild else f"<@{partner_id}>"
        )
        bal = await store.get_balance(target.id)
        embed = discord.Embed(
            title="Marriage Status",
            description=(
                f"{target.mention} is married to {partner_mention}.\n"
                f"Shared balance: 💵${bal}"
            ),
            color=discord.Color.blurple(),
        )
        embed.set_footer(text=f"Marriage ID: {mid}")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(MarriageCog(bot))
