import os
import time
import aiohttp

TOKEN_URL = "https://accounts.spotify.com/api/token"
PLAYER_URL = "https://api.spotify.com/v1/me/player"
PLAY_URL = "https://api.spotify.com/v1/me/player/play"
PAUSE_URL = "https://api.spotify.com/v1/me/player/pause"
NEXT_URL = "https://api.spotify.com/v1/me/player/next"
BACK_URL = "https://api.spotify.com/v1/me/player/previous"


class SpotifyClient:
    """Async client for reading Spotify playback state via OAuth refresh tokens."""

    def __init__(self) -> None:
        self._access_token: str | None = None
        self._expires_at: float = 0.0
        self._refresh_token: str | None = None

    async def _ensure_token(self, session: aiohttp.ClientSession) -> str:
        if self._access_token and time.monotonic() < self._expires_at - 30:
            return self._access_token

        client_id = os.getenv("SPOTIFY_CLIENT_ID")
        client_secret = os.getenv("SPOTIFY_CLIENT_SECRET")
        refresh_token = self._refresh_token or os.getenv("SPOTIFY_REFRESH_TOKEN")
        if not client_id or not client_secret or not refresh_token:
            raise RuntimeError(
                "Missing SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, or SPOTIFY_REFRESH_TOKEN in .env"
            )

        auth = aiohttp.BasicAuth(client_id, client_secret)
        data = {"grant_type": "refresh_token", "refresh_token": refresh_token}

        async with session.post(TOKEN_URL, data=data, auth=auth) as resp:
            payload = await resp.json(content_type=None)
            if resp.status != 200:
                raise RuntimeError(f"Spotify token refresh failed ({resp.status}): {payload}")

        self._access_token = payload["access_token"]
        self._expires_at = time.monotonic() + payload.get("expires_in", 3600)
        if rotated := payload.get("refresh_token"):
            self._refresh_token = rotated
        return self._access_token

    async def _request(self, method: str, url: str) -> dict | None:
        async with aiohttp.ClientSession() as session:
            for attempt in range(2):
                token = await self._ensure_token(session)
                headers = {"Authorization": f"Bearer {token}"}

                async with session.request(method, url, headers=headers) as resp:
                    if resp.status == 204 or (method != "GET" and resp.status in (200, 202)):
                        return None
                    if resp.status == 401 and attempt == 0:
                        self._access_token = None
                        continue
                    if resp.status != 200:
                        text = await resp.text()
                        raise RuntimeError(f"Spotify API error ({resp.status}): {text}")
                    return await resp.json()
        return None

    async def get_playback_state(self) -> dict | None:
        """Return the current Spotify playback state dict, or None when nothing is active."""
        return await self._request("GET", PLAYER_URL)

    async def play(self) -> None:
        """Start or resume Spotify playback on the active device."""
        await self._request("PUT", PLAY_URL)

    async def pause(self) -> None:
        """Pause Spotify playback on the active device."""
        await self._request("PUT", PAUSE_URL)

    async def next(self) -> None:
        """Go forward in queue"""
        await self._request("POST", NEXT_URL)

    async def back(self) -> None:
        """Go back in queue"""
        await self._request("POST", BACK_URL)
    
