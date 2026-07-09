"""Téléchargement de vidéos YouTube via yt-dlp.

Expose `download(url)` qui récupère la vidéo en mp4 (H.264/AAC pour rester
compatible FFmpeg) et retourne son chemin ainsi que ses métadonnées.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from config import DOWNLOADS_DIR, MAX_DOWNLOAD_HEIGHT, ensure_dirs


class DownloadFailed(Exception):
    """Levée quand la vidéo ne peut pas être téléchargée."""


@dataclass
class DownloadResult:
    path: Path
    title: str
    duration: float  # secondes
    video_id: str


def download(url: str) -> DownloadResult:
    """Télécharge une vidéo YouTube et retourne son chemin + métadonnées.

    Args:
        url: lien de la vidéo YouTube.

    Raises:
        DownloadFailed: vidéo privée, indisponible, restreinte, etc.
    """
    ensure_dirs()

    outtmpl = str(DOWNLOADS_DIR / "%(id)s.%(ext)s")
    ydl_opts = {
        # Préférer un flux mp4 (h264 + aac) fusionné, plafonné en hauteur.
        "format": (
            f"bestvideo[height<={MAX_DOWNLOAD_HEIGHT}][ext=mp4]"
            f"+bestaudio[ext=m4a]/best[height<={MAX_DOWNLOAD_HEIGHT}][ext=mp4]/best"
        ),
        "merge_output_format": "mp4",
        "outtmpl": outtmpl,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }

    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except DownloadError as exc:  # message yt-dlp lisible
        raise DownloadFailed(f"Téléchargement impossible : {exc}") from exc

    # Chemin réel du fichier produit (après fusion/remux).
    filepath = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
    if not filepath.exists():
        # Fallback : chercher par id si l'extension diffère.
        candidates = list(DOWNLOADS_DIR.glob(f"{info['id']}.*"))
        if not candidates:
            raise DownloadFailed("Fichier téléchargé introuvable après l'opération.")
        filepath = candidates[0]

    return DownloadResult(
        path=filepath,
        title=info.get("title", info["id"]),
        duration=float(info.get("duration") or 0.0),
        video_id=info["id"],
    )
