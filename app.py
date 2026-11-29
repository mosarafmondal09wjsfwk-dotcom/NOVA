from flask import Flask, render_template, request, jsonify, Response
import nova_llm
import nova_story as ns
import base64
import hashlib
import io
import wave
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from dotenv import load_dotenv
import os
import shutil
import time
import subprocess
import re
import json
from nova_chat import process_message
from nova_context import conversation_context

load_dotenv()

app = Flask(__name__)
from nova_story import story_bp
app.register_blueprint(story_bp)

@app.route("/")
def home():
    return render_template("index.html")

def guess_emotion(text):
    t = str(text or "").lower()
    naraz_cues = (
        "hmmph", "hmph", "naraz", "gussa", "chidh", "daant", "taane",
        "sote nahi", "so nahi", "kabhi toh", "kabhi to", "har waqt",
        "baat nahi", "pehle manao", "manana", "khatam kabhi", "baje",
        "itni raat", "kaam", "baki", "baaki", "neend", "aaram", "काम", "बाकी", "नींद", "सोने", "रात", "बजे", "नाराज", "गुस्सा", "चिढ़", "ताने",
    )
    if any(c in t for c in naraz_cues):
        return "naraz"
    if "sharma" in t:
        return "sharmila"
    if "intezaar" in t or "yaad aayi" in t:
        return "pyaar"
    if "arre wah" in t or "badhai" in t or "congrat" in t:
        return "khush"
    return "shant"

YT_RE = re.compile(r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/\S+")


def chat_video_reply(message):
    found = YT_RE.search(message)
    if not found:
        return None
    url = ns.clean_youtube_url(found.group(0))
    if not url:
        return "Yeh YouTube link sahi nahi lag raha. Public video ka link bhejo."
    if not ns._key():
        return "Gemini ki key nahi mili, isliye video nahi dekh paayi."
    body = {
        "contents": [{"parts": [{"fileData": {"fileUri": url}}, {"text": ns.build_prompt(url)}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    model = os.getenv("NOVA_VIDEO_MODEL", "gemini-3.5-flash-lite")
    t0 = time.time()
    try:
        raw = ns._text_of(ns._post(model, body))
    except Exception as exc:
        print("[NOVA] chat video error:", repr(exc)[:300], flush=True)
        return "Video dekh nahi paayi. Shaayad limit ya link ki dikkat hai: " + str(exc)[:150]
    print("[NOVA] chat video analyze mein %.1f sec" % (time.time() - t0), flush=True)
    try:
        notes = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
    except Exception:
        notes = {"summary": raw}
    if not isinstance(notes, dict):
        notes = {"summary": str(notes)}
    with ns._db() as db:
        db.execute(
            "INSERT INTO story_notes (series, part, source, notes, created_at) VALUES (?, ?, ?, ?, ?)",
            ("chat_videos", "poora video", url, json.dumps(notes, ensure_ascii=False), time.strftime("%Y-%m-%d %H:%M")),
        )
    characters = notes.get("characters", [])
    names = ", ".join(str(c.get("name", "")) for c in characters if isinstance(c, dict))[:150]
    reply = "Maine video dekh liya. Type: " + str(notes.get("genre", "pata nahi")) + ". Saar: " + str(notes.get("summary", ""))[:700]
    if names:
        reply += " Kirdaar: " + names + "."
    return reply + " Maine yeh yaad rakh liya hai, ab ismein se kuch bhi pooch sakte ho."


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json() or {}
    message = str(data.get("message", "")).strip()

    if not message:
        return jsonify({"error": "Message is required"}), 400

    history = conversation_context.get_history()
    conversation_context.add_message("user", message)

    db_path = os.path.join(app.root_path, "nova_memory.db")
    video_reply = chat_video_reply(message)
    if video_reply is not None:
        conversation_context.add_message("assistant", video_reply)
        return jsonify({"reply": video_reply, "emotion": "shant"})

    nova_llm.last_emotion = "shant"
    t0 = time.time()
    reply = process_message(message, db_path, history=history)
    print("[NOVA] jawab banne mein %.1f sec" % (time.time() - t0), flush=True)
    emotion = nova_llm.last_emotion
    if emotion == "shant":
        emotion = guess_emotion(reply)

    conversation_context.add_message("assistant", reply)

    return jsonify({"reply": reply, "emotion": emotion})

def _tts_open(req):
    try:
        return urlopen(req, timeout=90)
    except HTTPError as exc:
        if exc.code in (429, 500, 503):
            print("[NOVA] TTS dobara try:", exc.code, flush=True)
            print("[NOVA] TTS jawab:", exc.read()[:300], flush=True)
            time.sleep(3)
            return urlopen(req, timeout=90)
        raise


TTS_MODEL = "gemini-3.1-flash-tts-preview"
TTS_VOICE = "Aoede"
TTS_STYLES = {
    "khush": "Say in a cheerful, bright and happy way,",
    "pyaar": "Say softly, warmly and lovingly,",
    "sharmila": "Say shyly, in a soft, bashful, slightly giggly way,",
    "naraz": "Say in a slightly annoyed, playful pouting way,",
    "udaas": "Say gently and slowly, in a soft, caring and comforting way,",
    "mazaak": "Say in a playful, teasing and amused way,",
    "shant": "Say in a calm, warm and friendly way,",
}


@app.route("/tts", methods=["POST"])
def tts():
    data = request.get_json() or {}
    text = re.sub(r"\*[^*]*\*", " ", str(data.get("text", "")))
    text = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()[:600]
    emotion = str(data.get("emotion", "shant"))
    if not text:
        return jsonify({"error": "text khaali hai"}), 400

    from nova_tts import load_env, text_to_speech
    load_env()
    voice_id = os.getenv("CARTESIA_VOICE_ID", "").strip() or None

    cache_dir = os.path.join(app.root_path, "tts_cache")
    os.makedirs(cache_dir, exist_ok=True)
    cache_key = f"cartesia_soft|v2|{voice_id or "default"}|{emotion}|{text}"
    name = hashlib.sha1(cache_key.encode("utf-8")).hexdigest() + ".wav"
    path = os.path.join(cache_dir, name)

    if os.path.exists(path) and os.path.getsize(path) > 44:
        with open(path, "rb") as f:
            return Response(f.read(), mimetype="audio/wav")

    t1 = time.time()
    try:
        text_to_speech(
            text,
            out_path=path,
            model_id=os.getenv("CARTESIA_MODEL_ID", "sonic-latest").strip() or "sonic-latest",
            voice_id=voice_id,
            language="hi",
            emotion=emotion,
        )
        print("[NOVA] Cartesia TTS banne mein %.1f sec (%d bytes)" % (time.time() - t1, os.path.getsize(path)), flush=True)
    except Exception as exc:
        print("[NOVA] TTS error:", repr(exc)[:250], flush=True)
        return jsonify({"error": "tts fail", "detail": str(exc)[:200]}), 502

    with open(path, "rb") as f:
        return Response(f.read(), mimetype="audio/wav")

def read_cpu_usage():
    output = subprocess.check_output(
        ["top", "-b", "-n", "1"],
        text=True,
        timeout=3
    )
    cpu_line = next(
        line for line in output.splitlines()
        if "%cpu" in line.lower()
    )
    total_match = re.search(r"(\d+(?:\.\d+)?)%cpu", cpu_line, re.I)
    idle_match = re.search(r"(\d+(?:\.\d+)?)%idle", cpu_line, re.I)

    if not total_match or not idle_match:
        raise ValueError("CPU data unavailable")

    total = float(total_match.group(1))
    idle = float(idle_match.group(1))

    return round(max(0, min(100, (total - idle) / total * 100)), 1) if total else 0


@app.route("/system-status")
def system_status():
    # CPU usage
    try:
        cpu = {"usage_percent": read_cpu_usage()}
    except Exception:
        cpu = {"error": "CPU information unavailable"}

    # RAM information from Android/Linux
    memory = {}
    try:
        with open("/proc/meminfo", "r") as file:
            for line in file:
                key, value = line.split(":", 1)
                memory[key] = int(value.strip().split()[0])

        total_ram = memory.get("MemTotal", 0)
        available_ram = memory.get("MemAvailable", 0)
        used_ram = total_ram - available_ram

        ram = {
            "total_gb": round(total_ram / 1048576, 2),
            "used_gb": round(used_ram / 1048576, 2),
            "available_gb": round(available_ram / 1048576, 2),
            "usage_percent": round(used_ram / total_ram * 100, 1)
            if total_ram else 0
        }
    except Exception:
        ram = {"error": "RAM information unavailable"}

    # Storage information
    try:
        disk = shutil.disk_usage(os.path.expanduser("~"))
        storage = {
            "total_gb": round(disk.total / 1e9, 1),
            "used_gb": round(disk.used / 1e9, 1),
            "free_gb": round(disk.free / 1e9, 1),
            "usage_percent": round(disk.used / disk.total * 100, 1)
        }
    except Exception:
        storage = {"error": "Storage information unavailable"}

    try:
        battery = json.loads(subprocess.check_output(["termux-battery-status"], text=True, timeout=5))
    except Exception:
        battery = {"error": "Battery information unavailable"}

    return jsonify({
        "battery": battery,
        "cpu": cpu,
        "ram": ram,
        "storage": storage
    })


@app.route("/open-app", methods=["POST"])
def open_app():
    data = request.get_json() or {}
    apps = {
        "settings": "android.settings.SETTINGS",
        "dialer": "android.intent.action.DIAL",
        "camera": "android.media.action.IMAGE_CAPTURE"
    }
    name = str(data.get("app", "")).lower().strip()
    if name not in apps:
        return jsonify({"error": "App not supported"}), 400
    try:
        result = subprocess.run(
            ["am", "start", "-a", apps[name]],
            capture_output=True, text=True, timeout=10
        )
        output = (result.stdout + result.stderr).strip()
        if result.returncode != 0 or "Error:" in output:
            return jsonify({"error": "Android launch failed", "details": output}), 500
        return jsonify({"message": name.title() + " launch command sent", "details": output})
    except Exception as error:
        return jsonify({"error": "Could not launch app", "details": str(error)}), 500


@app.route("/memory", methods=["GET", "POST"])
def memory_api():
    import sqlite3

    db_path = os.path.join(app.root_path, "nova_memory.db")

    with sqlite3.connect(db_path) as db:
        db.row_factory = sqlite3.Row

        if request.method == "POST":
            data = request.get_json() or {}
            content = str(data.get("content", "")).strip()

            if not content:
                return jsonify({"error": "Memory content is required"}), 400

            if len(content) > 2000:
                return jsonify({"error": "Memory is too long"}), 400

            db.execute(
                "INSERT INTO memories (content) VALUES (?)",
                (content,)
            )
            db.commit()
            return jsonify({"message": "Memory saved successfully"})

        rows = db.execute(
            "SELECT id, content, created_at FROM memories ORDER BY id DESC"
        ).fetchall()

        return jsonify({"memories": [dict(row) for row in rows]})


@app.route("/memory/<int:memory_id>", methods=["DELETE"])
def forget_memory(memory_id):
    import sqlite3

    db_path = os.path.join(app.root_path, "nova_memory.db")

    with sqlite3.connect(db_path) as db:
        cursor = db.execute(
            "DELETE FROM memories WHERE id = ?",
            (memory_id,)
        )
        db.commit()

        if cursor.rowcount == 0:
            return jsonify({"error": "Memory not found"}), 404

    return jsonify({"message": "Memory deleted successfully"})



@app.route("/job-status", methods=["GET"])
def job_status():
    from nova_media_pipeline import load_job_status
    return jsonify(load_job_status(app.root_path))


@app.route("/media-job", methods=["POST"])
def media_job():
    from nova_media_pipeline import enqueue_episode
    data = request.get_json(silent=True) or {}
    item_name = (data.get("item") or data.get("title") or "").strip()
    if not item_name:
        return jsonify({"error": "Episode ya file ka naam zaroori hai"}), 400
    db_path = os.path.join(app.root_path, "nova_memory.db")
    status = enqueue_episode(app.root_path, item_name, db_path=db_path, run_async=True)
    return jsonify(status)


@app.route("/exports/<path:filename>", methods=["GET"])
def download_export_file(filename):
    import os
    from flask import send_from_directory
    exports_dir = os.path.join(app.root_path, "exports")
    return send_from_directory(exports_dir, filename, as_attachment=True)

@app.route("/story-export", methods=["POST"])
def story_export():
    import os
    from nova_media_pipeline import generate_story_from_episodes, export_story_audio
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "NOVA_Story").strip()
    prompt_text = (data.get("prompt") or "").strip()
    story_text = generate_story_from_episodes(app.root_path, prompt_text)
    exported = export_story_audio(app.root_path, title, story_text)
    mp3_path = exported.get("mp3_path")
    mp3_name = os.path.basename(mp3_path) if mp3_path else None
    mp3_url = f"/exports/{mp3_name}" if mp3_name else None
    return jsonify({
        "title": title,
        "story": story_text,
        "txt_path": exported["txt_path"],
        "wav_path": exported["wav_path"],
        "mp3_path": mp3_path,
        "mp3_download_url": mp3_url
    })



@app.after_request
def add_no_cache_headers(resp):
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
