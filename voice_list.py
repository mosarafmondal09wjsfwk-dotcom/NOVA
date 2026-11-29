import os, json, urllib.request, urllib.parse
import nova_tts

nova_tts.load_env()
key = os.environ.get("CARTESIA_API_KEY", "").strip()

print("Devanagari jaanch:", nova_tts._to_devanagari("Aa gaye? Main kab se tumhara intezaar kar rahi thi."))


def get(path, version):
    req = urllib.request.Request(
        "https://api.cartesia.ai" + path,
        headers={"Authorization": "Bearer " + key, "Cartesia-Version": version},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def call(path):
    last = None
    for version in ("2026-03-01", "2025-04-16"):
        try:
            return get(path, version)
        except Exception as exc:
            last = exc
    raise last


def native(v):
    loc = [x.get("locale") for x in v.get("locales", []) if x.get("is_native")]
    acc = [x.get("locale") for x in v.get("accents", []) if x.get("is_native")]
    return ",".join(loc or acc) or "?"


cur = os.environ.get("CARTESIA_VOICE_ID", "").strip()
if cur:
    try:
        v = call("/voices/" + cur)
        print("ABHI KI AWAAZ:", v.get("name"), "| bhasha:", v.get("language"), "| native:", native(v), "| gender:", v.get("gender"))
    except Exception as exc:
        print("abhi ki awaaz padh nahi paaya:", str(exc)[:100])

print("--- Hindi ki ladki wali awaazein ---")
try:
    data = call("/voices?" + urllib.parse.urlencode({"language": "hi", "gender": "feminine"}))
    items = data.get("data", data) if isinstance(data, dict) else data
    for v in items[:40]:
        print(v.get("name"), "|", v.get("id"), "| bhasha:", v.get("language"), "| native:", native(v), "|", str(v.get("description", ""))[:70])
except Exception as exc:
    print("list nahi mili:", str(exc)[:200])
