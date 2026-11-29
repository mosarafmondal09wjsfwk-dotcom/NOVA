import os
import re
import json
import urllib.request
import urllib.error

def load_env(env_path=None):
    path = env_path or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v



EMOTION_CONFIG = {
    "khush": {"speed": 1.07, "emotion": "positivity:high"},
    "pyaar": {"speed": 0.94, "emotion": "positivity:medium"},
    "sharmila": {"speed": 0.96, "emotion": "positivity:low"},
    "naraz": {"speed": 1.04, "emotion": "anger:medium"},
    "udaas": {"speed": 0.91, "emotion": "sadness:low"},
    "mazaak": {"speed": 1.07, "emotion": "positivity:high"},
    "nakhra": {"speed": 1.02, "emotion": "positivity:medium"},
    "shant": {"speed": 1.00, "emotion": "positivity:low"},
}

_DEVA_CACHE = {}


def _to_devanagari(text):
    if os.environ.get("NOVA_TTS_DEVANAGARI", "1").strip() != "1":
        return text
    if re.search(r"[\u0900-\u097F]", text) or not re.search(r"[A-Za-z]", text):
        return text
    if text in _DEVA_CACHE:
        return _DEVA_CACHE[text]
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return text
    model = os.environ.get("NOVA_GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    prompt = (
        "Neeche Roman Hindi (Hinglish) text hai. Use bolchal wali Devanagari Hindi mein likho, "
        "taaki awaaz mein padhne par uchcharan saaf Hindi jaisa aaye. Matlab mat badlo. "
        "Punctuation (... ! ? , .) jaisa hai waisa hi rakho. English ke shabd (jaise video, phone) "
        "Devanagari mein likho. Sirf badla hua text do, koi explanation, quotes ya markdown nahi.\n\nText: " + text
    )
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 800}}
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read())
        out = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"]).strip().strip('"').strip()
    except Exception as exc:
        print("[NOVA] Devanagari badalna fail:", repr(exc)[:120], flush=True)
        return text
    if not re.search(r"[\u0900-\u097F]", out) or len(out) > len(text) * 3 or len(out) < 2:
        return text
    _DEVA_CACHE[text] = out
    return out


def _polish_transcript(text, emotion="shant"):
    t = " ".join(str(text).split()).strip()
    if not t:
        return ""
    # English words aur common Hinglish terms ke aas-paas clean spacing taaki pronunciation natural rahe
    t = re.sub(r"([A-Za-z]+)([।!?.,])", r"\1\2", t)
    t = re.sub(r"\s+(aur|lekin|par|magar|kyunki|isliye|to|phir)\s+", r", \1 ", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*,\s*", ", ", t)
    t = re.sub(r"(,\s*){2,}", ", ", t)
    emo = str(emotion or "nakhra").strip().lower()
    if emo == "naraz":
        t = re.sub(r"\b(hmmph+|hmph+)\b[!.,?]*", "Hmmph! Hmph!", t, count=1, flags=re.IGNORECASE)
        t = re.sub(r"\b(kabhi toh|kabhi to|har time)\b", r"\1...", t, count=1, flags=re.IGNORECASE)
    if emo in ("nakhra", "mazaak", "pyaar"):
        t = re.sub(r"\b(achha|acha|sunno|suno|haan|yaar)\b", r"\1...", t, count=1, flags=re.IGNORECASE)
        t = re.sub(r"(\.\.\.){2,}", "...", t)
    if t[-1] not in ".!?।":
        if emo in ("khush", "mazaak", "pyaar", "nakhra"):
            t += "!"
        else:
            t += "."
    return t


def _post_cartesia(url, api_key, payload, timeout=35):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Cartesia-Version": "2025-04-16",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


_ROTATION_INDEX = 0
_DAILY_USAGE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tts_daily_usage.json")


def _today_str():
    import datetime
    return datetime.date.today().isoformat()


def _load_daily_usage():
    today = _today_str()
    default_doc = {"date": today, "providers": {}}
    if not os.path.exists(_DAILY_USAGE_FILE):
        return default_doc
    try:
        with open(_DAILY_USAGE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or data.get("date") != today:
            return default_doc
        if not isinstance(data.get("providers"), dict):
            data["providers"] = {}
        return data
    except Exception:
        return default_doc


def _save_daily_usage(data):
    tmp_path = _DAILY_USAGE_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, _DAILY_USAGE_FILE)


def _get_daily_limits(provider_name=None):
    default_chars = int(os.environ.get("NOVA_TTS_DAILY_CHAR_LIMIT", "300").strip() or "300")
    default_calls = int(os.environ.get("NOVA_TTS_DAILY_CALL_LIMIT", "10").strip() or "10")

    if not provider_name:
        return max(0, default_chars), max(0, default_calls)

    p = str(provider_name).strip().upper()
    char_val = os.environ.get(f"{p}_DAILY_CHAR_LIMIT", "").strip()
    call_val = os.environ.get(f"{p}_DAILY_CALL_LIMIT", "").strip()

    char_limit = int(char_val) if char_val else default_chars
    call_limit = int(call_val) if call_val else default_calls
    return max(0, char_limit), max(0, call_limit)


def _provider_within_daily_limit(usage_data, provider_name, text_len):
    max_chars, max_calls = _get_daily_limits(provider_name)
    p_stats = usage_data.get("providers", {}).get(provider_name, {"chars": 0, "calls": 0})
    used_chars = int(p_stats.get("chars", 0))
    used_calls = int(p_stats.get("calls", 0))

    if max_calls > 0 and used_calls >= max_calls:
        return False
    if max_chars > 0 and (used_chars + text_len) > max_chars and used_chars > 0:
        return False
    return True


def _record_daily_usage(provider_name, text_len):
    data = _load_daily_usage()
    p_stats = data["providers"].setdefault(provider_name, {"chars": 0, "calls": 0})
    p_stats["chars"] = int(p_stats.get("chars", 0)) + int(text_len)
    p_stats["calls"] = int(p_stats.get("calls", 0)) + 1
    _save_daily_usage(data)



def _boost_wav_gain(wav_path, gain=None):
    try:
        import array, wave
        val = os.environ.get("NOVA_TTS_GAIN", "1.05").strip() if gain is None else str(gain)
        g = float(val or "1.05")
        if abs(g - 1.0) < 0.01 or not os.path.exists(wav_path):
            return
        with wave.open(wav_path, "rb") as wf:
            params = wf.getparams()
            frames = wf.readframes(wf.getnframes())
        if params.sampwidth != 2 or not frames:
            return
        samples = array.array("h")
        samples.frombytes(frames)
        for i in range(len(samples)):
            s = int(round(samples[i] * g))
            if s > 32767:
                s = 32767
            elif s < -32768:
                s = -32768
            samples[i] = s
        with wave.open(wav_path, "wb") as wf:
            wf.setparams(params)
            wf.writeframes(samples.tobytes())
    except Exception:
        pass

def _ensure_wav_24k_mono(raw_bytes, out_path):
    import array
    import io
    import shutil
    import subprocess
    import tempfile
    import wave

    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    # Agar direct valid WAV bytes aaye hain
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WAVE":
        with wave.open(io.BytesIO(raw_bytes), "rb") as w_in:
            n_channels = w_in.getnchannels()
            sampwidth = w_in.getsampwidth()
            framerate = w_in.getframerate()
            frames = w_in.readframes(w_in.getnframes())

        # Agar sample rate 24000 aur mono 16-bit already hai to direct write kar do
        if n_channels == 1 and sampwidth == 2 and framerate == 24000:
            with wave.open(out_path, "wb") as w_out:
                w_out.setnchannels(1)
                w_out.setsampwidth(2)
                w_out.setframerate(24000)
                w_out.writeframes(frames)
            return out_path

        # Agar ffmpeg available hai to clean resampling/conversion karo
        if shutil.which("ffmpeg"):
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_in:
                tmp_in.write(raw_bytes)
                tmp_in_path = tmp_in.name
            try:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-loglevel", "error",
                        "-i", tmp_in_path,
                        "-ac", "1", "-ar", "24000", "-sample_fmt", "s16",
                        out_path,
                    ],
                    check=True,
                )
                return out_path
            finally:
                if os.path.exists(tmp_in_path):
                    os.remove(tmp_in_path)

        # Pure Python fallback (16-bit PCM mono + linear interpolation resampling)
        if sampwidth == 2:
            samples = array.array("h")
            samples.frombytes(frames[: len(frames) - (len(frames) % 2)])
            if n_channels > 1:
                mono = array.array("h")
                for i in range(0, len(samples) - (len(samples) % n_channels), n_channels):
                    avg = sum(samples[i : i + n_channels]) // n_channels
                    mono.append(avg)
                samples = mono

            if framerate != 24000 and len(samples) > 1 and framerate > 0:
                new_len = int(len(samples) * 24000 / framerate)
                resampled = array.array("h")
                ratio = (len(samples) - 1) / max(1, new_len - 1)
                for j in range(new_len):
                    pos = j * ratio
                    idx0 = int(pos)
                    idx1 = min(idx0 + 1, len(samples) - 1)
                    frac = pos - idx0
                    val = int(samples[idx0] * (1.0 - frac) + samples[idx1] * frac)
                    resampled.append(max(-32768, min(32767, val)))
                samples = resampled

            with wave.open(out_path, "wb") as w_out:
                w_out.setnchannels(1)
                w_out.setsampwidth(2)
                w_out.setframerate(24000)
                w_out.writeframes(samples.tobytes())
            return out_path

    # Agar MP3/other audio hai aur ffmpeg hai to convert karo
    if shutil.which("ffmpeg"):
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as tmp_in:
            tmp_in.write(raw_bytes)
            tmp_in_path = tmp_in.name
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-i", tmp_in_path,
                    "-ac", "1", "-ar", "24000", "-sample_fmt", "s16",
                    out_path,
                ],
                check=True,
            )
            return out_path
        finally:
            if os.path.exists(tmp_in_path):
                os.remove(tmp_in_path)

    with open(out_path, "wb") as f:
        f.write(raw_bytes)
    return out_path


def _post_json(url, payload, headers, timeout=25):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _tts_cartesia(spoken_text, emo_key, emo_cfg, model_id, voice_id, language):
    api_key = os.environ.get("CARTESIA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("CARTESIA_API_KEY missing")

    vid = (voice_id or os.environ.get("CARTESIA_VOICE_ID", "e6b71342-48f1-4c70-a13a-d197b176ff24")).strip()
    mid = (model_id or os.environ.get("CARTESIA_MODEL_ID", "sonic-latest")).strip()

    headers = {
        "X-API-Key": api_key,
        "Cartesia-Version": "2024-06-10",
        "Content-Type": "application/json",
    }

    payload = {
        "model_id": mid,
        "transcript": spoken_text,
        "voice": {"mode": "id", "id": vid},
        "output_format": {
            "container": "wav",
            "encoding": "pcm_s16le",
            "sample_rate": 24000,
        },
        "language": language or "hi",
        "generation_config": {
            "speed": 0.90,
            "volume": 1.0,
        },
    }

    return _post_json("https://api.cartesia.ai/tts/bytes", payload, headers, timeout=25)

def _tts_sarvam(spoken_text, emo_key, emo_cfg, language):
    import base64

    api_key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY missing")

    speaker = os.environ.get("SARVAM_VOICE_ID", "anushka").strip() or "anushka"
    model = os.environ.get("SARVAM_MODEL", "bulbul:v2").strip() or "bulbul:v2"
    target_lang = os.environ.get("SARVAM_LANGUAGE", "").strip()
    if not target_lang:
        target_lang = "hi-IN" if (language or "hi").lower().startswith("hi") else "en-IN"

    pace = max(0.5, min(2.0, float(emo_cfg.get("speed", 1.0))))

    headers = {
        "api-subscription-key": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "inputs": [spoken_text],
        "target_language_code": target_lang,
        "speaker": speaker,
        "model": model,
        "pace": pace,
        "enable_preprocessing": True,
    }

    raw_resp = _post_json("https://api.sarvam.ai/text-to-speech", payload, headers, timeout=25)
    data = json.loads(raw_resp.decode("utf-8"))
    audios = data.get("audios") or []
    if not audios:
        raise RuntimeError("Sarvam TTS response mein audio nahi mila")
    return base64.b64decode(audios[0])


def _tts_elevenlabs(spoken_text, emo_key, emo_cfg):
    api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY missing")

    voice_id = (os.environ.get("ELEVENLABS_VOICE_ID", "").strip() or "jUjRbhZWoMK4aDciW36V")
    if not voice_id:
        raise RuntimeError("ELEVENLABS_VOICE_ID missing")

    model_id = os.environ.get("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2").strip() or "eleven_multilingual_v2"

    stability = 0.30
    similarity = 0.76
    style = 0.12
    if emo_key in ("khush", "mazaak", "pyaar"):
        stability = 0.24
        similarity = 0.78
        style = 0.18
    elif emo_key in ("naraz", "udaas"):
        stability = 0.40
        similarity = 0.75
        style = 0.06

    el_text = re.sub(r"!{2,}", "!", spoken_text)
    el_text = re.sub(r"\.{2,}", ", ", el_text)
    el_text = " ".join(el_text.split()).strip() or spoken_text

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=pcm_24000"
    headers = {
        "xi-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/octet-stream",
    }
    payload = {
        "text": el_text,
        "model_id": model_id,
        "language_code": "hi",
        "voice_settings": {
            "stability": stability,
            "similarity_boost": similarity,
            "style": style,
            "use_speaker_boost": False,
        },
    }
    pcm_bytes = _post_json(url, payload, headers, timeout=30)

    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()



def _synthesize_free_fallback_wav(spoken_text, emo_key="shant", emo_cfg=None):
    """Free/local fallback WAV (24kHz mono 16-bit) jab API quota/credit khatam ho ya error aaye."""
    import io
    import math
    import shutil
    import subprocess
    import tempfile
    import wave
    import array

    cfg = emo_cfg or EMOTION_CONFIG.get(emo_key, EMOTION_CONFIG["shant"])
    speed = max(0.75, min(1.35, float(cfg.get("speed", 1.0))))
    sample_rate = 24000

    # Agar system mein koi free CLI tool baad mein install ho to usko use karo
    for bin_name in ("espeak-ng", "espeak", "pico2wave"):
        bin_path = shutil.which(bin_name)
        if bin_path:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_wav = tf.name
            try:
                if bin_name == "pico2wave":
                    subprocess.run([bin_path, "-l", "hi-IN", "-w", tmp_wav, spoken_text], check=True)
                else:
                    wpm = int(round(155 * speed))
                    subprocess.run([bin_path, "-v", "hi", "-s", str(wpm), "-w", tmp_wav, spoken_text], check=True)
                if os.path.exists(tmp_wav) and os.path.getsize(tmp_wav) > 44:
                    return open(tmp_wav, "rb").read()
            except Exception:
                pass
            finally:
                if os.path.exists(tmp_wav):
                    try:
                        os.remove(tmp_wav)
                    except Exception:
                        pass

    # Pure local fallback: वाक्य (sentences/clauses) ke hisaab se smooth cadence/tone WAV
    clauses = [c.strip() for c in re.split(r"[।!?.,;:\n]+", spoken_text) if c.strip()]
    if not clauses:
        clauses = [spoken_text.strip() or "Achha."]

    base_freq_map = {
        "khush": 225.0,
        "mazaak": 220.0,
        "pyaar": 195.0,
        "nakhra": 210.0,
        "sharmila": 205.0,
        "naraz": 185.0,
        "udaas": 175.0,
        "shant": 195.0,
    }
    base_f0 = base_freq_map.get(emo_key, 195.0)
    all_samples = array.array("h")

    for idx, clause in enumerate(clauses):
        words = max(1, len(clause.split()))
        # Har clause ki lambai aur speed ke mutabik duration
        dur_sec = max(0.35, min(2.4, (words * 0.14) / speed))
        n_samples = int(sample_rate * dur_sec)
        end_rise = 1.08 if clause.endswith("?") else (0.94 if idx == len(clauses) - 1 else 1.02)

        for i in range(n_samples):
            t = i / sample_rate
            prog = i / max(1, n_samples - 1)
            # Soft attack/release envelope taaki click/pop na aaye
            env = 1.0
            fade_len = min(n_samples // 6, int(0.03 * sample_rate))
            if fade_len > 0:
                if i < fade_len:
                    env = i / fade_len
                elif i > n_samples - fade_len:
                    env = (n_samples - i) / fade_len

            # Gentle syllable pulse + pitch contour
            syl_env = 0.65 + 0.35 * abs(math.sin(math.pi * max(1.0, words * 0.75) * prog))
            f0 = base_f0 * (1.0 + (end_rise - 1.0) * prog) + 6.0 * math.sin(2.0 * math.pi * 2.2 * t)
            sig = (
                0.55 * math.sin(2.0 * math.pi * f0 * t)
                + 0.25 * math.sin(2.0 * math.pi * (2.0 * f0) * t)
                + 0.12 * math.sin(2.0 * math.pi * (3.0 * f0) * t)
            )
            val = int(max(-24000, min(24000, sig * env * syl_env * 9000)))
            all_samples.append(val)

        # Clause ke beech chhota sa natural pause (120ms)
        pause_samples = int(sample_rate * 0.12)
        all_samples.extend([0] * pause_samples)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(all_samples.tobytes())
    return buf.getvalue()

def _get_configured_providers(preferred=None, text_len=0):
    providers = []

    if os.environ.get("CARTESIA_API_KEY", "").strip():
        providers.append("cartesia")
    if os.environ.get("SARVAM_API_KEY", "").strip():
        providers.append("sarvam")
    if os.environ.get("ELEVENLABS_API_KEY", "").strip() and os.environ.get("ELEVENLABS_VOICE_ID", "").strip():
        providers.append("elevenlabs")

    if not providers:
        return ["local_free"]

    mode = os.environ.get("NOVA_TTS_MODE", "fixed").strip().lower()
    if preferred:
        p = str(preferred).strip().lower()
        if p in providers:
            ordered = [p] + [x for x in providers if x != p]
        else:
            ordered = providers
    elif mode in ("fixed", "single"):
        default_first = "cartesia" if "cartesia" in providers else providers[0]
        first = os.environ.get("NOVA_TTS_PRIMARY", default_first).strip().lower()
        if first in providers:
            ordered = [first] + [x for x in providers if x != first]
        else:
            ordered = providers
    else:
        global _ROTATION_INDEX
        start_idx = _ROTATION_INDEX % len(providers)
        _ROTATION_INDEX += 1
        ordered = providers[start_idx:] + providers[:start_idx]

    usage = _load_daily_usage()
    within_limit = [p for p in ordered if _provider_within_daily_limit(usage, p, text_len)]
    if within_limit:
        return within_limit + ["local_free"]

    # Quota/limit khatam hone par least-used API ke baad turant local_free fallback
    p_map = usage.get("providers", {})
    api_sorted = sorted(ordered, key=lambda p: int(p_map.get(p, {}).get("chars", 0)))
    return api_sorted + ["local_free"]


def text_to_speech(
    text,
    out_path="reply.wav",
    model_id="sonic-latest",
    voice_id=None,
    language="hi",
    emotion=None,
    provider=None,
):
    load_env()

    emo_key = str(emotion or os.environ.get("NOVA_TTS_DEFAULT_EMOTION", "nakhra")).strip().lower()
    emo_cfg = EMOTION_CONFIG.get(emo_key, EMOTION_CONFIG["shant"])

    spoken_text = _to_devanagari(_polish_transcript(text, emotion=emo_key))
    if not spoken_text:
        raise ValueError("Bolne ke liye text khali hai.")

    text_len = len(spoken_text)
    ordered_providers = _get_configured_providers(preferred=provider, text_len=text_len)
    errors = []

    for prov in ordered_providers:
        try:
            if prov == "cartesia":
                audio_bytes = _tts_cartesia(spoken_text, emo_key, emo_cfg, model_id, voice_id, language)
            elif prov == "sarvam":
                audio_bytes = _tts_sarvam(spoken_text, emo_key, emo_cfg, language)
            elif prov == "elevenlabs":
                audio_bytes = _tts_elevenlabs(spoken_text, emo_key, emo_cfg)
            elif prov == "local_free":
                audio_bytes = _synthesize_free_fallback_wav(spoken_text, emo_key=emo_key, emo_cfg=emo_cfg)
            else:
                continue

            if not audio_bytes:
                raise RuntimeError(f"{prov} ne khali audio return kiya")

            _ensure_wav_24k_mono(audio_bytes, out_path)
            if emo_key == "naraz":
                try:
                    base_g = float(os.environ.get("NOVA_TTS_GAIN", "1.0").strip() or "1.05")
                    _boost_wav_gain(out_path, gain=1.0)
                except Exception:
                    _boost_wav_gain(out_path, gain=1.0)
            else:
                _boost_wav_gain(out_path)
            _record_daily_usage(prov, text_len)
            print("[NOVA] awaaz provider:", prov, flush=True)
            return out_path
        except Exception as exc:
            errors.append(f"{prov}: {exc}")
            print("[NOVA] awaaz provider fail:", prov, str(exc)[:200], flush=True)
            continue

    raise RuntimeError("Sabhi configured TTS providers fail ho gaye -> " + " | ".join(errors))
