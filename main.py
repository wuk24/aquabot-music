from typing import Final
import os
from dotenv import load_dotenv
from discord import Intents, Client, Message, app_commands

from commands import bot

load_dotenv()
TOKEN: Final[str] = os.getenv('DISCORD_TOKEN')

synced = False

@bot.event
async def on_ready() -> None:
    global synced
    if not synced:
        await bot.tree.sync()
        synced = True
    print(f'{bot.user} is now running!')

def main() -> None:
     bot.run(token=TOKEN)
if __name__ == '__main__':
	main()