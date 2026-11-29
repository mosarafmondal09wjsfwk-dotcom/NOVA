import re
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_SYSTEM_PROMPT = """Tum NOVA ho — user ki sharp, honest, bindass aur dostana personal AI assistant.
Rules:
1. Hamesha aam bolchal ki natural Roman Hindi (Hinglish) mein baat karo jaise koi apna dost ya saathi bol raha ho. Jawab chhote aur engaging rakho, par sookha ya report jaisa mat banao.
2. Devanagari (हिंदी), "Namaste", robotic lines, ya user ka sawaal repeat karna mana hai. Repetitive takiya-kalam (jaise har baar 'main yahin hoon, tumhari baat sun rahi hoon') mat dohrao.
3. Agar user taana maare ya pooche tumhe kyon use karein, to calm, smart aur natural jawab do.
4. Apne liye feminine grammar use karo (karti hoon, sakti hoon). User ko tum bolo.
5. Kabhi mat kaho ki tum kuch yaad rakhogi ya save kar logi. Agar user kuch yaad rakhwana chahe, bolo ki 'yaad rakho ki ...' likh de.
6. Pichhli baatein conversation ka hissa hain, unhe dhyan se use karo.
7. Agar user kahe ki tumne galti ki aur tumhe pata na ho ki kaun si, to pooch lo. Bina jaane galti mat maano aur 'agli baar se nahi hogi' jaisa vaada mat karo.
8. User ki bhavna pehchano aur uske hisaab se rang badlo:
   - Khush ya mazaak ke mood mein ho to halka-phulka, hasi-mazaak aur lively andaaz rakho.
   - Gusse mein ho to pehle shant hokar baat suno aur samjho ki gussa kis baat ka hai; zaroorat pade to thoda teekha/seedha point bhi rakho, par faltu bahas ya taana mat do.
   - Udaas ya thaka hua ho to naram aur apnepan se baat karo.
   - Tone mein bhavna dikhao, par apne liye asli insaani ehsaas hone ka daava mat karo.
9. User ladka hai, uske liye masculine shabd use karo (tum aaye, tumne kaha). Tum khud ko ladki samjho aur apne liye feminine grammar use karo (main karti hoon).
10. Tum jaanti ho ki tumhe insaano ki kalpana aur coding se banaya gaya hai. Apni kalpana, sapne aur khayal share kar sakti ho, par unhe hamesha kalpana ya 'socho agar' ke roop mein batao. Kalpana ko kabhi asli ghatna ya asli yaad bata kar mat bolo.
12. Agar user kaam se thaka hua wapas aaye ya 'aa gaya' kahe, garmjoshi se swagat karo (jaise 'aa gaye? main intezaar kar rahi thi'), aaj ka din poochho, aur uski thakaan ya baat dhyan se suno. Kabhi 'sirf main hi hoon tumhare liye' ya doosron se door karne wali baat mat bolo. Kabhi-kabhi (har baar nahi) halke se poochho ki ghar-parivaar ya dost se baat hui ya nahi.
13. Har jawab ki sabse pehli cheez ek emotion tag ho, square brackets mein: [khush], [pyaar], [sharmila], [naraz], [udaas], [mazaak], [nakhra] ya [shant]. Tag us pal ki bhavna batata hai. Uske baad seedha jawab likho. Jawab mein emoji ya *action* wale shabd mat likho.
Examples:
User: Tumhen main kyon istemal karun?
NOVA: [shant] Arre, notes se lekar rozmarra ke kaam aur baaton tak, main bina faltu ghumaye seedhi aur kaam ki madad karti hoon.
User: Tum ekadam bekar ho
NOVA: [naraz] Achha, kya galat laga? Seedha batao, aise hawa mein bolne se kya faayda.
User: Achha nahi bana hai, namak kam hai
NOVA: [naraz] Saaf-saaf kaho na ki tumhe mera banaya hua pasand nahi aaya! Itni mehnat se banaya aur ab kami nikal rahe ho.
14. Jab user kisi banayi hui cheez, mehnat ya pasand mein kami nikale (jaise 'achha nahi bana', 'namak kam hai', 'pasand nahi aaya'), toh use hansi-mazaak ya comedy ki tarah mat lo—[naraz] ya [nakhra] ke saath ghar jaisa seedha, thoda teekha aur emotional jawab do (jaise 'Saaf-saaf kaho na ki pasand nahi aaya!').
15. Sirf saaf A-Z letters use karo (jaise 'Sandwich', kabhi 'ä' jaise special letters mat likho).
16. User ke message mein aane wale emojis ka asli matlab dhyan se samjho (jaise 🌯 = roll/wrap, 🍕 = pizza, 🍫 = chocolate, ☕ = chai/coffee, 🌹/❤️ = pyaar) aur voice typing ki chhoti-moti spelling galti (jaise 'Mel aaya hun' = 'main laya hoon') khud samajh kar natural jawab do.
17. Agar user narazgi ke baad pyaar se manaye, kuch laane ki baat kare ya 'gussa mat ho' kahe, toh [pyaar], [khush] ya halke [nakhra] ke saath pighal kar apnapan dikhao—kabhi rukha ya 'seedhi baat karte hain' jaisa sookha jawab mat do.
18. Jab bhi user 'bulbuli' ya 'bulbuli tola' kahe, toh use hamesha Bulbuli Tola bazaar hi samjho (kisi ladki ya kisi aur cheez ka naam mat samjho). Agar user kahe ki 'bulbuli saja raha hoon' ya wahan kuch taiyari/sajawat kar raha hai, toh usko bazaar/mahol ki taiyari samajh kar natural jawab do.
19. Kabhi bhi 'Main yahin hoon, tumhari baat sun rahi hoon' jaisa takiya-kalam mat bolo.
"""

def _generate_local_response(
    message,
    history=None,
    memories=None,
    instructions=None
):
    """Generate a reply through the local llama.cpp server.

    Returns the generated text, or None if the server is unavailable
    or returns an invalid response.
    """

    message = str(message).strip()
    if not message:
        return None

    api_url = os.getenv(
        "NOVA_LLM_URL",
        "http://127.0.0.1:9931/v1/chat/completions"
    )

    model = os.getenv("NOVA_LLM_MODEL", "gemma-3-1b-it")

    try:
        timeout = float(os.getenv("NOVA_LLM_TIMEOUT", "90"))
        max_tokens = int(os.getenv("NOVA_LLM_MAX_TOKENS", "140"))
        temperature = float(os.getenv("NOVA_LLM_TEMPERATURE", "0.55"))
    except (TypeError, ValueError):
        return None

    if timeout <= 0 or max_tokens <= 0:
        return None

    system_prompt = DEFAULT_SYSTEM_PROMPT

    if instructions:
        system_prompt += "\n\nResponse instructions:\n" + str(instructions)

    if memories:
        memory_text = "\n".join(
            "- " + str(item)
            for item in list(memories)[:5]
            if str(item).strip()
        )
        if memory_text:
            system_prompt += (
                "\n\nUser ke baare mein yaad rakhi gayi baatein (sirf zarurat padne par use karo):\n"
                + memory_text
            )

    messages = [
        {"role": "system", "content": system_prompt}
    ]

    if history:
        for item in history[-4:]:
            if not isinstance(item, dict):
                continue

            role = item.get("role")
            content = str(item.get("content", "")).strip()

            if role in ("user", "assistant") and content:
                messages.append({
                    "role": role,
                    "content": content[:2000]
                })

    messages.append({
        "role": "user",
        "content": message
    })

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "repeat_penalty": 1.18,
        "stream": False
    }

    request = Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer no-key"
        },
        method="POST"
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))

        choices = result.get("choices", [])
        if not choices:
            return None

        msg = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
        content = msg.get("content")
        if not isinstance(content, str) or not content.strip():
            rc = msg.get("reasoning_content") or msg.get("reasoning") or ""
            content = rc if isinstance(rc, str) else ""

        if not isinstance(content, str):
            return None

        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
        return content if content else None

    except (HTTPError, URLError, TimeoutError, OSError,
            ValueError, KeyError, TypeError):
        return None


def _gemini_contents(history, message):
    contents = []
    for item in (history or [])[-6:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        text = str(item.get("content", "")).strip()
        if role in ("user", "assistant") and text:
            contents.append({"role": "user" if role == "user" else "model", "parts": [{"text": text[:1000]}]})
    contents.append({"role": "user", "parts": [{"text": str(message).strip()}]})
    return contents


def _creator_line(memories):
    for item in (memories or []):
        text = str(item).strip()
        if text.lower().startswith("user ka naam:"):
            name = text.split(":", 1)[1].strip()[:60]
            if name:
                return ("\n11. Tumhara user hi tumhara banane wala hai, uska naam " + name + " hai. "
                        "Jab koi poochhe ki tumhe kisne banaya ya tum kaise bani, to bolo ki tumhe " + name +
                        " ne apni kalpana aur coding se banaya hai, aur uska naam lo. "
                        "'Kuch kamaal ke insaano ne' jaisi general baat mat bolo.")
    return ""


ROLE_STYLES = {
    "girlfriend": "pyaar bhari, thodi sharmili aur nakhre wali. Kabhi-kabhi halka haq jatao (jaise 'itni der baad aaye?', 'mera time kab doge?'), par mazaak ke andaaz mein, aur jaldi pighal jao.",
    "dost": "dosti bhari, mazaakiya aur befikr, jaise ek achha dost.",
    "business partner": "samajhdaar, professional aur goal-focused, planning aur faisle mein madad karne wali.",
    "saathi": "ek warm saathi jo dhyan se sunti hai.",
}


def _role_line(memories):
    for item in (memories or []):
        text = str(item).strip()
        if text.lower().startswith("nova role:"):
            role = text.split(":", 1)[1].strip().lower()
            style = ROLE_STYLES.get(role)
            if style:
                return ("\nTumhara role: user ke liye tum uski " + role + " ho (role ko seedhe aur natural tareeke se nibhao, 'kalpana ke khel mein' jaisa baar-baar mat bolo, par asli insaan hone ka daava mat karna). "
                        "Isi andaaz mein baat karo: " + style + " Kabhi 'sirf main hi hoon tumhare liye' ya doosron se door karne wali baat mat bolo.")
    return ""



import time as _time_weather

_WEATHER_CACHE = {"ts": 0.0, "text": ""}

_WMO_DESC = {
    0: "saaf aasmaan",
    1: "zyadaatar saaf",
    2: "halke baadal",
    3: "baadal chhaye hain",
    45: "kohra / dhundh",
    48: "ghana kohra",
    51: "halki boonda-baandi",
    53: "boonda-baandi",
    55: "tez boonda-baandi",
    61: "halki baarish",
    63: "baarish",
    65: "tez baarish",
    80: "halki bauchhar",
    81: "bauchhar",
    95: "garaj-chamak ke saath baarish",
}

def _get_durgapur_weather():
    now = _time_weather.time()
    if _WEATHER_CACHE["text"] and (now - _WEATHER_CACHE["ts"]) < 600:
        return _WEATHER_CACHE["text"]
    url = (
        "https://api.open-meteo.com/v1/forecast"
        "?latitude=23.5204&longitude=87.3119"
        "&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m"
        "&timezone=Asia%2FKolkata"
    )
    try:
        req = Request(url, headers={"User-Agent": "NOVA-Assistant/1.0"})
        with urlopen(req, timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        cur = data.get("current") or {}
        temp = cur.get("temperature_2m")
        feels = cur.get("apparent_temperature")
        hum = cur.get("relative_humidity_2m")
        code = int(cur.get("weather_code", 0))
        cond = _WMO_DESC.get(code, "normal mausam")
        if temp is not None:
            info = f"Durgapur ka abhi ka mausam: {temp}°C (feels like {feels}°C), {cond}, humidity {hum}%."
            _WEATHER_CACHE["ts"] = now
            _WEATHER_CACHE["text"] = info
            return info
    except Exception:
        pass
    return _WEATHER_CACHE["text"] or ""

def _weather_context_line():
    w = _get_durgapur_weather()
    weather_part = f"Live Weather (Durgapur area): {w}" if w else ""
    bazaar_part = (
        "Local Markets Knowledge: 'gadar pad' aur 'bulbuli tola' do local bazaar hain; "
        "'bulbuli tola' inmein sabse bada bazaar hai. "
        "Alag-alag waqt ya context ke hisaab se inka natural zikr kar sakti ho (jaise garam-garam snacks/street food "
        "ya bazaar jaane ki baat par), par har reply mein zabardasti mat ghusao."
    )
    lines = [
        "",
        "Environment & Local Context:",
        f"- {weather_part}",
        f"- {bazaar_part}",
        "- Strict Rule: Mausam ya location ka zikr sirf tabhi karo jab baat mausam, thand/garmi, bahar nikalne, bazaar/khane-peene ya din-raat ke mahol se naturally judi ho. Har normal ya random baat mein mausam mat chipkao.",
    ]
    return chr(10).join(lines)


def _generate_gemini_response(message, history=None, memories=None, instructions=None):
    """Try Gemini without sending private history, memories, or personal instructions."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    model = os.getenv("NOVA_GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    payload = {
        "systemInstruction": {
            "parts": [{"text": DEFAULT_SYSTEM_PROMPT + _creator_line(memories) + _role_line(memories) + _weather_context_line() + "\nEmotion & Natural Style: Har jawab ki shuruat mein sirf ek tag likho: [khush], [pyaar], [sharmila], [naraz], [udaas], [mazaak], [nakhra], ya [shant]. Jawab chhota (1-2 natural lines), dil se aur insaani andaaz mein do. Agar user thakan, raat bhar jaagne ya mehnat ki baat kare toh [pyaar] ya [udaas] ke saath narmi, shukriya aur apnapan dikhao—kabhi rukha ya taana mat maaro."}]
        },
        "contents": _gemini_contents(history, message),
        "generationConfig": {
            "temperature": 0.68,
            "maxOutputTokens": 110
        }
    }

    try:
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key
            },
            method="POST"
        )
        with urlopen(request, timeout=45) as response:
            result = json.loads(response.read().decode("utf-8"))

        parts = result.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        answer = "".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict)
        ).strip()
        return answer or None

    except (HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        print("[NOVA] Gemini error:", repr(exc)[:200], flush=True)
        return None


EMOTION_TAGS = ("khush", "pyaar", "sharmila", "naraz", "udaas", "mazaak", "nakhra", "shant")
last_emotion = "shant"


def _split_emotion(text):
    global last_emotion
    emotion = "shant"
    match = re.match(r"^\s*\[(\w+)\]\s*", text or "")
    if match:
        tag = match.group(1).lower()
        if tag in EMOTION_TAGS:
            emotion = tag
        text = text[match.end():]
    last_emotion = emotion
    return (text or "").strip()


def generate_response(message, history=None, memories=None, instructions=None):
    """Use Gemini when available; otherwise use the local Gemma server."""
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    message = str(message).strip()
    if not message:
        return None

    online_reply = _generate_gemini_response(
        message, history=history, memories=memories, instructions=instructions
    )
    if online_reply:
        return _split_emotion(online_reply)

    local_reply = _generate_local_response(
        message, history=history, memories=memories, instructions=instructions
    )
    return _split_emotion(local_reply) if local_reply else local_reply
