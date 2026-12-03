import asyncio
import json
import os
import secrets
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlencode, urlparse

import aiohttp
from aiohttp import web
from dotenv import load_dotenv, set_key

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "spotify-config.json"
ENV_PATH = ROOT / ".env"

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
SCOPES = "user-read-playback-state user-read-currently-playing user-modify-playback-state"


def load_credentials() -> tuple[dict, str, str, str]:
    load_dotenv(ENV_PATH)
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}

    client_id = config.get("clientId") or os.getenv("SPOTIFY_CLIENT_ID")
    client_secret = config.get("clientSecret") or os.getenv("SPOTIFY_CLIENT_SECRET")
    redirect_uri = config.get("redirectUri") or os.getenv("SPOTIFY_REDIRECT_URI")

    if not client_id or not client_secret or not redirect_uri:
        raise RuntimeError("Missing clientId, clientSecret, or redirectUri in spotify-config.json / .env")

    return config, client_id, client_secret, redirect_uri


async def exchange_code(
    client_id: str, client_secret: str, redirect_uri: str, code: str
) -> dict:
    async with aiohttp.ClientSession() as session:
        auth = aiohttp.BasicAuth(client_id, client_secret)
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }
        async with session.post(TOKEN_URL, data=data, auth=auth) as resp:
            payload = await resp.json(content_type=None)
            if resp.status != 200:
                raise RuntimeError(f"Token exchange failed ({resp.status}): {payload}")
            return payload


async def main() -> None:
    config, client_id, client_secret, redirect_uri = load_credentials()
    parsed = urlparse(redirect_uri)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 3000
    callback_path = parsed.path or "/callback"

    expected_state = secrets.token_urlsafe(16)
    code_future: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    async def handle_callback(request: web.Request) -> web.Response:
        if error := request.query.get("error"):
            details = request.query.get("error_description") or dict(request.query)
            if not code_future.done():
                code_future.set_exception(
                    RuntimeError(f"Spotify authorization error: {error} ({details})")
                )
            return web.Response(text=f"Authorization failed: {error} ({details})", status=400)

        if request.query.get("state") != expected_state:
            return web.Response(text="Invalid state parameter.", status=400)

        code = request.query.get("code")
        if not code:
            return web.Response(text="Missing authorization code.", status=400)

        if not code_future.done():
            code_future.set_result(code)
        return web.Response(text="Spotify authorized! You can close this tab and return to the terminal.")

    app = web.Application()
    app.router.add_get(callback_path, handle_callback)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()

    try:
        params = urlencode(
            {
                "client_id": client_id,
                "response_type": "code",
                "redirect_uri": redirect_uri,
                "scope": SCOPES,
                "state": expected_state,
                "show_dialog": "true",
            }
        )
        url = f"{AUTH_URL}?{params}"
        print(f"Opening browser for Spotify authorization...\n{url}")
        webbrowser.open(url)

        code = await asyncio.wait_for(code_future, timeout=180)
        tokens = await exchange_code(client_id, client_secret, redirect_uri, code)
    finally:
        await runner.cleanup()

    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        raise RuntimeError(f"No refresh_token returned: {tokens}")

    # Update spotify-config.json (expiresAt in epoch milliseconds for JS/MCP compatibility)
    config.update(
        {
            "clientId": client_id,
            "clientSecret": client_secret,
            "redirectUri": redirect_uri,
            "accessToken": tokens["access_token"],
            "refreshToken": refresh_token,
            "expiresAt": int((time.time() + tokens.get("expires_in", 3600)) * 1000),
        }
    )
    CONFIG_PATH.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")

    # Update .env keys
    set_key(str(ENV_PATH), "SPOTIFY_CLIENT_ID", client_id)
    set_key(str(ENV_PATH), "SPOTIFY_CLIENT_SECRET", client_secret)
    set_key(str(ENV_PATH), "SPOTIFY_REDIRECT_URI", redirect_uri)
    set_key(str(ENV_PATH), "SPOTIFY_REFRESH_TOKEN", refresh_token)

    print("Saved tokens to spotify-config.json and .env.")


if __name__ == "__main__":
    asyncio.run(main())