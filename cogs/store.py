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


ITEMS = {
    "101": {
        "name": "Knife",
        "price": 500,
        "emoji": "<a:knife:1468984581133959278>",
        "unique": True,
        "aliases": ["knife"],
        "desc": "",
    },
    "102": {
        "name": "Pistol",
        "price": 1000,
        "emoji": "<a:gun:1468987304415592489>",
        "unique": True,
        "aliases": ["pistol"],
        "desc": "",
    },
    "103": {"name": "Dildo", "price": 1500, "emoji": "🍆", "unique": True, "aliases": ["dildo"], "desc": ""},
    "104": {
        "name": "Smoke Ampoule",
        "price": 700,
        "emoji": "🫧",
        "unique": False,
        "aliases": ["smoke", "ampoule", "knife-reset"],
        "desc": "Consumable — lets Knife ignore its cooldown for one attack.",
    },
    "105": {
        "name": "Silencer Kit",
        "price": 600,
        "emoji": "🤫",
        "unique": False,
        "aliases": ["silencer", "pistol-sneak"],
        "desc": "Consumable — next Pistol attack ignores defenses.",
    },
    "106": {
        "name": "Baby Oil",
        "price": 900,
        "emoji": "<:babyoil:1468996586091843615>",
        "unique": False,
        "aliases": ["oil", "baby", "dildo-double"],
        "desc": "Consumable — Dildo strikes twice; second hit at 50% value.",
    },
    "301": {
        "name": "Ring Pop",
        "price": 500,
        "emoji": "<:ringpop:1469001234017947891>",
        "unique": False,
        "aliases": ["ringpop", "ring pop"],
        "desc": "Sweet starter ring for proposals.",
    },
    "302": {
        "name": "Diamond Ring",
        "price": 1000,
        "emoji": "<:diamondring:1469001069173674015>",
        "unique": False,
        "aliases": ["diamond", "diamond ring"],
        "desc": "Shiny mid-tier proposal ring.",
    },
    "303": {
        "name": "Emerald Ring",
        "price": 5000,
        "emoji": "<:emeraldring:1469001438486200330>",
        "unique": False,
        "aliases": ["emerald", "emerald ring"],
        "desc": "Lux emerald ring for premium proposals.",
    },
    "204": {
        "name": "Sticky Gloves",
        "price": 500,
        "emoji": "<:gloves:1468996783228190864>",
        "unique": False,
        "aliases": ["gloves", "sticky"],
        "desc": "Consumable — next barehand robbery chance rises to 85%.",
    },
    "201": {
        "name": "Spicy Cologne",
        "price": 300,
        "emoji": "🌶️",
        "unique": False,
        "aliases": ["cologne", "spicy"],
        "desc": "Blocks knife attacks for 5m when activated (1h cooldown).",
    },
    "202": {
        "name": "Bang Flag Jammer",
        "price": 400,
        "emoji": "🏴‍☠️",
        "unique": False,
        "aliases": ["bang", "flag", "jammer"],
        "desc": "Blocks pistol attacks for 3m when activated (1h cooldown).",
    },
    "203": {
        "name": "Chastity Onesie",
        "price": 500,
        "emoji": "🩱",
        "unique": False,
        "aliases": ["chastity", "onesie"],
        "desc": "Blocks dildo attacks for 4m when activated (1h cooldown).",
    },
}

SECTIONS = {
    "weapons": ["101", "102", "103"],
    "defenses": ["201", "202", "203"],
    # Price-ordered
    "powerups": ["204", "105", "104", "106"],
    "rings": ["301", "302", "303"],
}


def build_store_embed(section: str) -> discord.Embed:
    title_map = {
        "weapons": "Riot's Market — Weapons",
        "defenses": "Riot's Market — Defenses",
        "powerups": "Riot's Market — Power-Ups",
        "rings": "Riot's Market — Rings",
    }
    color_map = {
        "weapons": discord.Color.orange(),
        "defenses": discord.Color.teal(),
        "powerups": discord.Color.purple(),
        "rings": discord.Color.gold(),
    }
    title = title_map.get(section, "Riot's Market")
    color = color_map.get(section, discord.Color.blurple())
    embed = discord.Embed(title=title, color=color)
    for key in SECTIONS[section]:
        item = ITEMS[key]
        embed.add_field(
            name=f"{item['emoji']} {item['name']}",
            value=f"ID: `{key}` • Price: 💵${item['price']}\n{item.get('desc', '')}",
            inline=False,
        )
    embed.set_footer(text="Use /buy <ID> to purchase")
    return embed


class StoreSectionView(discord.ui.View):
    def __init__(self, default_section: str = "weapons"):
        super().__init__(timeout=180)
        self.current = default_section

    @discord.ui.select(
        placeholder="Choose a section",
        options=[
            discord.SelectOption(label="Weapons", value="weapons", emoji="⚔️"),
            discord.SelectOption(label="Defenses", value="defenses", emoji="🛡️"),
            discord.SelectOption(label="Power-Ups", value="powerups", emoji="✨"),
            discord.SelectOption(label="Rings", value="rings", emoji="💍"),
        ],
    )
    async def select_section(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.current = select.values[0]
        embed = build_store_embed(self.current)
        await interaction.response.edit_message(embed=embed, view=self)


class StoreCog(commands.Cog):
    """Riot's Market: buy items with your cash."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="store", description="Browse Riot's Market.")
    async def store_cmd(self, interaction: discord.Interaction):
        if not await _check_channel(interaction):
            return
        view = StoreSectionView(default_section="weapons")
        embed = build_store_embed("weapons")
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name="buy", description="Buy an item from Riot's Market.")
    @app_commands.describe(item_id="Type the item ID: 101-106 weapons/powerups, 201-204 defenses/gloves, 301-303 rings")
    async def buy_cmd(self, interaction: discord.Interaction, item_id: str):
        if not await _check_channel(interaction):
            return
        raw = item_id.strip()
        item_key = None
        if raw in ITEMS:
            item_key = raw
        else:
            lowered = raw.lower()
            for k, data in ITEMS.items():
                if lowered in data.get("aliases", []):
                    item_key = k
                    break
        if item_key is None:
            await interaction.response.send_message(
                "Item not found. Use `/store` and the dropdown to see available IDs.",
                ephemeral=True,
            )
            return

        item = ITEMS[item_key]

        if item.get("unique"):
            current = await store.get_inventory(interaction.user.id)
            if item_key in current and current[item_key] > 0:
                await interaction.response.send_message(
                    f"You already own {item['emoji']} {item['name']}. Unique items can only be purchased once.",
                    ephemeral=True,
                )
                return
            quantity = 1
        else:
            quantity = 1  # stackable via multiple purchases

        total_cost = item["price"] * quantity
        balance = await store.get_balance(interaction.user.id)

        if balance < total_cost:
            shortage = total_cost - balance
            await interaction.response.send_message(
                f"Not enough cash. You still need **${shortage}**.",
                ephemeral=True,
            )
            return

        await store.change_balance(interaction.user.id, -total_cost)
        await store.add_item(interaction.user.id, item_key, quantity)

        embed = discord.Embed(
            title="Purchase Successful",
            description=f"{interaction.user.mention} bought **{quantity}× {item['emoji']} {item['name']}** for 💵${total_cost}.",
            color=discord.Color.green(),
        )
        new_bal = await store.get_balance(interaction.user.id)
        embed.set_footer(text=f"New balance: 💵${new_bal}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="inventory", description="View your inventory.")
    async def inventory_cmd(self, interaction: discord.Interaction):
        if not await _check_channel(interaction):
            return
        inv = await store.get_inventory(interaction.user.id)
        embed = discord.Embed(title=f"{interaction.user.display_name}'s Inventory", color=discord.Color.blurple())
        if not inv:
            embed.description = "Empty. Visit `/store` to buy something."
        else:
            lines = []
            for key, qty in inv.items():
                item = ITEMS.get(key, {"name": key.title(), "emoji": "📦"})
                lines.append(f"{item['emoji']} {item['name']} — **{qty}**")
            embed.description = "\n".join(lines)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(StoreCog(bot))
