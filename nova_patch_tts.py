import os, shutil, time
stamp = time.strftime("%Y%m%d-%H%M%S")


def patch(path, pairs, tag):
    s = open(path, encoding="utf-8").read()
    counts = [s.count(o) for o, n in pairs]
    print(path, "counts:", counts)
    if counts != [1] * len(pairs):
        raise SystemExit("RUKO: " + path + " nahi badli")
    for o, n in pairs:
        s = s.replace(o, n)
    shutil.copy(path, "backups/" + os.path.basename(path) + ".before-" + tag + "-" + stamp)
    open(path, "w", encoding="utf-8").write(s)


tts_code = r'''TTS_MODEL = "gemini-3.1-flash-tts-preview"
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
    style = TTS_STYLES.get(str(data.get("emotion", "shant")), TTS_STYLES["shant"])
    if not text:
        return jsonify({"error": "text khaali hai"}), 400
    key = os.getenv("GEMINI_API_KEY", "")
    if not key:
        return jsonify({"error": "API key nahi mili"}), 500

    cache_dir = os.path.join(app.root_path, "tts_cache")
    os.makedirs(cache_dir, exist_ok=True)
    name = hashlib.sha1((TTS_VOICE + "|" + style + "|" + text).encode("utf-8")).hexdigest() + ".wav"
    path = os.path.join(cache_dir, name)
    if os.path.exists(path):
        with open(path, "rb") as f:
            return Response(f.read(), mimetype="audio/wav")

    prompt = "You are a young woman speaking warmly to someone close to her. " + style + " in natural spoken Hindi: " + text
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": TTS_VOICE}}},
        },
    }
    url = "https://generativelanguage.googleapis.com/v1beta/models/" + TTS_MODEL + ":generateContent"
    req = Request(url, data=json.dumps(body).encode("utf-8"),
                  headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        result = json.loads(urlopen(req, timeout=90).read())
        pcm = base64.b64decode(result["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
    except HTTPError as exc:
        print("[NOVA] TTS error:", exc.code, flush=True)
        return jsonify({"error": "tts " + str(exc.code)}), 502
    except Exception as exc:
        print("[NOVA] TTS error:", repr(exc)[:200], flush=True)
        return jsonify({"error": "tts fail"}), 502

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(pcm)
    audio = buffer.getvalue()
    with open(path, "wb") as f:
        f.write(audio)
    return Response(audio, mimetype="audio/wav")


def read_cpu_usage():
'''

patch("app.py", [
    ("from flask import Flask, render_template, request, jsonify\nimport nova_llm\n",
     "from flask import Flask, render_template, request, jsonify, Response\nimport nova_llm\nimport base64\nimport hashlib\nimport io\nimport wave\nfrom urllib.request import Request, urlopen\nfrom urllib.error import HTTPError\n"),
    ("def read_cpu_usage():\n", tts_code),
], "tts")

play_fn = r'''let novaAudio = null;

async function playNovaVoice(text, emotion, btn) {
    if (btn) btn.textContent = "⏳";
    try {
        const response = await fetch("/tts", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({text, emotion})
        });
        if (!response.ok) throw new Error("tts " + response.status);
        const blob = await response.blob();
        if (novaAudio) novaAudio.pause();
        window.speechSynthesis.cancel();
        novaAudio = new Audio(URL.createObjectURL(blob));
        isSpeaking = true;
        const done = () => {
            isSpeaking = false;
            ignoreSpeechUntil = Date.now() + 1200;
            if (btn) btn.textContent = "🔊";
            if (shouldListen && !recognitionActive) {
                clearTimeout(restartTimer);
                restartTimer = setTimeout(startRecognition, 800);
            }
        };
        novaAudio.onended = done;
        novaAudio.onerror = done;
        await novaAudio.play();
        if (btn) btn.textContent = "🔊";
    } catch (error) {
        if (btn) btn.textContent = "🔊";
        isSpeaking = false;
        speak(text, emotion);
    }
}

let novaVoice = null;
'''

btn_code = r'''    item.textContent = sender + ": " + message;
    if (sender === "NOVA" && emotion) {
        const btn = document.createElement("button");
        btn.textContent = "🔊";
        btn.style.marginLeft = "8px";
        btn.onclick = () => playNovaVoice(message, emotion, btn);
        item.appendChild(btn);
    }
    chat.appendChild(item);
'''

patch("static/script.js", [
    ("function addMessage(sender, message) {\n", "function addMessage(sender, message, emotion) {\n"),
    ('    item.textContent = sender + ": " + message;\n    chat.appendChild(item);\n', btn_code),
    ('        addMessage("NOVA", data.reply);\n        speak(data.reply, data.emotion);\n',
     '        const emo = data.emotion || "shant";\n        addMessage("NOVA", data.reply, emo);\n        if (shouldListen) {\n            playNovaVoice(data.reply, emo);\n        }\n'),
    ("let novaVoice = null;\n", play_fn),
], "tts")
print("ho gaya")
