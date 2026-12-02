from typing import Final
import os
import discord
from dotenv import load_dotenv

load_dotenv()

from commands import bot

TOKEN: Final[str] = os.getenv('DISCORD_TOKEN')
GUILD_ID: Final[str | None] = os.getenv('DISCORD_GUILD_ID')

synced = False

@bot.event
async def on_ready() -> None:
    global synced
    if not synced:
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            bot.tree.copy_global_to(guild=guild)
            synced_commands = await bot.tree.sync(guild=guild)
        else:
            synced_commands = await bot.tree.sync()
        synced = True
        print(f'Synced {len(synced_commands)} command(s): {[c.name for c in synced_commands]}')
    print(f'{bot.user} is now running!')

def main() -> None:
     bot.run(token=TOKEN)
if __name__ == '__main__':
	main()