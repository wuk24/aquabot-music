import asyncio
from collections.abc import Awaitable, Callable

import discord
from discord.ext import commands
from discord import app_commands

from spotify import SpotifyClient

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix='$', intents=intents)
spotify = SpotifyClient()


def _format_ms(ms: int) -> str:
    seconds = max(0, ms // 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def _progress_bar(progress_ms: int, duration_ms: int, width: int = 14) -> str:
    if duration_ms <= 0:
        return ""
    ratio = min(max(progress_ms / duration_ms, 0.0), 1.0)
    pos = min(int(ratio * width), width - 1)
    bar = "─" * pos + "●" + "─" * (width - pos - 1)
    return f"`{_format_ms(progress_ms)}` {bar} `{_format_ms(duration_ms)}`"


@bot.tree.command(name="test", description="Echo back your argument")
@app_commands.describe(arg="Text to echo back")
async def test(interaction: discord.Interaction, arg: str) -> None:
    await interaction.response.send_message(arg)


def _build_playback_embed(state: dict, is_playing: bool | None = None) -> discord.Embed:
    item = state["item"]
    playing = state.get("is_playing", False) if is_playing is None else is_playing
    progress_ms = state.get("progress_ms") or 0
    duration_ms = item.get("duration_ms") or 0

    if state.get("currently_playing_type") == "episode":
        subtitle = item.get("show", {}).get("name", "Podcast")
        collection_label = "Show"
        collection_name = subtitle
        images = item.get("images") or item.get("show", {}).get("images", [])
    else:
        subtitle = ", ".join(a["name"] for a in item.get("artists", [])) or "Unknown Artist"
        collection_label = "Album"
        collection_name = item.get("album", {}).get("name", "Unknown")
        images = item.get("album", {}).get("images", [])

    embed = discord.Embed(
        title=item.get("name", "Unknown Track"),
        url=item.get("external_urls", {}).get("spotify"),
        description=f"**{subtitle}**\n\n{_progress_bar(progress_ms, duration_ms)}".strip(),
        color=discord.Color.from_rgb(29, 185, 84) if playing else discord.Color.light_grey(),
    )
    embed.set_author(name="Now Playing" if playing else "Paused")

    if images:
        embed.set_thumbnail(url=images[0]["url"])

    device = state.get("device") or {}
    device_text = device.get("name", "Unknown")
    if device.get("volume_percent") is not None:
        device_text += f" ({device['volume_percent']}%)"

    embed.add_field(name=collection_label, value=collection_name, inline=True)
    embed.add_field(name="Device", value=device_text, inline=True)
    embed.add_field(
        name="Mode",
        value=(
            f"Shuffle: {'On' if state.get('shuffle_state') else 'Off'} • "
            f"Repeat: {state.get('repeat_state', 'off').title()}"
        ),
        inline=False,
    )
    return embed


@bot.tree.command(name="now-playing", description="Show the current Spotify playback state")
async def now_playing(interaction: discord.Interaction) -> None:
    await interaction.response.defer()

    try:
        state = await spotify.get_playback_state()
    except Exception as exc:
        await interaction.followup.send(f"Could not fetch Spotify playback: {exc}", ephemeral=True)
        return

    if not state or not state.get("item"):
        await interaction.followup.send("Nothing is currently playing on Spotify.")
        return

    await interaction.followup.send(embed=_build_playback_embed(state))


@bot.tree.command(name="play", description="Start or resume the current track")
async def play(interaction: discord.Interaction) -> None:
    await interaction.response.defer()

    try:
        state = await spotify.get_playback_state()
        if not state or not state.get("is_playing"):
            await spotify.play()
            state = await spotify.get_playback_state()
    except Exception as exc:
        await interaction.followup.send(f"Could not resume Spotify playback: {exc}", ephemeral=True)
        return

    if not state or not state.get("item"):
        await interaction.followup.send("Playback resumed, but no track details are available.")
        return

    await interaction.followup.send(embed=_build_playback_embed(state, is_playing=True))


@bot.tree.command(name="pause", description="Pause the current track")
async def pause(interaction: discord.Interaction) -> None:
    await interaction.response.defer()

    try:
        state = await spotify.get_playback_state()
        if state and state.get("is_playing"):
            await spotify.pause()
    except Exception as exc:
        await interaction.followup.send(f"Could not pause Spotify playback: {exc}", ephemeral=True)
        return

    if not state or not state.get("item"):
        await interaction.followup.send("Nothing is currently playing on Spotify.")
        return

    await interaction.followup.send(embed=_build_playback_embed(state, is_playing=False))


async def _skip_and_get_state(action: Callable[[], Awaitable[None]]) -> dict | None:
    """Run a skip/previous action and poll until Spotify reflects the new playback state."""
    before = await spotify.get_playback_state()
    before_id = (before.get("item") or {}).get("id") if before else None
    before_progress = (before.get("progress_ms") or 0) if before else 0

    await action()

    state = None
    for _ in range(8):
        await asyncio.sleep(0.25)
        state = await spotify.get_playback_state()
        if not state or not state.get("item"):
            continue
        after_id = state["item"].get("id")
        after_progress = state.get("progress_ms") or 0
        if after_id != before_id or after_progress < before_progress:
            break
    return state


@bot.tree.command(name="next", description="Play next track in queue")
async def next_track(interaction: discord.Interaction) -> None:
    await interaction.response.defer()

    try:
        state = await _skip_and_get_state(spotify.next)
    except Exception as exc:
        await interaction.followup.send(f"Could not play next track: {exc}", ephemeral=True)
        return

    if not state or not state.get("item"):
        await interaction.followup.send("Nothing is currently playing on Spotify.")
        return

    await interaction.followup.send(embed=_build_playback_embed(state))


@bot.tree.command(name="back", description="Play current track from beginning or play previous track in queue")
async def back(interaction: discord.Interaction) -> None:
    await interaction.response.defer()

    try:
        state = await _skip_and_get_state(spotify.back)
    except Exception as exc:
        await interaction.followup.send(f"Could not play previous track: {exc}", ephemeral=True)
        return

    if not state or not state.get("item"):
        await interaction.followup.send("Nothing is currently playing on Spotify.")
        return

    await interaction.followup.send(embed=_build_playback_embed(state))
