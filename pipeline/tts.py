"""Étape 1 du pipeline Éternel Incompris : script texte -> voix + timings mot par mot.

Usage : python tts.py ../episodes/ep01.txt

Format du fichier épisode (UTF-8) :
    # Titre de l'épisode          <- 1re ligne, facultative
    voix: fr-FR-HenriNeural        <- facultatif
    vitesse: -5%                   <- facultatif
    (ligne vide)
    Texte lu par la voix...

Sorties dans pipeline/public/ :
    voice.mp3     voix générée par Edge TTS
    episode.json  props pour Remotion (titre, mots horodatés, durée)
"""

import asyncio
import json
import os
import re
import shutil
import sys
from pathlib import Path

import edge_tts

DEFAULT_VOICE = "fr-FR-HenriNeural"
DEFAULT_RATE = "-5%"
TICKS_PER_SECOND = 10_000_000  # Edge TTS donne les offsets en unités de 100 ns
MP3_BITRATE = 48_000  # sortie Edge TTS : MP3 CBR 48 kbit/s
TAIL_SECONDS = 1.2  # silence gardé après la dernière phrase

HERE = Path(__file__).resolve().parent
PUBLIC = HERE / "public"


def parse_episode(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    title = path.stem
    voice, rate = DEFAULT_VOICE, DEFAULT_RATE
    body_start = 0
    for i, raw in enumerate(lines):
        line = raw.strip()
        if i == body_start and line.startswith("#"):
            title = line.lstrip("#").strip()
            body_start = i + 1
            continue
        m = re.match(r"^(voix|vitesse)\s*:\s*(.+)$", line, re.IGNORECASE)
        if i == body_start and m:
            key, value = m.group(1).lower(), m.group(2).strip()
            if key == "voix":
                voice = value
            else:
                rate = value if value[0] in "+-" else f"+{value}"
            body_start = i + 1
            continue
        if i == body_start and line == "":
            body_start = i + 1
            continue
        break
    text = "\n".join(lines[body_start:]).strip()
    if not text:
        sys.exit(f"Fichier vide : {path}")
    return {"title": title, "voice": voice, "rate": rate, "text": text}


async def synthesize(ep: dict) -> list[dict]:
    communicate = edge_tts.Communicate(
        ep["text"], ep["voice"], rate=ep["rate"], boundary="WordBoundary"
    )
    words: list[dict] = []
    PUBLIC.mkdir(parents=True, exist_ok=True)
    with open(PUBLIC / "voice.mp3", "wb") as audio:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / TICKS_PER_SECOND
                end = (chunk["offset"] + chunk["duration"]) / TICKS_PER_SECOND
                words.append({"text": chunk["text"], "start": round(start, 3), "end": round(end, 3)})
    return words


def copy_images(episode_path: Path) -> list[str]:
    """Images facultatives : episodes/<nom-episode>/*.jpg|jpeg|png|webp"""
    src_dir = episode_path.with_suffix("")
    dest = PUBLIC / "images"
    shutil.rmtree(dest, ignore_errors=True)
    if not src_dir.is_dir():
        return []
    dest.mkdir(parents=True)
    names = []
    for img in sorted(src_dir.iterdir()):
        if img.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            shutil.copy(img, dest / img.name)
            names.append(f"images/{img.name}")
    return names


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage : python tts.py <fichier-episode.txt>")
    episode_path = Path(sys.argv[1]).resolve()
    ep = parse_episode(episode_path)
    words = asyncio.run(synthesize(ep))
    if not words:
        sys.exit("Edge TTS n'a renvoyé aucun mot : vérifie le nom de la voix.")
    audio_seconds = os.path.getsize(PUBLIC / "voice.mp3") * 8 / MP3_BITRATE
    duration = max(audio_seconds, words[-1]["end"]) + TAIL_SECONDS
    props = {
        "title": ep["title"],
        "words": words,
        "durationSec": round(duration, 3),
        "images": copy_images(episode_path),
    }
    (PUBLIC / "episode.json").write_text(json.dumps(props, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK : « {ep['title']} » — {len(words)} mots, {duration:.1f} s, voix {ep['voice']} {ep['rate']}")


if __name__ == "__main__":
    main()
