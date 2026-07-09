"""Interface Streamlit : lien YouTube → clips verticaux TikTok.

Lancer avec :  streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

from config import (
    DEFAULT_MAX_DURATION,
    DEFAULT_MIN_DURATION,
    DEFAULT_N_CLIPS,
    OLLAMA_MODELS_CHOICES,
)
from core.pipeline import PipelineParams, run
from core.subtitles import TEMPLATES

st.set_page_config(page_title="YouTube → Clips TikTok", page_icon="🎬", layout="centered")

st.title("🎬 YouTube → Clips TikTok")
st.caption(
    "Génère des clips verticaux 9:16 sous-titrés, recadrés sur le locuteur et "
    "montés automatiquement, à partir d'un lien YouTube. 100 % local et gratuit."
)

# --- Réglages ---------------------------------------------------------------
url = st.text_input("Lien YouTube", placeholder="https://www.youtube.com/watch?v=…")

with st.expander("Réglages", expanded=True):
    col1, col2 = st.columns(2)
    with col1:
        n_clips = st.number_input(
            "Nombre de clips", min_value=1, max_value=10, value=DEFAULT_N_CLIPS
        )
        min_dur = st.number_input(
            "Durée min (s)", min_value=5, max_value=180, value=DEFAULT_MIN_DURATION
        )
        model = st.selectbox("Modèle Ollama", OLLAMA_MODELS_CHOICES)
    with col2:
        max_dur = st.number_input(
            "Durée max (s)", min_value=10, max_value=180, value=DEFAULT_MAX_DURATION
        )
        template = st.selectbox("Style de sous-titres", list(TEMPLATES.keys()))

    st.markdown("**Options de montage**")
    c1, c2, c3 = st.columns(3)
    subtitles = c1.checkbox("Sous-titres", value=True)
    auto_reframe = c2.checkbox("Suivi locuteur", value=True)
    split_screen = c3.checkbox("Split-screen 2 pers.", value=True)
    c4, c5, c6 = st.columns(3)
    remove_silence = c4.checkbox("Couper silences", value=True)
    remove_fillers = c5.checkbox("Couper tics", value=True)
    broll = c6.checkbox("B-roll auto", value=False, help="Nécessite PEXELS_API_KEY + réseau")

# --- Lancement --------------------------------------------------------------
if st.button("🚀 Générer les clips", type="primary", disabled=not url):
    if min_dur >= max_dur:
        st.error("La durée minimale doit être inférieure à la durée maximale.")
        st.stop()

    params = PipelineParams(
        n_clips=int(n_clips),
        min_duration=float(min_dur),
        max_duration=float(max_dur),
        model=model,
        subtitles=subtitles,
        template=template,
        auto_reframe=auto_reframe,
        remove_silence=remove_silence,
        remove_fillers=remove_fillers,
        split_screen=split_screen,
        broll=broll,
    )

    progress_bar = st.progress(0.0)
    status = st.empty()

    def _cb(message: str, frac: float) -> None:
        status.write(message)
        progress_bar.progress(min(max(frac, 0.0), 1.0))

    try:
        with st.spinner("Traitement en cours…"):
            results = run(url, params, progress_cb=_cb)
    except Exception as exc:  # remonter proprement l'erreur à l'utilisateur
        st.error(f"Échec du traitement : {exc}")
        st.stop()

    if not results:
        st.warning("Aucun moment fort détecté. Essaie une autre vidéo ou d'autres réglages.")
        st.stop()

    st.success(f"{len(results)} clip(s) généré(s), triés par score de viralité !")
    for i, clip in enumerate(results, 1):
        st.subheader(f"Clip {i} — {clip.title}")
        st.progress(min(clip.score / 100.0, 1.0), text=f"🔥 Score viral : {clip.score:.0f}/100")
        if clip.hook:
            st.markdown(f"**Accroche :** {clip.hook}")
        if clip.reasoning:
            st.caption(f"💡 {clip.reasoning}")
        st.video(str(clip.path))

        if clip.description or clip.hashtags:
            caption = clip.description
            if clip.hashtags:
                caption = f"{caption}\n\n{' '.join(clip.hashtags)}".strip()
            st.text_area(
                "Légende à copier (TikTok)", value=caption, height=100, key=f"cap_{i}"
            )

        with open(clip.path, "rb") as fh:
            st.download_button(
                "⬇️ Télécharger la vidéo",
                data=fh,
                file_name=clip.path.name,
                mime="video/mp4",
                key=f"dl_{i}",
            )
        st.divider()

st.caption(
    "⚠️ Ne clippe que des vidéos dont tu as le droit (contenu propre, licence "
    "Creative Commons ou autorisation)."
)
