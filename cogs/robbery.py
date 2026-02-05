import random
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from .economy_store import EconomyStore

store = EconomyStore()

# weapon config
WEAPONS = {
    "101": {"name": "Knife", "emoji": "<a:knife:1468984581133959278>", "min": 20, "max": 80, "cooldown": 60 * 60},
    "102": {"name": "Pistol", "emoji": "<a:gun:1468987304415592489>", "min": 60, "max": 160, "cooldown": 35 * 60},
    "103": {"name": "Dildo", "emoji": "🍆", "min": 120, "max": 260, "cooldown": 45 * 60},
}

DEFENSES = {
    "spicy": {"weapon": "101", "duration": 5 * 60, "cooldown": 60 * 60, "emoji": "🌶️", "item": "201"},
    "bang": {"weapon": "102", "duration": 3 * 60, "cooldown": 60 * 60, "emoji": "🏴‍☠️", "item": "202"},
    "chastity": {"weapon": "103", "duration": 4 * 60, "cooldown": 60 * 60, "emoji": "🩱", "item": "203"},
}

POWERUP_KEYS = {
    "104": "smoke",      # knife cooldown skip
    "105": "silencer",   # pistol defense ignore
    "106": "baby_oil",   # dildo double hit
    "204": "gloves",     # barehand 85% success
}

FUNNY_LINES = {
    "101": [
        "{attacker} tried to be stealthy and still tripped—yet somehow nicked {target} for ${amount}.",
        "{attacker} whispered \"just a scratch\" and lifted ${amount} from {target}.",
        "{attacker} pulled a shiv speedrun on {target} and looted ${amount}.",
    ],
    "102": [
        "{attacker} went pew-pew and {target} went oof—wallet drops ${amount}!",
        "One warning shot from {attacker} and {target} suddenly \"donated\" ${amount}.",
        "{attacker} said \"stick 'em up\"; {target} said \"fine\"; ${amount} changed hands.",
    ],
    "103": [
        "{attacker} bonked {target} with the 🍆 of justice and pocketed ${amount}.",
        "Dignity lost, ${amount} gained. Thanks, {target}. – {attacker}",
        "{attacker} wielded the mighty dildo; {target} surrendered ${amount} (and pride).",
    ],
}


def weapon_from_name_or_id(raw: str) -> Optional[str]:
    val = raw.strip().lower()
    for wid, data in WEAPONS.items():
        if val == wid or val == data["name"].lower():
            return wid
    return None


class RobberyCog(commands.Cog):
    """Use owned weapons to rob other players for cash."""

    HAND_COOLDOWN = 30 * 60

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cooldowns: dict[tuple[int, int], dict[str, float]] = {}
        self.hand_cd: dict[tuple[int, int], float] = {}

    async def _check_channel(self, interaction: discord.Interaction) -> bool:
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

    def _cooldown_ready(self, attacker: int, target: int, weapon_id: str) -> float:
        key = (attacker, target)
        now = time.time()
        cd = WEAPONS[weapon_id]["cooldown"]
        last_ts = self.cooldowns.get(key, {}).get(weapon_id, 0)
        remaining = last_ts + cd - now
        return remaining

    def _set_cooldown(self, attacker: int, target: int, weapon_id: str):
        key = (attacker, target)
        now = time.time()
        if key not in self.cooldowns:
            self.cooldowns[key] = {}
        self.cooldowns[key][weapon_id] = now

    def _hand_cd_remaining(self, attacker: int, target: int) -> float:
        key = (attacker, target)
        now = time.time()
        last = self.hand_cd.get(key, 0)
        return last + self.HAND_COOLDOWN - now

    def _set_hand_cd(self, attacker: int, target: int):
        key = (attacker, target)
        self.hand_cd[key] = time.time()

    async def _active_defense(self, user_id: int, weapon_id: str):
        for dkey, cfg in DEFENSES.items():
            if cfg["weapon"] == weapon_id:
                active_until, _ = await store.get_defense_state(user_id, dkey)
                if active_until > int(time.time()):
                    return dkey, cfg
        return None

    async def _attack(self, interaction: discord.Interaction, weapon_id: str, target: discord.Member):
        if not await self._check_channel(interaction):
            return
        attacker = interaction.user
        if target.id == attacker.id:
            await interaction.response.send_message("You can't attack yourself.", ephemeral=True)
            return
        if target.bot:
            await interaction.response.send_message("You can't attack bots.", ephemeral=True)
            return

        defense = await self._active_defense(target.id, weapon_id)
        defense_bypassed = False
        if defense:
            if weapon_id == "102" and await store.get_powerup_ready(attacker.id, "silencer"):
                defense_bypassed = True
                await store.set_powerup_ready(attacker.id, "silencer", False)
            else:
                _, cfg = defense
                await interaction.response.send_message(
                    embed=discord.Embed(
                        title="Blocked!",
                        description=f"{target.mention}'s {cfg['emoji']} defense is active. Attack failed.",
                        color=discord.Color.blue(),
                    ),
                    ephemeral=True,
                )
                return

        if weapon_id not in WEAPONS:
            await interaction.response.send_message("Invalid weapon.", ephemeral=True)
            return

        qty = await store.get_item_quantity(attacker.id, weapon_id)
        if qty < 1:
            await interaction.response.send_message("You don't own that weapon. Buy it first.", ephemeral=True)
            return

        remaining = self._cooldown_ready(attacker.id, target.id, weapon_id)
        bypassed_cd = False
        if remaining > 0 and weapon_id == "101":
            # Smoke Ampoule must be pre-armed via /consume 104
            if await store.get_powerup_ready(attacker.id, "smoke"):
                await store.set_powerup_ready(attacker.id, "smoke", False)
                remaining = 0
                bypassed_cd = True
        if remaining > 0:
            minutes = int(remaining // 60)
            seconds = int(remaining % 60)
            await interaction.response.send_message(
                f"Cooldown: you can use this weapon on {target.mention} again in **{minutes}m {seconds}s**.",
                ephemeral=True,
            )
            return

        target_bal = await store.get_balance(target.id)
        weapon_cfg = WEAPONS[weapon_id]
        amount = random.randint(weapon_cfg["min"], weapon_cfg["max"])

        amount = min(amount, target_bal)

        if amount <= 0:
            await interaction.response.send_message(f"{target.mention} is broke. Nothing to steal.", ephemeral=True)
            return

        await store.transfer(target.id, attacker.id, amount)
        self._set_cooldown(attacker.id, target.id, weapon_id)

        line = random.choice(FUNNY_LINES[weapon_id]).format(
            attacker=attacker.mention, target=target.mention, amount=amount
        )

        # Baby Oil: double-hit for Dildo (must be armed via /consume 106)
        if weapon_id == "103" and await store.get_powerup_ready(attacker.id, "baby_oil"):
            await store.set_powerup_ready(attacker.id, "baby_oil", False)
            remaining_bal = await store.get_balance(target.id)
            if remaining_bal > 0:
                second_amount = max(1, int(amount * 0.5))
                second_amount = min(second_amount, remaining_bal)
                if second_amount > 0:
                    await store.transfer(target.id, attacker.id, second_amount)
                    line += f"\n<:babyoil:1468996586091843615> Baby Oil consumed — bonus bonk for ${second_amount}."

        if bypassed_cd:
            line += "\n🫧 Smoke Ampoule consumed — no cooldown for this strike."
        if defense_bypassed:
            line += "\n🤫 Silencer Kit consumed — defenses ignored."

        embed = discord.Embed(
            title=f"{weapon_cfg['emoji']} {weapon_cfg['name']} used!",
            description=line,
            color=discord.Color.dark_gold(),
        )
        embed.set_footer(text=f"Cooldown vs {target.display_name}: {weapon_cfg['cooldown']//60:.0f} minutes")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="stab", description="Use your knife (ID 101) on someone. 25m cooldown per target.")
    async def stab(self, interaction: discord.Interaction, target: discord.Member):
        await self._attack(interaction, "101", target)

    @app_commands.command(name="shoot", description="Use your pistol (ID 102) on someone. 35m cooldown per target.")
    async def shoot(self, interaction: discord.Interaction, target: discord.Member):
        await self._attack(interaction, "102", target)

    @app_commands.command(name="dildofy", description="Bonk with the dildo (ID 103). 45m cooldown per target.")
    async def dildofy(self, interaction: discord.Interaction, target: discord.Member):
        await self._attack(interaction, "103", target)

    @app_commands.command(
        name="rob",
        description="Try to rob someone with your bare hands (50/50). You might lose money if it fails.",
    )
    @app_commands.describe(target="The user you want to rob")
    async def rob(self, interaction: discord.Interaction, target: discord.Member):
        if not await self._check_channel(interaction):
            return
        attacker = interaction.user
        if target.id == attacker.id:
            await interaction.response.send_message("You can't rob yourself.", ephemeral=True)
            return
        if target.bot:
            await interaction.response.send_message("You can't rob bots.", ephemeral=True)
            return

        remaining = self._hand_cd_remaining(attacker.id, target.id)
        if remaining > 0:
            m = int(remaining // 60)
            s = int(remaining % 60)
            await interaction.response.send_message(
                f"Hand robbery cooldown vs {target.mention}: **{m}m {s}s** remaining.",
                ephemeral=True,
            )
            return

        self._set_hand_cd(attacker.id, target.id)

        success_chance = 0.5
        glove_used = False
        # Sticky Gloves power-up for barehand robbery (must be armed via /consume 204)
        if await store.get_powerup_ready(attacker.id, "gloves"):
            await store.set_powerup_ready(attacker.id, "gloves", False)
            success_chance = 0.85
            glove_used = True

        success = random.random() < success_chance
        if success:
            target_bal = await store.get_balance(target.id)
            amount = random.randint(30, 120)
            amount = min(amount, target_bal)
            if amount > 0:
                await store.transfer(target.id, attacker.id, amount)
        else:
            attacker_bal = await store.get_balance(attacker.id)
            amount = random.randint(20, 90)
            amount = min(amount, attacker_bal)
            if amount > 0:
                await store.transfer(attacker.id, target.id, amount)

        if success and amount > 0:
            desc = f"{attacker.mention} clumsily but successfully lifted **${amount}** from {target.mention}."
            color = discord.Color.green()
        elif success and amount == 0:
            desc = f"{attacker.mention} found lint. {target.mention} had nothing to steal."
            color = discord.Color.gold()
        elif not success and amount > 0:
            desc = f"{attacker.mention} got caught and paid **${amount}** to {target.mention} as \"apology fees.\""
            color = discord.Color.red()
        else:
            desc = f"{attacker.mention} failed miserably, but both were broke so nothing changed."
            color = discord.Color.gold()

        if glove_used:
            desc += " <:gloves:1468996783228190864> Sticky Gloves burned for 85% odds."

        embed = discord.Embed(title="Barehand Robbery", description=desc, color=color)
        embed.set_footer(text="Cooldown: 5 minutes per target")
        await interaction.response.send_message(embed=embed)

    async def _activate_defense(self, interaction: discord.Interaction, defense_key: str):
        user = interaction.user
        cfg = DEFENSES[defense_key]
        qty = await store.get_item_quantity(user.id, cfg["item"])
        if qty < 1:
            await interaction.response.send_message("You don't own this defense item. Buy it first.", ephemeral=True)
            return
        now = int(time.time())
        active_until, cooldown_until = await store.get_defense_state(user.id, defense_key)
        if cooldown_until > now:
            remaining = cooldown_until - now
            minutes = int(remaining // 60)
            seconds = int(remaining % 60)
            await interaction.response.send_message(
                f"Defense on cooldown. Try again in **{minutes}m {seconds}s**.", ephemeral=True
            )
            return
        new_active = now + cfg["duration"]
        new_cd = now + cfg["cooldown"]
        await store.set_defense_state(user.id, defense_key, new_active, new_cd)
        embed = discord.Embed(
            title="Defense Activated",
            description=f"{cfg['emoji']} Active for {cfg['duration']//60} minutes. Cooldown 60 minutes.",
            color=discord.Color.green(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="consume", description="Activate a defense or power-up (201-203 or 104-106,204).")
    @app_commands.describe(item_id="IDs: 201 spicy, 202 bang, 203 chastity, 104 smoke, 105 silencer, 106 baby oil, 204 gloves")
    async def consume(self, interaction: discord.Interaction, item_id: str):
        if not await self._check_channel(interaction):
            return
        raw = item_id.strip()
        defense_map = {"201": "spicy", "202": "bang", "203": "chastity"}
        power_map = {"104": "smoke", "105": "silencer", "106": "baby_oil", "204": "gloves"}

        if raw in defense_map:
            await self._activate_defense(interaction, defense_map[raw])
            return

        if raw in power_map:
            key = power_map[raw]
            qty = await store.get_item_quantity(interaction.user.id, raw)
            if qty < 1:
                await interaction.response.send_message("You don't own that item. Buy it first.", ephemeral=True)
                return
            consumed = await store.consume_item(interaction.user.id, raw)
            if not consumed:
                await interaction.response.send_message("No charges left to consume.", ephemeral=True)
                return
            await store.set_powerup_ready(interaction.user.id, key, True)
            names = {
                "smoke": "Smoke Ampoule armed: next Knife ignores cooldown.",
                "silencer": "Silencer Kit armed: next Pistol bypasses defenses.",
                "baby_oil": "Baby Oil armed: next Dildo hits twice (second at 50%).",
                "gloves": "Sticky Gloves armed: next barehand robbery has 85% success.",
            }
            embed = discord.Embed(
                title="Power-Up Armed",
                description=names.get(key, "Ready for next use."),
                color=discord.Color.orange(),
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        await interaction.response.send_message("Invalid ID. Use 201-203 for defenses or 104-106,204 for power-ups.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(RobberyCog(bot))
