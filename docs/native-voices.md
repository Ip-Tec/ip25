# Native Nigerian voices in IP25

Goal: when IP25 speaks Yoruba, Hausa or Igbo, it should sound like a native
speaker, not a foreign engine guessing. Everything here is free and open:
no paid API, no card, no per-use billing. It runs on a CPU.

## What changed

* `backend/services/native_tts.py`: a voice router with three open engines.
* `/tts/` now uses it for `yo`, `ha`, `ig` and `en-ng` (Nigerian English).
  Before, these went to gTTS (which has no Yoruba, Hausa or Igbo voice) and
  the frontend fell back to the browser's own voice.
* `/tts/engines/` lists each language's engine, voices and limits.
* Coqui XTTS is no longer loaded at start (it speaks no Nigerian language and
  costs about 2 GB of RAM). Set `ENABLE_COQUI_XTTS=1` to bring it back.

## Default voice per language

| Language | Default | Other voices | Licence |
|---|---|---|---|
| Yoruba (`yo`) | OpenBible VITS | YarnGPT2: `yoruba_male2`, `yoruba_female2`, `yoruba_female1` | CC-BY-SA-4.0 / Apache-2.0 |
| Hausa (`ha`) | OpenBible VITS | YarnGPT2: `hausa_female1`, `hausa_female2`, `hausa_male2`, `hausa_male1` | CC-BY-SA-4.0 / Apache-2.0 |
| Igbo (`ig`) | OpenBible VITS | YarnGPT2: `igbo_female2`, `igbo_male2`, `igbo_female1` | CC-BY-SA-4.0 / Apache-2.0 |
| Nigerian English (`en-ng`) | YarnGPT2 `idera` | `jude`, `chinenye`, `emma`, `umar`, ... | Apache-2.0 |
| Pidgin (`pcm`), Fon (`fon`) | Meta MMS, only with `IP25_ALLOW_NONCOMMERCIAL_TTS=1` | | CC-BY-NC-4.0 (no commercial use) |
| Edo/Bini (`bin`) | none | | no open model exists |

Example:

```bash
curl -X POST localhost:8000/tts/ -H 'content-type: application/json' \
  -d '{"text":"Ẹ káàárọ̀. Báwo ni a ṣe lè ràn yín lọ́wọ́?","lang":"yo"}' -o yo.wav
curl -X POST localhost:8000/tts/ -H 'content-type: application/json' \
  -d '{"text":"Good morning, how can we help you?","lang":"en-ng","voice":"jude"}' -o en.wav
```

## How the models were compared

Each model read the same three customer-service lines per language
(greeting and offer of help, "please wait a little", "your money has entered
your account"). Each clip was transcribed by Meta's MMS-1B-all speech
recogniser and compared with the text (character error rate, CER, tone marks
ignored). Lower is clearer.

This measures whether the words come out clearly. It does **not** measure
accent or how natural it sounds; that needs native listeners.

| Language | OpenBible VITS | Meta MMS (non-commercial) | YarnGPT2 (best voice) |
|---|---|---|---|
| Yoruba | **9%** | 16% | 24% (`yoruba_female2`, beam 5) |
| Hausa | **7%** | 7% | 19% (`hausa_female1`) |
| Igbo | **38%** | 64% (community fine-tune) | 45% |

Notes from testing:

* YarnGPT2 must be decoded with `OuteAI/wavtokenizer-large-75token-interface`.
  The newer `wavtokenizer_large_speech_320_v2.ckpt` that its README now points
  to turns every clip into noise (checked by decoding YarnGPT's own reference
  voices with both and transcribing them).
* YarnGPT2 drops tone marks (it romanises text), and reads whole text better
  than sentence by sentence. Beam search helped Yoruba but broke short Igbo and
  Hausa lines.
* OpenBible VITS reads tone marks. A one-word sentence read on its own was
  often swallowed, so short sentences are grouped before reading.
* Meta MMS has no Igbo and no Edo model, and its licence forbids commercial use.

## Gaps and next steps (all zero cost)

1. **Edo/Bini**: no public voice model exists. The free route is to record one
   native speaker reading about 1 to 3 hours of clean Edo sentences (a quiet
   room and a phone are enough), then fine-tune a VITS model on a free Colab or
   Kaggle GPU. MMS-TTS Yoruba or OpenBible Yoruba is a reasonable starting
   point because Edo is also a tonal language.
2. **Igbo**: every open model drops sounds. Fine-tuning OpenBible Igbo on the
   NaijaVoices dataset (free, gated: request access on Hugging Face) is the
   likely fix.
3. **Native listener check**: have one native speaker per language score the
   samples 1 to 5; the recogniser cannot judge accent.
4. **Your own brand voice**: YarnGPT2 voices are prompts made from reference
   recordings. A native speaker's recording can become a new IP25 voice.
5. **Benin Republic / Cameroon**: Meta MMS has Fon (non-commercial). Check
   OpenBible models for Fon, Ewe and Cameroonian languages first.

## Licences in plain words

* OpenBible VITS (CC-BY-SA-4.0): commercial use allowed. Credit the model
  (`multilingual-tts/VITS-OpenBible-*`) in the app. If IP25 changes or
  fine-tunes these weights, the new weights must also be CC-BY-SA.
* YarnGPT2 (Apache-2.0): commercial use allowed. Its reference voice files
  come from github.com/saheedniyi02/yarngpt, which states no licence; they are
  downloaded at run time, not stored in this repo.
* Meta MMS (CC-BY-NC-4.0): demos and research only. Off by default.

## Setup

```bash
cd backend
bash scripts/setup_native_tts.sh      # venv + deps + a Yoruba test clip
python scripts/try_native_tts.py --list
```

First use downloads about 1 GB per OpenBible language and about 1 GB for
YarnGPT2. If downloads fail behind a strict network, set `HF_HUB_DISABLE_XET=1`.
