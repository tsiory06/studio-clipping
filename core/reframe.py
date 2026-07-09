"""Analyse des visages : suivi du locuteur et détection multi-locuteurs.

Échantillonne des frames de la vidéo une seule fois (MediaPipe), puis en déduit :
- `single_track` : trajectoire lissée du centre horizontal (recadrage mono) ;
- `decide_layout` : mono vs bi-locuteur (pour le split-screen) et les positions.
En l'absence de MediaPipe/OpenCV ou de visage, l'analyse renvoie None →
recadrage centré classique.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core.editor import _remap_time

# Boîte visage en fractions de l'image : centre x, centre y, largeur, hauteur.
Box = tuple[float, float, float, float]


@dataclass
class FaceAnalysis:
    comp_times: list[float]           # temps sur la timeline compressée
    faces: list[list[Box]] = field(default_factory=list)  # par échantillon, tri taille desc


def _detect_faces_opencv(video_path: str, sample_times: list[float]) -> list[list[Box]]:
    """Détecte les visages (boîtes en fractions) aux temps donnés.

    Lève ImportError/RuntimeError si les dépendances/fichier manquent.
    """
    import cv2  # type: ignore
    import mediapipe as mp  # type: ignore

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Impossible d'ouvrir la vidéo : {video_path}")

    detector = mp.solutions.face_detection.FaceDetection(
        model_selection=1, min_detection_confidence=0.5
    )
    per_sample: list[list[Box]] = []
    try:
        for t in sample_times:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                per_sample.append([])
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            result = detector.process(rgb)
            boxes: list[Box] = []
            for det in result.detections or []:
                b = det.location_data.relative_bounding_box
                cx = max(0.0, min(1.0, b.xmin + b.width / 2.0))
                cy = max(0.0, min(1.0, b.ymin + b.height / 2.0))
                boxes.append((cx, cy, b.width, b.height))
            boxes.sort(key=lambda bx: bx[2] * bx[3], reverse=True)  # plus grand d'abord
            per_sample.append(boxes)
    finally:
        cap.release()
        detector.close()
    return per_sample


def analyze(
    video_path: str,
    kept: list[tuple[float, float]],
    sample_interval: float = 0.3,
) -> FaceAnalysis | None:
    """Analyse les visages sur les intervalles conservés (timeline compressée)."""
    if not kept:
        return None

    sample_times: list[float] = []
    comp_times: list[float] = []
    for start, end in kept:
        t = start
        while t < end:
            ct = _remap_time(t, kept)
            if ct is not None:
                sample_times.append(t)
                comp_times.append(ct)
            t += sample_interval
    if not sample_times:
        return None

    try:
        faces = _detect_faces_opencv(video_path, sample_times)
    except Exception:
        return None

    if all(len(f) == 0 for f in faces):
        return None
    return FaceAnalysis(comp_times=comp_times, faces=faces)


def _smooth(values: list[float], window: int = 5) -> list[float]:
    if not values:
        return values
    half = window // 2
    out: list[float] = []
    for i in range(len(values)):
        lo = max(0, i - half)
        hi = min(len(values), i + half + 1)
        out.append(sum(values[lo:hi]) / (hi - lo))
    return out


def single_track(analysis: FaceAnalysis) -> list[tuple[float, float]]:
    """Trajectoire (t_compressé, x_fraction) du visage principal, lissée."""
    xs: list[float] = []
    last = 0.5
    for boxes in analysis.faces:
        if boxes:
            last = boxes[0][0]  # centre x du plus grand visage
        xs.append(last)
    return list(zip(analysis.comp_times, _smooth(xs)))


def decide_layout(
    analysis: FaceAnalysis,
    min_double_ratio: float = 0.4,
) -> tuple[str, tuple[Box, Box] | None]:
    """Décide mono vs bi-locuteur.

    Retourne ("single", None) ou ("double", (box_gauche, box_droite)) où les
    boîtes sont des positions moyennes (fractions).
    """
    samples_with_two = [f for f in analysis.faces if len(f) >= 2]
    ratio = len(samples_with_two) / max(len(analysis.faces), 1)
    if ratio < min_double_ratio:
        return ("single", None)

    left_acc: list[Box] = []
    right_acc: list[Box] = []
    for boxes in samples_with_two:
        two = sorted(boxes[:2], key=lambda b: b[0])  # tri par x
        left_acc.append(two[0])
        right_acc.append(two[1])

    def _mean(acc: list[Box]) -> Box:
        n = len(acc)
        return (
            sum(b[0] for b in acc) / n,
            sum(b[1] for b in acc) / n,
            sum(b[2] for b in acc) / n,
            sum(b[3] for b in acc) / n,
        )

    return ("double", (_mean(left_acc), _mean(right_acc)))
