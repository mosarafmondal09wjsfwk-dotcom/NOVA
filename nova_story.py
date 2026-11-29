import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import time
import wave
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import Request, urlopen

from flask import Blueprint, Response, jsonify, request

story_bp = Blueprint("story", __name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "nova_story.db")
AUDIO_DIR = os.path.join(BASE_DIR, "story_audio")
API = "https://generativelanguage.googleapis.com/v1beta/models/"
TTS_MODEL = "gemini-3.1-flash-tts-preview"

VOICES = {
    "Fenrir (ladka - fix default)": "Fenrir",
    "Charon (ladka)": "Charon",
    "Puck (ladka)": "Puck",
    "Orus (ladka)": "Orus",
}
DEFAULT_VOICE = "Fenrir"


def _db():
    db = sqlite3.connect(DB_PATH)
    db.execute(
        "CREATE TABLE IF NOT EXISTS story_notes ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, series TEXT, part TEXT, "
        "source TEXT, notes TEXT, created_at TEXT)"
    )
    return db


def _key():
    return os.getenv("GEMINI_API_KEY", "")


def _post(model, body, timeout=300):
    req = Request(
        API + model + ":generateContent",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": _key()},
    )
    for attempt in range(2):
        try:
            return json.loads(urlopen(req, timeout=timeout).read())
        except HTTPError as exc:
            if attempt == 0 and exc.code in (429, 500, 503):
                print("[NOVA] Studio dobara try:", exc.code, flush=True)
                time.sleep(3)
                continue
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "ignore")[:300]
            except Exception:
                pass
            raise RuntimeError("Gemini error %s %s" % (exc.code, detail))


def _text_of(data):
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts).strip()


def clean_youtube_url(url):
    url = (url or "").strip()
    parsed = urlparse(url)
    host = (parsed.netloc or "").lower()
    video_id = ""
    if host.endswith("youtu.be"):
        video_id = parsed.path.strip("/")
    elif "youtube.com" in host:
        video_id = (parse_qs(parsed.query).get("v") or [""])[0]
        if not video_id and parsed.path.startswith(("/shorts/", "/live/")):
            video_id = parsed.path.split("/")[2]
    if not re.fullmatch(r"[\w-]{6,20}", video_id or ""):
        return ""
    return "https://www.youtube.com/watch?v=" + video_id


ANALYZE_PROMPT = (
    "Is video ko dhyan se dekho aur suno (aawaz aur drishya dono). Sirf JSON do, in keys ke saath: "
    "genre (kahani ka prakaar, jaise horror, romantic, comedy), "
    "summary (poori kahani ka vistaar se saar, Roman Hindi mein), "
    "characters (list; har ek mein name, role, traits), "
    "plot_points (list; kya-kya hua, kram se), "
    "setting (jagah aur samay), "
    "tone_and_style (kahani sunane ka andaaz, bhasha, mood). "
    "Agar yeh kahani nahi hai to bhi isi dhaanche mein bataao ki video kis baare mein hai."
)


def video_title(url):
    try:
        link = "https://www.youtube.com/oembed?format=json&url=" + quote(url, safe="")
        data = json.loads(urlopen(Request(link, headers={"User-Agent": "Mozilla/5.0"}), timeout=10).read())
        return (str(data.get("title", "")) + " | channel: " + str(data.get("author_name", ""))).strip(" |")
    except Exception:
        return ""


EXTRA_RULES = (
    "Yeh video aksar Bengali, Hindi ya kisi aur bhasha mein audio kahani hota hai. "
    "Pehle poori audio dhyan se suno aur samjho. Kahani ka naam, kirdaar aur jagah title aur audio ke hisaab se hi likho. "
    "Jo baat tumne asli mein sunayi ya dekhi nahi, ya jo pakki nahi hai, use 'pata nahi' likho. "
    "Kabhi bhi apni taraf se kahani, kirdaar ya naam mat banao. "
    "Kirdaaron ke naam original script (jaise Bengali) mein aur Roman mein dono likho. "
    "summary mein shuru se ant tak kya hua, kram se likho."
)


def build_prompt(url):
    title = video_title(url)
    extra = EXTRA_RULES
    if title:
        extra = "Video ka asli title aur channel (yeh bharosemand hai): " + title + ". " + extra
    return ANALYZE_PROMPT + " " + extra



LIBRARY_DIR = os.path.join(BASE_DIR, "story_library")

def _safe_slug(name, fallback="general"):
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(name or "").strip().lower()).strip("_")
    return (s[:48] or fallback)

MAX_LIBRARY_FILES = int(os.getenv("NOVA_MAX_LIBRARY_FILES", "15"))


def _extract_story_fingerprint(notes_obj):
    if not isinstance(notes_obj, dict):
        return set()
    tokens = set()
    chars = notes_obj.get("characters") or []
    for c in chars[:6]:
        if isinstance(c, dict):
            name = str(c.get("name") or "").lower()
            clean_name = re.sub(r"\([^)]*\)", " ", name)
            for tok in re.findall(r"[a-z]{3,}", clean_name):
                tokens.add(tok)
    setting = str(notes_obj.get("setting") or "").lower()
    for tok in re.findall(r"[a-z]{4,}", setting)[:8]:
        tokens.add(tok)
    return tokens


def _file_shares_identity(fpath, new_notes):
    new_fp = _extract_story_fingerprint(new_notes)
    if not new_fp:
        return False
    try:
        with open(fpath, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list) or not data:
            return False
        old_fp = set()
        for item in data[-5:]:
            if isinstance(item, dict):
                old_fp |= _extract_story_fingerprint(item.get("notes"))
        if not old_fp:
            return False
        return len(new_fp & old_fp) >= 2
    except Exception:
        return False


def _find_matching_type_file(trope_or_series, notes_obj):
    os.makedirs(LIBRARY_DIR, exist_ok=True)
    wanted = _safe_slug(trope_or_series, "general")
    existing_files = sorted(
        [fn for fn in os.listdir(LIBRARY_DIR) if fn.endswith(".json") and not fn.startswith("series_")]
    )
    exact_path = os.path.join(LIBRARY_DIR, f"{wanted}.json")
    if f"{wanted}.json" in existing_files:
        if _file_shares_identity(exact_path, notes_obj):
            return exact_path
        fp_tokens = sorted(list(_extract_story_fingerprint(notes_obj)))[:2]
        suffix = "_" + "_".join(fp_tokens) if fp_tokens else "_alt"
        alt_path = os.path.join(LIBRARY_DIR, _safe_slug(wanted + suffix, wanted + "_alt") + ".json")
        if os.path.exists(alt_path) and not _file_shares_identity(alt_path, notes_obj):
            return os.path.join(LIBRARY_DIR, _safe_slug(wanted + "_" + str(int(time.time()))[-4:], "alt") + ".json")
        return alt_path
    haystack = (wanted + " " + json.dumps(notes_obj or {}, ensure_ascii=False)).lower()
    for fn in existing_files:
        stem = fn[:-5].replace("_", " ").strip()
        cand_path = os.path.join(LIBRARY_DIR, fn)
        if stem and len(stem) >= 4 and any(tok in haystack for tok in stem.split() if len(tok) >= 4):
            if _file_shares_identity(cand_path, notes_obj):
                return cand_path
    if len(existing_files) >= MAX_LIBRARY_FILES and existing_files:
        for fn in existing_files:
            if fn != "general.json":
                return os.path.join(LIBRARY_DIR, fn)
        return os.path.join(LIBRARY_DIR, existing_files[0])
    return exact_path


def _save_to_type_file(trope_or_series, entry, relation="new_story"):
    os.makedirs(LIBRARY_DIR, exist_ok=True)
    series_slug = _safe_slug(entry.get("series"), "story")
    if str(relation or "").strip().lower() == "continuation":
        fpath = os.path.join(LIBRARY_DIR, f"series_{series_slug}.json")
    else:
        fpath = _find_matching_type_file(trope_or_series, entry.get("notes"))
    existing = []
    if os.path.exists(fpath):
        try:
            with open(fpath, encoding="utf-8") as f:
                existing = json.load(f)
            if not isinstance(existing, list):
                existing = []
        except Exception:
            existing = []
    existing.append(entry)
    existing = existing[-30:]
    with open(fpath, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)
    return fpath


def _file_shares_identity(fpath, new_notes):
    new_fp = _extract_story_fingerprint(new_notes)
    if not new_fp:
        return False
    try:
        with open(fpath, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list) or not data:
            return False
        old_fp = set()
        for item in data[-5:]:
            if isinstance(item, dict):
                old_fp |= _extract_story_fingerprint(item.get("notes"))
        if not old_fp:
            return False
        return len(new_fp & old_fp) >= 2
    except Exception:
        return False


def _find_matching_type_file(trope_or_series, notes_obj):
    os.makedirs(LIBRARY_DIR, exist_ok=True)
    wanted = _safe_slug(trope_or_series, "general")
    existing_files = sorted(
        [fn for fn in os.listdir(LIBRARY_DIR) if fn.endswith(".json") and not fn.startswith("series_")]
    )
    exact_path = os.path.join(LIBRARY_DIR, f"{wanted}.json")
    if f"{wanted}.json" in existing_files:
        if _file_shares_identity(exact_path, notes_obj):
            return exact_path
        fp_tokens = sorted(list(_extract_story_fingerprint(notes_obj)))[:2]
        suffix = "_" + "_".join(fp_tokens) if fp_tokens else "_alt"
        alt_path = os.path.join(LIBRARY_DIR, _safe_slug(wanted + suffix, wanted + "_alt") + ".json")
        if os.path.exists(alt_path) and not _file_shares_identity(alt_path, notes_obj):
            return os.path.join(LIBRARY_DIR, _safe_slug(wanted + "_" + str(int(time.time()))[-4:], "alt") + ".json")
        return alt_path
    haystack = (wanted + " " + json.dumps(notes_obj or {}, ensure_ascii=False)).lower()
    for fn in existing_files:
        stem = fn[:-5].replace("_", " ").strip()
        cand_path = os.path.join(LIBRARY_DIR, fn)
        if stem and len(stem) >= 4 and any(tok in haystack for tok in stem.split() if len(tok) >= 4):
            if _file_shares_identity(cand_path, notes_obj):
                return cand_path
    if len(existing_files) >= MAX_LIBRARY_FILES and existing_files:
        for fn in existing_files:
            if fn != "general.json":
                return os.path.join(LIBRARY_DIR, fn)
        return os.path.join(LIBRARY_DIR, existing_files[0])
    return exact_path


def _save_to_type_file(trope_or_series, entry, relation="new_story"):
    os.makedirs(LIBRARY_DIR, exist_ok=True)
    series_slug = _safe_slug(entry.get("series"), "story")
    if str(relation or "").strip().lower() == "continuation":
        fpath = os.path.join(LIBRARY_DIR, f"series_{series_slug}.json")
    else:
        fpath = _find_matching_type_file(trope_or_series, entry.get("notes"))
    existing = []
    if os.path.exists(fpath):
        try:
            with open(fpath, encoding="utf-8") as f:
                existing = json.load(f)
            if not isinstance(existing, list):
                existing = []
        except Exception:
            existing = []
    existing.append(entry)
    existing = existing[-30:]
    with open(fpath, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)
    return fpath


def _detect_continuity_and_type(new_notes, previous_rows):
    genre = str((new_notes or {}).get("genre") or "general").strip().lower()
    trope_tag = _safe_slug(genre, "general")
    if not previous_rows:
        return {
            "relation": "new_story",
            "reason": "Pehla video hai, isliye nayi kahani aur naya type bucket shuru kiya gaya.",
            "trope_bucket": trope_tag,
            "matched_series": None,
        }
    prev_compact = []
    for part_lbl, raw_n in previous_rows[-5:]:
        prev_compact.append(f"{part_lbl}: {str(raw_n)[:500]}")
    prompt = (
        "Tum ek story continuity aur genre/trope classifier ho. "
        "Pichhle videos ke notes aur naye video ke notes ko dekho aur sirf JSON return karo with keys: "
        '{"relation": "continuation" | "new_story_same_type" | "new_story_new_type", '
        '"trope_bucket": "short_snake_case_type_like_villain_system_or_horror_or_romance", '
        '"reason": "short 1-line reason in Hinglish"}.\n'
        "Pichhle notes:\n" + "\n".join(prev_compact) + "\n\nNaya video notes:\n" + json.dumps(new_notes, ensure_ascii=False)[:1500]
    )
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}}
    model = os.getenv("NOVA_GEMINI_MODEL", "gemini-3.5-flash-lite")
    try:
        raw = _text_of(_post(model, body, timeout=90))
        parsed = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
        if isinstance(parsed, dict):
            parsed["trope_bucket"] = _safe_slug(parsed.get("trope_bucket") or genre, trope_tag)
            return parsed
    except Exception:
        pass
    return {
        "relation": "new_story_same_type",
        "reason": "Pichhle notes ke hisaab se compare kiya gaya.",
        "trope_bucket": trope_tag,
        "matched_series": None,
    }

def _research_trope_mechanics(topic_query):
    q = (topic_query or "").strip()
    if not q:
        return ""
    # Agar nova_search ya nova_research module maujood ho to use karke trope mechanics nikaalein
    snippets = []
    for mod_name in ("nova_research", "nova_search"):
        try:
            mod = __import__(mod_name)
            for fn_name in ("research_topic", "web_search", "search_web", "search"):
                fn = getattr(mod, fn_name, None)
                if callable(fn):
                    res = fn(q)
                    if res:
                        snippets.append(str(res)[:1200])
                        break
        except Exception:
            continue
    if snippets:
        return "\n".join(snippets)[:2200]
    try:
        prompt = (
            f"Is novel/story type ya trope ke kaam karne ka tareeka samjhao taaki kahani boring na ho: {q}. "
            "Mukhya hooks, rules, system/progression ya tension points, aur common clichés se bachne ke 5 short points Hinglish mein likho."
        )
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"maxOutputTokens": 900}}
        model = os.getenv("NOVA_GEMINI_MODEL", "gemini-3.5-flash-lite")
        return _text_of(_post(model, body, timeout=90))[:1800]
    except Exception:
        return ""

@story_bp.route("/studio/analyze", methods=["POST"])
def analyze():
    data = request.get_json() or {}
    series = (data.get("series") or "meri_kahani").strip()[:60]
    url = clean_youtube_url(data.get("url"))
    if not url:
        return jsonify({"error": "YouTube link sahi nahi lag raha (public video ka link do)."}), 400
    if not _key():
        return jsonify({"error": "GEMINI_API_KEY nahi mili."}), 500

    part = {"fileData": {"fileUri": url}}
    start, end = str(data.get("start") or "").strip(), str(data.get("end") or "").strip()
    label = "poora video"
    if start or end:
        meta = {}
        if start:
            meta["startOffset"] = str(int(float(start) * 60)) + "s"
        if end:
            meta["endOffset"] = str(int(float(end) * 60)) + "s"
        part["videoMetadata"] = meta
        label = "minute %s se %s" % (start or "0", end or "end")

    body = {
        "contents": [{"parts": [part, {"text": build_prompt(url)}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    model = os.getenv("NOVA_VIDEO_MODEL", "gemini-3.5-flash-lite")
    t0 = time.time()
    try:
        raw = _text_of(_post(model, body))
    except Exception as exc:
        print("[NOVA] Studio analyze error:", repr(exc)[:300], flush=True)
        return jsonify({"error": str(exc)[:400]}), 502
    print("[NOVA] video analyze mein %.1f sec" % (time.time() - t0), flush=True)

    try:
        notes = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
    except Exception:
        notes = {"summary": raw}
    with _db() as db:
        prev_rows = db.execute(
            "SELECT part, notes FROM story_notes WHERE series=? ORDER BY id", (series,)
        ).fetchall()
    continuity = _detect_continuity_and_type(notes, prev_rows)
    bucket_file = _save_to_type_file(continuity.get("trope_bucket") or series, {
        "series": series,
        "part": label,
        "source": url,
        "continuity": continuity,
        "notes": notes,
        "created_at": time.strftime("%Y-%m-%d %H:%M"),
    })
    with _db() as db:
        db.execute(
            "INSERT INTO story_notes (series, part, source, notes, created_at) VALUES (?, ?, ?, ?, ?)",
            (series, label, url, json.dumps(notes, ensure_ascii=False), time.strftime("%Y-%m-%d %H:%M")),
        )
    return jsonify({
        "series": series,
        "part": label,
        "notes": notes,
        "continuity": continuity,
        "type_file": os.path.basename(bucket_file),
        "tts_credit_used": False,
    })


@story_bp.route("/studio/notes")
def notes():
    series = request.args.get("series", "").strip()
    with _db() as db:
        if series:
            rows = db.execute(
                "SELECT part, source, notes, created_at FROM story_notes WHERE series=? ORDER BY id", (series,)
            ).fetchall()
            return jsonify({"series": series, "parts": [
                {"part": r[0], "source": r[1], "notes": json.loads(r[2]), "at": r[3]} for r in rows]})
        rows = db.execute("SELECT series, COUNT(*) FROM story_notes GROUP BY series ORDER BY MAX(id) DESC").fetchall()
    return jsonify({"series": [{"name": r[0], "parts": r[1]} for r in rows]})


@story_bp.route("/studio/story", methods=["POST"])
def story():
    data = request.get_json() or {}
    series = (data.get("series") or "").strip()
    wish = (data.get("request") or "").strip()[:800]
    script = data.get("script", "roman")
    if not wish:
        return jsonify({"error": "Batao kaisi kahani chahiye."}), 400
    with _db() as db:
        rows = db.execute("SELECT part, notes FROM story_notes WHERE series=? ORDER BY id", (series,)).fetchall()
    if not rows:
        return jsonify({"error": "Is naam se koi notes nahi mile. Pehle video analyze karo."}), 400
    notes_text = "\n".join("[%s] %s" % (r[0], r[1]) for r in rows)[:12000]
    do_research = bool(data.get("research", True))
    research_info = _research_trope_mechanics(f"{series} {wish} {notes_text[:600]}") if do_research else ""
    lang = "Devanagari Hindi" if script == "devanagari" else "Roman Hindi (Hinglish, English letters mein)"
    research_section = ("\n\nTrope & Novel Mechanics Research:\n" + research_info) if research_info else ""
    prompt = (
        "Neeche ek kahani ke notes hain (genre, kirdaar, plot, andaaz).\n\n" + notes_text +
        research_section +
        "\n\nIn notes aur trope research ke aadhar par ek bilkul NAYI, engaging, non-boring original kahani likho. "
        "Mool kahani ki nakal mat karo, scenes mein tension, twist aur clear progression rakho. Maang: " + wish +
        "\nBhasha: " + lang + ". Lambai lagbhag 900 se 1400 shabd. Pehli line mein kahani ka title, phir kahani. "
        "Markdown, bullet ya * ka istemal mat karo. Sirf kahani likho."
    )
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"maxOutputTokens": 6000}}
    model = os.getenv("NOVA_GEMINI_MODEL", "gemini-3.5-flash-lite")
    try:
        text = _text_of(_post(model, body, timeout=180))
    except Exception as exc:
        print("[NOVA] Studio story error:", repr(exc)[:300], flush=True)
        return jsonify({"error": str(exc)[:400]}), 502
    return jsonify({"story": text, "researched": bool(research_info), "tts_credit_used": False})


def _chunks(text, limit=450):
    pieces, current = [], ""
    for sentence in re.split(r"(?<=[.!?\u0964])\s+", re.sub(r"\s+", " ", text).strip()):
        if current and len(current) + len(sentence) + 1 > limit:
            pieces.append(current)
            current = sentence
        else:
            current = (current + " " + sentence).strip()
    if current:
        pieces.append(current)
    return pieces


def _tts_pcm(text, voice):
    prompt = "Strictly speak ONLY in natural Hindi (Hindustani/Hindi). Do NOT switch to English narration even if English words appear. Read this aloud like a warm, engaging male storyteller: " + text
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }
    data = _post(TTS_MODEL, body, timeout=120)
    return base64.b64decode(data["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])


@story_bp.route("/studio/audio", methods=["POST"])
def audio():
    data = request.get_json() or {}
    text = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", " ", str(data.get("text", ""))).strip()
    voice = data.get("voice") if data.get("voice") in VOICES.values() else DEFAULT_VOICE
    if not text:
        return jsonify({"error": "Pehle kahani likhwao."}), 400
    if not _key():
        return jsonify({"error": "GEMINI_API_KEY nahi mili."}), 500
    os.makedirs(AUDIO_DIR, exist_ok=True)
    path = os.path.join(AUDIO_DIR, hashlib.sha1((voice + "|" + text).encode("utf-8")).hexdigest() + ".wav")
    if os.path.exists(path):
        with open(path, "rb") as f:
            return Response(f.read(), mimetype="audio/wav")

    pieces = _chunks(text)[:25]
    pcm = b""
    t0 = time.time()
    try:
        for i, piece in enumerate(pieces):
            pcm += _tts_pcm(piece, voice) + b"\x00\x00" * 6000
            print("[NOVA] kahani awaaz %d/%d (%.0f sec)" % (i + 1, len(pieces), time.time() - t0), flush=True)
    except Exception as exc:
        print("[NOVA] Studio audio error:", repr(exc)[:300], flush=True)
        return jsonify({"error": str(exc)[:400]}), 502
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(pcm)
    with open(path, "wb") as f:
        f.write(buffer.getvalue())
    return Response(buffer.getvalue(), mimetype="audio/wav")


PAGE = """<!doctype html>
<html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NOVA Story Studio</title>
<style>
body{background:#0b1220;color:#e6edf7;font-family:sans-serif;margin:0;padding:14px;max-width:720px;margin:auto}
h2{color:#5eead4;margin:18px 0 6px} input,select,textarea,button{width:100%;box-sizing:border-box;margin:5px 0;padding:10px;border-radius:8px;border:1px solid #2b3a55;background:#111c30;color:#e6edf7;font-size:15px}
button{background:#0f766e;border:0;font-weight:bold} .row{display:flex;gap:8px}
pre{white-space:pre-wrap;background:#111c30;padding:10px;border-radius:8px;font-size:13px}
#msg{color:#fbbf24;min-height:20px}
</style></head><body>
<h1>NOVA Story Studio</h1><div id="msg"></div>

<h2>1. Video analyze karo</h2>
<input id="series" placeholder="Kahani ka naam (jaise: meri_horror)">
<input id="url" placeholder="Public YouTube link">
<div class="row"><input id="start" placeholder="Shuru (minute, optional)"><input id="end" placeholder="Khatam (minute, optional)"></div>
<button onclick="analyze()">Analyze karo</button>
<pre id="notes"></pre>

<h2>2. Nayi kahani likhwao</h2>
<select id="saved"></select>
<textarea id="wish" rows="3" placeholder="Kaisi kahani chahiye? (jaise: isi type ki nayi horror kahani, ek gaon ki)"></textarea>
<select id="script"><option value="roman">Roman Hindi</option><option value="devanagari">Devanagari</option></select>
<button onclick="makeStory()">Kahani likho</button>
<textarea id="story" rows="14" placeholder="Kahani yahan aayegi. Aap ise badal bhi sakte ho."></textarea>

<h2>3. KikiVoice / Male Helper (0 Paid Voice Credit)</h2>
<select id="voice">__VOICES__</select>
<button onclick="makeHelper()">Helper Parts & Download Tayyar Karo (6-Min Chunks)</button>
<div id="helper_links"></div>
<h2>4. Direct Awaaz Banao (Paid Voice Credit Lagega)</h2>
<button onclick="makeAudio()">Direct Awaaz Banao</button>
<audio id="player" controls style="width:100%;margin-top:8px"></audio>

<script>
const $=id=>document.getElementById(id);
const say=t=>$("msg").textContent=t;
async function call(path,body){
  const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const d=await r.json().catch(()=>({error:"jawab samajh nahi aaya"}));
  if(!r.ok) throw new Error(d.error||("error "+r.status));
  return d;
}
async function loadSaved(){
  const d=await (await fetch("/studio/notes")).json();
  $("saved").innerHTML=d.series.map(s=>`<option value="${s.name}">${s.name} (${s.parts} hisse)</option>`).join("")||"<option value=''>abhi koi notes nahi</option>";
}
async function analyze(){
  say("Video dekh raha hoon... lamba video ho to kuch minute lag sakte hain.");
  try{
    const d=await call("/studio/analyze",{series:$("series").value,url:$("url").value,start:$("start").value,end:$("end").value});
    $("notes").textContent=JSON.stringify(d.notes,null,2);
    say("Notes save ho gaye: "+d.series+" ("+d.part+")"); async function makeHelper(){
  say("Helper parts taiyar kar raha hoon (0 voice credit)...");
  try{
    const d=await call("/studio/helper_export",{text:$("story").value,voice:$("voice").value});
    const partsHtml=(d.parts||[]).map(p=>`<div>Part ${p.part}/${p.total} (~${p.approx_minutes} min, ${p.words} shabd): <a href="${p.download_url}" style="color:#5eead4">${p.filename}</a></div>`).join("");
    $("helper_links").innerHTML=`<pre>Voice: ${d.selected_voice} | KikiVoice: ${d.external_tool_url}\nFull text: <a href="${d.full_download_url}" style="color:#5eead4">${d.full_file}</a>\n${partsHtml}</pre>`;
    say("Helper parts & download links taiyar hain.");
  }catch(e){say("Dikkat: "+e.message)}
}
loadSaved();
  }catch(e){say("Dikkat: "+e.message)}
}
async function makeStory(){
  say("Kahani likh raha hoon...");
  try{
    const d=await call("/studio/story",{series:$("saved").value,request:$("wish").value,script:$("script").value});
    $("story").value=d.story; say("Kahani taiyar. Padhkar badal sakte ho, phir awaaz banao.");
  }catch(e){say("Dikkat: "+e.message)}
}
async function makeAudio(){
  say("Awaaz ban rahi hai... lambi kahani mein kuch minute lagte hain, page band mat karna.");
  try{
    const r=await fetch("/studio/audio",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:$("story").value,voice:$("voice").value})});
    if(!r.ok){const d=await r.json().catch(()=>({}));throw new Error(d.error||("error "+r.status));}
    $("player").src=URL.createObjectURL(await r.blob()); $("player").play(); say("Awaaz taiyar.");
  }catch(e){say("Dikkat: "+e.message)}
}
loadSaved();
</script></body></html>"""



@story_bp.route("/studio/free_audio", methods=["POST"])
def studio_free_audio():
    import subprocess, shutil
    data = request.get_json() or {}
    raw_text = str(data.get("text", "")).strip()
    title = str(data.get("title") or "").strip()
    if not raw_text:
        return jsonify({"error": "Pehle kahani likho ya paste karo."}), 400

    clean_text = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", " ", raw_text)
    clean_text = re.sub(r"\s+", " ", clean_text).strip()
    if not title:
        first_line = raw_text.splitlines()[0].strip() if raw_text.splitlines() else "nova_story"
        title = first_line[:40]

    espeak_bin = shutil.which("espeak") or shutil.which("espeak-ng")
    ffmpeg_bin = shutil.which("ffmpeg")
    if not espeak_bin or not ffmpeg_bin:
        return jsonify({"error": "espeak ya ffmpeg nahi mila."}), 500

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports", "studio_free")
    os.makedirs(out_dir, exist_ok=True)
    tmp_dir = os.path.join(os.environ.get("PREFIX", "/data/data/com.termux/files/usr"), "tmp", "nova_free_chunks")
    os.makedirs(tmp_dir, exist_ok=True)

    safe_slug = _safe_slug(title, "nova_story")[:32]
    stamp = int(time.time())

    # Lagbhag 6 minute (~900 shabd, 165 wpm pe) ke tukdon mein todna
    words = clean_text.split()
    chunk_words = 900
    word_chunks = [" ".join(words[i:i + chunk_words]) for i in range(0, len(words), chunk_words)] or [clean_text]

    part_mp3_paths = []
    concat_list_path = os.path.join(tmp_dir, f"{safe_slug}_{stamp}.txt")

    try:
        for idx_p, w_chunk in enumerate(word_chunks, start=1):
            wav_p = os.path.join(tmp_dir, f"{safe_slug}_{stamp}_part{idx_p}.wav")
            mp3_p = os.path.join(out_dir, f"{safe_slug}_{stamp}_part{idx_p}.mp3")
            r1 = subprocess.run(
                [espeak_bin, "-v", "hi+m1", "-s", "165", "-w", wav_p, w_chunk],
                capture_output=True, text=True, timeout=900
            )
            if r1.returncode != 0 or not os.path.exists(wav_p) or os.path.getsize(wav_p) <= 44:
                return jsonify({"error": f"Part {idx_p} audio banane mein dikkat aayi."}), 500

            r2 = subprocess.run(
                [ffmpeg_bin, "-y", "-i", wav_p, "-codec:a", "libmp3lame", "-q:a", "4", mp3_p],
                capture_output=True, text=True, timeout=900
            )
            if r2.returncode != 0 or not os.path.exists(mp3_p) or os.path.getsize(mp3_p) == 0:
                return jsonify({"error": f"Part {idx_p} MP3 convert karne mein dikkat aayi."}), 500
            part_mp3_paths.append(mp3_p)

        merged_name = f"{safe_slug}_{stamp}_FULL.mp3"
        merged_path = os.path.join(out_dir, merged_name)

        if len(part_mp3_paths) == 1:
            shutil.copy2(part_mp3_paths[0], merged_path)
        else:
            with open(concat_list_path, "w", encoding="utf-8") as lf:
                for mp in part_mp3_paths:
                    esc = mp.replace("'", "'\\''")
                    lf.write(f"file '{esc}'\n")
            rm = subprocess.run(
                [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", concat_list_path, "-c", "copy", merged_path],
                capture_output=True, text=True, timeout=900
            )
            if rm.returncode != 0 or not os.path.exists(merged_path) or os.path.getsize(merged_path) == 0:
                return jsonify({"error": "Parts jodkar final MP3 banane mein dikkat aayi."}), 500

        dl_dir = os.path.expanduser("~/storage/downloads")
        os.makedirs(dl_dir, exist_ok=True)
        phone_dl_path = os.path.join(dl_dir, merged_name)
        shutil.copy2(merged_path, phone_dl_path)

        parts_info = []
        for i_p, mp in enumerate(part_mp3_paths, start=1):
            bname = os.path.basename(mp)
            parts_info.append({
                "part": i_p,
                "total": len(part_mp3_paths),
                "filename": bname,
                "size_kb": round(os.path.getsize(mp) / 1024, 1),
                "download_url": f"/studio/free_download/{bname}"
            })

        return jsonify({
            "ok": True,
            "voice": "hi+m1 (Free Hindi Male, 0 Paid Credit)",
            "parts_count": len(part_mp3_paths),
            "parts": parts_info,
            "merged_filename": merged_name,
            "merged_size_kb": round(os.path.getsize(merged_path) / 1024, 1),
            "download_url": f"/studio/free_download/{merged_name}",
            "phone_download_path": phone_dl_path
        })
    except Exception as exc:
        return jsonify({"error": str(exc)[:400]}), 500

@story_bp.route("/studio/free_download/<path:filename>", methods=["GET"])
def studio_free_download(filename):
    from flask import send_from_directory
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports", "studio_free")
    safe_name = os.path.basename(filename)
    full_path = os.path.join(out_dir, safe_name)
    if not os.path.isfile(full_path):
        return jsonify({"error": "File nahi mili."}), 404
    return send_from_directory(out_dir, safe_name, as_attachment=True)

@story_bp.route("/studio/helper_export", methods=["POST"])
def helper_export():
    import kikivoice_helper as kh
    data = request.get_json() or {}
    text = str(data.get("text", "")).strip()
    if not text:
        return jsonify({"error": "Pehle kahani likho ya paste karo."}), 400
    first_line = text.splitlines()[0].strip() if text.splitlines() else "kahani"
    voice_val = data.get("voice") if data.get("voice") in VOICES.values() else DEFAULT_VOICE
    pkg = kh.prepare_helper_package(text, title=first_line, voice_label=f"Male ({voice_val})")
    return jsonify(pkg)

@story_bp.route("/studio/download/<path:filename>", methods=["GET"])
def studio_download(filename):
    from flask import send_from_directory
    import kikivoice_helper as kh
    safe_name = os.path.basename(filename)
    full_path = os.path.join(kh.HELPER_OUT_DIR, safe_name)
    if not os.path.isfile(full_path):
        return jsonify({"error": "File nahi mili."}), 404
    return send_from_directory(kh.HELPER_OUT_DIR, safe_name, as_attachment=True)

@story_bp.route("/studio")
def studio():
    options = "".join('<option value="%s">%s</option>' % (v, k) for k, v in VOICES.items())
    html = PAGE.replace("__VOICES__", options)
    free_block = (
        '<h2>Free Hindi Male MP3 + Chunk Merge (0 Paid Credit)</h2>\n'
        '<button onclick="makeFreeAudio()" style="background:#15803d">Free Awaaz Banao + Parts Jodo + Download</button>\n'
        '<div id="free_audio_box"></div>\n'
        '<audio id="free_player" controls style="width:100%;margin-top:8px"></audio>\n'
    )
    free_js = (
        'async function makeFreeAudio(){\n'
        '  say("Free Hindi male audio ban raha hai (~6-min parts + merge, 0 paid credit)...");\n'
        '  try{\n'
        '    const d = await call("/studio/free_audio", {text: $("story").value, title: $("series").value});\n'
        '    const partsHtml = (d.parts||[]).map(p=>`<div>Part ${p.part}/${p.total} (${p.size_kb} KB): <a href="${p.download_url}" style="color:#5eead4">${p.filename}</a></div>`).join("");\n'
        '    $("free_audio_box").innerHTML = `<pre>Voice: ${d.voice} | Parts: ${d.parts_count}\\nFull Merged MP3 (${d.merged_size_kb} KB): <a href="${d.download_url}" style="color:#4ade80;font-weight:bold">${d.merged_filename}</a>\\nPhone Download Folder: ${d.phone_download_path}\\n${partsHtml}</pre>`;\n'
        '    $("free_player").src = d.download_url;\n'
        '    $("free_player").play().catch(()=>{});\n'
        '    say("MP3 taiyar aur Download folder mein save ho gaya!");\n'
        '  }catch(e){ say("Dikkat: " + e.message); }\n'
        '}\n'
    )
    html = html.replace("<h2>4. Direct Awaaz Banao", free_block + "<h2>4. Direct Awaaz Banao", 1)
    html = html.replace("loadSaved();\n</script>", free_js + "loadSaved();\n</script>", 1)
    return Response(html, mimetype="text/html")
