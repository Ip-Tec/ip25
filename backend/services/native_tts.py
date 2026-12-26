"""Native-sounding Nigerian voices for IP25.

Three free, open engines, picked per language (no paid API anywhere):

* OpenBible VITS (multilingual-tts/VITS-OpenBible-*, CC-BY-SA-4.0): trained
  from scratch on native-speaker Bible readings. Yoruba, Hausa, Igbo. Reads
  tone marks. Commercial use allowed with attribution (share-alike applies
  to changed model weights).
* YarnGPT2 (saheedniyi/YarnGPT2, Apache-2.0): trained on Nigerian speakers.
  Yoruba, Igbo, Hausa and Nigerian-accented English, with named voices.
  Commercial use is allowed by the model licence.
* Meta MMS-TTS (facebook/mms-tts-*, CC-BY-NC-4.0): small VITS models that
  read text with tone marks. Yoruba, Hausa, Nigerian Pidgin, Fon. The licence
  is NON-COMMERCIAL, so these models are off unless
  IP25_ALLOW_NONCOMMERCIAL_TTS=1 is set (for research and demos only).

Edo/Bini has no public TTS model yet; see docs/native-voices.md.

Both engines run on CPU. Models download from Hugging Face on first use.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Language aliases used across the app -> canonical name.
LANG_ALIASES = {
    "yo": "yoruba", "yor": "yoruba", "yoruba": "yoruba",
    "ig": "igbo", "ibo": "igbo", "igbo": "igbo",
    "ha": "hausa", "hau": "hausa", "hausa": "hausa",
    "en": "english", "eng": "english", "english": "english", "en-ng": "english",
    "pcm": "pidgin", "pidgin": "pidgin",
    "fon": "fon", "fr-bj": "fon",
    "bin": "edo", "edo": "edo", "bini": "edo",
}

ALLOW_NONCOMMERCIAL = os.getenv("IP25_ALLOW_NONCOMMERCIAL_TTS", "0") == "1"
CACHE_DIR = Path(os.getenv("IP25_TTS_CACHE", Path.home() / ".cache" / "ip25_tts"))


def canonical_lang(lang: str) -> str:
    key = (lang or "").strip().lower()
    if key not in LANG_ALIASES:
        raise ValueError(f"Unsupported language: {lang!r}")
    return LANG_ALIASES[key]


# --------------------------------------------------------------------------
# YarnGPT2
# --------------------------------------------------------------------------

YARN_VOICES: Dict[str, List[str]] = {
    # Ordered best first, following the model card.
    "yoruba": ["yoruba_male2", "yoruba_female2", "yoruba_female1"],
    "igbo": ["igbo_female2", "igbo_male2", "igbo_female1"],
    "hausa": ["hausa_female1", "hausa_female2", "hausa_male2", "hausa_male1"],
    "english": ["idera", "chinenye", "jude", "emma", "umar", "joke", "zainab", "osagie", "remi", "tayo"],
}

# Reference-voice prompts published with YarnGPT (github.com/saheedniyi02/yarngpt).
# They are fetched on first use, not shipped in this repo.
_SPEAKER_URL = "https://raw.githubusercontent.com/saheedniyi02/yarngpt/main/{folder}/{name}.json"


class YarnGPTEngine:
    model_id = "saheedniyi/YarnGPT2"
    codec_repo = "OuteAI/wavtokenizer-large-75token-interface"  # MIT
    sample_rate = 24000
    licence = "apache-2.0"

    _SPECIAL = {
        "text_start": "<|text_start|>", "text_end": "<|text_end|>",
        "audio_start": "<|audio_start|>", "code_start": "<|code_start|>",
        "code_end": "<|code_end|>", "text_sep": "<|text_sep|>",
    }

    def __init__(self, device: str = "cpu", num_beams: int = 1, repetition_penalty: float = 1.1,
                 split_sentences: bool = True):
        self.device = device
        self.num_beams = num_beams
        self.repetition_penalty = repetition_penalty
        self.split_sentences = split_sentences
        self._lock = threading.Lock()
        self._model = None
        self._tokenizer = None
        self._codec = None
        self._uroman = None
        self._inflect = None

    # -- loading -----------------------------------------------------------
    def _load(self):
        if self._model is not None:
            return
        import torch  # noqa: F401
        import inflect
        import uroman
        from huggingface_hub import snapshot_download
        from transformers import AutoModelForCausalLM, AutoTokenizer
        # The decoder is the only part of outetts we need.
        from outetts.wav_tokenizer.audio_codec import AudioCodec

        logger.info("Loading YarnGPT2 (first run downloads about 1 GB)...")
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_id)
        self._model = AutoModelForCausalLM.from_pretrained(self.model_id, torch_dtype="auto").to(self.device).eval()
        codec_dir = CACHE_DIR / "wavtokenizer_75_token_interface"
        snapshot_download(self.codec_repo, local_dir=str(codec_dir))
        # NB: the codebook must match training. The newer *_v2.ckpt WavTokenizer
        # checkpoint decodes YarnGPT codes into noise; this interface does not.
        self._codec = AudioCodec(device=self.device, model_path=str(codec_dir))
        self._uroman = uroman.Uroman()
        self._inflect = inflect.engine()

    def _speaker(self, lang: str, voice: str) -> dict:
        folder = "default_speakers" if lang == "english" else "default_speakers_local"
        path = CACHE_DIR / "yarngpt_speakers" / f"{voice}.json"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            url = _SPEAKER_URL.format(folder=folder, name=voice)
            logger.info("Fetching voice prompt %s", url)
            with urllib.request.urlopen(url, timeout=60) as r:
                path.write_bytes(r.read())
        return json.loads(path.read_text(encoding="utf-8"))

    # -- text and prompt ----------------------------------------------------
    def _words(self, text: str) -> List[str]:
        # YarnGPT was trained on romanised text: tone marks are dropped here.
        text = self._uroman.romanize_string(text)
        text = re.sub(r"\d+(\.\d+)?", lambda m: self._inflect.number_to_words(m.group()), text.lower())
        text = re.sub(r"[-_/,\.\\]", " ", text)
        text = re.sub(r"[^a-z\s]", "", text)
        return re.sub(r"\s+", " ", text).strip().split()

    def _prompt(self, text: str, lang: str, voice: str) -> str:
        s = self._SPECIAL
        spk = self._speaker(lang, voice)
        words = self._words(spk["text"]) + self._words(text)
        head = (f"<|im_start|>\n{s['text_start']}{s['text_sep'].join(words)}{s['text_end']}\n"
                f"<|{lang}|>\n{s['audio_start']}\n")
        ref = []
        for w in spk["words"]:
            codes = "".join(f"<|{c}|>" for c in w["codes"])
            ref.append(f"{w['word']}<|t_{float(w['duration']):.2f}|>{s['code_start']}{codes}{s['code_end']}")
        return head + "\n".join(ref)

    # -- synthesis ----------------------------------------------------------
    def synthesize(self, text: str, lang: str, voice: Optional[str] = None):
        """Return (float32 numpy waveform, sample_rate)."""
        import torch
        if lang not in YARN_VOICES:
            raise ValueError(f"YarnGPT2 does not speak {lang}")
        voice = voice or YARN_VOICES[lang][0]
        if voice not in YARN_VOICES[lang]:
            raise ValueError(f"Unknown {lang} voice {voice!r}; choose from {YARN_VOICES[lang]}")
        with self._lock:
            self._load()
            chunks = []
            for sentence in (_split_sentences(text) if self.split_sentences else [text]):
                ids = self._tokenizer(self._prompt(sentence, lang, voice), add_special_tokens=False,
                                      return_tensors="pt").input_ids.to(self.device)
                with torch.no_grad():
                    out = self._model.generate(input_ids=ids, do_sample=False, max_length=4000,
                                               num_beams=self.num_beams,
                                               repetition_penalty=self.repetition_penalty)
                gen = self._tokenizer.decode(out[0][ids.shape[1]:])
                codes = [int(c) for c in re.findall(r"<\|(\d+)\|>", gen)]
                if not codes:
                    continue
                with torch.no_grad():
                    wav = self._codec.decode(torch.tensor([[codes]], device=self.device))
                chunks.append(wav.squeeze().float().cpu().numpy())
        if not chunks:
            raise RuntimeError("YarnGPT2 produced no audio")
        return _join(chunks, self.sample_rate), self.sample_rate


# --------------------------------------------------------------------------
# OpenBible VITS (CC-BY-SA-4.0)
# --------------------------------------------------------------------------

OPENBIBLE_MODELS = {
    "yoruba": "multilingual-tts/VITS-OpenBible-Yoruba",
    "hausa": "multilingual-tts/VITS-OpenBible-Hausa",
    "igbo": "multilingual-tts/VITS-OpenBible-Igbo",
}


class OpenBibleEngine:
    licence = "cc-by-sa-4.0"

    def __init__(self, device: str = "cpu"):
        self.device = device
        self._cache: Dict[str, object] = {}
        self._lock = threading.Lock()

    def _load(self, lang: str):
        if lang in self._cache:
            return self._cache[lang]
        from huggingface_hub import hf_hub_download
        from TTS.utils.synthesizer import Synthesizer
        repo = OPENBIBLE_MODELS[lang]
        logger.info("Loading %s (first run downloads about 1 GB)...", repo)
        ckpt = hf_hub_download(repo, "model_last.pth")
        cfg = json.loads(Path(hf_hub_download(repo, "config.json")).read_text(encoding="utf-8"))
        # The published config says 6 speakers, but the weights hold no speaker
        # table, so Coqui refuses to run. It is one voice: load it as such.
        for d in (cfg, cfg.get("model_args", {})):
            d["use_speaker_embedding"] = False
            d["num_speakers"] = 0
            d["speakers_file"] = None
        cfg_path = CACHE_DIR / f"openbible_{lang}_config.json"
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        syn = Synthesizer(tts_checkpoint=ckpt, tts_config_path=str(cfg_path), use_cuda=self.device != "cpu")
        self._cache[lang] = syn
        return syn

    def synthesize(self, text: str, lang: str, voice: Optional[str] = None):
        import numpy as np
        if lang not in OPENBIBLE_MODELS:
            raise ValueError(f"OpenBible has no {lang} voice")
        with self._lock:
            syn = self._load(lang)
            # A very short sentence on its own (e.g. a one-word greeting) tends
            # to get swallowed, so short sentences are read together.
            chunks = [np.asarray(syn.tts(text=c, split_sentences=False), dtype="float32")
                      for c in _group_sentences(text)]
        return _join(chunks, syn.output_sample_rate), syn.output_sample_rate


# --------------------------------------------------------------------------
# Meta MMS-TTS (non-commercial)
# --------------------------------------------------------------------------

MMS_MODELS = {
    "yoruba": "facebook/mms-tts-yor",
    "hausa": "facebook/mms-tts-hau",
    "pidgin": "facebook/mms-tts-pcm",
    "fon": "facebook/mms-tts-fon",
}


class MMSEngine:
    licence = "cc-by-nc-4.0"

    def __init__(self, device: str = "cpu"):
        self.device = device
        self._cache: Dict[str, tuple] = {}
        self._lock = threading.Lock()

    def synthesize(self, text: str, lang: str, voice: Optional[str] = None):
        import torch
        from transformers import AutoTokenizer, VitsModel
        if lang not in MMS_MODELS:
            raise ValueError(f"MMS-TTS has no {lang} model")
        with self._lock:
            if lang not in self._cache:
                name = MMS_MODELS[lang]
                self._cache[lang] = (AutoTokenizer.from_pretrained(name),
                                     VitsModel.from_pretrained(name).to(self.device).eval())
            tok, model = self._cache[lang]
            chunks = []
            for sentence in _split_sentences(text):
                inputs = tok(sentence, return_tensors="pt").to(self.device)
                with torch.no_grad():
                    chunks.append(model(**inputs).waveform[0].cpu().numpy())
        sr = model.config.sampling_rate
        return _join(chunks, sr), sr


# --------------------------------------------------------------------------
# Router
# --------------------------------------------------------------------------

@dataclass
class Route:
    engine: str
    voices: List[str] = field(default_factory=list)
    note: str = ""


class NativeTTS:
    """Picks the most native-sounding open model for each language."""

    def __init__(self, device: str = "cpu"):
        # Whole-text decoding beat sentence splitting; beam search (5) helped
        # Yoruba but broke short Igbo/Hausa lines (see docs/native-voices.md).
        self.yarn = YarnGPTEngine(device, split_sentences=False)
        self.openbible = OpenBibleEngine(device)
        self.mms = MMSEngine(device)

    def routes(self) -> Dict[str, Route]:
        r = {
            "yoruba": Route("openbible", ["openbible"] + YARN_VOICES["yoruba"],
                            "Native reader, tone marks read; YarnGPT2 voices also available"),
            "hausa": Route("openbible", ["openbible"] + YARN_VOICES["hausa"],
                           "Native reader; YarnGPT2 voices also available"),
            "igbo": Route("openbible", ["openbible"] + YARN_VOICES["igbo"],
                          "Weakest language so far: every open model drops sounds"),
            "english": Route("yarngpt", YARN_VOICES["english"], "Nigerian-accented English"),
            "edo": Route("none", [], "No open Edo/Bini voice exists yet; needs recorded data"),
        }
        if ALLOW_NONCOMMERCIAL:
            r["pidgin"] = Route("mms", ["default"], "Non-commercial licence")
            r["fon"] = Route("mms", ["default"], "Non-commercial licence")
        return r

    def synthesize(self, text: str, lang: str, voice: Optional[str] = None,
                   engine: str = "auto") -> str:
        """Write a 16-bit WAV file and return its path."""
        import soundfile as sf
        lang = canonical_lang(lang)
        if engine == "auto":
            route = self.routes().get(lang)
            if route is None or route.engine == "none":
                raise ValueError(f"No native voice for {lang} yet")
            engine = route.engine
            # A named voice picks its engine.
            if voice == "openbible":
                engine = "openbible"
            elif voice in YARN_VOICES.get(lang, []):
                engine = "yarngpt"
        if voice == "openbible":
            voice = None
        if engine == "mms" and not ALLOW_NONCOMMERCIAL:
            raise ValueError("MMS-TTS is non-commercial; set IP25_ALLOW_NONCOMMERCIAL_TTS=1 for demos")
        eng = {"yarngpt": self.yarn, "openbible": self.openbible, "mms": self.mms}.get(engine)
        if eng is None:
            raise ValueError(f"Unknown engine {engine!r}")
        if engine == "yarngpt":
            self.yarn.num_beams = 5 if lang == "yoruba" else 1
        wav, sr = eng.synthesize(text, lang, voice)
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        sf.write(path, wav, sr, subtype="PCM_16")
        return path


# --------------------------------------------------------------------------
def _split_sentences(text: str) -> List[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p.strip()]
    return parts or [text.strip()]


def _group_sentences(text: str, min_words: int = 6, max_chars: int = 250) -> List[str]:
    groups, cur = [], ""
    for sent in _split_sentences(text):
        if cur and (len(cur) + len(sent) > max_chars or len(cur.split()) >= min_words):
            groups.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        groups.append(cur)
    return groups


def _join(chunks, sr, gap_s: float = 0.25):
    import numpy as np
    gap = np.zeros(int(sr * gap_s), dtype="float32")
    out = []
    for i, c in enumerate(chunks):
        if i:
            out.append(gap)
        out.append(c.astype("float32"))
    return np.concatenate(out)
