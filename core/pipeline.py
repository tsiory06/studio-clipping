"""Orchestration du pipeline complet.

Enchaîne : téléchargement → transcription → (libération VRAM Whisper) →
détection LLM (score viral + métadonnées) → pour chaque moment : montage auto
(silences/tics) → auto-reframe → sous-titres animés → rendu FFmpeg.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from config import (
    BROLL_CUE_LEN,
    BROLL_DIR,
    BROLL_MAX_SEGMENTS,
    CLIPS_DIR,
    OLLAMA_MODEL,
    OUTPUT_HEIGHT,
    OUTPUT_WIDTH,
    SPLIT_MIN_DOUBLE_RATIO,
    TRANSCRIPTS_DIR,
    ensure_dirs,
)
from core.broll import fetch_all, plan_broll
from core.clipper import overlay_broll, render_clip
from core.downloader import download
from core.editor import compute_edit
from core.highlighter import Highlight, find_highlights
from core.reframe import analyze, decide_layout, single_track
from core.subtitles import DEFAULT_TEMPLATE, build_ass
from core.transcriber import Segment, Transcriber

# Callback de progression : (message, fraction 0..1).
ProgressCB = Callable[[str, float], None]


@dataclass
class ClipResult:
    path: Path
    title: str
    start: float
    end: float
    score: float
    hook: str = ""
    description: str = ""
    hashtags: list[str] = field(default_factory=list)
    reasoning: str = ""


@dataclass
class PipelineParams:
    n_clips: int
    min_duration: float
    max_duration: float
    model: str = OLLAMA_MODEL
    subtitles: bool = True
    template: str = DEFAULT_TEMPLATE
    auto_reframe: bool = True
    remove_silence: bool = True
    remove_fillers: bool = True
    split_screen: bool = True
    broll: bool = False


def _slug(text: str, maxlen: int = 40) -> str:
    slug = re.sub(r"[^\w\s-]", "", text).strip().lower()
    slug = re.sub(r"[\s_-]+", "-", slug)
    return slug[:maxlen] or "clip"


def _noop(_msg: str, _frac: float) -> None:
    pass


def run(
    url: str,
    params: PipelineParams,
    progress_cb: ProgressCB | None = None,
) -> list[ClipResult]:
    """Exécute le pipeline complet et retourne la liste des clips produits."""
    progress = progress_cb or _noop
    ensure_dirs()

    # 1. Téléchargement
    progress("Téléchargement de la vidéo…", 0.05)
    dl = download(url)

    # 2. Transcription (GPU)
    progress("Transcription (Whisper)…", 0.20)
    transcriber = Transcriber()
    segments: list[Segment] = transcriber.transcribe(dl.path)
    _save_transcript(dl.video_id, segments)

    # 3. Libération VRAM avant Ollama (contrainte 8 Go)
    progress("Libération de la mémoire GPU…", 0.40)
    transcriber.unload()

    all_words = [w for seg in segments for w in seg.words]

    # 4. Détection des meilleurs moments (LLM local)
    progress("Analyse des meilleurs moments (Ollama)…", 0.50)
    highlights: list[Highlight] = find_highlights(
        segments,
        video_duration=dl.duration or (segments[-1].end if segments else 0.0),
        n_clips=params.n_clips,
        min_dur=params.min_duration,
        max_dur=params.max_duration,
        model=params.model,
    )

    # 5. Montage + reframe + sous-titres + rendu, clip par clip
    results: list[ClipResult] = []
    total = max(len(highlights), 1)
    for i, hl in enumerate(highlights):
        progress(
            f"Génération du clip {i + 1}/{len(highlights)}…",
            0.55 + 0.45 * (i / total),
        )

        # 5a. Montage : intervalles à garder + mots remappés (timeline compressée)
        plan = compute_edit(
            all_words,
            clip_start=hl.start,
            clip_end=hl.end,
            remove_silence=params.remove_silence,
            remove_fillers=params.remove_fillers,
        )
        if not plan.kept:
            continue

        base = CLIPS_DIR / f"{dl.video_id}_{i + 1:02d}_{_slug(hl.title)}"
        out_path = base.with_suffix(".mp4")

        # 5b. Analyse des visages : layout (split-screen) + trajectoire (suivi mono)
        reframe_centers = None
        split_centers = None
        if params.auto_reframe or params.split_screen:
            face = analyze(str(dl.path), plan.kept)
            if face is not None:
                layout, centers = ("single", None)
                if params.split_screen:
                    layout, centers = decide_layout(face, SPLIT_MIN_DOUBLE_RATIO)
                if layout == "double":
                    split_centers = centers
                elif params.auto_reframe:
                    reframe_centers = single_track(face)

        # 5c. Sous-titres animés (mots déjà sur la timeline compressée → 0..durée)
        ass_path = None
        if params.subtitles and plan.words:
            ass_path = build_ass(
                plan.words,
                clip_start=0.0,
                clip_end=plan.duration,
                out_path=base.with_suffix(".ass"),
                width=OUTPUT_WIDTH,
                height=OUTPUT_HEIGHT,
                template=params.template,
                keywords=hl.keywords,
            )

        # 5d. Rendu principal
        render_clip(
            dl.path,
            plan.kept,
            out_path,
            ass_path=ass_path,
            reframe_centers=reframe_centers,
            split_centers=split_centers,
        )

        # 5e. B-roll optionnel (2e passe, nécessite PEXELS_API_KEY + réseau)
        if params.broll and hl.keywords:
            cues = plan_broll(
                plan.words, hl.keywords, plan.duration,
                cue_len=BROLL_CUE_LEN, max_segments=BROLL_MAX_SEGMENTS,
            )
            cues = fetch_all(cues, BROLL_DIR)
            if cues:
                broll_out = base.with_name(base.name + "_broll").with_suffix(".mp4")
                overlay_broll(out_path, [c.__dict__ for c in cues], broll_out)
                out_path = broll_out

        results.append(
            ClipResult(
                path=out_path,
                title=hl.title,
                start=hl.start,
                end=hl.end,
                score=hl.score,
                hook=hl.hook,
                description=hl.description,
                hashtags=hl.hashtags,
                reasoning=hl.reasoning,
            )
        )

    progress("Terminé.", 1.0)
    return results


def _save_transcript(video_id: str, segments: list[Segment]) -> None:
    import json

    data = [
        {
            "start": s.start,
            "end": s.end,
            "text": s.text,
            "words": [{"word": w.word, "start": w.start, "end": w.end} for w in s.words],
        }
        for s in segments
    ]
    path = TRANSCRIPTS_DIR / f"{video_id}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
