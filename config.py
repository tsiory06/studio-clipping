"""Constantes de configuration du projet.

Centralise les chemins, les modèles et les dimensions vidéo pour que tous les
modules du pipeline partagent les mêmes réglages.
"""

from __future__ import annotations

from pathlib import Path

# ---------------------------------------------------------------------------
# Dossiers de travail
# ---------------------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent
WORK_DIR = ROOT_DIR / "work"
DOWNLOADS_DIR = WORK_DIR / "downloads"
TRANSCRIPTS_DIR = WORK_DIR / "transcripts"
CLIPS_DIR = WORK_DIR / "clips"
BROLL_DIR = WORK_DIR / "broll"


def ensure_dirs() -> None:
    """Crée les dossiers de travail s'ils n'existent pas encore."""
    for directory in (DOWNLOADS_DIR, TRANSCRIPTS_DIR, CLIPS_DIR, BROLL_DIR):
        directory.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Transcription (faster-whisper)
# ---------------------------------------------------------------------------
WHISPER_MODEL = "large-v3"
WHISPER_DEVICE = "cuda"          # "cuda" (RTX 3070) ou "cpu"
WHISPER_COMPUTE_TYPE = "float16"  # "float16" sur GPU, "int8" sur CPU

# ---------------------------------------------------------------------------
# Détection des meilleurs moments (Ollama)
# ---------------------------------------------------------------------------
OLLAMA_MODEL = "llama3.1:8b"     # doit être préalablement `ollama pull`
OLLAMA_MODELS_CHOICES = ["llama3.1:8b", "mistral:7b"]

# ---------------------------------------------------------------------------
# Format vidéo de sortie (vertical 9:16 pour TikTok)
# ---------------------------------------------------------------------------
OUTPUT_WIDTH = 1080
OUTPUT_HEIGHT = 1920

# Durée cible des clips (secondes)
DEFAULT_MIN_DURATION = 20
DEFAULT_MAX_DURATION = 60
DEFAULT_N_CLIPS = 3

# Résolution max au téléchargement (limite le poids)
MAX_DOWNLOAD_HEIGHT = 1080

# ---------------------------------------------------------------------------
# Options avancées
# ---------------------------------------------------------------------------
# Split-screen : proportion d'échantillons avec 2 visages pour basculer en bi-locuteur.
SPLIT_MIN_DOUBLE_RATIO = 0.4

# B-roll (nécessite la variable d'environnement PEXELS_API_KEY et un accès réseau).
BROLL_MAX_SEGMENTS = 3
BROLL_CUE_LEN = 3.0
