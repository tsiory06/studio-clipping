"""B-roll automatique : insertion de plans de coupe illustratifs.

Planifie des fenêtres d'insertion (`plan_broll`) alignées sur les mots-clés forts
du clip, puis récupère des vidéos libres de droits via un fournisseur (Pexels par
défaut, optionnel — nécessite la variable d'environnement PEXELS_API_KEY). En
l'absence de clé/réseau, la planification reste utilisable mais aucun média n'est
téléchargé (le pipeline continue sans B-roll).

Note : contrairement au reste du pipeline, cette brique nécessite un accès réseau.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from core.transcriber import Word


@dataclass
class BrollCue:
    start: float          # début (timeline compressée)
    end: float            # fin
    query: str            # terme de recherche
    path: str | None = None  # chemin du média téléchargé (rempli par fetch)


def _norm(word: str) -> str:
    import re

    return re.sub(r"[^\w'’]", "", word.strip().lower())


def plan_broll(
    words: list[Word],
    keywords: list[str],
    clip_duration: float,
    cue_len: float = 3.0,
    min_spacing: float = 6.0,
    max_segments: int = 3,
    lead_in: float = 3.0,
) -> list[BrollCue]:
    """Planifie les fenêtres de B-roll sur les occurrences de mots-clés.

    Args:
        words: mots du clip (timeline compressée, démarrant à 0).
        keywords: mots forts fournis par le LLM.
        cue_len: durée d'un insert B-roll (s).
        min_spacing: écart minimal entre deux inserts (s).
        max_segments: nombre max d'inserts.
        lead_in: on n'insère pas de B-roll avant ce temps (garder le hook au visage).
    """
    key_set = {k.lower() for k in (keywords or [])}
    if not key_set or not words:
        return []

    cues: list[BrollCue] = []
    last_end = lead_in
    for w in words:
        if _norm(w.word) not in key_set:
            continue
        start = w.start
        if start < last_end:
            continue
        end = min(start + cue_len, clip_duration)
        if end - start < 1.0:
            continue
        cues.append(BrollCue(start=start, end=end, query=_norm(w.word)))
        last_end = end + min_spacing
        if len(cues) >= max_segments:
            break
    return cues


# ---------------------------------------------------------------------------
# Fournisseur de médias (Pexels) — optionnel
# ---------------------------------------------------------------------------
class PexelsProvider:
    """Recherche et télécharge des vidéos libres via l'API Pexels."""

    API_URL = "https://api.pexels.com/videos/search"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.environ.get("PEXELS_API_KEY")

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _search_url(self, query: str, min_duration: float) -> str | None:
        import requests

        resp = requests.get(
            self.API_URL,
            headers={"Authorization": self.api_key},
            params={"query": query, "orientation": "portrait", "per_page": 5},
            timeout=15,
        )
        resp.raise_for_status()
        for video in resp.json().get("videos", []):
            if video.get("duration", 0) < min_duration:
                continue
            files = sorted(
                video.get("video_files", []),
                key=lambda f: (f.get("width") or 0),
                reverse=True,
            )
            if files:
                return files[0].get("link")
        return None

    def fetch(self, cue: BrollCue, out_dir: Path) -> str | None:
        """Télécharge un média pour la cue ; retourne le chemin ou None."""
        if not self.available:
            return None
        try:
            import requests

            link = self._search_url(cue.query, min_duration=cue.end - cue.start)
            if not link:
                return None
            out_dir.mkdir(parents=True, exist_ok=True)
            dest = out_dir / f"broll_{cue.query}_{int(cue.start * 1000)}.mp4"
            with requests.get(link, stream=True, timeout=30) as r:
                r.raise_for_status()
                with open(dest, "wb") as fh:
                    for chunk in r.iter_content(chunk_size=1 << 16):
                        fh.write(chunk)
            return str(dest)
        except Exception:
            return None


def fetch_all(cues: list[BrollCue], out_dir: Path, provider: PexelsProvider | None = None) -> list[BrollCue]:
    """Télécharge les médias et ne conserve que les cues abouties."""
    provider = provider or PexelsProvider()
    if not provider.available:
        return []
    ready: list[BrollCue] = []
    for cue in cues:
        path = provider.fetch(cue, out_dir)
        if path:
            cue.path = path
            ready.append(cue)
    return ready
