
# ♥️♥️♥️♥️♥️ RISHU VISIT API
# I LOVE YOU VINNY TOOO MUCH 😋😋😋😋

import os
import json
import asyncio
import aiohttp
import zlib
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from flask import Flask, request, jsonify

try:
    import blackboxprotobuf
    HasBlackbox = True
except ImportError:
    HasBlackbox = False

App = Flask(__name__)

AesKey = b'4>!?DMF*4U+:T$.4'
AesIv = b'tru1*eN!tIC.b}j~'
Endpoint = "https://client.ind.freefiremobile.com/GetPlayerPersonalShow"

RegionFullMap = {
    "IND": "India",
    "BD": "Bangladesh",
    "PK": "Pakistan",
    "US": "United States",
    "ID": "Indonesia",
    "MY": "Malaysia",
    "SG": "Singapore",
    "TH": "Thailand",
    "VN": "Vietnam",
    "PH": "Philippines",
    "BR": "Brazil",
    "RU": "Russia",
    "MX": "Mexico",
    "CO": "Colombia",
    "AR": "Argentina",
    "PE": "Peru",
    "CL": "Chile",
    "EG": "Egypt",
    "SA": "Saudi Arabia",
    "AE": "United Arab Emirates",
    "TR": "Turkey",
    "KR": "South Korea",
    "JP": "Japan",
    "CN": "China",
    "TW": "Taiwan",
    "HK": "Hong Kong",
    "MM": "Myanmar",
    "KH": "Cambodia",
    "LA": "Laos",
    "NP": "Nepal",
    "LK": "Sri Lanka",
    "GH": "Ghana",
    "NG": "Nigeria",
    "KE": "Kenya",
    "ZA": "South Africa",
}

SmallCapsMap = {
    'ᴀ': 'A', 'ʙ': 'B', 'ᴄ': 'C', 'ᴅ': 'D', 'ᴇ': 'E',
    'ꜰ': 'F', 'ɢ': 'G', 'ʜ': 'H', 'ɪ': 'I', 'ᴊ': 'J',
    'ᴋ': 'K', 'ʟ': 'L', 'ᴍ': 'M', 'ɴ': 'N', 'ᴏ': 'O',
    'ᴘ': 'P', 'ʀ': 'R', 'ꜱ': 'S', 'ᴛ': 'T', 'ᴜ': 'U',
    'ᴠ': 'V', 'ᴡ': 'W', 'ʏ': 'Y', 'ᴢ': 'Z',
}


def RishuEncrypt(Data: bytes) -> bytes:
    Cipher = AES.new(AesKey, AES.MODE_CBC, AesIv)
    return Cipher.encrypt(pad(Data, AES.block_size))


def RishuDecrypt(Data: bytes):
    if not Data or len(Data) % 16 != 0:
        return None
    try:
        Cipher = AES.new(AesKey, AES.MODE_CBC, AesIv)
        try:
            return unpad(Cipher.decrypt(Data), AES.block_size)
        except ValueError:
            return Cipher.decrypt(Data)
    except Exception:
        return None


def WriteVarint(Value: int) -> bytes:
    Result = []
    while Value > 0x7F:
        Result.append((Value & 0x7F) | 0x80)
        Value >>= 7
    Result.append(Value)
    return bytes(Result)


def WriteField(FieldNum: int, FieldType: int, Value: int) -> bytes:
    Key = (FieldNum << 3) | FieldType
    return WriteVarint(Key) + WriteVarint(Value)


def BuildPayload(TargetUid: int) -> bytes:
    Payload = WriteField(1, 0, TargetUid)
    Payload += WriteField(2, 0, 9)
    Payload += WriteField(3, 0, 1)         # MY LOVE 💕 💕 💕 💕 💕 💕 VINNY 
    Payload += WriteField(4, 0, 1)
    return Payload


def TryBlackboxDecode(Data: bytes):
    if not HasBlackbox or not Data:
        return None
    try:
        Decoded, _ = blackboxprotobuf.decode_message(Data)
        if Decoded:
            return Decoded
    except Exception:
        pass
    return None


def DecodeResponse(Data: bytes) -> dict:
    if not isinstance(Data, bytes) or not Data:
        return {"source": "empty", "data": {}, "raw_hex": "", "length": 0}

    if Data.startswith(b"\x1f\x8b"):
        try:
            Data = zlib.decompress(Data, 16 + zlib.MAX_WBITS)
        except zlib.error:
            pass

    Candidates = [("raw", Data)]
    if len(Data) > 64:
        Candidates.append(("offset-64", Data[64:]))
    Decrypted = RishuDecrypt(Data)
    if Decrypted:
        Candidates.insert(0, ("aes-decrypted", Decrypted))

    for Label, Raw in Candidates:
        Decoded = TryBlackboxDecode(Raw)
        if Decoded is not None:
            return {
                "source": Label,
                "data": Decoded,
                "raw_hex": Raw.hex(),
                "length": len(Raw),
            }

    return {
        "source": "unparsed",
        "data": {},
        "raw_hex": Data.hex(),
        "length": len(Data),
    }


def BytesToText(Value):
    if isinstance(Value, bytes):
        return Value.decode("utf-8", errors="replace")
    if isinstance(Value, str):
        return Value
    return ""


def SafeDict(Value):
    return Value if isinstance(Value, dict) else {}


def SafeInt(Value, Default=0):
    try:
        return int(Value)
    except (ValueError, TypeError):
        return Default


def NormalizeAscii(Text: str) -> str:
    Out = []
    for Ch in Text:
        Code = ord(Ch)
        if 32 <= Code < 127:
            Out.append(Ch.upper())
        elif Ch in SmallCapsMap:
            Out.append(SmallCapsMap[Ch])
    return ''.join(Out).strip()


def ExtractFirst(Data, Paths):
    for Path in Paths:
        Value = Data
        for Key in Path:
            if isinstance(Value, dict):
                Value = Value.get(Key)
            else:
                Value = None
                break
        if Value is not None and Value != "":
            return Value
    return None


# Zesty MeRA DOST ♥️♥️♥️♥️♥️♥️

def ExtractPlayerInfo(Response: dict) -> dict:
    Data = SafeDict(Response.get("data"))

    Main = SafeDict(Data.get("1"))
    GuildData = SafeDict(Data.get("5"))
    ProfileData = SafeDict(Data.get("9"))

    RawName = BytesToText(Main.get("3", b""))
    NameAscii = NormalizeAscii(RawName)

    Uid = SafeInt(Main.get("1", 0))
    Lvl = SafeInt(Main.get("6", 0))
    RegionCode = BytesToText(Main.get("5", "")).upper()

    GuildName = BytesToText(GuildData.get("2", ""))

    Bio = BytesToText(ProfileData.get("9", ""))

    RegionFull = RegionFullMap.get(RegionCode, RegionCode or "Unknown")

    return {
        "Name": RawName or "Unknown",
        "NameASCII": NameAscii or "Unknown",
        "UID": Uid,
        "LVL": Lvl,
        "Bio": Bio,
        "Region": RegionFull,
        "RegionCode": RegionCode or "Unknown",
        "Guild": GuildName or "None",
    }


async def Visit(Session, Jwt: str, TargetUid: int):
    RequestRaw = BuildPayload(TargetUid)
    EncryptedRequest = RishuEncrypt(RequestRaw)

    Headers = {
        'User-Agent': 'Dalvik/2.1.0 (Linux; U; Android 9; ASUS_Z01QD Build/PI)',
        'Connection': 'Keep-Alive',
        'Accept-Encoding': 'gzip',
        'Content-Type': 'application/octet-stream',
        'Authorization': f'Bearer {Jwt}',
        'X-Unity-Version': '2018.4.11f1',
        'X-GA': 'v1 1',
        'ReleaseVersion': 'OB56',
    }

    try:
        async with Session.post(Endpoint, headers=Headers, data=EncryptedRequest, timeout=15) as Resp:
            if Resp.status != 200:
                Body = await Resp.read()
                return {
                    "status": Resp.status,
                    "error": f"HTTP {Resp.status}",
                    "body_hex": Body.hex()[:200],
                }
            ResponseData = await Resp.read()
            Decoded = DecodeResponse(ResponseData)
            return {"status": 200, "data": Decoded}
    except Exception as E:
        return {"status": None, "error": str(E)}

# 1.2k KAB COMPLETE HOGA 😂😂😂😂😂
def LoadTokens():
    tokens_json = os.environ.get("TOKENS_JSON")

    try:
        if tokens_json:
            data = json.loads(tokens_json)
        else:
            with open("tokens.json", "r") as f:
                data = json.load(f)

        if not isinstance(data, list):
            return []

        tokens = []

        for item in data:
            if isinstance(item, str):
                jwt = item
            elif isinstance(item, dict):
                jwt = item.get("jwt") or item.get("JWT")
            else:
                continue

            if isinstance(jwt, str) and jwt.strip():
                tokens.append(jwt.strip())

        return tokens

    except (OSError, json.JSONDecodeError) as e:
        print(f"Token loading error: {e}")
        return []


def Handler(Request):
    if hasattr(Request, "query_params"):
        UID = Request.query_params.get("UID")
    else:
        UID = Request.get("queryStringParameters", {}).get("UID")

    if not UID:
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Missing UID"})
        }

    try:
        TargetUid = int(UID)
    except (ValueError, TypeError):
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Account Id Must Be Number"})
        }

    Tokens = LoadTokens()
    if not Tokens:
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": "No tokens available. Set TOKENS_JSON env var or provide tokens.json"
            })
        }

    async def RunAll():
        async with aiohttp.ClientSession() as Session:
            Tasks = [
                Visit(Session, Jwt.strip(), TargetUid)
                for Jwt in Tokens
                if Jwt.strip()
            ]
            if not Tasks:
                return []
            return await asyncio.gather(*Tasks, return_exceptions=False)

    Loop = asyncio.new_event_loop()
    try:
        Results = Loop.run_until_complete(RunAll())
    finally:
        Loop.close()

    Total = len(Results)
    Successful = sum(1 for R in Results if isinstance(R, dict) and R.get("status") == 200)
    Failed = Total - Successful

    Info = {
        "Name": "Unknown",
        "NameASCII": "Unknown",
        "UID": TargetUid,
        "LVL": 0,
        "Bio": "",
        "Region": "Unknown",
        "RegionCode": "Unknown",
        "Guild": "None",
    }
    Source = "none"

    for R in Results:
        if not isinstance(R, dict) or R.get("status") != 200:
            continue
        Response = R.get("data") or {}
        Candidate = ExtractPlayerInfo(Response)
        if Candidate.get("Name") and Candidate["Name"] != "Unknown":
            Info = Candidate
            Source = Response.get("source", "raw")
            break
        if Info["Name"] == "Unknown":
            Info = Candidate
            Source = Response.get("source", "raw")

    Summary = {
        "Name": Info["Name"],
      
        "UID": Info["UID"],
        "LVL": Info["LVL"],
        "Bio": Info["Bio"],
        "Region": Info["Region"],
        "RegionCode": Info["RegionCode"],
       
        "Visit Sent": Total,
        "Success": Successful,
        "Failed": Failed,
     
        "Creator": "Created by Rishu",
    }

    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(Summary, indent=2, default=str)
    }


@App.route("/", methods=["GET"])
def LocalHandler():
    FlaskRequest = {"queryStringParameters": request.args.to_dict()}
    Response = Handler(FlaskRequest)
    StatusCode = Response.get("statusCode", 200)
    Body = Response.get("body", "{}")
    try:
        Data = json.loads(Body)
    except (json.JSONDecodeError, TypeError):
        Data = {"response": Body}
    return jsonify(Data), StatusCode


@App.route("/health", methods=["GET"])
def Health():
    return jsonify({
        "Status": "Online",
        "Service": "Rishu",
        "Creator": "Created by Rishu"
    })


if __name__ == "__main__":
    App.run(host="0.0.0.0", port=5000, debug=False, threaded=True)