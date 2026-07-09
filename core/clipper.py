"""Rendu FFmpeg des clips verticaux 9:16.

Passe principale (`render_clip`), en un seul encodage :
- concaténation des intervalles conservés (montage / suppression de silences) ;
- layout : recadrage centré, suivi du locuteur (`sendcmd`) ou split-screen bi-locuteur ;
- incrustation des sous-titres ASS.

Passe optionnelle (`overlay_broll`) : incruste des plans de coupe (B-roll) sur
des fenêtres temporelles précises, en conservant l'audio d'origine.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from config import OUTPUT_HEIGHT, OUTPUT_WIDTH

_TARGET_RATIO = OUTPUT_WIDTH / OUTPUT_HEIGHT  # 9/16
_CELL_H = OUTPUT_HEIGHT // 2                  # hauteur d'une cellule split-screen


class ClipError(Exception):
    """Levée quand FFmpeg échoue à produire le clip."""


def _escape_filter_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:")


def _even(value: float) -> int:
    v = int(round(value))
    return v - (v % 2)


def probe_dimensions(video_path: str | Path) -> tuple[int, int]:
    """Retourne (largeur, hauteur) de la vidéo via ffprobe."""
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "json", str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ClipError(f"ffprobe a échoué : {proc.stderr[-500:]}")
    stream = json.loads(proc.stdout)["streams"][0]
    return int(stream["width"]), int(stream["height"])


def _crop_geometry(src_w: int, src_h: int) -> tuple[int, int, bool]:
    """Géométrie du crop 9:16 (crop_w, crop_h, pan_horizontal possible)."""
    if src_w / src_h > _TARGET_RATIO:
        crop_h = src_h
        crop_w = _even(src_h * _TARGET_RATIO)
        return min(crop_w, src_w), crop_h, True
    crop_w = src_w
    crop_h = _even(src_w / _TARGET_RATIO)
    return crop_w, min(crop_h, src_h), False


def _cell_geometry(src_w: int, src_h: int) -> tuple[int, int]:
    """Géométrie d'une cellule split-screen (aspect 1080x960)."""
    ratio = OUTPUT_WIDTH / _CELL_H
    crop_h = src_h
    crop_w = _even(src_h * ratio)
    if crop_w > src_w:
        crop_w = src_w
        crop_h = _even(src_w / ratio)
    return crop_w, crop_h


def _pos(center_frac: float, src_dim: int, crop_dim: int) -> int:
    """Coin supérieur/gauche du crop centré sur `center_frac`, borné."""
    x = center_frac * src_dim - crop_dim / 2.0
    return _even(max(0, min(src_dim - crop_dim, x)))


def _write_sendcmd(centers, src_w: int, crop_w: int, path: Path) -> Path:
    max_x = max(0, src_w - crop_w)
    lines = []
    for t, frac in centers:
        x = max(0, min(max_x, int(round(frac * src_w - crop_w / 2.0))))
        lines.append(f"{max(0.0, t):.3f} crop@rf x {x};")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _build_concat(kept: list[tuple[float, float]]) -> tuple[str, int]:
    parts, labels = [], []
    for i, (s, e) in enumerate(kept):
        parts.append(
            f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{i}];"
            f"[0:a]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{i}];"
        )
        labels.append(f"[v{i}][a{i}]")
    n = len(kept)
    return "".join(parts) + f"{''.join(labels)}concat=n={n}:v=1:a=1[cv][ca];", n


def render_clip(
    video_path: str | Path,
    kept: list[tuple[float, float]],
    out_path: str | Path,
    ass_path: str | Path | None = None,
    reframe_centers: list[tuple[float, float]] | None = None,
    split_centers: tuple[tuple, tuple] | None = None,
) -> Path:
    """Rend un clip vertical à partir des intervalles conservés.

    Args:
        split_centers: si fourni ((cx,cy,..) gauche, (cx,cy,..) droite), rend en
            split-screen (deux locuteurs empilés) et ignore `reframe_centers`.
        reframe_centers: trajectoire (t, x_frac) pour le suivi du locuteur mono.
    """
    video_path = Path(video_path)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if not kept:
        raise ClipError("Aucun intervalle à rendre.")
    for s, e in kept:
        if e <= s:
            raise ClipError(f"Intervalle invalide : ({s}, {e})")

    src_w, src_h = probe_dimensions(video_path)
    concat, _n = _build_concat(kept)

    sendcmd_file: Path | None = None

    if split_centers is not None:
        # --- Layout split-screen bi-locuteur ---
        cw, ch = _cell_geometry(src_w, src_h)
        (lcx, lcy, *_), (rcx, rcy, *_) = split_centers
        x0, y0 = _pos(lcx, src_w, cw), _pos(lcy, src_h, ch)
        x1, y1 = _pos(rcx, src_w, cw), _pos(rcy, src_h, ch)
        video_branch = (
            "[cv]split=2[c0][c1];"
            f"[c0]crop={cw}:{ch}:{x0}:{y0},scale={OUTPUT_WIDTH}:{_CELL_H},setsar=1[top];"
            f"[c1]crop={cw}:{ch}:{x1}:{y1},scale={OUTPUT_WIDTH}:{_CELL_H},setsar=1[bot];"
            "[top][bot]vstack=inputs=2[vbase];"
        )
    else:
        # --- Layout mono : crop centré, éventuellement suivi du locuteur ---
        crop_w, crop_h, pan = _crop_geometry(src_w, src_h)
        base_x, base_y = _even((src_w - crop_w) / 2), _even((src_h - crop_h) / 2)
        chain = ["[cv]"]
        if reframe_centers and pan:
            sendcmd_file = out_path.with_suffix(".cmds.txt")
            _write_sendcmd(reframe_centers, src_w, crop_w, sendcmd_file)
            chain.append(f"sendcmd=f={_escape_filter_path(sendcmd_file)}")
        chain.append(f"crop@rf=w={crop_w}:h={crop_h}:x={base_x}:y={base_y}")
        chain.append(f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}")
        chain.append("setsar=1")
        video_branch = ",".join(chain) + "[vbase];"

    # --- Sous-titres (ou passthrough) vers [vout] ---
    if ass_path is not None:
        final = f"[vbase]ass={_escape_filter_path(Path(ass_path))}[vout]"
    else:
        final = "[vbase]null[vout]"

    filter_complex = concat + video_branch + final

    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[ca]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not out_path.exists():
        raise ClipError(f"FFmpeg a échoué (code {proc.returncode}).\n{proc.stderr[-2000:]}")

    if sendcmd_file is not None:
        sendcmd_file.unlink(missing_ok=True)
    return out_path


def _build_broll_filter(cues: list[dict]) -> str:
    """Construit le filtre d'overlay B-roll (plein cadre) sur des fenêtres.

    Chaque `cue` : {"start": s, "end": e, "path": ...}. Les inputs FFmpeg sont
    [0]=vidéo de base, [i+1]=B-roll n°i. Retourne la chaîne filter_complex ; le
    label vidéo final est [vout].
    """
    segments = []
    for i, cue in enumerate(cues):
        start = float(cue["start"])
        segments.append(
            f"[{i + 1}:v]scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:"
            f"force_original_aspect_ratio=increase,"
            f"crop={OUTPUT_WIDTH}:{OUTPUT_HEIGHT},setsar=1,"
            f"setpts=PTS-STARTPTS+{start:.3f}/TB[b{i}];"
        )
    prev = "[0:v]"
    for i, cue in enumerate(cues):
        start, end = float(cue["start"]), float(cue["end"])
        label = "[vout]" if i == len(cues) - 1 else f"[o{i}]"
        # Les virgules de l'expression enable sont échappées dans le filtergraph.
        segments.append(
            f"{prev}[b{i}]overlay=enable='between(t\\,{start:.3f}\\,{end:.3f})'"
            f":x=0:y=0{label};"
        )
        prev = f"[o{i}]"
    return "".join(segments).rstrip(";")


def overlay_broll(base_clip: str | Path, cues: list[dict], out_path: str | Path) -> Path:
    """Incruste des B-rolls sur le clip de base (audio d'origine conservé)."""
    base_clip = Path(base_clip)
    out_path = Path(out_path)
    if not cues:
        return base_clip

    inputs = ["-i", str(base_clip)]
    for cue in cues:
        inputs += ["-i", str(cue["path"])]

    filter_complex = _build_broll_filter(cues)
    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "0:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not out_path.exists():
        raise ClipError(f"FFmpeg (B-roll) a échoué (code {proc.returncode}).\n{proc.stderr[-2000:]}")
    return out_path


def cut_clip(
    video_path: str | Path,
    start: float,
    end: float,
    out_path: str | Path,
    ass_path: str | Path | None = None,
) -> Path:
    """Découpe simple d'un seul intervalle, recadrage centré (compat/simple)."""
    return render_clip(video_path, [(start, end)], out_path, ass_path=ass_path)
