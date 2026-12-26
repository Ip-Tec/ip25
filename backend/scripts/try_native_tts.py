"""Quick CLI to hear a native voice.

  python scripts/try_native_tts.py --lang ig --text "Daalụ maka ịkpọ anyị." --out igbo.wav
  python scripts/try_native_tts.py --list
"""
import argparse, os, shutil, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from services.native_tts import NativeTTS

ap = argparse.ArgumentParser()
ap.add_argument("--lang", default="yo", help="yo, ig, ha, en-ng, pcm, fon")
ap.add_argument("--text", default="Ẹ káàárọ̀. Báwo ni a ṣe lè ràn yín lọ́wọ́?")
ap.add_argument("--voice", default=None)
ap.add_argument("--engine", default="auto", help="auto, yarngpt, mms")
ap.add_argument("--out", default="out.wav")
ap.add_argument("--list", action="store_true")
a = ap.parse_args()
tts = NativeTTS()
if a.list:
    for lang, r in tts.routes().items():
        print(f"{lang:8s} {r.engine:8s} {', '.join(r.voices) or '-':60s} {r.note}")
    sys.exit()
shutil.move(tts.synthesize(a.text, a.lang, voice=a.voice, engine=a.engine), a.out)
print("wrote", a.out)
