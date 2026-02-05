# cogs/ticket.py

import re
import sqlite3
import io
import discord
from discord import app_commands
from discord.ext import commands
from discord.ui import View, Button, Modal, TextInput, Select
from typing import Optional

# Regex to extract opener ID from channel topic
TOPIC_RE = re.compile(r"Ticket for <@!?\d+> \(ID: (\d+)\)")

DB_FILE = "ticket.db"
ISSUE_CHOICES = {
    "tournament": ("Tournament", "Tournament signup, schedule, or bracket help"),
    "report": ("Report", "Report a user, bug, or rule issue"),
    "feedback": ("Feedback", "Share feedback about the server/bot"),
    "suggestions": ("Suggestions", "Offer a new feature or idea"),
}
ISSUE_COLUMNS = {
    "tournament": "tournament_role_id",
    "report": "report_role_id",
    "feedback": "feedback_role_id",
    "suggestions": "suggestions_role_id",
}

# ─── Modal for "Close with Reason" ───────────────────────────────────
class CloseReasonModal(Modal, title="Close Ticket – Provide a Reason"):
    reason = TextInput(
        label="Reason for closing",
        style=discord.TextStyle.paragraph,
        placeholder="Enter the reason…"
    )
    def __init__(self, cog: "Ticket"):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog._close(interaction, reason=self.reason.value)

# ─── Views ──────────────────────────────────────────────────────────
class SupportPromptView(View):
    def __init__(self, cog: "Ticket"):
        super().__init__(timeout=None)
        self.cog = cog
        # Present the dropdown directly in the support panel message
        self.add_item(TicketIssueSelect(cog))

class UnclaimView(View):
    def __init__(self, cog: "Ticket"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="🔄 Unclaim Ticket",
        style=discord.ButtonStyle.secondary,
        custom_id="ticket_unclaim"
    )
    async def unclaim(self, interaction: discord.Interaction, button: Button):
        if not self.cog._is_staff(interaction.user):
            return await interaction.response.send_message("❌ No permission.", ephemeral=True)
        try:
            await interaction.message.unpin()
        except:
            pass
        await interaction.message.edit(content="🎟️ Ticket unclaimed", view=TicketActionView(self.cog))
        await interaction.response.defer()

    @discord.ui.button(
        label="🔒 Close Ticket",
        style=discord.ButtonStyle.secondary,
        custom_id="ticket_close2"
    )
    async def close2(self, interaction: discord.Interaction, button: Button):
        await self.cog._close(interaction)

class TicketActionView(View):
    def __init__(self, cog: "Ticket"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="✅ Claim Ticket",
        style=discord.ButtonStyle.secondary,
        custom_id="ticket_claim"
    )
    async def claim(self, interaction: discord.Interaction, button: Button):
        if not self.cog._is_staff(interaction.user):
            return await interaction.response.send_message("❌ No permission.", ephemeral=True)
        try:
            await interaction.message.pin()
        except:
            pass
        await interaction.message.edit(
            content=f"🎟️ Ticket claimed by {interaction.user.mention}",
            view=UnclaimView(self.cog)
        )
        await interaction.response.defer()

    @discord.ui.button(
        label="🔒 Close Ticket",
        style=discord.ButtonStyle.secondary,
        custom_id="ticket_close"
    )
    async def close(self, interaction: discord.Interaction, button: Button):
        await self.cog._close(interaction)

    @discord.ui.button(
        label="🔒 Close with Reason",
        style=discord.ButtonStyle.secondary,
        custom_id="ticket_close_reason"
    )
    async def close_with_reason(self, interaction: discord.Interaction, button: Button):
        if self.cog._is_staff(interaction.user):
            await interaction.response.send_modal(CloseReasonModal(self.cog))
        else:
            await interaction.response.send_message("❌ Only staff can close with reason.", ephemeral=True)

class TranscriptView(View):
    def __init__(self, cog: "Ticket", guild_id: int=None, opener_id: int=None):
        super().__init__(timeout=None)
        self.cog = cog
        self.key = (guild_id, opener_id)

    @discord.ui.button(
        label="📄 Download Transcript",
        style=discord.ButtonStyle.secondary,
        custom_id="transcript_button"
    )
    async def send_transcript(self, interaction: discord.Interaction, button: Button):
        transcript = self.cog._transcripts.get(self.key)
        if not transcript:
            return await interaction.response.send_message("❌ Transcript not found.", ephemeral=True)
        file = discord.File(io.StringIO(transcript), filename="transcript.txt")
        await interaction.response.send_message("Here’s your transcript:", file=file, ephemeral=True)

class TicketIssueSelect(Select):
    def __init__(self, cog: "Ticket"):
        options = [
            discord.SelectOption(label=label, value=key, description=desc)
            for key, (label, desc) in ISSUE_CHOICES.items()
        ]
        super().__init__(
            placeholder="Choose what this ticket is about",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="ticket_issue_select"
        )
        self.cog = cog

    async def callback(self, interaction: discord.Interaction):
        issue_value = self.values[0]
        # Use followup because the original response (the dropdown) already exists
        await interaction.response.defer(ephemeral=True)
        await self.cog._create_and_post(interaction, issue_type=issue_value, respond_in_followup=True)
        # Reset the dropdown state for the next user/use
        try:
            await interaction.message.edit(view=TicketIssueView(self.cog))
        except Exception:
            pass

class TicketIssueView(View):
    def __init__(self, cog: "Ticket"):
        super().__init__(timeout=None)
        self.add_item(TicketIssueSelect(cog))

# ─── Cog ────────────────────────────────────────────────────────────
class Ticket(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db  = sqlite3.connect(DB_FILE)
        self._ensure_table()
        self._transcripts: dict[tuple[int,int], str] = {}
        # register views so they persist
        bot.add_view(SupportPromptView(self))
        bot.add_view(TicketActionView(self))
        bot.add_view(UnclaimView(self))
        bot.add_view(TranscriptView(self))

    def _issue_label(self, key: Optional[str]) -> str:
        if not key:
            return "General"
        return ISSUE_CHOICES.get(key, (key.title(), ""))[0]

    def _issue_role_mention(self, guild: discord.Guild, key: Optional[str]) -> Optional[str]:
        if not key:
            return "@everyone"
        role = self._get_issue_role(guild, key)
        return role.mention if role else "@everyone"

    def _existing_ticket(self, guild: discord.Guild, user_id: int):
        for ch in guild.text_channels:
            if ch.topic:
                m = TOPIC_RE.match(ch.topic)
                if m and int(m.group(1)) == user_id:
                    return ch
        return None

    def _ensure_table(self):
        cur = self.db.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS ticket_settings (
                guild_id        INTEGER PRIMARY KEY,
                category_id     INTEGER NOT NULL,
                log_channel_id  INTEGER NOT NULL
            )
        """)
        # Ensure additional columns exist
        try:
            cur.execute("PRAGMA table_info(ticket_settings)")
            cols = [r[1] for r in cur.fetchall()]
            if "staff_role_id" not in cols:
                cur.execute("ALTER TABLE ticket_settings ADD COLUMN staff_role_id INTEGER")
            for col in ISSUE_COLUMNS.values():
                if col not in cols:
                    cur.execute(f"ALTER TABLE ticket_settings ADD COLUMN {col} INTEGER")
        except Exception:
            pass
        self.db.commit()

    def _get_settings(self, guild_id: int):
        cur = self.db.cursor()
        cur.execute(
            """
            SELECT category_id, log_channel_id, staff_role_id,
                   tournament_role_id, report_role_id, feedback_role_id, suggestions_role_id
            FROM ticket_settings WHERE guild_id = ?
            """,
            (guild_id,)
        )
        row = cur.fetchone()
        if not row:
            return (None, None, None, None, None, None, None)
        return row

    def _set_settings(self, guild_id: int, category_id: int, log_channel_id: int, staff_role_id: Optional[int]):
        cur = self.db.cursor()
        cur.execute("""
            INSERT INTO ticket_settings(guild_id,category_id,log_channel_id,staff_role_id)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
              category_id=excluded.category_id,
              log_channel_id=excluded.log_channel_id,
              staff_role_id=excluded.staff_role_id
        """, (guild_id, category_id, log_channel_id, staff_role_id))
        self.db.commit()

    def _get_issue_roles(self, guild_id: int) -> dict[str, Optional[int]]:
        row = self._get_settings(guild_id)
        if not row:
            return {}
        return {
            "tournament": row[3],
            "report": row[4],
            "feedback": row[5],
            "suggestions": row[6],
        }

    def _set_issue_roles(
        self,
        guild_id: int,
        tournament: Optional[int],
        report: Optional[int],
        feedback: Optional[int],
        suggestions: Optional[int],
    ):
        cur = self.db.cursor()
        cur.execute("""
            UPDATE ticket_settings SET
              tournament_role_id = ?,
              report_role_id = ?,
              feedback_role_id = ?,
              suggestions_role_id = ?
            WHERE guild_id = ?
        """, (tournament, report, feedback, suggestions, guild_id))
        if cur.rowcount == 0:
            # Insert placeholder row; category/log/staff must already exist, otherwise configure first
            cur.execute("""
                INSERT INTO ticket_settings(
                    guild_id, category_id, log_channel_id, staff_role_id,
                    tournament_role_id, report_role_id, feedback_role_id, suggestions_role_id
                ) VALUES (?, 0, 0, NULL, ?, ?, ?, ?)
            """, (guild_id, tournament, report, feedback, suggestions))
        self.db.commit()

    def _get_issue_role(self, guild: discord.Guild, issue_key: str) -> Optional[discord.Role]:
        rid = self._get_issue_roles(guild.id).get(issue_key)
        return guild.get_role(rid) if rid else None

    def _get_staff_role(self, guild: discord.Guild):
        try:
            _, _, staff_role_id, *_ = self._get_settings(guild.id)
            return guild.get_role(staff_role_id) if staff_role_id else None
        except Exception:
            return None

    def _detect_staff_roles(self, guild: discord.Guild) -> list[discord.Role]:
        # Prefer explicitly configured role if present
        cfg = self._get_staff_role(guild)
        if cfg:
            return [cfg]

        # Otherwise auto-detect likely staff roles by name or permissions
        name_hints = {"staff", "mod", "moderator", "support", "helper"}
        candidates: list[discord.Role] = []
        for role in guild.roles:
            if role.is_default():
                continue
            rname = role.name.lower()
            by_name = any(hint in rname for hint in name_hints)
            perms = role.permissions
            by_perm = any([
                perms.manage_channels,
                perms.manage_messages,
                perms.kick_members,
                perms.ban_members,
            ])
            if by_name or by_perm:
                candidates.append(role)
        # Sort by position (highest first) and take a few to avoid too many overwrites
        candidates.sort(key=lambda r: r.position, reverse=True)
        return candidates[:3]

    def _is_staff(self, member: discord.Member) -> bool:
        # Staff: admin OR manage_channels OR member has any detected staff role
        if member.guild_permissions.administrator:
            return True
        if member.guild_permissions.manage_channels:
            return True
        for role in self._detect_staff_roles(member.guild):
            if role in member.roles:
                return True
        return False

    @commands.Cog.listener()
    async def on_ready(self):
        # re-register views
        self.bot.add_view(SupportPromptView(self))
        self.bot.add_view(TicketActionView(self))
        self.bot.add_view(UnclaimView(self))
        self.bot.add_view(TranscriptView(self))

    async def _start_ticket_flow(self, interaction: discord.Interaction):
        guild, user = interaction.guild, interaction.user
        existing = self._existing_ticket(guild, user.id)
        if existing:
            return await interaction.response.send_message(
                f"❌ You already have a ticket: {existing.mention}", ephemeral=True
            )
        await interaction.response.send_message(
            "Pick what you need help with:",
            view=TicketIssueView(self),
            ephemeral=True
        )

    async def _create_and_post(
        self,
        interaction: discord.Interaction,
        issue_type: Optional[str] = None,
        respond_in_followup: bool = False
    ):
        guild, user = interaction.guild, interaction.user
        # prevent duplicates (race with multiple clicks)
        existing = self._existing_ticket(guild, user.id)
        send = interaction.followup.send if respond_in_followup or interaction.response.is_done() else interaction.response.send_message
        if existing:
            return await send(f"❌ You already have a ticket: {existing.mention}", ephemeral=True)
        category_id, _, staff_role_id, *_ = self._get_settings(guild.id)
        category = guild.get_channel(category_id) if category_id else None
        issue_slug = (issue_type or "general").lower().replace(" ", "-")
        issue_label = self._issue_label(issue_type)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                mention_everyone=True
            )
        }
        # Allow staff roles (configured or auto-detected) to see/send in ticket channels
        for staff_role in self._detect_staff_roles(guild):
            overwrites[staff_role] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True
            )

        channel = await guild.create_text_channel(
            name=f"ticket-{issue_slug}-{user.name}".lower(),
            category=category,
            overwrites=overwrites,
            topic=f"Ticket for {user.mention} (ID: {user.id}) | Issue: {issue_label}"
        )
        embed = discord.Embed(
            title=f"Ticket Opened - {issue_label}",
            description=f"🎟️ **{user.mention}** has opened this ticket.",
            color=discord.Color.blue()
        )
        mention_text = self._issue_role_mention(guild, issue_type)
        allowed = discord.AllowedMentions(
            roles=mention_text != "@everyone",
            everyone=mention_text == "@everyone",
            users=False
        )
        await channel.send(
            content=mention_text,
            embed=embed,
            view=TicketActionView(self),
            allowed_mentions=allowed
        )
        await send(
            f"✅ Your **{issue_label}** ticket has been created: {channel.mention}",
            ephemeral=True
        )

    async def _close(self, interaction: discord.Interaction, reason: str = None):
        # Defer quickly to avoid timeouts
        try:
            await interaction.response.defer(ephemeral=True)
        except:
            pass

        ch = interaction.channel
        # Must be used inside a ticket text channel
        if not isinstance(ch, discord.TextChannel) or not ch.topic:
            return await interaction.followup.send("❌ Use this inside a ticket channel.", ephemeral=True)

        m = TOPIC_RE.match(ch.topic)
        if not (m and ch.name.startswith("ticket-")):
            return await interaction.followup.send("❌ This isn’t a ticket channel.", ephemeral=True)

        opener_id = int(m.group(1))
        is_staff = self._is_staff(interaction.user)
        if interaction.user.id != opener_id and not is_staff:
            return await interaction.followup.send("❌ Only the ticket opener or staff can close this.", ephemeral=True)

        guild = interaction.guild

        # Build transcript from THIS channel
        lines = []
        async for msg in ch.history(oldest_first=True, limit=None):
            ts = msg.created_at.strftime("%Y-%m-%d %H:%M")
            content = msg.clean_content or ""
            if msg.attachments:
                urls = ", ".join(a.url for a in msg.attachments)
                content += f" [Attachments: {urls}]"
            if content:
                lines.append(f"[{ts}] {msg.author}: {content}")
        transcript = "\n".join(lines)
        self._transcripts[(guild.id, opener_id)] = transcript

        # DM opener (best-effort)
        dm_failed = False
        try:
            user_obj = await self.bot.fetch_user(opener_id)
            dm_embed = discord.Embed(title="Your Ticket Was Closed", color=discord.Color.red())
            dm_embed.add_field(name="Closed by", value=interaction.user.mention, inline=False)
            dm_embed.add_field(name="Reason", value=reason or "No Reason Provided", inline=False)
            dm_embed.add_field(name="Ticket Name", value=ch.name, inline=False)
            dm_embed.add_field(name="Server", value=guild.name, inline=False)
            await user_obj.send(embed=dm_embed, view=TranscriptView(self, guild.id, opener_id))
        except Exception as e:
            dm_failed = True
            print("Failed to DM user:", e)

        # Post to logs (best-effort)
        log_failed = False
        try:
            _, log_ch_id, _ = self._get_settings(guild.id)
            log_ch = guild.get_channel(log_ch_id)
            if log_ch:
                log_embed = discord.Embed(
                    title="Ticket Closed",
                    description=f"**{ch.name}** was closed by {interaction.user.mention}.",
                    color=discord.Color.dark_gray()
                )
                log_embed.add_field(name="Reason", value=reason or "No Reason Provided", inline=False)
                await log_ch.send(embed=log_embed, view=TranscriptView(self, guild.id, opener_id))
        except Exception as e:
            log_failed = True
            print("Failed to post to logs channel:", e)

        # Delete the current ticket channel
        try:
            await ch.delete(reason=f"Closed by {interaction.user} (reason: {reason})")
        except:
            pass

        msg = "✅ Ticket closed."
        if not dm_failed:
            msg += " Check your DMs for the transcript button."
        if log_failed:
            msg += " (Failed to post in logs channel.)"
        await interaction.followup.send(msg, ephemeral=True)


    # ─── slash command group ───────────────────────────────────────
    ticket = app_commands.Group(name="ticket", description="Ticket system commands")

    

    @ticket.command(name="configure", description="Configure and post the support prompt")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(
        announce="Channel to post the button",
        category="Category for new tickets",
        logs="Channel to receive ticket logs"
    )
    async def configure(
        self,
        interaction: discord.Interaction,
        announce: discord.TextChannel,
        category: discord.CategoryChannel,
        logs: discord.TextChannel,
    ):
        # Runtime enforcement: admin-only safeguard even if command perms are overridden
        member = getattr(interaction, "user", None)
        if not isinstance(member, discord.Member) or not member.guild_permissions.administrator:
            return await interaction.response.send_message(
                "❌ You must be an administrator to use this command.", ephemeral=True
            )

        guild = interaction.guild
        if not guild or announce.guild.id != guild.id or category.guild.id != guild.id or logs.guild.id != guild.id:
            return await interaction.response.send_message("Selected channels must be from this server.", ephemeral=True)

        # Save settings
        self._set_settings(guild.id, category.id, logs.id, None)

        # Post the support prompt in the chosen channel
        embed = discord.Embed(
            title="Help & Support",
            description="Select what you need help with to open a ticket.",
            color=discord.Color.green(),
        ).set_footer(text="We're here to help!")
        embed.set_image(url="https://raw.githubusercontent.com/Mecene201/MST-Bot/main/rainbow%20gif.gif")

        try:
            # announce/logs are restricted to text channels by the type hint above
            await announce.send(embed=embed, view=SupportPromptView(self))
        except Exception as e:
            return await interaction.response.send_message(f"Couldn't post in {announce.mention}: {e}", ephemeral=True)

        # Acknowledge
        await interaction.response.send_message(
            content=(
                f"Deployed ticket panel to {announce.mention}\n"
                f"Category: {category.name}\n"
                f"Logs: {logs.mention}\n"
                "Tip: set per-issue mention roles with `/ticket roles`."
            ),
            ephemeral=True,
        )

    @ticket.command(name="roles", description="Set mention roles per ticket type")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(
        tournament="Role to mention for Tournament tickets",
        report="Role to mention for Report tickets",
        feedback="Role to mention for Feedback tickets",
        suggestions="Role to mention for Suggestions tickets",
    )
    async def roles(
        self,
        interaction: discord.Interaction,
        tournament: Optional[discord.Role] = None,
        report: Optional[discord.Role] = None,
        feedback: Optional[discord.Role] = None,
        suggestions: Optional[discord.Role] = None,
    ):
        guild = interaction.guild
        if not guild:
            return await interaction.response.send_message("Use this inside a server.", ephemeral=True)
        category_id, log_id, staff_id, *_ = self._get_settings(guild.id)
        if not category_id or not log_id:
            return await interaction.response.send_message(
                "Configure tickets first with `/ticket configure`.", ephemeral=True
            )
        existing = self._get_issue_roles(guild.id)
        self._set_issue_roles(
            guild.id,
            tournament.id if tournament else existing.get("tournament"),
            report.id if report else existing.get("report"),
            feedback.id if feedback else existing.get("feedback"),
            suggestions.id if suggestions else existing.get("suggestions"),
        )
        summary = [
            f"Tournament: { (tournament or guild.get_role(existing.get('tournament'))).mention if (tournament or existing.get('tournament')) else 'None'}",
            f"Report: { (report or guild.get_role(existing.get('report'))).mention if (report or existing.get('report')) else 'None'}",
            f"Feedback: { (feedback or guild.get_role(existing.get('feedback'))).mention if (feedback or existing.get('feedback')) else 'None'}",
            f"Suggestions: { (suggestions or guild.get_role(existing.get('suggestions'))).mention if (suggestions or existing.get('suggestions')) else 'None'}",
        ]
        await interaction.response.send_message(
            "Updated ticket mention roles:\n" + "\n".join(summary),
            ephemeral=True
        )

    @ticket.command(name="create", description="Open a support ticket")
    async def create(self, interaction: discord.Interaction):
        await self._start_ticket_flow(interaction)

    @ticket.command(name="close", description="Close your ticket (no reason)")
    async def close_ticket(self, interaction: discord.Interaction):
        await self._close(interaction)

    def cog_load(self):
        existing = {c.name for c in self.bot.tree.get_commands()}

        if "rename" not in existing:
            @app_commands.command(name="rename", description="Rename this ticket channel")
            @app_commands.default_permissions(manage_channels=True)
            async def rename(inter: discord.Interaction, new_name: str):
                topic = inter.channel.topic or ""
                m = TOPIC_RE.match(topic)
                opener = int(m.group(1)) if m else None
                if opener != inter.user.id and not self._is_staff(inter.user):
                    return await inter.response.send_message("❌ You can’t rename this channel.", ephemeral=True)
                final = f"ticket-{new_name.strip().replace(' ','-').lower()}"
                await inter.channel.edit(name=final)
                await inter.response.send_message(
                    embed=discord.Embed(
                        title="Ticket Renamed",
                        description=f"✏️ This ticket is now **#{final}**.",
                        color=discord.Color.gold()
                    )
                )
            self.bot.tree.add_command(rename)

        if "add" not in existing:
            @app_commands.command(name="add", description="Add a user to this ticket")
            @app_commands.default_permissions(manage_channels=True)
            async def add(inter: discord.Interaction, member: discord.Member):
                topic = inter.channel.topic or ""
                m = TOPIC_RE.match(topic)
                opener = int(m.group(1)) if m else None
                if opener != inter.user.id and not self._is_staff(inter.user):
                    return await inter.response.send_message("❌ You can’t add users here.", ephemeral=True)
                await inter.channel.set_permissions(member, view_channel=True, send_messages=True)
                await inter.response.send_message(
                    embed=discord.Embed(
                        title="User Added",
                        description=f"➕ {member.mention} has been added.",
                        color=discord.Color.green()
                    )
                )
            self.bot.tree.add_command(add)

        if "remove" not in existing:
            @app_commands.command(name="remove", description="Remove a user from this ticket")
            @app_commands.default_permissions(manage_channels=True)
            async def remove(inter: discord.Interaction, member: discord.Member):
                topic = inter.channel.topic or ""
                m = TOPIC_RE.match(topic)
                opener = int(m.group(1)) if m else None
                if opener != inter.user.id and not self._is_staff(inter.user):
                    return await inter.response.send_message("❌ You can’t remove users here.", ephemeral=True)
                await inter.channel.set_permissions(member, overwrite=None)
                await inter.response.send_message(
                    embed=discord.Embed(
                        title="User Removed",
                        description=f"➖ {member.mention} has been removed.",
                        color=discord.Color.red()
                    )
                )
            self.bot.tree.add_command(remove)

        if "thread" not in existing:
            @app_commands.command(name="thread", description="Create a private staff thread")
            @app_commands.default_permissions(manage_channels=True)
            async def thread(inter: discord.Interaction):
                topic = inter.channel.topic or ""
                m = TOPIC_RE.match(topic)
                if not (m and inter.channel.name.startswith("ticket-")):
                    return await inter.response.send_message("❌ Use inside a ticket channel.", ephemeral=True)
                await inter.response.defer(ephemeral=True)
                th = await inter.channel.create_thread(
                    name="staff-discussion", type=discord.ChannelType.private_thread
                )
                opener_id = int(m.group(1))
                opener = inter.guild.get_member(opener_id)
                if opener:
                    await th.add_user(opener)
                for mem in inter.guild.members:
                    if self._is_staff(mem) and mem != inter.user:
                        await th.add_user(mem)
                await inter.followup.send(
                    embed=discord.Embed(
                        title="Staff Thread Created",
                        description=f"🔒 {th.mention}",
                        color=discord.Color.blue()
                    ), ephemeral=True
                )
                await th.send("🔒 **Staff discussion thread created.**")
            self.bot.tree.add_command(thread)

        if "unclaim" not in existing:
            @app_commands.command(
                name="unclaim",
                description="Unclaim this ticket and restore the Claim button"
            )
            @app_commands.default_permissions(manage_channels=True)
            async def unclaim_global(inter: discord.Interaction):
                topic = inter.channel.topic or ""
                m = TOPIC_RE.match(topic)
                opener = int(m.group(1)) if m else None
                if opener != inter.user.id and not self._is_staff(inter.user):
                    return await inter.response.send_message("❌ You can’t unclaim this ticket.", ephemeral=True)
                target_msg = None
                async for msg in inter.channel.history(limit=50, oldest_first=False):
                    if msg.author.id == self.bot.user.id and msg.components:
                        for row in msg.components:
                            for comp in row.children:
                                if getattr(comp, "custom_id", "") == "ticket_unclaim":
                                    target_msg = msg
                                    break
                            if target_msg:
                                break
                    if target_msg:
                        break
                if target_msg:
                    try:
                        await target_msg.unpin()
                    except:
                        pass
                    await target_msg.edit(
                        content="🎟️ Ticket unclaimed — click below to claim again:",
                        view=TicketActionView(self)
                    )
                await inter.response.send_message(
                    embed=discord.Embed(
                        title="Ticket Unclaimed",
                        description=f"🔄 Ticket unclaimed by {inter.user.mention}.",
                        color=discord.Color.blue()
                    ), ephemeral=True
                )
            self.bot.tree.add_command(unclaim_global)

        if "close" not in existing:
            @app_commands.command(name="close", description="Close this ticket (admin or opener)")
            async def close_global(inter: discord.Interaction):
                await self._close(inter)
            self.bot.tree.add_command(close_global)

async def setup(bot: commands.Bot):
    await bot.add_cog(Ticket(bot))
