import os, sys
import nova_tts
nova_tts.load_env()
import nova_story as ns

link = sys.argv[1]
start = float(sys.argv[2]) if len(sys.argv) > 2 else 0
end = float(sys.argv[3]) if len(sys.argv) > 3 else 0
url = ns.clean_youtube_url(link)
model = os.getenv("NOVA_VIDEO_MODEL", "gemini-3.5-flash-lite")
part = {"fileData": {"fileUri": url}}
meta = {}
if start:
    meta["startOffset"] = str(int(start * 60)) + "s"
if end:
    meta["endOffset"] = str(int(end * 60)) + "s"
if meta:
    part["videoMetadata"] = meta
body = {
    "contents": [{"parts": [part, {"text": ns.build_prompt(url)}]}],
    "generationConfig": {"responseMimeType": "application/json"},
}
print("model:", model, "| title:", ns.video_title(url), "| hissa:", start, "se", end or "end")
try:
    print(ns._text_of(ns._post(model, body)))
except Exception as exc:
    print("error:", str(exc)[:400])
