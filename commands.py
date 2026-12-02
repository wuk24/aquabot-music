import discord
from discord.ext import commands
from discord import app_commands

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix='$', intents=intents)

@bot.tree.command(name="test", description="Echo back your argument")
@app_commands.describe(arg="Text to echo back")
async def test(interaction: discord.Interaction, arg: str) -> None:
    await interaction.response.send_message(arg)
