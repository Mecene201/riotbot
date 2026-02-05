import asyncio
import random
from typing import Dict, Optional, Tuple, List

import discord
from discord import app_commands
from discord.ext import commands

from .economy_store import EconomyStore

store = EconomyStore()


# --------- Helpers ----------

CHOICES = {
    "rock": "<:rock:1468854663402229905> Rock",
    "paper": "📄 Paper",
    "scissors": "✂️ Scissors",
}


def hand_value(cards: list[str]) -> int:
    total = 0
    aces = 0
    for card in cards:
        rank = card[:-1]
        if rank in {"J", "Q", "K"}:
            total += 10
        elif rank == "A":
            aces += 1
            total += 11
        else:
            total += int(rank)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total

SUIT_EMOJI = {
    "♦": "<:diamond:1468851806699524106>",
    "♠": "<:spade:1468850606205567108>",
    "♣": "<:club:1468850353066872936>",
    "♥": "<:heart:1468849975256551619>",
}


def card_str(card: str) -> str:
    rank, suit = card[:-1], card[-1]
    suit_emoji = SUIT_EMOJI.get(suit, suit)
    return f"`{rank}`{suit_emoji}"


def hand_str(cards: list[str]) -> str:
    return " ".join(card_str(c) for c in cards)


def blackjack_state_embed(player_name: str, hand: list[str], dealer_show: str, value: int) -> discord.Embed:
    embed = discord.Embed(title="Blackjack", color=discord.Color.blurple())
    embed.add_field(name=f"{player_name}'s Hand", value=f"{hand_str(hand)}\nValue: **{value}**", inline=False)
    embed.add_field(name="Dealer Shows", value=card_str(dealer_show), inline=False)
    embed.set_footer(text="Hit or Stand")
    return embed


def new_deck() -> list[str]:
    suits = ["♠", "♥", "♦", "♣"]
    ranks = ["A"] + [str(n) for n in range(2, 11)] + ["J", "Q", "K"]
    deck = [f"{r}{s}" for r in ranks for s in suits]
    random.shuffle(deck)
    return deck


# --------- RPS Views ----------


class RPSAcceptView(discord.ui.View):
    def __init__(self, challenger: discord.Member, opponent: discord.Member, wager: int, resolver):
        super().__init__(timeout=45)
        self.challenger = challenger
        self.opponent = opponent
        self.wager = wager
        self.resolver = resolver

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message("Only the challenged player can accept.", ephemeral=True)
            return
        self.stop()
        await self.resolver(True, interaction)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message("Only the challenged player can decline.", ephemeral=True)
            return
        self.stop()
        await self.resolver(False, interaction)

    async def on_timeout(self) -> None:
        # Auto-decline on timeout
        await self.resolver(False, None)


class RPSPlayView(discord.ui.View):
    def __init__(self, players: tuple[int, int], resolver):
        super().__init__(timeout=30)
        self.players = set(players)
        self.choices: Dict[int, str] = {}
        self.resolver = resolver

    async def _call_resolver(self, choices, reason=None):
        result = self.resolver(choices, reason)
        if asyncio.iscoroutine(result):
            await result

    async def _choose(self, interaction: discord.Interaction, choice: str):
        if interaction.user.id not in self.players:
            await interaction.response.send_message("You're not in this game.", ephemeral=True)
            return
        self.choices[interaction.user.id] = choice
        await interaction.response.send_message(f"You picked {CHOICES[choice]}.", ephemeral=True)
        if len(self.choices) == len(self.players):
            self.stop()
            await self._call_resolver(self.choices, None)

    @discord.ui.button(label="🪨 Rock", style=discord.ButtonStyle.secondary)
    async def rock(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._choose(interaction, "rock")

    @discord.ui.button(label="📄 Paper", style=discord.ButtonStyle.secondary)
    async def paper(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._choose(interaction, "paper")

    @discord.ui.button(label="✂️ Scissors", style=discord.ButtonStyle.secondary)
    async def scissors(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._choose(interaction, "scissors")

    async def on_timeout(self) -> None:
        await self._call_resolver(self.choices, "timeout")


# --------- Blackjack Views ----------


class HitStandView(discord.ui.View):
    def __init__(self, player_id: int):
        super().__init__(timeout=45)
        self.player_id = player_id
        self.choice: Optional[str] = None

    async def _handle(self, interaction: discord.Interaction, action: str):
        if interaction.user.id != self.player_id:
            await interaction.response.send_message("Not your turn.", ephemeral=True)
            return
        self.choice = action
        self.stop()
        # Silent ack to avoid clutter; the main game message will update.
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.success)
    async def hit(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._handle(interaction, "hit")

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.secondary)
    async def stand(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._handle(interaction, "stand")

    async def on_timeout(self) -> None:
        self.choice = "timeout"
        self.stop()


# --------- Cog ----------


class GamesCog(commands.Cog):
    """Economy games: RPS and Blackjack."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ----- RPS -----
    @app_commands.command(name="rps", description="Rock Paper Scissors. Solo (vs bot) or challenge a player with a wager.")
    @app_commands.describe(opponent="Leave empty to play the bot", wager="Wager amount (>=1)")
    async def rps(self, interaction: discord.Interaction, wager: app_commands.Range[int, 1, 1_000_000], opponent: Optional[discord.Member] = None):
        challenger = interaction.user
        await store.ensure_account(challenger.id)

        # Solo vs bot
        if opponent is None:
            bal = await store.get_balance(challenger.id)
            if bal < wager:
                await interaction.response.send_message("Insufficient funds.", ephemeral=True)
                return
            view = RPSPlayView((challenger.id,), resolver=lambda choices, reason: None)
            pick_embed = discord.Embed(
                title="Rock · Paper · Scissors",
                description="Pick your move:",
                color=discord.Color.blurple(),
            )
            await interaction.response.send_message(embed=pick_embed, view=view, ephemeral=True)

            def resolve_single(choices, reason):
                pass

            async def wait_and_score():
                await view.wait()
                if not view.choices:
                    await interaction.followup.send("Timed out. No wager changed.", ephemeral=True)
                    return
                player_choice = next(iter(view.choices.values()))
                bot_choice = random.choice(list(CHOICES.keys()))
                outcome = result_rps(player_choice, bot_choice)
                if outcome == "win":
                    await store.change_balance(challenger.id, wager)
                elif outcome == "lose":
                    await store.change_balance(challenger.id, -wager)
                bot_mention = interaction.client.user.mention if interaction.client.user else "Bot"
                embed = format_rps_result(challenger.mention, bot_mention, player_choice, bot_choice, outcome, wager, solo=True)
                await interaction.followup.send(embed=embed)

            self.bot.loop.create_task(wait_and_score())
            return

        # Duel
        if opponent.bot:
            await interaction.response.send_message("You cannot challenge a bot.", ephemeral=True)
            return
        if opponent.id == challenger.id:
            await interaction.response.send_message("You cannot challenge yourself.", ephemeral=True)
            return

        if await store.get_balance(challenger.id) < wager:
            await interaction.response.send_message("You lack the funds for that wager.", ephemeral=True)
            return
        if await store.get_balance(opponent.id) < wager:
            await interaction.response.send_message(f"{opponent.display_name} lacks the funds for that wager.", ephemeral=True)
            return

        # ask for acceptance
        async def resolve_accept(accepted: bool, ack_interaction: Optional[discord.Interaction]):
            if not accepted:
                if ack_interaction:
                    await ack_interaction.response.send_message("Challenge declined.", ephemeral=True)
                await interaction.followup.send(f"{opponent.mention} declined or timed out.", ephemeral=True)
                return
            # accepted; start game
            if ack_interaction and not ack_interaction.response.is_done():
                await ack_interaction.response.send_message("Challenge accepted. Game starting!", ephemeral=True)
            play_view = RPSPlayView((challenger.id, opponent.id), resolver=lambda c, reason: None)
            pick_embed = discord.Embed(
                title="Rock · Paper · Scissors",
                description=f"{challenger.mention} vs {opponent.mention}\nPick your move:",
                color=discord.Color.blurple(),
            )
            await interaction.followup.send(embed=pick_embed, view=play_view)

            async def finish():
                await play_view.wait()
                choices = play_view.choices
                # Timeout handling
                if len(choices) < 2:
                    # determine who failed
                    missing = challenger if challenger.id not in choices else opponent
                    winner = opponent if missing == challenger else challenger
                    await store.transfer(missing.id, winner.id, wager)
                    await interaction.followup.send(
                        f"{missing.mention} failed to play in time. {winner.mention} wins ${wager} by forfeit."
                    )
                    return
                p_choice = choices[challenger.id]
                o_choice = choices[opponent.id]
                outcome = result_rps(p_choice, o_choice)
                if outcome == "win":
                    await store.transfer(opponent.id, challenger.id, wager)
                elif outcome == "lose":
                    await store.transfer(challenger.id, opponent.id, wager)
                embed = format_rps_result(challenger.mention, opponent.mention, p_choice, o_choice, outcome, wager)
                await interaction.followup.send(embed=embed)

            self.bot.loop.create_task(finish())

        view = RPSAcceptView(challenger, opponent, wager, resolver=resolve_accept)
        await interaction.response.send_message(
            f"{opponent.mention}, {challenger.mention} challenged you to RPS for ${wager}. Accept?",
            view=view,
        )

    # ----- Blackjack -----
    @app_commands.command(name="blackjack", description="Blackjack vs bot or another player with a wager.")
    @app_commands.describe(opponent="Leave empty to play the bot", wager="Wager amount (>=1)")
    async def blackjack(self, interaction: discord.Interaction, wager: app_commands.Range[int, 1, 1_000_000], opponent: Optional[discord.Member] = None):
        player = interaction.user
        await store.ensure_account(player.id)
        if await store.get_balance(player.id) < wager:
            await interaction.response.send_message("Insufficient funds for that wager.", ephemeral=True)
            return

        # Solo vs bot dealer
        if opponent is None:
            deck = new_deck()
            player_hand = [deck.pop(), deck.pop()]
            dealer_hand = [deck.pop(), deck.pop()]

            # send initial message
            view = HitStandView(player.id)
            embed = blackjack_state_embed(player.display_name, player_hand, dealer_hand[0], hand_value(player_hand))
            await interaction.response.send_message(embed=embed, view=view)
            message = await interaction.original_response()

            player_busted = False
            while True:
                await view.wait()
                action = view.choice or "timeout"
                if action == "timeout":
                    await store.change_balance(player.id, -wager)
                    await message.edit(content=f"Timed out. You forfeit ${wager}.", view=None)
                    return
                if action == "hit":
                    player_hand.append(deck.pop())
                    val = hand_value(player_hand)
                    if val > 21:
                        player_busted = True
                        break
                    view = HitStandView(player.id)
                    embed = blackjack_state_embed(player.display_name, player_hand, dealer_hand[0], val)
                    await message.edit(content=None, embed=embed, view=view)
                    continue
                if action == "stand":
                    break

            # dealer plays
            dealer_value = hand_value(dealer_hand)
            while dealer_value < 17:
                dealer_hand.append(deck.pop())
                dealer_value = hand_value(dealer_hand)

            player_value = hand_value(player_hand)
            result = compare_blackjack(player_value, dealer_value)
            if player_busted:
                result = "dealer"
            if result == "player":
                await store.change_balance(player.id, wager)
            elif result == "dealer":
                await store.change_balance(player.id, -wager)

            embed = format_blackjack_result(player.mention, player_hand, player_value, dealer_hand, dealer_value, result, wager)
            await message.edit(content=None, embed=embed, view=None)
            return

        # Two-player blackjack
        if opponent.bot:
            await interaction.response.send_message("You cannot challenge a bot.", ephemeral=True)
            return
        if opponent.id == player.id:
            await interaction.response.send_message("You cannot challenge yourself.", ephemeral=True)
            return
        if await store.get_balance(opponent.id) < wager:
            await interaction.response.send_message(f"{opponent.display_name} lacks the funds for that wager.", ephemeral=True)
            return

        async def start_blackjack_pvp():
            deck = new_deck()
            hands: Dict[int, List[str]] = {
                player.id: [deck.pop(), deck.pop()],
                opponent.id: [deck.pop(), deck.pop()],
            }

            async def take_turn(user_id: int):
                while True:
                    hand = hands[user_id]
                    value = hand_value(hand)
                    if value >= 21:
                        break
                    view = HitStandView(user_id)
                    embed = blackjack_state_embed(f"<@{user_id}>", hand, "??", value)
                    await interaction.followup.send(embed=embed, view=view)
                    await view.wait()
                    action = view.choice or "timeout"
                    if action == "timeout":
                        loser = user_id
                        winner = opponent.id if user_id == player.id else player.id
                        await store.transfer(loser, winner, wager)
                        await interaction.followup.send(
                            f"<@{user_id}> timed out. <@{winner}> wins ${wager} by forfeit."
                        )
                        return "forfeit"
                    if action == "hit":
                        hand.append(deck.pop())
                        continue
                    if action == "stand":
                        break
                return "done"

            res = await take_turn(player.id)
            if res == "forfeit":
                return
            res = await take_turn(opponent.id)
            if res == "forfeit":
                return

            p_val = hand_value(hands[player.id])
            o_val = hand_value(hands[opponent.id])
            result = compare_blackjack(p_val, o_val)
            if result == "player":
                await store.transfer(opponent.id, player.id, wager)
            elif result == "dealer":  # opponent wins
                await store.transfer(player.id, opponent.id, wager)

            embed = format_blackjack_pvp_result(
                player.mention,
                opponent.mention,
                hands[player.id],
                p_val,
                hands[opponent.id],
                o_val,
                result,
                wager,
            )
            await interaction.followup.send(embed=embed)

        async def resolve_accept(accepted: bool, ack: Optional[discord.Interaction]):
            if not accepted:
                if ack and not ack.response.is_done():
                    await ack.response.send_message("Challenge declined.", ephemeral=True)
                await interaction.followup.send(f"{opponent.mention} declined or timed out.", ephemeral=True)
                return
            if ack and not ack.response.is_done():
                await ack.response.send_message("Challenge accepted. Game starting!", ephemeral=True)
            await start_blackjack_pvp()

        view = RPSAcceptView(player, opponent, wager, resolver=resolve_accept)
        await interaction.response.send_message(
            f"{opponent.mention}, {player.mention} challenged you to Blackjack for ${wager}. Accept?",
            view=view,
        )


# --------- RPS helpers ----------


def result_rps(p1: str, p2: str) -> str:
    if p1 == p2:
        return "tie"
    beats = {"rock": "scissors", "scissors": "paper", "paper": "rock"}
    if beats[p1] == p2:
        return "win"
    return "lose"


def format_rps_result(p1_name: str, p2_name: str, p1_choice: str, p2_choice: str, outcome: str, wager: int, solo: bool = False) -> discord.Embed:
    embed = discord.Embed(color=discord.Color.blurple(), title="Rock · Paper · Scissors")
    embed.add_field(name=p1_name, value=CHOICES[p1_choice], inline=True)
    embed.add_field(name=p2_name, value=CHOICES[p2_choice], inline=True)
    if outcome == "tie":
        embed.description = "It's a tie. No money exchanged."
    elif outcome == "win":
        embed.description = f"{p1_name} wins ${wager}."
    else:
        embed.description = f"{p2_name} wins ${wager}."
    return embed


# --------- Blackjack helpers ----------


def compare_blackjack(player_val: int, dealer_val: int) -> str:
    if player_val > 21 and dealer_val > 21:
        return "push"
    if player_val > 21:
        return "dealer"
    if dealer_val > 21:
        return "player"
    if player_val > dealer_val:
        return "player"
    if dealer_val > player_val:
        return "dealer"
    return "push"


def format_blackjack_result(player_name: str, p_hand: list[str], p_val: int, d_hand: list[str], d_val: int, result: str, wager: int) -> str:
    embed = discord.Embed(title="Blackjack Result", color=discord.Color.green() if result == "player" else discord.Color.red() if result == "dealer" else discord.Color.gold())
    embed.add_field(name="Your Hand", value=f"{hand_str(p_hand)}\nValue: **{p_val}**", inline=False)
    embed.add_field(name="Dealer Hand", value=f"{hand_str(d_hand)}\nValue: **{d_val}**", inline=False)
    if result == "player":
        embed.description = f"{player_name} wins ${wager}!"
    elif result == "dealer":
        embed.description = f"{player_name} loses ${wager}."
    else:
        embed.description = "Push. No money exchanged."
    return embed


def format_blackjack_pvp_result(p1: str, p2: str, h1: list[str], v1: int, h2: list[str], v2: int, result: str, wager: int) -> str:
    embed = discord.Embed(title="Blackjack Result", color=discord.Color.green() if result == "player" else discord.Color.red() if result == "dealer" else discord.Color.gold())
    embed.add_field(name=p1, value=f"{hand_str(h1)}\nValue: **{v1}**", inline=False)
    embed.add_field(name=p2, value=f"{hand_str(h2)}\nValue: **{v2}**", inline=False)
    if result == "player":
        embed.description = f"{p1} wins ${wager}."
    elif result == "dealer":
        embed.description = f"{p2} wins ${wager}."
    else:
        embed.description = "Push. No money exchanged."
    return embed


async def setup(bot: commands.Bot):
    await bot.add_cog(GamesCog(bot))
