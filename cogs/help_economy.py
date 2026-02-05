import discord
from discord import app_commands
from discord.ext import commands


class EconomyHelpCog(commands.Cog):
    """Provides a compact guide to the economy system."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="economy-help", description="Show how the economy works.")
    async def economy_help(self, interaction: discord.Interaction):
        embed = discord.Embed(
            title="Riot Economy — Quick Guide",
            description="Key commands and rules at a glance.",
            color=discord.Color.blurple(),
        )

        embed.add_field(
            name="Wallet & Bank",
            value=(
                "• Wallet cash can be robbed.\n"
                "• Bank: one deposit per hour (shared if married); 2% fee on withdrawals.\n"
                "• Commands: `/balance`, `/deposit`, `/withdraw`."
            ),
            inline=False,
        )

        embed.add_field(
            name="Earning & Spending",
            value=(
                "• Store: `/store`, `/buy`, `/inventory`.\n"
                "• Daily: `/daily`.\n"
                "• Games/other earnings stay in wallet until you deposit."
            ),
            inline=False,
        )

        embed.add_field(
            name="Combat & Power-Ups",
            value=(
                "• Weapons: `/stab` (Knife), `/shoot` (Pistol), `/dildofy` (Dildo).\n"
                "• Power-ups must be armed with `/consume` (IDs 104,105,106,204) before they apply.\n"
                "• Barehand rob: `/rob` (30m per-target cooldown); Sticky Gloves boost to 85% when armed."
            ),
            inline=False,
        )

        embed.add_field(
            name="Marriage",
            value=(
                "• Buy a ring (301–303) then propose: `/marry @user <ringId>`.\n"
                "• Accept in 2 minutes to merge wallet & bank into a shared pool.\n"
                "• `/divorce` splits shared wallet & bank 50/50 back to personal.\n"
                "• Check status: `/spouse [user]`."
            ),
            inline=False,
        )

        embed.add_field(
            name="Transfers",
            value="• Send money: `/pay @user <amount>` (wallet/shared pool).",
            inline=False,
        )

        embed.set_footer(text="Economy commands may be restricted to a specific channel.")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(EconomyHelpCog(bot))
