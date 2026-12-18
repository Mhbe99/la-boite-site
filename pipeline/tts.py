"""Étape 1 du pipeline Éternel Incompris : script -> voix + timings mot par mot (+ visuels).

Usage : python tts.py ../episodes/ep01.json   (ou .txt)

Format JSON (celui généré dans Claude/ChatGPT) :
    {"titre": "...", "segments": [{"n": 1, "texte": "...", "mots_cles_visuels": ["...", "..."]}, ...]}
    Champs facultatifs : "voix_edge" (ex. fr-FR-HenriNeural), "vitesse" (ex. -5%).
    Les guillemets typographiques “ ” collés depuis le téléphone sont acceptés.

Format TXT :
    # Titre                (facultatif)
    voix: fr-FR-HenriNeural (facultatif)
    vitesse: -5%           (facultatif)

    Texte...

Visuels, par ordre de priorité :
    1. Images déposées dans episodes/<nom-episode>/ (réparties à parts égales)
    2. Si PEXELS_API_KEY est défini et que le JSON a des mots-clés : chaque segment est découpé
       en 1 à 3 plans (un par mot-clé), chacun illustré par un clip vidéo Pexels (photo en secours)
    3. Sinon : fond sombre animé

Sorties dans pipeline/public/ : voice.mp3, episode.json (props Remotion), images/
"""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import edge_tts

import clone_voice

DEFAULT_VOICE = "fr-FR-HenriNeural"
DEFAULT_RATE = "-5%"
TICKS_PER_SECOND = 10_000_000  # offsets Edge TTS en unités de 100 ns
MP3_BITRATE = 48_000  # sortie Edge TTS : MP3 CBR 48 kbit/s mono
TAIL_SECONDS = 1.2

HERE = Path(__file__).resolve().parent
PUBLIC = HERE / "public"
IMAGES = PUBLIC / "images"


# ---------- Lecture des épisodes ----------

def parse_txt(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    title, voice, rate = path.stem, DEFAULT_VOICE, DEFAULT_RATE
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        m = re.match(r"^(voix|vitesse)\s*:\s*(.+)$", line, re.IGNORECASE)
        if i == 0 and line.startswith("#"):
            title = line.lstrip("#").strip()
        elif m:
            key, value = m.group(1).lower(), m.group(2).strip()
            if key == "voix":
                voice = value
            else:
                rate = value if value[0] in "+-" else f"+{value}"
        elif line != "":
            break
        i += 1
    text = "\n".join(lines[i:]).strip()
    if not text:
        sys.exit(f"Fichier vide : {path}")
    return {"title": title, "voice": voice, "rate": rate,
            "segments": [{"text": text, "keywords": []}]}


def parse_json(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Guillemets typographiques collés depuis un téléphone -> guillemets droits
        data = json.loads(raw.replace("\u201c", '"').replace("\u201d", '"').replace("\u00ab", '"').replace("\u00bb", '"'))
    segments = []
    for seg in sorted(data.get("segments", []), key=lambda s: s.get("n", 0)):
        text = str(seg.get("texte", "")).strip()
        if text:
            segments.append({"text": text, "keywords": list(seg.get("mots_cles_visuels", []))})
    if not segments:
        sys.exit(f"Aucun segment avec du texte dans {path}")
    voice = data.get("voix_edge") or DEFAULT_VOICE
    rate = str(data.get("vitesse") or DEFAULT_RATE)
    if rate[0] not in "+-":
        rate = f"+{rate}"
    return {"title": data.get("titre") or path.stem, "voice": voice, "rate": rate, "segments": segments}


# ---------- Voix ----------

async def synthesize(ep: dict) -> tuple[list[dict], list[dict]]:
    """Synthétise chaque segment séparément pour connaître ses bornes exactes."""
    PUBLIC.mkdir(parents=True, exist_ok=True)
    words: list[dict] = []
    seg_times: list[dict] = []
    offset_sec = 0.0
    with open(PUBLIC / "voice.mp3", "wb") as audio:
        for seg in ep["segments"]:
            communicate = edge_tts.Communicate(seg["text"], ep["voice"], rate=ep["rate"], boundary="WordBoundary")
            seg_bytes = 0
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio.write(chunk["data"])
                    seg_bytes += len(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start = offset_sec + chunk["offset"] / TICKS_PER_SECOND
                    end = start + chunk["duration"] / TICKS_PER_SECOND
                    words.append({"text": chunk["text"], "start": round(start, 3), "end": round(end, 3)})
            seg_duration = seg_bytes * 8 / MP3_BITRATE
            seg_times.append({"start": round(offset_sec, 3), "end": round(offset_sec + seg_duration, 3)})
            offset_sec += seg_duration
    return words, seg_times


# ---------- Visuels ----------

def local_images(episode_path: Path) -> list[str]:
    src_dir = episode_path.with_suffix("")
    if not src_dir.is_dir():
        return []
    names = []
    for img in sorted(src_dir.iterdir()):
        if img.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            IMAGES.mkdir(parents=True, exist_ok=True)
            shutil.copy(img, IMAGES / img.name)
            names.append(f"images/{img.name}")
    return names


def pexels_photo(query: str, key: str, used: set[int]) -> bytes | None:
    url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
        {"query": query, "orientation": "portrait", "per_page": 15})
    req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": "eternel-incompris"})
    with urllib.request.urlopen(req, timeout=20) as r:
        photos = json.load(r).get("photos", [])
    for p in photos:
        if p["id"] in used:
            continue
        used.add(p["id"])
        img_url = p["src"]["original"] + "?auto=compress&cs=tinysrgb&fit=crop&w=1080&h=1920"
        req = urllib.request.Request(img_url, headers={"User-Agent": "eternel-incompris"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    return None


def pexels_video(query: str, key: str, used: set[int]) -> bytes | None:
    """Clip vidéo vertical Pexels : fichier MP4 le plus proche de 1080x1920."""
    url = "https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
        {"query": query, "orientation": "portrait", "per_page": 15})
    req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": "eternel-incompris"})
    with urllib.request.urlopen(req, timeout=20) as r:
        videos = json.load(r).get("videos", [])
    for v in videos:
        if v["id"] in used:
            continue
        files = [f for f in v.get("video_files", [])
                 if f.get("file_type") == "video/mp4" and f.get("width") and f.get("height")
                 and f["height"] >= f["width"] and f["height"] >= 960]
        if not files:
            continue
        best = min(files, key=lambda f: abs(f["height"] - 1920))
        used.add(v["id"])
        req = urllib.request.Request(best["link"], headers={"User-Agent": "eternel-incompris"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    return None


def prepare_clip(raw: Path, out: Path, seconds: float) -> bool:
    """Recadre en 1080x1920, 30 i/s, sans son, boucle si le clip est trop court."""
    cmd = ["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(raw),
           "-t", f"{seconds + 0.6:.2f}", "-an",
           "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", str(out)]
    return subprocess.run(cmd).returncode == 0


def pexels_scenes(segments: list[dict], seg_times: list[dict]) -> list[dict]:
    """Découpe chaque segment en 1 à 3 plans (un par mot-clé) : clip vidéo, sinon photo."""
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key or not any(s["keywords"] for s in segments):
        return []
    IMAGES.mkdir(parents=True, exist_ok=True)
    scenes, used_v, used_p = [], set(), set()
    for i, (seg, t) in enumerate(zip(segments, seg_times), start=1):
        kws = seg["keywords"][:3] or [""]
        part = (t["end"] - t["start"]) / len(kws)
        for j, kw in enumerate(kws):
            p_start, p_end = t["start"] + j * part, t["start"] + (j + 1) * part
            scene = None
            if kw:
                try:
                    data = pexels_video(kw, key, used_v)
                    if data:
                        raw = IMAGES / f"raw{i:02d}{j}.mp4"
                        raw.write_bytes(data)
                        name = f"images/seg{i:02d}-{j}.mp4"
                        if prepare_clip(raw, PUBLIC / name, p_end - p_start):
                            scene = {"src": name, "kind": "video"}
                        raw.unlink(missing_ok=True)
                except Exception as exc:
                    print(f"  Vidéo Pexels « {kw} » : {exc}")
                if scene is None:
                    try:
                        data = pexels_photo(kw, key, used_p)
                        if data:
                            name = f"images/seg{i:02d}-{j}.jpg"
                            (PUBLIC / name).write_bytes(data)
                            scene = {"src": name, "kind": "image"}
                    except Exception as exc:
                        print(f"  Photo Pexels « {kw} » : {exc}")
            if scene:
                print(f"  Segment {i}.{j + 1} : {scene['kind']} « {kw} »")
                scene.update(start=round(p_start, 3), end=round(p_end, 3))
                scenes.append(scene)
            elif scenes:  # rien trouvé : on prolonge le plan précédent
                scenes[-1]["end"] = round(p_end, 3)
    return scenes


# ---------- Main ----------

def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage : python tts.py <episode.json|episode.txt>")
    episode_path = Path(sys.argv[1]).resolve()
    ep = parse_json(episode_path) if episode_path.suffix.lower() == ".json" else parse_txt(episode_path)

    if clone_voice.available():
        print("Voix : clonée (Chatterbox)", flush=True)
        words, seg_times = clone_voice.synthesize(ep["segments"], PUBLIC / "voice.mp3")
        ep["voice"], ep["rate"] = "voix clonée", ""
    else:
        print("Voix : Edge TTS", flush=True)
        words, seg_times = asyncio.run(synthesize(ep))
    if not words:
        sys.exit("Edge TTS n'a renvoyé aucun mot : vérifie le nom de la voix.")
    duration = max(seg_times[-1]["end"], words[-1]["end"]) + TAIL_SECONDS

    shutil.rmtree(IMAGES, ignore_errors=True)
    images = local_images(episode_path)
    scenes = [] if images else pexels_scenes(ep["segments"], seg_times)
    if scenes:  # couvre le tout début et la fin de la vidéo
        scenes[0]["start"] = 0
        scenes[-1]["end"] = round(duration, 3)

    props = {"title": ep["title"], "words": words, "durationSec": round(duration, 3),
             "images": images, "scenes": scenes, "segments": seg_times}
    (PUBLIC / "episode.json").write_text(json.dumps(props, ensure_ascii=False, indent=1), encoding="utf-8")
    visuals = f"{len(images)} images déposées" if images else (f"{sum(x['kind'] == 'video' for x in scenes)} clips vidéo + {sum(x['kind'] == 'image' for x in scenes)} photos Pexels" if scenes else "fond animé")
    print(f"OK : « {ep['title']} » — {len(ep['segments'])} segments, {len(words)} mots, "
          f"{duration:.1f} s, voix {ep['voice']} {ep['rate']}, visuels : {visuals}")


if __name__ == "__main__":
    main()
