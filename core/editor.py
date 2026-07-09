"""Montage automatique : suppression des silences et des tics de langage.

À partir des timings mot-à-mot, calcule les intervalles à conserver dans un
clip (en supprimant les longs blancs et les mots de remplissage), puis
« remappe » les mots sur la nouvelle timeline compressée (démarrant à 0). Cela
permet de densifier les clips à la manière d'Opus Clip.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from core.transcriber import Word

# Tics de langage courants (FR + EN), comparés sur le mot nettoyé en minuscules.
DEFAULT_FILLERS = {
    "euh", "euhh", "heu", "hum", "hmm", "ben", "bah", "genre", "voilà",
    "um", "uh", "uhh", "erm", "ah", "like", "you know",
}


@dataclass
class EditPlan:
    kept: list[tuple[float, float]]   # intervalles à garder (temps ABSOLU source)
    words: list[Word]                 # mots remappés (timeline compressée, dès 0)
    duration: float                   # durée finale du clip après montage


def _clean(word: str) -> str:
    return re.sub(r"[^\w'’]", "", word.strip().lower())


def _merge_intervals(
    intervals: list[tuple[float, float]], gap: float
) -> list[tuple[float, float]]:
    """Fusionne les intervalles se chevauchant ou séparés de < gap."""
    if not intervals:
        return []
    intervals = sorted(intervals)
    merged = [list(intervals[0])]
    for start, end in intervals[1:]:
        if start - merged[-1][1] <= gap:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(s, e) for s, e in merged]


def _remap_time(t: float, kept: list[tuple[float, float]]) -> float | None:
    """Convertit un temps absolu en temps sur la timeline compressée.

    Retourne None si `t` tombe dans un segment supprimé.
    """
    offset = 0.0
    for start, end in kept:
        if t < start:
            return None
        if t <= end:
            return offset + (t - start)
        offset += end - start
    return None


def compute_edit(
    words: list[Word],
    clip_start: float,
    clip_end: float,
    remove_silence: bool = True,
    remove_fillers: bool = True,
    max_gap: float = 0.5,
    pad: float = 0.10,
    fillers: set[str] | None = None,
) -> EditPlan:
    """Calcule le plan de montage d'un clip.

    Args:
        words: mots (timings absolus) de toute la vidéo.
        clip_start, clip_end: bornes brutes du clip.
        remove_silence: couper les blancs plus longs que `max_gap`.
        remove_fillers: supprimer les tics de langage.
        max_gap: silence max toléré entre deux mots conservés (s).
        pad: marge ajoutée autour de chaque mot conservé (s).
        fillers: ensemble de tics (défaut: DEFAULT_FILLERS).
    """
    fillers = DEFAULT_FILLERS if fillers is None else fillers

    # Mots du clip.
    clip_words = [w for w in words if w.end > clip_start and w.start < clip_end]

    # Sans montage : on garde tout le segment tel quel.
    if not clip_words or (not remove_silence and not remove_fillers):
        kept = [(clip_start, clip_end)]
        remapped = [
            Word(w.word, max(0.0, w.start - clip_start), max(0.0, w.end - clip_start))
            for w in clip_words
        ]
        return EditPlan(kept=kept, words=remapped, duration=clip_end - clip_start)

    # 1. Retirer les tics de langage éventuels.
    if remove_fillers:
        kept_words = [w for w in clip_words if _clean(w.word) not in fillers]
    else:
        kept_words = list(clip_words)
    if not kept_words:
        kept_words = clip_words  # sécurité : ne pas produire un clip vide

    # 2. Construire les intervalles autour des mots conservés (+ marge).
    intervals = [
        (
            max(clip_start, w.start - pad),
            min(clip_end, w.end + pad),
        )
        for w in kept_words
    ]

    # 3. Fusionner : les blancs > max_gap créent une coupure ; les autres soudent.
    merge_gap = max_gap if remove_silence else float("inf")
    kept = _merge_intervals(intervals, gap=merge_gap)

    # 4. Remapper les mots sur la timeline compressée.
    remapped: list[Word] = []
    for w in kept_words:
        ns = _remap_time(w.start, kept)
        ne = _remap_time(w.end, kept)
        if ns is None or ne is None or ne <= ns:
            continue
        remapped.append(Word(w.word, ns, ne))

    duration = sum(e - s for s, e in kept)
    return EditPlan(kept=kept, words=remapped, duration=duration)
