"""Voix clonée (Chatterbox Multilingual, licence MIT) + timings mot par mot (faster-whisper).

Activé quand le secret VOICE_KEY est présent : déchiffre pipeline/voice/ref.wav.enc,
génère chaque segment avec la voix de référence, puis aligne les mots du script
sur la transcription horodatée de faster-whisper.
"""

import difflib
import os
import re
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENCRYPTED_REF = HERE / "voice" / "ref.wav.enc"
GAP_SECONDS = 1.0  # silence entre deux segments
SENTENCE_GAP = 0.6  # silence entre deux phrases (narration posée)
MAX_CHARS = 260  # Chatterbox est plus stable sur des phrases courtes


def available() -> bool:
    return bool(os.environ.get("VOICE_KEY", "").strip()) and ENCRYPTED_REF.exists()


def _decrypt_ref(dest: Path) -> None:
    subprocess.run(
        ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000",
         "-in", str(ENCRYPTED_REF), "-out", str(dest), "-pass", "env:VOICE_KEY"],
        check=True,
    )


def _chunks(text: str) -> list[str]:
    """Une génération par phrase : pauses maîtrisées entre phrases, voix plus stable."""
    # Une génération par ligne (retour à la ligne) ou par phrase : une pause après chacune
    sentences = [s.strip() for s in re.split(r"\n+|(?<=[.!?…])\s+", text) if s.strip()]
    if all(len(s) <= MAX_CHARS for s in sentences):
        return sentences
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    out, cur = [], ""
    for s in sentences:
        if cur and len(cur) + len(s) + 1 > MAX_CHARS:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out


# Prononciation : la voix lit la forme de droite, les sous-titres gardent le texte d'origine.
# Ajoute ici les mots mal prononcés (mot exact, sensible aux majuscules).
PRONONCIATION = {
    "halls": "ôles",
    "hall": "ôle",
    "Halls": "Ôles",
    "Hall": "Ôle",
}


def _for_voice(text: str, extra: dict | None = None) -> str:
    table = {**PRONONCIATION, **(extra or {})}
    for word, spoken in table.items():
        text = re.sub(rf"(?<![\w’']){re.escape(word)}(?!\w)", spoken, text)
    return text


def _norm(word: str) -> str:
    w = unicodedata.normalize("NFD", word.lower().replace("’", "'"))
    w = "".join(c for c in w if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9']", "", w)


def _display_words(text: str) -> list[str]:
    words = []
    for raw in text.replace("…", " ").split():
        w = raw.strip(".,;:!?«»\"“”()—–-")
        if w:
            words.append(w)
    return words


def _align(script_words: list[str], heard: list[dict], offset: float, seg_end: float) -> list[dict]:
    """Associe chaque mot du script aux timings Whisper ; interpole les mots non reconnus."""
    a = [_norm(w) for w in script_words]
    b = [_norm(h["text"]) for h in heard]
    times: list[tuple[float, float] | None] = [None] * len(script_words)
    for block in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(block.size):
            h = heard[block.b + k]
            times[block.a + k] = (h["start"], h["end"])
    # Interpolation des trous
    n = len(times)
    i = 0
    while i < n:
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < n and times[j] is None:
            j += 1
        left = times[i - 1][1] if i > 0 else (heard[0]["start"] if heard else 0.0)
        right = times[j][0] if j < n else (heard[-1]["end"] if heard else seg_end - offset)
        step = max(0.05, (right - left) / (j - i))
        for k in range(i, j):
            s = left + (k - i) * step
            times[k] = (s, s + step * 0.9)
        i = j
    return [{"text": w, "start": round(offset + t[0], 3), "end": round(offset + t[1], 3)}
            for w, t in zip(script_words, times)]


DOUBLE_FILTER = ("[0:a]asplit=2[a][b];[b]asetrate={sr}*0.97,aresample={sr},atempo=1.0309,"
                 "adelay=22,volume=0.6[d];[a][d]amix=inputs=2:normalize=0,alimiter=limit=0.95")


def _double_voice(wav, sr: int, tmp: Path):
    """Voix doublée : 2e prise légèrement plus grave (-0,5 ton) et décalée de 22 ms, mixée dessous."""
    import torchaudio as ta
    src, dst = tmp / "dbl_in.wav", tmp / "dbl_out.wav"
    ta.save(str(src), wav, sr)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-filter_complex",
                    DOUBLE_FILTER.format(sr=sr), "-ar", str(sr), "-ac", "1", str(dst)], check=True)
    out, _ = ta.load(str(dst))
    return out[..., : wav.shape[-1]]


def _clean_piece(wav, sr: int, heard: list[dict]):
    """Supprime les bruits parasites en début/fin de phrase (souffles, artefacts) et adoucit les raccords.

    Coupe tout ce qui précède le premier mot et suit le dernier mot entendu par Whisper,
    puis applique un fondu d'entrée (15 ms) et de sortie (60 ms) pour éviter les clics.
    Renvoie l'audio nettoyé et le décalage appliqué au début (en secondes).
    """
    import torch
    n = wav.shape[-1]
    if heard:
        start = max(0, int((heard[0]["start"] - 0.08) * sr))
        end = min(n, int((heard[-1]["end"] + 0.22) * sr))
        if end - start > int(0.3 * sr):
            wav = wav[..., start:end]
        else:
            start = 0
    else:
        start = 0
    m = wav.shape[-1]
    fin, fout = min(int(0.015 * sr), m // 4), min(int(0.06 * sr), m // 4)
    env = torch.ones(m)
    if fin > 0:
        env[:fin] = torch.linspace(0.0, 1.0, fin)
    if fout > 0:
        env[-fout:] = torch.linspace(1.0, 0.0, fout)
    return wav * env, start / sr


def synthesize(segments: list[dict], out_mp3: Path, extra_pron: dict | None = None) -> tuple[list[dict], list[dict]]:
    import torch
    import torchaudio as ta
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    from faster_whisper import WhisperModel

    torch.set_num_threads(os.cpu_count() or 4)
    tmp = Path(tempfile.mkdtemp())
    ref = tmp / "ref.wav"
    _decrypt_ref(ref)

    print("  Chargement de Chatterbox Multilingual (CPU)…", flush=True)
    tts = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    print("  Chargement de faster-whisper small…", flush=True)
    whisper = WhisperModel("small", device="cpu", compute_type="int8")

    tts.prepare_conditionals(str(ref), exaggeration=0.5)  # analyse de ta voix : une seule fois
    sr = tts.sr
    seg_gap = torch.zeros(1, int(GAP_SECONDS * sr))
    sent_gap = torch.zeros(1, int(SENTENCE_GAP * sr))
    pieces, words, seg_times = [], [], []
    t_start = time.time()
    t = 0.0
    question_mode = False  # activé à partir du segment « Mais dis-moi… »
    for i, seg in enumerate(segments, start=1):
        seg_start = t
        if seg["text"].lower().lstrip().startswith("mais dis-moi"):
            question_mode = True
        chunks = _chunks(seg["text"])
        for c_idx, chunk in enumerate(chunks):
            # Réglages validés à l écoute (fidélité au timbre) ; le rythme posé vient des silences insérés
            # Partie question : intonation neutre (expressivité réduite) ; sinon réglages validés
            wav = tts.generate(_for_voice(chunk, extra_pron), language_id="fr", exaggeration=0.25 if question_mode else 0.5,
                               cfg_weight=0.5)
            # Audio passé en mémoire (16 kHz mono float32) : évite le décodage via PyAV
            audio16 = ta.functional.resample(wav, sr, 16000).squeeze(0).numpy().astype("float32")
            segs, _ = whisper.transcribe(audio16, language="fr", word_timestamps=True)
            heard = [{"text": w.word.strip(), "start": w.start, "end": w.end}
                     for s in segs for w in (s.words or [])]
            wav, shift = _clean_piece(wav, sr, heard)
            if question_mode:
                wav = _double_voice(wav, sr, tmp)
            heard = [{**h, "start": max(0.0, h["start"] - shift), "end": max(0.0, h["end"] - shift)} for h in heard]
            dur = wav.shape[-1] / sr
            words += _align(_display_words(chunk), heard, t, t + dur)
            gap = sent_gap if c_idx < len(chunks) - 1 else seg_gap
            pieces += [wav, gap]
            t += dur + gap.shape[-1] / sr
        seg_times.append({"start": round(seg_start, 3), "end": round(t, 3)})
        print(f"  Segment {i}/{len(segments)} : {t - seg_start:.1f} s ({time.time() - t_start:.0f} s écoulées)", flush=True)

    full = tmp / "voice.wav"
    ta.save(str(full), torch.cat(pieces, dim=-1), sr)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(full), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                    "-ar", "44100", "-b:a", "128k", str(out_mp3)], check=True)
    ref.unlink(missing_ok=True)
    return words, seg_times
