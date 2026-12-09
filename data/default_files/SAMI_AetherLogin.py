#════════════════════════════

import asyncio
import random
import uuid
import time
import json
import sys
from datetime import datetime

import httpx
from google_play_scraper import app as play_scraper
from protobuf_decoder.protobuf_decoder import Parser
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from Pb2 import SAMI_LoginResponse, SAMI_PortSchema


# ═══════════════════════════════════════════════════════════════
#              ★ প্রিমিয়াম কনসোল ডিজাইন ইউটিল (SAMI YT) ★
# ═══════════════════════════════════════════════════════════════

def _c(text, color):
    """সহজ রঙিন টেক্সট হেল্পার"""
    colors = {
        "cyan":    "\033[1;36m",
        "green":   "\033[1;32m",
        "yellow":  "\033[1;33m",
        "red":     "\033[1;31m",
        "magenta": "\033[1;35m",
        "white":   "\033[1;37m",
        "gray":    "\033[1;90m",
        "reset":   "\033[0m",
    }
    return f"{colors.get(color, '')}{text}{colors['reset']}"


def log(level, msg):
    """টাইমস্ট্যাম্প ও আইকনসহ প্রিমিয়াম লগ"""
    icons = {
        "INFO":  ("cyan",    "ℹ"),
        "OK":    ("green",   "✔"),
        "WAIT":  ("yellow",  "⏳"),
        "WARN":  ("yellow",  "⚠"),
        "ERROR": ("red",     "✘"),
        "BOT":   ("magenta", "★"),
        "NET":   ("cyan",    "⇄"),
    }
    color, icon = icons.get(level, ("white", "•"))
    ts = time.strftime("%H:%M:%S")
    print(f"{_c(f'[{ts}]', 'gray')} {_c(f'{icon} {level:<5}', color)} │ {msg}")


def print_banner():
    """লগইন ইঞ্জিনের প্রিমিয়াম ব্যানার"""
    print("\n" + "═" * 68)
    print(_c("      ★  R A F I N  T x T  —  P R E M I U M   L O G I N  ★", "magenta"))
    print(_c("             Free Fire OB55 Guest Login Engine", "cyan"))
    print("═" * 68 + "\n")


def print_box(title, pairs):
    """সুন্দর বক্সে কী-ভ্যালু দেখাবে"""
    width = 60
    print(_c(f"┌{'─' * width}┐", "magenta"))
    print(_c("│", "magenta") + _c(f" {title.center(width - 2)} ", "yellow") + _c("│", "magenta"))
    print(_c(f"├{'─' * width}┤", "magenta"))
    for k, v in pairs:
        line = f"  {_c(f'{k:<16}', 'cyan')}: {_c(str(v), 'green')}"
        pad_len = width - 4 - len(k) - len(str(v))
        print(_c("│", "magenta") + f" {line}{' ' * max(pad_len, 0)}" + _c("│", "magenta"))
    print(_c(f"└{'─' * width}┘", "magenta") + "\n")


# ═══════════════════════════════════════════════════════════════
#              ★ কনস্ট্যান্ট (SAMI YT এডিশন) ★
# ═══════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════
# SAMI_Login.py — SAMI লগইন ইঞ্জিন (OB55 ফিক্সড)
# ═══════════════════════════════════════════════════════════════

import asyncio, random, uuid, time, json
import httpx
from datetime import datetime
from protobuf_decoder.protobuf_decoder import Parser
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

# ═══════════════════════════════════════════════════════════════
# SAMI — গ্লোবাল কী ও সেটিংস
# ═══════════════════════════════════════════════════════════════

AES_KEY = b'Yg&tc%DEuh6%Zc^8'
AES_IV  = b'6oyZDr22E3ychjM%'

REGION_LANG = {
    "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
    "ME": "ar", "VN": "vi", "TW": "zh", "CIS": "ru", "TH": "th",
    "EU": "en", "US": "en", "SAC": "es", "LK": "en", "BR": "pt",
}

DEFAULT_HEADERS = {
    'User-Agent': 'UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)',
    'Connection': 'Keep-Alive',
    'Accept-Encoding': 'gzip',
    'Content-Type': 'application/x-www-form-urlencoded',
    'Expect': '100-continue',
    'X-Unity-Version': '2018.4.12f1',
    'X-GA': 'v1 1',
    'ReleaseVersion': 'OB55',
}


# ═══════════════════════════════════════════════════════════════
# SAMI — প্রোটোবাফ সহায়ক ফাংশন
# ═══════════════════════════════════════════════════════════════

def _pb_varint(n):
    """SAMI — ভ্যারিয়েন্ট এনকোড"""
    if n < 0:
        n = (1 << 64) + n
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            b |= 0x80
        out.append(b)
        if not n:
            break
    return bytes(out)


def _pb_tag(f, w):
    """SAMI — ট্যাগ তৈরি"""
    return _pb_varint((f << 3) | w)


def _pb_field(f, v):
    """SAMI — প্রোটোবাফ ফিল্ড এনকোড"""
    if isinstance(v, bool):
        v = int(v)
    if isinstance(v, int):
        return _pb_tag(f, 0) + _pb_varint(v)
    if isinstance(v, str):
        d = v.encode('utf-8')
        return _pb_tag(f, 2) + _pb_varint(len(d)) + d
    if isinstance(v, (bytes, bytearray)):
        d = bytes(v)
        return _pb_tag(f, 2) + _pb_varint(len(d)) + d
    return b""


def _read_varint(data, pos):
    """SAMI — ভ্যারিয়েন্ট পড়া"""
    r = 0
    s = 0
    while pos < len(data):
        b = data[pos]
        pos += 1
        r |= (b & 0x7F) << s
        if not (b & 0x80):
            break
        s += 7
    return r, pos


def _parse_protobuf(data: bytes) -> dict:
    """SAMI — প্রোটোবাফ পার্সার"""
    fields = {}
    pos = 0
    n = len(data)
    while pos < n:
        try:
            key, pos = _read_varint(data, pos)
        except Exception:
            break
        fn = key >> 3
        wt = key & 7
        try:
            if wt == 0:
                v, pos = _read_varint(data, pos)
            elif wt == 2:
                ln, pos = _read_varint(data, pos)
                v = data[pos:pos + ln]
                pos += ln
            elif wt == 5:
                v = data[pos:pos + 4]
                pos += 4
            elif wt == 1:
                v = data[pos:pos + 8]
                pos += 8
            else:
                break
        except Exception:
            break
        fields.setdefault(fn, []).append(v)
    return fields


def _get_field(fields, n):
    """SAMI — ফিল্ড মান বের করা"""
    v = fields.get(n)
    if v is None:
        return None
    return v[0] if isinstance(v, list) else v


# ═══════════════════════════════════════════════════════════════
# SAMI — AES সহায়ক
# ═══════════════════════════════════════════════════════════════

async def aes_encrypt(payload: bytes, key: bytes, iv: bytes) -> bytes:
    """SAMI — AES-CBC এনক্রিপশন"""
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return cipher.encrypt(pad(payload, AES.block_size))


def aes_decrypt(key, iv, cipher: bytes) -> bytes:
    """SAMI — AES-CBC ডিক্রিপশন (ম্যানুয়াল প্যাডিং অপসারণ)"""
    d = AES.new(key, AES.MODE_CBC, iv).decrypt(cipher)
    pl = d[-1]
    if 1 <= pl <= 16:
        d = d[:-pl]
    return d


# ═══════════════════════════════════════════════════════════════
# SAMI — গেস্ট OAuth (গেস্ট অ্যাক্সেস টোকেন)
# ═══════════════════════════════════════════════════════════════

async def get_access_token(client_http, uid, password):
    """SAMI — গেস্ট OAuth টোকেন সংগ্রহ"""
    url = "https://100067.connect.garena.com/api/v2/oauth/guest/token:grant"
    headers = {
        "User-Agent": "GarenaMSDK/4.0.19P4(G011A ;Android 9;en;US;)",
        "Content-Type": "application/json; charset=utf-8",
    }
    payload = {
        "client_id": 100067,
        "client_secret": "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3",
        "client_type": 2,
        "device_id": "",
        "password": str(password),
        "response_type": "token",
        "uid": int(uid),
    }
    for attempt in range(3):
        try:
            r = await client_http.post(url, headers=headers, json=payload)
            if r.status_code in (200, 201):
                j = r.json()
                if j.get("code") == 0:
                    d = j.get("data", {})
                    return d.get("open_id"), d.get("access_token"), 4
            print(f"[SAMI OAuth {attempt+1}] HTTP {r.status_code}: {r.text[:200]}")
        except Exception as e:
            print(f"[SAMI OAuth {attempt+1}] সমস্যা: {e}")
        await asyncio.sleep(0.8)
    return None


# ═══════════════════════════════════════════════════════════════
# SAMI — MajorLogin পেলোড তৈরি
# ═══════════════════════════════════════════════════════════════

async def build_majorlogin_payload(open_id, access_token, platform, client_version,
                                    client_ip=None, region="BD"):
    """SAMI — MajorLogin এর জন্য সম্পূর্ণ প্রোটোবাফ পেলোড তৈরি"""
    P = {}
    P[3]  = time.strftime("%Y-%m-%d %H:%M:%S")
    P[4]  = "free fire"
    P[5]  = 1
    P[7]  = str(client_version)
    P[8]  = "Android OS 14 / API-34 (UP1A.231005.007/V816.0.15.0.UNQMIXM)"
    P[9]  = "Handheld"
    P[10] = "Grameenphone" if region == "BD" else "JIO"
    P[11] = "CarrierDataNetwork"
    P[12] = 1666
    P[13] = 750
    P[14] = "352"
    P[15] = "ARM64 FP ASIMD AES | 2400 | 8"
    P[16] = 5563
    P[17] = "Mali-G57 MC2"
    P[18] = "OpenGL ES 3.2 v1.r32p1-01eac0.0a0b917d9265b4c01be9925306306139"
    P[19] = f"Google|{str(uuid.uuid4())}"
    if client_ip:
        P[20] = str(client_ip)
    P[21] = REGION_LANG.get(region, "en")
    P[22] = str(open_id)
    P[23] = "4"
    P[24] = "Handheld"
    P[25] = _pb_field(6, 55) + _pb_field(8, 81)
    P[29] = str(access_token)
    P[30] = 1
    P[41] = P[10]
    P[42] = "Cellular"
    P[57] = "7428b253defc164018c604a1ebbfebdf"
    P[60] = 109685
    P[61] = 58294
    P[62] = 797
    P[63] = 18000
    P[64] = 58818
    P[65] = 109685
    P[66] = 58818
    P[67] = 109685
    P[73] = 2
    P[74] = "/data/app/~~cqQgpdMykLQEM3odipXatw==/com.dts.freefireth-G6e5yOt1dtuXG5Ambhj18g==/lib/arm64"
    P[76] = 1
    P[77] = "b8e0cd5e295eee42f5860d3c86e483dd|/data/app/~~cqQgpdMykLQEM3odipXatw==/com.dts.freefireth-G6e5yOt1dtuXG5Ambhj18g==/base.apk"
    P[78] = 3
    P[79] = 2
    P[81] = "64"
    P[83] = "2019121229"
    P[85] = 3
    P[86] = "OpenGLES2"
    P[87] = 4095
    P[88] = 8
    P[89] = b"FwQVTgUPX1UaUllDDwcWCRBpWAUOUgsvA1snWlBaO1kFYg=="
    P[90] = "Dhaka" if region == "BD" else "Mumbai"
    P[91] = "C"
    P[92] = 8043
    P[93] = "android"
    P[94] = ("KqsHT4XbSZhqerDNUhjbS3DxG/4+I62zQU2tZFJN91kBUICAlZ5yujshLKvjlk/"
             "KiShfKfis8EeB1PMhFHIodWPncZC4fCHYF3TcTwNj95aWY/S3")
    P[95] = 111207
    P[96] = '{"cur_rate":[60,90,120],"support_etc2":false}'
    P[97] = 1
    P[98] = 1
    P[99] = "4"
    P[100] = "4"
    P[102] = "GQ]        e"
    P[103] = 1
    P[104] = 45174
    P[105] = 1
    P[106] = ("https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|"
              "https://core-bs.ggpolarbear.com/live/ABHotUpdates/|"
              "a4332cb1c1a84e51dd77441e4856ed5a")
    P[107] = "1.9393e7b8e53e8aeb"

    proto_bytes = b""
    for f, v in P.items():
        proto_bytes += _pb_field(f, v)

    return await aes_encrypt(proto_bytes, AES_KEY, AES_IV)


# ═══════════════════════════════════════════════════════════════
# SAMI — MajorLogin কল
# ═══════════════════════════════════════════════════════════════

async def send_majorlogin(client_http, data, release_version, server_url):
    """SAMI — MajorLogin অনুরোধ পাঠানো ও প্রতিক্রিয়া ডিকোড"""
    try:
        url = server_url.rstrip('/') + "/MajorLogin"
        hdrs = DEFAULT_HEADERS.copy()
        hdrs["ReleaseVersion"] = str(release_version)
        hdrs["X-GA-SV"] = str(int(time.time()))
        r = await client_http.post(url, headers=hdrs, data=data)
        print(f"[SAMI MajorLogin] HTTP {r.status_code} | {len(r.content)} বাইট")
        if r.status_code not in (200, 201) or len(r.content) < 40:
            print(f"[SAMI MajorLogin ব্যর্থ] {r.text[:300]}")
            return None

        raw = r.content
        fields = None
        # বিভিন্ন অফসেটে পার্স করার চেষ্টা
        for method, body in [("raw", raw), ("skip64", raw[64:]),
                             ("skip32", raw[32:]), ("skip16", raw[16:])]:
            try:
                parsed = _parse_protobuf(body)
                if 8 in parsed:
                    fields = parsed
                    print(f"[SAMI MajorLogin] {method} দিয়ে ডিকোড সফল")
                    break
            except Exception:
                pass

        if not fields:
            for skip in (0, 16, 32, 64):
                try:
                    body = raw[skip:]
                    if len(body) % 16 != 0:
                        continue
                    dec = aes_decrypt(AES_KEY, AES_IV, body)
                    parsed = _parse_protobuf(dec)
                    if 8 in parsed:
                        fields = parsed
                        print(f"[SAMI MajorLogin] aes_skip_{skip} দিয়ে ডিকোড সফল")
                        break
                except Exception:
                    pass

        if not fields:
            print("[SAMI MajorLogin] ডিকোড ব্যর্থ")
            return None

        def _s(v):
            if v is None: return None
            if isinstance(v, bytes):
                try: return v.decode('utf-8')
                except UnicodeDecodeError: return None
            return str(v)

        return {
            "token":      _s(_get_field(fields, 8)),
            "url":        _s(_get_field(fields, 10)),
            "key":        _get_field(fields, 22) or AES_KEY,
            "iv":         _get_field(fields, 23) or AES_IV,
            "account_id": _get_field(fields, 1),
            "region":     _s(_get_field(fields, 2)),
            "timestamp":  _get_field(fields, 21) or int(time.time()),
        }
    except Exception as e:
        print(f"[SAMI MajorLogin ত্রুটি] {e}")
        return None


# ═══════════════════════════════════════════════════════════════
# SAMI — GetLoginData কল
# ═══════════════════════════════════════════════════════════════

async def send_getlogin(client_http, data, base_url, token, release_version):
    """SAMI — GetLoginData অনুরোধ পাঠানো"""
    try:
        url = base_url.rstrip('/') + "/GetLoginData"
        hdrs = DEFAULT_HEADERS.copy()
        hdrs["ReleaseVersion"] = str(release_version)
        hdrs["Authorization"] = f"Bearer {token}"
        hdrs["X-GA-SV"] = str(int(time.time()))
        r = await client_http.post(url, headers=hdrs, data=data)
        print(f"[SAMI GetLoginData] HTTP {r.status_code} | {len(r.content)} বাইট")
        if r.status_code not in (200, 201):
            return None

        raw = r.content
        fields = None
        for body in (raw, raw[64:], raw[32:]):
            try:
                parsed = _parse_protobuf(body)
                if parsed and len(parsed) > 3:
                    fields = parsed
                    break
            except Exception:
                pass

        if not fields:
            for skip in (0, 16, 32, 64):
                try:
                    body = raw[skip:]
                    if len(body) % 16 != 0:
                        continue
                    dec = aes_decrypt(AES_KEY, AES_IV, body)
                    parsed = _parse_protobuf(dec)
                    if parsed and len(parsed) > 3:
                        fields = parsed
                        break
                except Exception:
                    pass

        if not fields:
            return None

        def _s(v):
            if v is None: return None
            if isinstance(v, bytes):
                try: return v.decode('utf-8')
                except UnicodeDecodeError: return None
            return str(v)

        return {
            "online_addr":  _s(_get_field(fields, 14)) or "0.0.0.0:0",
            "chat_addr":    _s(_get_field(fields, 32)),
            "account_name": _s(_get_field(fields, 4)) or "অজানা",
        }
    except Exception as e:
        print(f"[SAMI GetLoginData ত্রুটি] {e}")
        return None


# ═══════════════════════════════════════════════════════════════
# SAMI — ভার্সন কনফিগারেশন
# ═══════════════════════════════════════════════════════════════

async def version_config(client_http, region="BD"):
    """SAMI — সার্ভার ভার্সন তথ্য সংগ্রহ"""
    lang = REGION_LANG.get(region, "en")
    api_url = (f"https://version.ggwhitehawk.com/live/ver.php"
               f"?version=1.132.9&lang={lang}&device=android&channel=android"
               f"&appstore=googleplay&region={region}")
    try:
        r = await client_http.get(api_url)
        data = r.json()
        return (data.get("latest_release_version", "OB55"),
                data.get("remote_version", "1.132.9"),
                data.get("server_url", "https://loginbp.ggpolarbear.com"))
    except Exception as e:
        print(f"[SAMI ভার্সন কনফিগ ত্রুটি] {e}")
        return ("OB55", "1.132.9", "https://loginbp.ggpolarbear.com")


# ═══════════════════════════════════════════════════════════════
# SAMI — মূল লগইন প্রক্রিয়া
# ═══════════════════════════════════════════════════════════════

async def do_login(uid, password, region_pref="BD", client_ip=None):
    """SAMI — সম্পূর্ণ লগইন প্রক্রিয়া (OAuth → MajorLogin → GetLoginData)"""
    async with httpx.AsyncClient(verify=False, timeout=20.0) as client:
        print("[SAMI] ভার্সন কনফিগ সংগ্রহ হচ্ছে...")
        rel, cver, srv = await version_config(client, region_pref)
        print(f"[SAMI] রিলিজ={rel} | ভার্সন={cver} | সার্ভার={srv}")

        print("[SAMI] OAuth টোকেন সংগ্রহ হচ্ছে...")
        tg = await get_access_token(client, uid, password)
        if not tg:
            print("[SAMI] ❌ OAuth ব্যর্থ হয়েছে")
            return None
        open_id, access_token, platform = tg
        print(f"[SAMI] ✅ open_id={open_id}")

        print("[SAMI] MajorLogin পেলোড তৈরি হচ্ছে...")
        payload = await build_majorlogin_payload(
            open_id, access_token, platform, cver,
            client_ip=client_ip, region=region_pref)

        print("[SAMI] MajorLogin অনুরোধ পাঠানো হচ্ছে...")
        major = await send_majorlogin(client, payload, rel, srv)
        if not major or not major.get("token"):
            print("[SAMI] ❌ MajorLogin ব্যর্থ হয়েছে")
            return None

        base = major.get("url") or srv
        if not base.startswith("http"):
            base = "https://" + base

        print("[SAMI] GetLoginData অনুরোধ পাঠানো হচ্ছে...")
        gl = await send_getlogin(client, payload, base, major["token"], rel)
        if not gl:
            print("[SAMI] ❌ GetLoginData ব্যর্থ হয়েছে")
            return None

        oa = gl["online_addr"]
        oip, oport = oa.split(":", 1) if ":" in oa else ("0.0.0.0", "0")
        ca = gl["chat_addr"] or oa
        cip, cport = ca.split(":", 1) if ":" in ca else (oip, oport)

        print(f"[SAMI] ✅ লগইন সফল — অ্যাকাউন্ট: {gl.get('account_name', 'অজানা')}")
        print(f"[SAMI] অনলাইন ঠিকানা: {oip}:{oport}")
        print(f"[SAMI] চ্যাট ঠিকানা: {cip}:{cport}")

        return {
            "bot_uid":      str(major["account_id"]),
            "token":        major["token"],
            "region":       major.get("region") or region_pref,
            "key":          major.get("key") or AES_KEY,
            "iv":           major.get("iv") or AES_IV,
            "timestamp":    major.get("timestamp") or int(time.time()),
            "online_ip":    oip,
            "online_port":  oport,
            "chat_ip":      cip,
            "chat_port":    cport,
            "account_name": gl.get("account_name", "অজানা"),
            "clan_id":      None,
            "clan_data":    None,
            "server_url":   base,
        }