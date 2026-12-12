import asyncio
import aiosqlite
import time
import re
from copy import deepcopy

from datetime import datetime, timezone, timedelta
from dateutil.relativedelta import relativedelta

import discord
from discord import app_commands, ui
from discord.ext import commands, tasks

from bot.core.module import Module
from bot.constants import FOLLOWUP_EMOJI, EDIT_EMOJI


class TemprolesViewUI(ui.LayoutView):
    def __init__(self, bot: commands.Bot, guild: int, module, temproles: list[dict]):
        super().__init__()
        
        self.bot = bot
        self.guild: discord.Guild = guild
        self.module = module
        self.temproles = temproles

        self.original_msg: discord.Message | None = None

        self.pages: list[list[dict]] = []
        self.current_page = 0
        self.PER_PAGE = 5

        self.filter: list[tuple[str, int]] | None = None

        self.build()

    def build(self):
        self.build_pages()
        self.render_current_page()

    def _filter(self, role) -> bool:
        if self.filter is None:
            return True
        
        member_id = role["member_id"]
        role_id = role["role_id"]

        return ("user", member_id) in self.filter or ("role", role_id) in self.filter

    def build_pages(self):
        temproles = list(filter(
            self._filter,
            deepcopy(self.temproles)
        ))
        for i in range(0, len(temproles), self.PER_PAGE):
            page = []
            roles = temproles[i:i+self.PER_PAGE]
            for r in roles:
                page.append({
                    "member_id": r["member_id"],
                    "role_id": r["role_id"],
                    "expiry": r["expiry"]
                })
                
            self.pages.append(page)

    def build_role_slot(self, member_id: int, role_id: int, expiry: int) -> ui.Section:
        manage_btn = ui.Button(
            emoji=EDIT_EMOJI,
            style=discord.ButtonStyle.gray,
            custom_id=f"tr:manage:{member_id}:{role_id}"
        )
        manage_btn.callback = self.manage_btn_callback

        section = ui.Section(
            (
                f"-# <@{member_id}>\n"
                f"-# {FOLLOWUP_EMOJI}🏷️ <@&{role_id}>\n"
                f"-# {FOLLOWUP_EMOJI}⏳ <t:{expiry}:R>"
            ),
            accessory=manage_btn
        )
        return section

    def render_current_page(self):
        self.clear_items()

        container = ui.Container()
        header = ui.TextDisplay(
            f"## ⏱️ Active Temporary Roles"
        )
        container.add_item(header)

        # container.add_item(ui.Separator(spacing=discord.SeparatorSpacing.large))

        filter = ui.MentionableSelect(
            placeholder="🔍 Filter by user or role",
            min_values=0,
            max_values=25,
            default_values=[
                discord.SelectDefaultValue(
                    id=_id,
                    type=discord.SelectDefaultValueType.user
                    if _type == "user" else discord.SelectDefaultValueType.role
                ) for _type, _id in self.filter
            ] if self.filter is not None else None
        )
        filter.callback = self.filter_callback
        container.add_item(ui.ActionRow(filter))

        container.add_item(ui.Separator(spacing=discord.SeparatorSpacing.large))

        if len(self.pages) >= 1:
            page = self.pages[self.current_page]

            for p in page:
                container.add_item(self.build_role_slot(p["member_id"], p["role_id"], p["expiry"]))

                if p != page[-1]:
                    container.add_item(ui.Separator(spacing=discord.SeparatorSpacing.large))
        else:
            container.add_item(
                ui.TextDisplay(
                    "*No temporary roles found...*\n"
                    "Use `/temproles add` to create one!"
                )
            )

        if len(self.pages) > 1:
            container.add_item(ui.Separator(spacing=discord.SeparatorSpacing.large))

            container.add_item(
                ui.TextDisplay(
                    f"-# Showing {len(self.pages[self.current_page]) if self.pages else 0} of {len(self.temproles)} • Page {self.current_page+1}/{len(self.pages)}"
                )
            )

            prev_btn = ui.Button(
                emoji="◀️",
                custom_id="-1",
                style=discord.ButtonStyle.gray, 
                disabled=self.current_page <= 0
            )
            prev_btn.callback = self.pagination_callback

            page_btn = ui.Button(
                label=f"{self.current_page+1}/{len(self.pages)}",
                custom_id="input",
                style=discord.ButtonStyle.gray
            )
            page_btn.callback = self.pagination_callback

            next_btn = ui.Button(
                emoji="▶️",
                custom_id="1",
                style=discord.ButtonStyle.gray,
                disabled=self.current_page >= len(self.pages)-1
            )
            next_btn.callback = self.pagination_callback

            container.add_item(ui.ActionRow(prev_btn, page_btn, next_btn))

        self.add_item(container)

    async def refresh(self):
        if self.original_msg is not None:
            self.pages.clear()
            self.build_pages()
            self.current_page = min(self.current_page, len(self.pages)-1) if self.pages else 0
            self.render_current_page()
            await self.original_msg.edit(view=self)

    async def manage_btn_callback(self, i: discord.Interaction):
        custom_id = i.data.get("custom_id")
        if custom_id is None:
            return
        split = custom_id.split(":")

        member_id = int(split[2])
        role_id = int(split[3])

        view = TemprolesManageUI(
            bot=self.bot,
            guild=self.guild,
            module=self.module,
            parent_view=self,
            member_id=member_id,
            role_id=role_id,
            expiry=next(
                r["expiry"]
                for r in self.temproles
                if r["member_id"] == member_id and r["role_id"] == role_id
            )
        )
        await i.response.send_message(view=view, ephemeral=True)

    async def pagination_callback(self, i: discord.Interaction):
        custom_id = i.data.get("custom_id")
        if custom_id is None:
            return
        if custom_id == "input":
            modal = ui.Modal(title="Jump to a page")
            text_input = ui.TextInput(
                label="Page Number",
                style=discord.TextStyle.short,
                placeholder=f"1-{len(self.pages)}",
                default=self.current_page+1,
                required=True,
                min_length=1,
                max_length=len(str(len(self.pages)))
            )
            modal.add_item(text_input)

            async def paginate_modal_callback(i: discord.Interaction):
                try:
                    page_input = int(text_input.value)
                    if page_input > len(self.pages):
                        await i.response.send_message(f"Page number must not be more than page count.", ephemeral=True)
                        return
                    if page_input <= 0:
                        await i.response.send_message(f"Page number must not be below 0.", ephemeral=True)
                        return
                    if page_input-1 == self.current_page:
                        await i.response.send_message(f"You're already in that page.")
                        return
                    
                    self.current_page = page_input-1
                    self.render_current_page()
                    await i.response.edit_message(view=self)
                except ValueError:
                    await i.response.send_message("Please enter a valid page number.", ephemeral=True)

            modal.on_submit = paginate_modal_callback

            await i.response.send_modal(modal)
        else:
            self.current_page += int(custom_id)
            self.render_current_page()
            await i.response.edit_message(view=self)

    async def filter_callback(self, i: discord.Interaction):
        values = i.data.get("values", [])
        resolved = i.data.get("resolved", {})

        selected = []

        for value in values:
            _id = int(value)
            if value in resolved.get("members", {}):
                selected.append(("user", _id))
            elif value in resolved.get("roles", {}):
                selected.append(("role", _id))

        self.filter = selected or None

        self.pages.clear()
        self.current_page = 0
        self.build()

        await i.response.edit_message(view=self)

    async def interaction_check(self, i: discord.Interaction):
        if not i.user.guild_permissions.manage_roles:
            await i.response.send_message(
                "You don't have permission to manage roles.",
                ephemeral=True
            )
            return False
        return True


class TemprolesManageUI(ui.LayoutView):
    def __init__(self, bot: commands.Bot, guild: int, module: TempRoles, parent_view: TemprolesViewUI, member_id: int, role_id: int, expiry: int):
        super().__init__()

        self.bot = bot
        self.guild = guild
        self.module = module
        self.parent_view: TemprolesViewUI = parent_view
        self.member_id = member_id
        self.role_id = role_id
        self.expiry = expiry

        container = ui.Container()
        header = ui.TextDisplay(
            f"## ⚙️ Manage Temporary Role"
        )
        container.add_item(header)

        container.add_item(ui.Separator(spacing=discord.SeparatorSpacing.large))
        container.add_item(ui.TextDisplay("### Temporary Role Details"))

        container.add_item(
            ui.TextDisplay(
                (
                    f"-# <@{self.member_id}>\n"
                    f"-# {FOLLOWUP_EMOJI}🏷️ <@&{self.role_id}>\n"
                    f"-# {FOLLOWUP_EMOJI}⏳ <t:{self.expiry}:R>"
                )
            )
        )

        container.add_item(ui.Separator(spacing=discord.SeparatorSpacing.large))
        container.add_item(ui.TextDisplay("### Actions"))

        self.extend_btn = ui.Button(
            label="Extend Duration",
            style=discord.ButtonStyle.gray,
            custom_id="extend"
        )
        self.extend_btn.callback = self.extend_btn_callback

        self.replace_btn = ui.Button(
            label="Replace Duration",
            style=discord.ButtonStyle.gray,
            custom_id="replace"
        )
        self.replace_btn.callback = self.replace_btn_callback

        self.remove_btn = ui.Button(
            label="Remove Temporary Role",
            style=discord.ButtonStyle.red,
            custom_id="remove"
        )
        self.remove_btn.callback = self.remove_btn_callback

        self.permanent_btn = ui.Button(
            label="Make Permanent",
            style=discord.ButtonStyle.green,
            custom_id="permanent"
        )
        self.permanent_btn.callback = self.permanent_btn_callback

        container.add_item(ui.ActionRow(self.extend_btn, self.replace_btn, self.remove_btn, self.permanent_btn))

        self.add_item(container)

    def disable_all_buttons(self):
        self.extend_btn.disabled = True
        self.replace_btn.disabled = True
        self.remove_btn.disabled = True
        self.permanent_btn.disabled = True

    async def interaction_check(self, i: discord.Interaction):
        if not i.user.guild_permissions.manage_roles:
            await i.response.send_message(
                "You don't have permission to manage roles.",
                ephemeral=True
            )
            return False
        return True

    async def extend_btn_callback(self, i: discord.Interaction):
        await i.response.send_message("Extend duration clicked", ephemeral=True)

    async def replace_btn_callback(self, i: discord.Interaction):
        await i.response.send_message("Replace duration clicked", ephemeral=True)

    async def remove_btn_callback(self, i: discord.Interaction):
        guild = i.guild
        try:
            member = guild.get_member(self.member_id) or await guild.fetch_member(self.member_id)
            role = guild.get_role(self.role_id) or await guild.fetch_role(self.role_id)
        except (discord.NotFound, discord.Forbidden):
            await i.response.send_message(
                "I could not find the member or role.\nplease ensure that the member and role still exist in the server.",
                ephemeral=True
            )
            return
        except discord.HTTPException:
            await i.response.send_message(
                "An error occured while trying to get the member or role\n Please try again later.",
                ephemeral=True
            )
            return

        if role in member.roles:
            try:
                await member.remove_roles(role)
            except discord.Forbidden:
                await i.response.send_message(
                    "I don't have permission to remove the role from the member.",
                    ephemeral=True
                )
                return
            except discord.NotFound:
                await i.response.send_message(
                    "The member or role was not found\n Please ensure that the member and role still exist in the server.",
                    ephemeral=True
                )
                return
            except discord.HTTPException:
                await i.response.send_message(
                    "An error occurred while trying to remove the role from the member.\n Please try again later.",
                    ephemeral=True
                )
                return

        await self.module.delete_state(
                self.guild,
                where={'member_id': self.member_id, 'role_id': self.role_id}
            )
        new_temproles = [
            r for r in self.parent_view.temproles
            if not (r["member_id"] == self.member_id and r["role_id"] == self.role_id)
        ]
        self.parent_view.temproles = new_temproles
        self.disable_all_buttons()
        await self.parent_view.refresh()

        await i.response.edit_message(view=self)

    async def permanent_btn_callback(self, i: discord.Interaction):
        await self.module.delete_state(
            self.guild,
            where={'member_id': self.member_id, 'role_id': self.role_id}
        )
        new_temproles = [
            r for r in self.parent_view.temproles
            if not (r["member_id"] == self.member_id and r["role_id"] == self.role_id)
        ]
        self.parent_view.temproles = new_temproles
        self.disable_all_buttons()
        await self.parent_view.refresh()

        await i.response.edit_message(view=self)


class GuildRoleRemoverQueue:
    def __init__(
        self,
        module: Module,
        bot: commands.Bot, 
        guild: discord.Guild,
        timeout_callback
    ):
        self.module = module
        self.bot = bot
        self.guild = guild
        self.timeout_callback = timeout_callback

        self.queue: asyncio.Queue[tuple[discord.Member, discord.Role]] = asyncio.Queue()
        self.queued_items: set[tuple[int, int]] = set()
        self.task: asyncio.Task | None = None

    async def start(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(
                self.__role_remover(),
                name=f"RoleRemover-{self.guild.id}"
            )

    async def stop(self):
        if self.task is not None and not self.task.done():
            task = self.task
            self.task = None

            task.cancel()

            try:
                await task
            except asyncio.CancelledError:
                pass

    async def queue_item(self, member: discord.Member, role: discord.Role):
        if self.task.cancelling() or self.task.done():
            raise RuntimeError("Queue is not running")
        await self.queue.put((member, role))
        self.queued_items.add((member.id, role.id))

    def is_queued(self, member: discord.Member, role: discord.Role) -> bool:
        return (member.id, role.id) in self.queued_items

    async def __role_remover(self):
        while True:
            try:
                member, role = await asyncio.wait_for(
                    self.queue.get(),
                    timeout=120
                )
            except asyncio.TimeoutError:
                await self.timeout_callback(self.guild.id, self)
                return

            try:
                if role in member.roles:
                    await member.remove_roles(role, reason="Temporary Role Removal")

                await self.module.delete_state(
                    self.guild.id,
                    where={
                        'member_id': member.id, 
                        'role_id': role.id
                    }
                )

            except asyncio.CancelledError:
                raise

            except (discord.Forbidden, discord.NotFound):
                await self.module.delete_state(
                    self.guild.id,
                    where={
                        'member_id': member.id,
                        'role_id': role.id
                    }
                )

            except discord.HTTPException:
                continue

            finally:
                self.queued_items.discard((member.id, role.id))
                self.queue.task_done()


class TempRoles(Module):
    def __init__(self, bot: commands.Bot):
        super().__init__(
            bot=bot,
            module_name="Temporary Roles",
            module_description="Assign roles for a specified duration.",
            internal_name="temp_roles",
            config_table="temp_roles_config",
            state_table="temp_roles_state"
        )
        self.PROCESSING_LIMIT_UNIX = 180
        self.MAX_TEMPORARY_ROLES_DURATION = relativedelta(months=2)

        self.guild_queues: dict[int, GuildRoleRemoverQueue] = {}

    async def initialize(self):
        await self.bot.db.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.STATE_TABLE} (
                guild_id BIGINT NOT NULL,
                member_id BIGINT NOT NULL,
                role_id BIGINT NOT NULL,
                expiry BIGINT NOT NULL,
                status INT NOT NULL DEFAULT 0,
                processing_since BIGINT DEFAULT NULL,
                
                PRIMARY KEY (guild_id, member_id, role_id)
            )
        """)

        await self.bot.db.execute(f"""
            CREATE INDEX IF NOT EXISTS idx_{self.STATE_TABLE}_expiry
            ON {self.STATE_TABLE} (status, expiry)
        """)

    async def cog_load(self):
        await self.initialize()

    async def cog_unload(self):
        if self.temproles_task.is_running() and not self.temproles_task.is_being_cancelled():
            self.temproles_task.cancel()

        queues = self.guild_queues.values()

        await asyncio.gather(*(queue.stop() for queue in queues))

    async def on_queue_timeout(self, guild_id: int, cls_instance):
        if self.guild_queues.get(guild_id) is cls_instance:
            self.guild_queues.pop(guild_id, None)

    @tasks.loop(seconds=60)
    async def temproles_task(self):
        now = int(time.time())
        raw_expired_roles = await self.bot.db.fetch(f"""
            SELECT
                guild_id,
                member_id,
                role_id,
                expiry,
                status,
                processing_since
            FROM {self.STATE_TABLE}
            WHERE expiry < ? AND (status = 0 OR (status = 1 AND processing_since < ?))
            LIMIT 100
            """,
            (now, now - self.PROCESSING_LIMIT_UNIX)
        )

        for row in raw_expired_roles:
            guild_id = row["guild_id"]
            member_id = row["member_id"]
            role_id = row["role_id"]

            try:
                guild = self.bot.get_guild(guild_id) or await self.bot.fetch_guild(guild_id)
                if guild is None:
                    continue

                member = guild.get_member(member_id) or await guild.fetch_member(member_id)
                role = guild.get_role(role_id) or await guild.fetch_role(role_id)

                if member is None or role is None:
                    continue

            except (discord.NotFound, discord.Forbidden):
                await self.delete_state(
                    guild_id=guild_id,
                    where={'member_id': member_id, 'role_id': role_id}
                )
                continue

            except discord.HTTPException:
                continue

            task = self.guild_queues.get(guild_id)
            if task is None:
                task = GuildRoleRemoverQueue(
                    module=self,
                    bot=self.bot,
                    guild=guild,
                    timeout_callback=self.on_queue_timeout
                )
                await task.start()
                self.guild_queues[guild_id] = task

            if task.is_queued(member, role):
                await self.update_state(
                    guild_id=guild_id,
                    where={'member_id': member_id, "role_id": role_id},
                    processing_since=now
                )
                continue

            try:
                await self.update_state(
                    guild_id=guild_id,
                    where={'member_id': member_id, 'role_id': role_id},
                    status=1,
                    processing_since=now
                )
            except Exception as e:
                # Abort after every error for now.
                print(f"[BOT][TEMPROLES][ERROR]: {e}")
                continue

            try:
                await task.queue_item(member, role)
            except RuntimeError:
                task = GuildRoleRemoverQueue(
                    module=self,
                    bot=self.bot,
                    guild=guild,
                    timeout_callback=self.on_queue_timeout
                )
                await task.start()
                self.guild_queues[guild_id] = task
                await task.queue_item(member, role)


    @commands.Cog.listener()
    async def on_ready(self):
        if not self.temproles_task.is_running():
            self.temproles_task.start()


    def time_parser(self, duration: str) -> relativedelta | None:
        text = duration.strip()
        pattern = re.compile(r'(\d+)\s*(y|mo|d|h|m|s)(?![a-z])', re.IGNORECASE)
        matches = pattern.findall(text)

        if not matches:
            return None

        if pattern.sub('', text).strip():
            return None

        time_table = {
            "y": "years",
            "mo": "months",
            "d": "days",
            "h": "hours",
            "m": "minutes",
            "s": "seconds"
        }

        kwargs = {}
        for time, field in matches:
            key = time_table[field.lower()]
            kwargs[key] = kwargs.get(key, 0) + int(time)

        return relativedelta(**kwargs)

    temproles = app_commands.Group(name="temproles", description="Manage Temporary Roles")

    @temproles.command(
        name="add",
        description="Assign a temporary role to someone"
    )
    @app_commands.checks.has_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def temproles_add(
        self, 
        i: discord.Interaction, 
        user: discord.Member, 
        role: discord.Role,
        duration: str
    ):
        if role >= i.user.top_role:
            await i.response.send_message(
                f"The target role is above yours. Please select a role that is below yours.",
                ephemeral=True
            )
            return
        
        bot_member = i.guild.me

        if not bot_member.guild_permissions.manage_roles:
            await i.response.send_message(
                "Please make sure i have **Manage Roles** permission.",
                ephemeral=True
            )
            return

        if role >= bot_member.top_role:
            await i.response.send_message(
                f"The target role: {role.mention} is higher than me. Please ensure that my bot is above in hierarchy.",
                ephemeral=True
            )
            return

        if role.is_default():
            await i.response.send_message(
                "You cannot assign @everyone as a temporary role",
                ephemeral=True
            )
            return

        if role.managed:
            await i.response.send_message(
                "This role is managed by an integration. I cannot add it.",
                ephemeral=True
            )
            return
        
        if not role.is_assignable():
            await i.response.send_message(
                "This role is not assignable by me.",
                ephemeral=True
            )
            return

        await i.response.defer(ephemeral=True)

        try:
            parsed_duration = self.time_parser(duration)
            if parsed_duration is None:
                raise ValueError

            now = datetime.now(timezone.utc)
            expiry = now + parsed_duration

            min_expiry = now + timedelta(seconds=5)
            max_expiry = now + self.MAX_TEMPORARY_ROLES_DURATION

            unix_expiry = int(expiry.timestamp())

        except (ValueError, OverflowError):
            await i.followup.send(
                f"Invalid format: {duration}\nPlease enter the correct format: (e.g., 1s 2m 3h 4d 5mo 6y)",
                ephemeral=True
            )
            return

        if expiry < min_expiry:
            await i.followup.send(
                f"Minimum duration limit exceeded. Duration must be more than 5 seconds.",
                ephemeral=True
            )
            return

        if expiry > max_expiry:
            await i.followup.send(
                f"Maximum duration limit exceeded. You cannot have duration more than 2 months. Please enter a lower duration.",
                ephemeral=True
            )
            return

        delete_entry: bool = False
        try:
            await self.insert_state(
                i.guild.id,
                member_id=user.id,
                role_id=role.id,
                expiry=unix_expiry
            )
            if role not in user.roles:
                await user.add_roles(
                    role,
                    reason=f"Temporary role assigned by {i.user.name} for {duration}"
                )

        except discord.NotFound:
            await i.followup.send(
                f"Role {role.mention} not found.",
                ephemeral=True
            )
            delete_entry = True
            return

        except discord.Forbidden:
            await i.followup.send(
                f"I don't have **Manage Roles** permission.",
                ephemeral=True
            )
            delete_entry = True
            return

        except discord.HTTPException:
            await i.followup.send(
                "Something went wrong. Please try again later",
                ephemeral=True
            )
            delete_entry = True
            return

        except aiosqlite.IntegrityError:
            await i.followup.send(
                f"{role.mention} temporary role is already assigned to {user.mention}",
                ephemeral=True
            )
            return
            
        except Exception as e:
            await i.followup.send(content=f"An error occured: {e}", ephemeral=True)
            delete_entry = True
            return

        finally:
            if delete_entry:
                await self.delete_state(
                    i.guild.id,
                    where={'member_id': user.id, 'role_id': role.id}
                )

        await i.followup.send(
            f"Added {role.mention} to {user.mention}. expiring <t:{unix_expiry}:R>",
            ephemeral=True
        )

    @temproles.command(
        name="view",
        description="View all temporary roles"
    )
    @app_commands.checks.has_permissions(manage_roles=True)
    @app_commands.guild_only()
    async def temproles_view(self, i: discord.Interaction):
        temproles: list[dict] = [
            dict(r)
            for r in await self.get_states(i.guild.id) or []
        ]
        if len(temproles) <= 0:
            await i.response.send_message("There are no temporary roles assigned yet.", ephemeral=True)
            return
        
        view = TemprolesViewUI(
            bot=self.bot,
            guild=i.guild.id,
            module=self,
            temproles=temproles
        )
        await i.response.send_message(view=view, ephemeral=True)
        view.original_msg = await i.original_response()

    @commands.Cog.listener()
    async def on_guild_member_update(self, before, after):
        guild_id = after.guild.id
        user_id = after.id

        removed_roles = list({r.id for r in before.roles} - {r.id for r in after.roles})

        for r in removed_roles:
            await self.delete_state(
                guild_id,
                where={'member_id': user_id, 'role_id': r}
            )

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild):
        await self.delete_state(
            guild_id=guild.id
        )

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        await self.delete_state(
            guild_id=role.guild.id,
            where={'role_id': role.id}
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        await self.delete_state(
            guild_id=member.guild.id,
            where={'member_id': member.id}
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(TempRoles(bot))