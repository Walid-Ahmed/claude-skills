#!/usr/bin/env python3
"""free-voice: text-to-speech with Google Gemini TTS (free tier), stdlib only.

Commands:
  say      TEXT|-f FILE [-o OUT.wav] [--voice NAME|voice_id] [--style "tired"] [--model M]
  design   --name NAME --desc "1-2 sentences" [--gender male|female|neutral] [--lang en-US] [-o preview.wav]
  delete   VOICE_ID
  list     [--search WORD] [--gender ...] [--lang en-US]
  voices   (show studio voices + your saved voices)
  default  NAME|voice_id      (set default voice)
  usage    (today's request counts per model)
  where    (show where the key, settings and audio are kept)

The API key is read from key.txt next to this file (or GEMINI_API_KEY). It is never printed.
"""
import argparse, base64, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
# Where your key, settings and audio live. A copied skill folder keeps them inside itself;
# a plugin install (whose folder is replaced on updates) keeps them in ~/.free-voice.
_HOME_SKILL = os.path.realpath(os.path.expanduser("~/.claude/skills/free-voice"))
DATA = os.environ.get("FREE_VOICE_HOME") or (
    HERE if os.path.realpath(HERE) == _HOME_SKILL else os.path.expanduser("~/.free-voice"))
os.makedirs(os.path.join(DATA, "out"), exist_ok=True)
API = "https://generativelanguage.googleapis.com/v1beta"
MODELS = [
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
]
# Designed voices (voice_...) only work on the 3.8 models.
CUSTOM_OK = {"gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"}
STUDIO = {
    "Zephyr": "Bright", "Puck": "Upbeat", "Charon": "Informative", "Kore": "Firm",
    "Fenrir": "Excitable", "Leda": "Youthful", "Orus": "Firm", "Aoede": "Breezy",
    "Callirrhoe": "Easy-going", "Autonoe": "Bright", "Enceladus": "Breathy",
    "Iapetus": "Clear", "Umbriel": "Easy-going", "Algieba": "Smooth", "Despina": "Smooth",
    "Erinome": "Clear", "Algenib": "Gravelly", "Rasalgethi": "Informative",
    "Laomedeia": "Upbeat", "Achernar": "Soft", "Alnilam": "Firm", "Schedar": "Even",
    "Gacrux": "Mature", "Pulcherrima": "Forward", "Achird": "Friendly",
    "Zubenelgenubi": "Casual", "Sadachbia": "Lively", "Sadaltager": "Knowledgeable",
    "Vindemiatrix": "Gentle", "Sulafat": "Warm",
}
MAX_WORDS = 1200  # input limit is 8,192 tokens; stay well under


def path(name):
    return os.path.join(DATA, name)


def load(name, default):
    try:
        with open(path(name)) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(name, data):
    with open(path(name), "w") as f:
        json.dump(data, f, indent=2)


def api_key():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        try:
            with open(path("key.txt")) as f:
                key = f.read().strip()
        except FileNotFoundError:
            pass
    if not key:
        sys.exit("No API key yet. Ask Claude: \"set up free-voice\" (key goes in " + path("key.txt") + ")")
    return key


def request(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "x-goog-api-key": api_key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"error": {"message": raw[:500]}}


# ---------- usage tracking (resets midnight Pacific; UTC-8 is close enough) ----------
def today():
    return (datetime.now(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d")


def usage():
    u = load("usage.json", {})
    if u.get("day") != today():
        u = {"day": today(), "count": {}, "blocked": {}}
    return u


def bump(model):
    u = usage()
    u["count"][model] = u["count"].get(model, 0) + 1
    save("usage.json", u)


def block(model, seconds):
    u = usage()
    u["blocked"][model] = time.time() + seconds
    save("usage.json", u)


def retry_seconds(err):
    msg = json.dumps(err)
    m = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', msg)
    if m:
        return float(m.group(1))
    m = re.search(r"retry in ((?:\d+h)?(?:\d+m)?(?:[\d.]+s)?)", msg)
    if m and m.group(1):
        t = 0.0
        for n, unit in re.findall(r"([\d.]+)([hms])", m.group(1)):
            t += float(n) * {"h": 3600, "m": 60, "s": 1}[unit]
        return t
    return 3600.0


# ---------- speech ----------
def extract_audio(resp):
    for c in resp.get("candidates", []):
        for p in c.get("content", {}).get("parts", []):
            d = p.get("inlineData") or p.get("inline_data")
            if d and d.get("data"):
                return base64.b64decode(d["data"]), d.get("mimeType") or d.get("mime_type", "")
    return None, None


def pcm_to_wav(pcm, rate=24000):
    import struct
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) +
            b"data" + struct.pack("<I", len(pcm)) + pcm)


def synth_one(text, voice, style, model):
    part = {"text": text}
    if style:
        part["speech_metadata"] = {"style": style}
    if model.startswith("gemini-3.8"):
        speech = {"voiceConfig": {"voice": voice}}
    else:  # older models use the prebuiltVoiceConfig shape
        speech = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}
        if style:  # older models take style as a spoken instruction
            part = {"text": f"Say in a {style} way: {text}"}
    body = {"contents": [{"role": "user", "parts": [part]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": speech}}
    return request("POST", f"{API}/models/{model}:generateContent", body)


def synth(text, voice, style, models):
    u = usage()
    custom = voice.startswith(("voice_", "voicekey_"))
    tried = []
    for model in models:
        if custom and model not in CUSTOM_OK:
            continue
        if u["blocked"].get(model, 0) > time.time():
            continue
        for attempt in range(3):
            status, resp = synth_one(text, voice, style, model)
            if status == 200:
                audio, mime = extract_audio(resp)
                if audio is None:
                    tried.append(f"{model}: no audio in response")
                    break
                bump(model)
                if not audio.startswith(b"RIFF"):
                    audio = pcm_to_wav(audio)
                return audio, model
            if status == 429:
                wait = retry_seconds(resp)
                if wait <= 60 and attempt < 2:
                    time.sleep(wait + 1)
                    continue
                block(model, wait)
                tried.append(f"{model}: quota full (retry in ~{int(wait // 60)} min)")
            else:
                msg = resp.get("error", {}).get("message", str(resp))[:300]
                tried.append(f"{model}: HTTP {status} {msg}")
            break
    sys.exit("All models failed:\n  " + "\n  ".join(tried or ["no model available"]))


def split_text(text):
    words = text.split()
    if len(words) <= MAX_WORDS:
        return [text]
    chunks, cur = [], []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if cur and len(" ".join(cur + [sent]).split()) > MAX_WORDS:
            chunks.append(" ".join(cur)); cur = []
        cur.append(sent)
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def join_wavs(wavs):
    pcm = b"".join(w[44:] for w in wavs)  # standard 44-byte header
    return pcm_to_wav(pcm)


def resolve_voice(v):
    cfg = load("config.json", {})
    v = v or cfg.get("default_voice", "Kore")
    saved = load("voices.json", {})
    return saved.get(v, {}).get("id", v)


def cmd_say(a):
    text = open(a.file).read() if a.file else " ".join(a.text)
    if not text.strip():
        sys.exit("No text given.")
    voice = resolve_voice(a.voice)
    models = [a.model] if a.model else MODELS
    wavs, used = [], []
    for chunk in split_text(text):
        audio, model = synth(chunk, voice, a.style, models)
        wavs.append(audio); used.append(model)
    out = a.out or os.path.join(DATA, "out", datetime.now().strftime("voice-%Y%m%d-%H%M%S.wav"))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "wb") as f:
        f.write(wavs[0] if len(wavs) == 1 else join_wavs(wavs))
    print(f"Saved {out}")
    print(f"Voice: {a.voice or load('config.json', {}).get('default_voice', 'Kore')} | "
          f"model: {', '.join(sorted(set(used)))} | requests: {len(wavs)}")


def cmd_design(a):
    body = {"store": True, "voice": {
        "model": "gemini-3.8-flash-tts", "type": "prompted", "display_name": a.name,
        "gender": a.gender, "language_code": a.lang, "prompted": {"input": a.desc}}}
    status, resp = request("POST", f"{API}/voices", body)
    if status != 200:
        sys.exit(f"HTTP {status}: {resp.get('error', {}).get('message', resp)}")
    vid = resp.get("id") or resp.get("name", "").split("/")[-1]
    saved = load("voices.json", {})
    saved[a.name] = {"id": vid, "description": a.desc}
    save("voices.json", saved)
    sample = resp.get("sample_audio") or resp.get("sampleAudio") or {}
    if sample.get("data"):
        slug = re.sub(r"\W+", "-", a.name)
        out = a.out or os.path.join(DATA, "out", f"preview-{slug}.wav")
        with open(out, "wb") as f:
            f.write(base64.b64decode(sample["data"]))
        print(f"Preview: {out}")
    print(f"Created {a.name} = {vid}")


def cmd_delete(a):
    saved = load("voices.json", {})
    vid = saved.get(a.voice, {}).get("id", a.voice)
    status, resp = request("DELETE", f"{API}/voices/{vid}")
    if status not in (200, 204):
        sys.exit(f"HTTP {status}: {resp.get('error', {}).get('message', resp)}")
    save("voices.json", {k: v for k, v in saved.items() if v.get("id") != vid})
    print(f"Deleted {vid}")


def cmd_list(a):
    q = ["page_size=100"]
    if a.search: q.append("search=" + urllib.parse.quote(a.search))
    if a.gender: q.append("gender=" + a.gender)
    if a.lang: q.append("language_code=" + a.lang)
    status, resp = request("GET", f"{API}/voices?" + "&".join(q))
    if status != 200:
        sys.exit(f"HTTP {status}: {resp.get('error', {}).get('message', resp)}")
    for v in resp.get("voices", []):
        print(f"{v.get('id')}\t{v.get('display_name', '')}\t{v.get('gender', '')}\t"
              f"{v.get('language_code', '')}\t{v.get('description', '')[:80]}")


def cmd_voices(a):
    print("Studio voices:")
    for n, d in STUDIO.items():
        print(f"  {n:14} {d}")
    saved = load("voices.json", {})
    if saved:
        print("Your voices:")
        for n, v in saved.items():
            print(f"  {n:14} {v['id']}  {v.get('description', '')[:60]}")
    print("Default:", load("config.json", {}).get("default_voice", "Kore"))


def cmd_default(a):
    cfg = load("config.json", {})
    cfg["default_voice"] = a.voice
    save("config.json", cfg)
    print("Default voice:", a.voice)


def cmd_where(a):
    key = path("key.txt")
    has = os.path.exists(key) and os.path.getsize(key) > 0
    print("Data folder:", DATA)
    print("Key file:   ", key, "(has a key)" if has else "(EMPTY - run setup)")
    print("Audio:      ", os.path.join(DATA, "out"))


def cmd_usage(a):
    u = usage()
    print("Day (Pacific):", u["day"])
    for m in MODELS:
        b = u["blocked"].get(m, 0)
        note = f" (quota full, retry ~{int((b - time.time()) // 60)} min)" if b > time.time() else ""
        print(f"  {m:32} {u['count'].get(m, 0)} requests{note}")


def main():
    p = argparse.ArgumentParser(description="Free Gemini TTS voiceovers")
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("say"); x.add_argument("text", nargs="*"); x.add_argument("-f", "--file")
    x.add_argument("-o", "--out"); x.add_argument("--voice"); x.add_argument("--style")
    x.add_argument("--model"); x.set_defaults(fn=cmd_say)
    x = s.add_parser("design"); x.add_argument("--name", required=True)
    x.add_argument("--desc", required=True); x.add_argument("--gender", default="neutral")
    x.add_argument("--lang", default="en-US"); x.add_argument("-o", "--out"); x.set_defaults(fn=cmd_design)
    x = s.add_parser("delete"); x.add_argument("voice"); x.set_defaults(fn=cmd_delete)
    x = s.add_parser("list"); x.add_argument("--search"); x.add_argument("--gender")
    x.add_argument("--lang"); x.set_defaults(fn=cmd_list)
    s.add_parser("voices").set_defaults(fn=cmd_voices)
    x = s.add_parser("default"); x.add_argument("voice"); x.set_defaults(fn=cmd_default)
    s.add_parser("usage").set_defaults(fn=cmd_usage)
    s.add_parser("where").set_defaults(fn=cmd_where)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
