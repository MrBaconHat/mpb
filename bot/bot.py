import os
import traceback

from dotenv import load_dotenv
load_dotenv()

from colorama import Fore, Style, init
init(autoreset=True)

import discord
from discord.ext import commands

from bot.core.database import Database


class MyBot(commands.Bot):
    def __init__(self):
        
        intents = discord.Intents.default()

        intents.message_content = True
        intents.members = True
        intents.guilds = True
        intents.guild_messages = True

        self.db = Database("data/mpb.db")
        
        super().__init__(command_prefix="/", intents=intents, help_command=None)


    async def setup_hook(self):
        # === Connect and initialize db ===
        await self.db.connect()
        await self.db.initialize()

        # === Load the cogs ===
        cogs = [
            cog[:-3]
            for cog in os.listdir("bot/cogs")
            if cog.endswith(".py") and not cog.startswith("__")
        ]
        for cog in cogs:
            try:
                await self.load_extension(f"bot.cogs.{cog}")
                print(
                    Fore.GREEN + Style.BRIGHT +
                    f"[+] Successfully loaded: {cog}"
                )
            except Exception as e:
                print(
                    Fore.RED + Style.BRIGHT +
                    f"[-] Failed to load: {cog}"
                )
                traceback.print_exception(
                    type(e), e, e.__traceback__
                )

    async def on_ready(self):
        await self.tree.sync()
        
        print(
            Fore.GREEN + Style.BRIGHT +
            f"Successfully logged in as: {self.user.name} ({self.user.id})"
        )

    async def close(self):
        try:
            await super().close()
        finally:
            await self.db.close()

    async def start_bot(self):
        discord.utils.setup_logging(root=True)
        
        token = os.environ.get("DISCORD_BOT_TOKEN", None)
        if token is None:
            print(
                Fore.RED + Style.BRIGHT +
                f"DISCORD_BOT_TOKEN should not be a NoneType."
            )
            return

        try:
            await self.start(token)
            
        except discord.LoginFailure as e:
            print(
                Fore.RED + Style.BRIGHT +
                f"Error logging in: {e}"
            )
            
        except Exception as e:
            print(
                Fore.RED + Style.BRIGHT +
                f"Unexpected error when starting the bot."
            )
            traceback.print_exception(
                type(e), e, e.__traceback__
            )


bot = MyBot()