from typing import Callable

import discord
from discord import ui

from bot.constants import TOGGLE_ON, TOGGLE_OFF


def toggle_btn(toggle: bool, callback: Callable, custom_id: str = None, style: discord.ButtonStyle = discord.ButtonStyle.gray) -> ui.Button:
    button = ui.Button(
        emoji=TOGGLE_ON if toggle else TOGGLE_OFF,
        custom_id=custom_id
    )
    button.callback = callback
    return button