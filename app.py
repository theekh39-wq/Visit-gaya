from flask import Flask, jsonify
import aiohttp
import asyncio
import json
from pathlib import Path
import os
from byte import encrypt_api, Encrypt_ID
from visit_count_pb2 import Info

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent

def load_tokens(server_name):
    env_key = f"FF_TOKEN_{server_name.upper()}"
    env_token = os.getenv(env_key, "").strip()
    if env_token and env_token != "N/A":
        return [env_token]
    server_name = server_name.upper()
    if server_name == "IND":
        path = BASE_DIR / "token_ind.json"
    elif server_name in {"BR", "US", "SAC", "NA"}:
        path = BASE_DIR / "token_br.json"
    else:
        path = BASE_DIR / "token_bd.json"

    if not path.exists():
        return []

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [
            item["token"].strip()
            for item in data
            if isinstance(item, dict)
            and isinstance(item.get("token"), str)
            and item["token"].strip()
            and item["token"].strip() != "N/A"
        ]
    except Exception as exc:
        app.logger.exception("Token file error: %s", exc)
        return []

def get_url(server_name):
    server_name = server_name.upper()
    if server_name == "IND":
        return "https://client.ind.freefiremobile.com/GetPlayerPersonalShow"
    if server_name in {"BR", "US", "SAC", "NA"}:
        return "https://client.us.freefiremobile.com/GetPlayerPersonalShow"
    return "https://clientbp.ggblueshark.com/GetPlayerPersonalShow"

def parse_protobuf_response(response_data):
    try:
        info = Info()
        info.ParseFromString(response_data)
        account = info.AccountInfo
        return {
            "uid": int(account.UID or 0),
            "nickname": account.PlayerNickname or "",
            "likes": int(account.Likes or 0),
            "region": account.PlayerRegion or "",
            "level": int(account.Levels or 0),
        }
    except Exception as exc:
        app.logger.exception("Protobuf parsing error: %s", exc)
        return None

async def single_request(server_name, uid, token):
    url = get_url(server_name)
    payload_hex = encrypt_api("08" + Encrypt_ID(str(uid)) + "1801")
    payload = bytes.fromhex(payload_hex)

    headers = {
        "ReleaseVersion": "OB56",
        "X-GA": "v1 1",
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/octet-stream",
    }

    timeout = aiohttp.ClientTimeout(total=15)
    connector = aiohttp.TCPConnector(ssl=False)

    async with aiohttp.ClientSession(
        timeout=timeout, connector=connector
    ) as session:
        async with session.post(url, headers=headers, data=payload) as resp:
            body = await resp.read()
            return resp.status, body

@app.get("/")
def index():
    return jsonify({
        "ok": True,
        "service": "Royal Visit API",
        "mode": "safe diagnostic",
        "usage": "/IND/<uid>",
    })

@app.get("/health")
def health():
    return jsonify({"ok": True})

@app.get("/<string:server>/<int:uid>")
def player_check(server, uid):
    server = server.upper()

    if uid <= 0:
        return jsonify({"ok": False, "error": "Invalid UID"}), 400

    tokens = load_tokens(server)
    if not tokens:
        return jsonify({
            "ok": False,
            "error": "Token missing. Set FF_TOKEN_IND (or provide a private token_ind.json).",
            "server": server,
        }), 500

    try:
        status, body = asyncio.run(single_request(server, uid, tokens[0]))
    except Exception as exc:
        app.logger.exception("Upstream request failed")
        return jsonify({
            "ok": False,
            "error": "Upstream request failed",
            "detail": "Check server logs and token/network configuration.",
        }), 502

    result = {
        "ok": status == 200,
        "upstream_status": status,
        "server": server,
        "uid_requested": uid,
    }

    if status == 200:
        info = parse_protobuf_response(body)
        if info:
            result["player"] = info
        else:
            result["error"] = "Response received but protobuf could not be decoded"
    else:
        # Do not expose the upstream response body/token material.
        result["error"] = "Upstream rejected the request"

    return jsonify(result), (200 if status == 200 else 502)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
