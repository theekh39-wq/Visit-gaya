import os
import json
import asyncio
import aiohttp
import zlib
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
import blackboxprotobuf
from flask import Flask, request, jsonify
app = Flask(__name__)

# ---------- Constants ----------
AES_KEY = b'4>!?DMF*4U+:T$.4'
AES_IV  = b'tru1*eN!tIC.b}j~'
ENDPOINT = "https://client.ind.freefiremobile.com/GetPlayerPersonalShow"

def RISHU(data: bytes) -> bytes:
    cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    return cipher.encrypt(pad(data, AES.block_size))

def BuiLd(target_uid: int) -> bytes:
    def write_varint(value: int) -> bytes:
        result = []
        while value > 0x7f:
            result.append((value & 0x7f) | 0x80)
            value >>= 7
        result.append(value)
        return bytes(result) if result else b'\x00'

    def write_field(field_num: int, field_type: int, value: int) -> bytes:
        key = (field_num << 3) | field_type
        return write_varint(key) + write_varint(value)

    payload = write_field(1, 0, target_uid)
    payload += write_field(2, 0, 9)
    payload += write_field(3, 0, 1)
    payload += write_field(4, 0, 1)
    return payload

def DeCode(data: bytes) -> dict:
    if data.startswith(b'\x1f\x8b'):
        data = zlib.decompress(data, 16 + zlib.MAX_WBITS)
    decoded, _ = blackboxprotobuf.decode_message(data)
    return decoded

async def ViSit(session, jwt: str, target_uid: int):
    request_raw = BuiLd(target_uid)
    encrypted_request = RISHU(request_raw)

    headers = {
        'User-Agent': 'Dalvik/2.1.0 (Linux; U; Android 9; ASUS_Z01QD Build/PI)',
        'Connection': 'Keep-Alive',
        'Accept-Encoding': 'gzip',
        'Content-Type': 'application/octet-stream',
        'Authorization': f'Bearer {jwt}',
        'X-Unity-Version': '2018.4.11f1',
        'X-GA': 'v1 1',
        'ReleaseVersion': 'OB56'
    }

    try:
        async with session.post(ENDPOINT, headers=headers, data=encrypted_request, timeout=15) as resp:
            if resp.status != 200:
                return {"status": resp.status, "error": f"HTTP {resp.status}"}
            response_data = await resp.read()
            decoded = DeCode(response_data)
            return {"status": 200, "data": decoded}
    except Exception as e:
        return {"status": None, "error": str(e)}

def load_tokens():
  
    tokens_json = os.environ.get('TOKENS_JSON')
    if tokens_json:
        try:
            return json.loads(tokens_json)
        except:
            return []
 
    try:
        with open('tokens.json', 'r') as f:
            return json.load(f)
    except:
        return []


import json
import asyncio
import aiohttp
from flask import Flask, request, jsonify

app = Flask(__name__)


#

def handler(request):
    

   
    if hasattr(request, "query_params"):
        UID = request.query_params.get("UID")
    else:
        UID = request.get("queryStringParameters", {}).get("UID")

    if not UID:
        return {
            "statusCode": 400,
            "body": json.dumps({
                "error": "MiSSinG UID"
            })
        }

    try:
        target_uid = int(UID)
    except (ValueError, TypeError):
        return {
            "statusCode": 400,
            "body": json.dumps({
                "error": "Account Id MuSt Be NumBer"
            })
        }

    tokens = load_tokens()

    if not tokens:
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": (
                    "No tokens available. Set TOKENS_JSON "
                    "env var or provide tokens.json"
                )
            })
        }


    async def run_all():
        async with aiohttp.ClientSession() as session:
            tasks = [
                ViSit(session, jwt.strip(), target_uid)
                for jwt in tokens
                if jwt.strip()
            ]

            if not tasks:
                return []

            return await asyncio.gather(
                *tasks,
                return_exceptions=False
            )

    loop = asyncio.new_event_loop()

    try:
        asyncio.set_event_loop(loop)
        results = loop.run_until_complete(run_all())
    finally:
        loop.close()
        asyncio.set_event_loop(None)

    total = len(results)

    successful = sum(
        1 for r in results
        if isinstance(r, dict) and r.get("status") == 200
    )

    failed = total - successful

    summary = {
        "UID": UID,
        "ViSit Sent": total,
        "Succesful": successful,
        "Failed": failed,
        "CrEaTor": "Created by Rishu"
    }

    return {
        "statusCode": 200,
        "headers": {
            "Content-Type": "application/json"
        },
        "body": json.dumps(
            summary,
            indent=2,
            default=str
        )
    }



@app.route("/", methods=["GET"])
def local_handler():

    
    flask_request = {
        "queryStringParameters": request.args.to_dict()
    }

    response = handler(flask_request)

    status_code = response.get("statusCode", 200)

    body = response.get("body", "{}")

    try:
        data = json.loads(body)
    except (json.JSONDecodeError, TypeError):
        data = {
            "response": body
        }

    return jsonify(data), status_code


#
# ============================================================

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "StatuS":"OnLine",
        "sErViCe": "RiShu",
        "CrEator": "Created by Rishu"
    })



if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
