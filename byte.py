from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

# =================== Keys / IVs ===================
# Packet channel (encrypt_packet / decrypt_packet)
_KEY_PACKET = bytes([101, 116, 33, 120, 72, 83, 97, 119, 82, 94, 37, 56, 74, 50, 83, 53])   # "et!xHSawR^%8J2S5"
_IV_PACKET  = bytes([84, 76, 82, 118, 120, 100, 114, 114, 117, 51, 37, 80, 85, 113, 65, 54])  # "TLRvxdrru3%PUqA6"

# API channel (encrypt_api / decrypt_api) — legacy
_KEY_API = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])        # "Yg&tc%DEuh6%Zc^8"
_IV_API  = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])     # "6oyZDr22E3ychjM%"

# Direct (current) AES — first = KEY, second = IV
_DIRECT_AES_KEY        = b"4>!?DMF*4U+:T$.4"
_DIRECT_AES_IV         = b"tru1*eN!tIC.b}j~"
_DIRECT_AES_KEY_LEGACY = _KEY_API
_DIRECT_AES_IV_LEGACY  = _IV_API

_DIRECT_CLIENT_VERSION  = "1.135.3"
_DIRECT_RELEASE_VERSION = "OB56"

# =================== Byte tables ===================
_DEC = ['80','81','82','83','84','85','86','87','88','89','8a','8b','8c','8d','8e','8f',
        '90','91','92','93','94','95','96','97','98','99','9a','9b','9c','9d','9e','9f',
        'a0','a1','a2','a3','a4','a5','a6','a7','a8','a9','aa','ab','ac','ad','ae','af',
        'b0','b1','b2','b3','b4','b5','b6','b7','b8','b9','ba','bb','bc','bd','be','bf',
        'c0','c1','c2','c3','c4','c5','c6','c7','c8','c9','ca','cb','cc','cd','ce','cf',
        'd0','d1','d2','d3','d4','d5','d6','d7','d8','d9','da','db','dc','dd','de','df',
        'e0','e1','e2','e3','e4','e5','e6','e7','e8','e9','ea','eb','ec','ed','ee','ef',
        'f0','f1','f2','f3','f4','f5','f6','f7','f8','f9','fa','fb','fc','fd','fe','ff']

_XXX = ['00','01','02','03','04','05','06','07','08','09','0a','0b','0c','0d','0e','0f',
        '10','11','12','13','14','15','16','17','18','19','1a','1b','1c','1d','1e','1f',
        '20','21','22','23','24','25','26','27','28','29','2a','2b','2c','2d','2e','2f',
        '30','31','32','33','34','35','36','37','38','39','3a','3b','3c','3d','3e','3f',
        '40','41','42','43','44','45','46','47','48','49','4a','4b','4c','4d','4e','4f',
        '50','51','52','53','54','55','56','57','58','59','5a','5b','5c','5d','5e','5f',
        '60','61','62','63','64','65','66','67','68','69','6a','6b','6c','6d','6e','6f',
        '70','71','72','73','74','75','76','77','78','79','7a','7b','7c','7d','7e','7f']

# =================== AES helpers ===================
def encrypt_packet(plain_text: str) -> str:
    cipher = AES.new(_KEY_PACKET, AES.MODE_CBC, _IV_PACKET)
    return cipher.encrypt(pad(bytes.fromhex(plain_text), AES.block_size)).hex()

def decrypt_packet(packet: str) -> str:
    cipher = AES.new(_KEY_PACKET, AES.MODE_CBC, _IV_PACKET)
    return unpad(cipher.decrypt(bytes.fromhex(packet)), AES.block_size).hex()

def encrypt_api(plain_text: str) -> str:
    cipher = AES.new(_KEY_API, AES.MODE_CBC, _IV_API)
    return cipher.encrypt(pad(bytes.fromhex(plain_text), AES.block_size)).hex()

def decrypt_api(cipher_text: str) -> str:
    cipher = AES.new(_KEY_API, AES.MODE_CBC, _IV_API)
    return unpad(cipher.decrypt(bytes.fromhex(cipher_text)), AES.block_size).hex()

# =================== ID encode / decode ===================
def Decrypt_ID(da):
    """Hex string -> decimal string. Supports 4-byte (8 hex) and 5-byte (10 hex)."""
    if da is None:
        return None
    da = da.lower()

    if len(da) == 10:  # 5 bytes: [LSB, 2nd, 3rd, 4th, MSB]
        x1, x2, x3, x4, x5 = da[0:2], da[2:4], da[4:6], da[6:8], da[8:10]
        return str(
            _XXX.index(x5) * 128**4
            + _DEC.index(x2) * 128
            + _DEC.index(x1)
            + _DEC.index(x3) * 128**2
            + _DEC.index(x4) * 128**3
        )

    if len(da) == 8:   # 4 bytes: [LSB, 2nd, 3rd, MSB]
        x1, x2, x3, x4 = da[0:2], da[2:4], da[4:6], da[6:8]
        return str(
            _XXX.index(x4) * 128**3
            + _DEC.index(x2) * 128
            + _DEC.index(x1)
            + _DEC.index(x3) * 128**2
        )

    return None


def Encrypt_ID(x) -> str:
    """Decimal ID -> hex string. Pure integer math, full branch coverage."""
    x = int(x)
    if x < 0:
        raise ValueError("ID must be non-negative")
    if x >= 128**5:
        raise ValueError("ID too large (max 5 bytes / 128**5)")

    if x < 128:                       # 1 byte
        return _XXX[x]
    if x < 128**2:                    # 2 bytes
        return _DEC[x % 128] + _XXX[x // 128]
    if x < 128**3:                    # 3 bytes
        return (_DEC[x % 128]
                + _DEC[(x // 128) % 128]
                + _XXX[x // 128**2])
    if x < 128**4:                    # 4 bytes
        return (_DEC[x % 128]
                + _DEC[(x // 128) % 128]
                + _DEC[(x // 128**2) % 128]
                + _XXX[x // 128**3])
    # 5 bytes
    return (_DEC[x % 128]
            + _DEC[(x // 128) % 128]
            + _DEC[(x // 128**2) % 128]
            + _DEC[(x // 128**3) % 128]
            + _XXX[x // 128**4])


# Backwards-compatible alias (old name had print() debug spam + same bugs)
Encrypt = Encrypt_ID


# =================== Smoke test ===================
if __name__ == "__main__":
    print(decrypt_api(b'\xb7C\x1bG\xb8u\x8b\xec\xad\x82\x9c\xa9)\xe3\xde)'.hex()))
    print(Encrypt_ID(270279853))                    # -> adc9f08001
    print(Decrypt_ID(Encrypt_ID(270279853)))        # -> 270279853  (round-trip OK)