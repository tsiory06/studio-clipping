"""Sous-titres animés mot-à-mot (style TikTok / Opus / Hormozi) en ASS.

Pour chaque ligne (groupe de mots), on émet un événement Dialogue par mot,
affichant la ligne entière avec :
- le mot courant surligné et animé (effet « pop » via \\t) ;
- les mots-clés forts colorés même quand ils ne sont pas actifs.
Plusieurs templates visuels sont disponibles.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from core.transcriber import Word


@dataclass
class Template:
    fontname: str
    fontsize: int
    primary: str      # couleur texte normal   (&H00BBGGRR)
    active: str       # couleur mot actif
    keyword: str      # couleur mots-clés
    outline_colour: str
    outline: int      # épaisseur du contour
    shadow: int
    marginv: int      # marge basse
    bold: int         # -1 = gras
    uppercase: bool


TEMPLATES: dict[str, Template] = {
    "hormozi": Template(
        fontname="Arial Black", fontsize=96,
        primary="&H00FFFFFF", active="&H0000F0FF", keyword="&H0000FF00",
        outline_colour="&H00000000", outline=6, shadow=2,
        marginv=340, bold=-1, uppercase=True,
    ),
    "minimal": Template(
        fontname="Arial", fontsize=82,
        primary="&H00FFFFFF", active="&H00E6E6E6", keyword="&H0000F0FF",
        outline_colour="&H00000000", outline=3, shadow=0,
        marginv=300, bold=-1, uppercase=False,
    ),
    "neon": Template(
        fontname="Arial Black", fontsize=92,
        primary="&H00FFFFFF", active="&H00FF00FF", keyword="&H00FFFF00",
        outline_colour="&H00202020", outline=5, shadow=1,
        marginv=340, bold=-1, uppercase=True,
    ),
}
DEFAULT_TEMPLATE = "hormozi"

_ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Base,{fontname},{fontsize},{primary},&H000000FF,{outline_colour},&H64000000,{bold},0,0,0,100,100,0,0,1,{outline},{shadow},2,60,60,{marginv},1

[Events]
Format: Layer, Start, End, Style, MarginL, MarginR, Effect, Text
"""


def _fmt_time(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hours}:{minutes:02d}:{secs:05.2f}"


def _clean(word: str, uppercase: bool) -> str:
    text = word.strip().replace("{", "(").replace("}", ")")
    return text.upper() if uppercase else text


def _norm(word: str) -> str:
    return re.sub(r"[^\w'’]", "", word.strip().lower())


def _group_lines(words: list[Word], words_per_line: int) -> list[list[Word]]:
    return [words[i : i + words_per_line] for i in range(0, len(words), words_per_line)]


def _render_token(text: str, role: str, tpl: Template) -> str:
    """Rend un mot avec ses tags ASS selon son rôle (active/keyword/normal)."""
    if role == "active":
        # Pop : grossit puis revient à 100 % (\t), couleur d'accent.
        return (
            f"{{\\c{tpl.active}\\fscx125\\fscy125"
            f"\\t(0,150,\\fscx100\\fscy100)}}{text}{{\\r}}"
        )
    if role == "keyword":
        return f"{{\\c{tpl.keyword}}}{text}{{\\r}}"
    return text


def build_ass(
    words: list[Word],
    clip_start: float,
    clip_end: float,
    out_path: str | Path,
    width: int,
    height: int,
    words_per_line: int = 4,
    template: str = DEFAULT_TEMPLATE,
    keywords: list[str] | None = None,
) -> Path:
    """Génère un fichier .ass animé mot-à-mot pour un clip.

    Args:
        words: mots recouvrant le clip (timings absolus sur la timeline du clip).
        clip_start, clip_end: bornes du clip (secondes). Passer 0/durée si les
            mots sont déjà sur une timeline compressée démarrant à 0.
        keywords: mots forts à mettre en couleur (issus du LLM).
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tpl = TEMPLATES.get(template, TEMPLATES[DEFAULT_TEMPLATE])
    key_set = {k.lower() for k in (keywords or [])}

    clip_words = [
        Word(
            word=w.word,
            start=max(0.0, w.start - clip_start),
            end=max(0.0, w.end - clip_start),
        )
        for w in words
        if w.end > clip_start and w.start < clip_end and _clean(w.word, False)
    ]

    lines_out: list[str] = []
    for line in _group_lines(clip_words, words_per_line):
        if not line:
            continue
        for idx, active in enumerate(line):
            start_t = active.start
            end_t = line[idx + 1].start if idx + 1 < len(line) else active.end
            if end_t <= start_t:
                end_t = start_t + 0.3

            parts = []
            for j, w in enumerate(line):
                text = _clean(w.word, tpl.uppercase)
                if j == idx:
                    role = "active"
                elif _norm(w.word) in key_set:
                    role = "keyword"
                else:
                    role = "normal"
                parts.append(_render_token(text, role, tpl))
            rendered = " ".join(parts)

            lines_out.append(
                f"Dialogue: 0,{_fmt_time(start_t)},{_fmt_time(end_t)},Base,,0,0,,,{rendered}"
            )

    header = _ASS_HEADER.format(
        width=width, height=height,
        fontname=tpl.fontname, fontsize=tpl.fontsize,
        primary=tpl.primary, outline_colour=tpl.outline_colour,
        bold=tpl.bold, outline=tpl.outline, shadow=tpl.shadow, marginv=tpl.marginv,
    )
    out_path.write_text(header + "\n".join(lines_out) + "\n", encoding="utf-8")
    return out_path
