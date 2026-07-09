"""Transcription locale via faster-whisper (GPU CUDA).

Produit une liste de segments normalisés avec les timings mot-à-mot, requis
pour les sous-titres karaoké. Gère aussi la libération de la VRAM (`unload`)
pour laisser la place à Ollama sur les 8 Go de la RTX 3070.
"""

from __future__ import annotations

import gc
from dataclasses import dataclass, field
from pathlib import Path

from config import WHISPER_COMPUTE_TYPE, WHISPER_DEVICE, WHISPER_MODEL


@dataclass
class Word:
    word: str
    start: float
    end: float


@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list[Word] = field(default_factory=list)


class Transcriber:
    """Encapsule le modèle Whisper pour permettre un `unload` explicite."""

    def __init__(
        self,
        model_name: str = WHISPER_MODEL,
        device: str = WHISPER_DEVICE,
        compute_type: str = WHISPER_COMPUTE_TYPE,
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type
        self._model = None  # chargement paresseux

    def _load(self):
        if self._model is None:
            # Import local : évite de charger CUDA tant qu'on ne transcrit pas.
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_name,
                device=self.device,
                compute_type=self.compute_type,
            )
        return self._model

    def transcribe(self, video_path: str | Path, language: str | None = None) -> list[Segment]:
        """Transcrit l'audio de la vidéo avec timings mot-à-mot."""
        model = self._load()
        raw_segments, _info = model.transcribe(
            str(video_path),
            word_timestamps=True,
            language=language,
            vad_filter=True,  # coupe les longs silences → timings plus propres
        )

        segments: list[Segment] = []
        for seg in raw_segments:  # générateur : itérer déclenche le calcul
            words = [
                Word(word=w.word, start=float(w.start), end=float(w.end))
                for w in (seg.words or [])
                if w.start is not None and w.end is not None
            ]
            segments.append(
                Segment(
                    start=float(seg.start),
                    end=float(seg.end),
                    text=seg.text.strip(),
                    words=words,
                )
            )
        return segments

    def unload(self) -> None:
        """Libère le modèle et vide le cache CUDA (avant d'appeler Ollama)."""
        self._model = None
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass
