"""Détection des meilleurs moments via un LLM local (Ollama).

Envoie la transcription horodatée à un modèle Ollama et lui demande de choisir
les passages les plus accrocheurs, avec un score de viralité et des métadonnées
prêtes à publier (titre, description, hashtags, mots-clés à surligner).
Parsing/validation défensifs, avec repli sur une heuristique de densité de
parole si le LLM échoue.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from config import OLLAMA_MODEL
from core.transcriber import Segment


@dataclass
class Highlight:
    start: float
    end: float
    title: str
    score: float = 0.0                       # score de viralité 0–100
    hook: str = ""                           # phrase d'accroche (1re ligne)
    description: str = ""                    # légende prête à publier
    hashtags: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)  # mots à surligner
    reasoning: str = ""                      # pourquoi ce passage marche


_SYSTEM_PROMPT = (
    "Tu es un monteur vidéo expert en contenu court viral (TikTok, Reels, Shorts). "
    "On te donne la transcription horodatée d'une vidéo. Sélectionne les passages "
    "les plus accrocheurs, autonomes et percutants, et évalue leur potentiel viral. "
    "Réponds UNIQUEMENT en JSON valide."
)


def _build_user_prompt(
    segments: list[Segment], n_clips: int, min_dur: float, max_dur: float
) -> str:
    lines = [
        f"[{seg.start:.1f}-{seg.end:.1f}] {seg.text}"
        for seg in segments
        if seg.text
    ]
    transcript = "\n".join(lines)
    return (
        f"Transcription :\n{transcript}\n\n"
        f"Sélectionne les {n_clips} meilleurs moments. Chaque extrait doit durer "
        f"entre {min_dur:.0f} et {max_dur:.0f} secondes et former une idée complète. "
        "Réponds avec un objet JSON de la forme :\n"
        "{\n"
        '  "clips": [\n'
        "    {\n"
        '      "start": <sec>, "end": <sec>,\n'
        '      "title": "<titre court et accrocheur>",\n'
        '      "hook": "<phrase d\'accroche des 3 premières secondes>",\n'
        '      "virality_score": <0-100>,\n'
        '      "reasoning": "<pourquoi ce passage est fort>",\n'
        '      "description": "<légende prête à poster>",\n'
        '      "hashtags": ["#..."],\n'
        '      "keywords": ["<mots forts à surligner dans les sous-titres>"]\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Les 'start'/'end' doivent correspondre aux timecodes de la transcription. "
        "Rédige les textes dans la langue de la transcription."
    )


def _as_str_list(value) -> list[str]:
    """Normalise une valeur JSON en liste de chaînes non vides."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def _parse_response(
    raw: str, video_duration: float, min_dur: float, max_dur: float
) -> list[Highlight]:
    """Parse et valide la réponse JSON du LLM."""
    data = json.loads(raw)
    clips = data.get("clips", []) if isinstance(data, dict) else []

    highlights: list[Highlight] = []
    for c in clips:
        if not isinstance(c, dict):
            continue
        try:
            start = max(0.0, float(c["start"]))
            end = min(video_duration, float(c["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if end <= start:
            continue
        duration = end - start
        if duration < min_dur:
            continue
        if duration > max_dur:
            end = start + max_dur

        # Le score peut arriver sous "virality_score" ou "score", en 0-1 ou 0-100.
        raw_score = c.get("virality_score", c.get("score", 0.0))
        try:
            score = float(raw_score or 0.0)
        except (TypeError, ValueError):
            score = 0.0
        if score <= 1.0:  # normalisé 0-1 -> 0-100
            score *= 100.0
        score = max(0.0, min(100.0, score))

        highlights.append(
            Highlight(
                start=start,
                end=end,
                title=str(c.get("title", "Clip")).strip()[:120] or "Clip",
                score=score,
                hook=str(c.get("hook", "")).strip()[:200],
                description=str(c.get("description", "")).strip()[:500],
                hashtags=_as_str_list(c.get("hashtags"))[:10],
                keywords=[k.lower() for k in _as_str_list(c.get("keywords"))[:20]],
                reasoning=str(c.get("reasoning", "")).strip()[:300],
            )
        )
    return highlights


def _heuristic_fallback(
    segments: list[Segment], n_clips: int, min_dur: float, max_dur: float
) -> list[Highlight]:
    """Repli : fenêtres de parole les plus denses (mots/seconde)."""
    candidates: list[Highlight] = []
    for i, seg in enumerate(segments):
        start = seg.start
        end = seg.end
        j = i
        # Étendre la fenêtre jusqu'à atteindre la durée minimale.
        while end - start < min_dur and j + 1 < len(segments):
            j += 1
            end = segments[j].end
        if end - start < min_dur:
            continue
        if end - start > max_dur:
            end = start + max_dur
        words = sum(len(s.words) or len(s.text.split()) for s in segments[i : j + 1])
        density = words / max(end - start, 1e-3)
        # Convertir la densité en pseudo-score 0-100 (borne ~4 mots/s = 100).
        score = min(100.0, density / 4.0 * 100.0)
        candidates.append(
            Highlight(start=start, end=end, title=seg.text[:80] or "Clip", score=score)
        )

    candidates.sort(key=lambda h: h.score, reverse=True)

    # Éviter les chevauchements.
    selected: list[Highlight] = []
    for cand in candidates:
        if all(cand.end <= s.start or cand.start >= s.end for s in selected):
            selected.append(cand)
        if len(selected) >= n_clips:
            break
    return selected


def find_highlights(
    segments: list[Segment],
    video_duration: float,
    n_clips: int,
    min_dur: float,
    max_dur: float,
    model: str = OLLAMA_MODEL,
) -> list[Highlight]:
    """Sélectionne les meilleurs moments via Ollama, avec repli heuristique."""
    if not segments:
        return []

    try:
        import ollama

        response = ollama.chat(
            model=model,
            format="json",
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": _build_user_prompt(segments, n_clips, min_dur, max_dur),
                },
            ],
        )
        raw = response["message"]["content"]
        highlights = _parse_response(raw, video_duration, min_dur, max_dur)
    except Exception:
        highlights = []

    if not highlights:
        highlights = _heuristic_fallback(segments, n_clips, min_dur, max_dur)

    highlights.sort(key=lambda h: h.score, reverse=True)
    return highlights[:n_clips]
