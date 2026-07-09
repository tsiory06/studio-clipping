# 🎬 YouTube → Clips TikTok

Application **locale, gratuite et 100 % open-source** qui transforme un lien
YouTube en clips verticaux (9:16) prêts à poster sur TikTok — dans l'esprit
d'Opus Clip / BlitzReels.

**Pipeline :** lien YouTube → téléchargement → transcription → détection des
meilleurs moments (LLM local, **score de viralité + métadonnées**) → **montage
auto** (coupe silences/tics) → **auto-reframe** (suivi du locuteur) →
**sous-titres animés** (pop mot-à-mot, mots-clés, templates) → export `.mp4`.

### Fonctionnalités
- 🔥 **Score de viralité 0–100** + accroche, titre, description et hashtags prêts à publier.
- ✂️ **Montage automatique** : suppression des silences et des tics de langage via les timings mots.
- 🎯 **Auto-reframe** : recadrage 9:16 qui suit le locuteur (MediaPipe), avec repli centré.
- 👥 **Split-screen bi-locuteur** : détection de 2 visages → mise en page empilée automatique.
- 💬 **Sous-titres animés** : mot actif « pop », mots-clés surlignés, 3 templates (`hormozi`, `minimal`, `neon`).
- 🎞️ **B-roll auto** (optionnel) : inserts illustratifs sur les mots-clés via Pexels (nécessite `PEXELS_API_KEY` + réseau).

## Stack

| Rôle | Outil |
|---|---|
| Téléchargement | [yt-dlp](https://github.com/yt-dlp/yt-dlp) |
| Transcription | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (GPU CUDA) |
| Meilleurs moments | [Ollama](https://ollama.com) (LLM local) |
| Découpe / recadrage / sous-titres | [FFmpeg](https://ffmpeg.org) |
| Interface | [Streamlit](https://streamlit.io) |

## Prérequis système

1. **Python 3.10+**
2. **FFmpeg** installé et accessible dans le `PATH`
   Vérifier : `ffmpeg -version`
3. **CUDA + cuDNN** (pour la transcription GPU sur RTX 3070)
   Sans GPU, mettre `WHISPER_DEVICE = "cpu"` et `WHISPER_COMPUTE_TYPE = "int8"` dans `config.py`.
4. **Ollama** installé, avec un modèle téléchargé :
   ```
   ollama pull llama3.1:8b
   ```
5. *(Optionnel, B-roll)* clé API [Pexels](https://www.pexels.com/api/) gratuite :
   ```powershell
   $env:PEXELS_API_KEY = "ta_cle"
   ```

## Installation

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Lancement

```powershell
streamlit run app.py
```

Puis, dans le navigateur : coller un lien YouTube, régler le nombre/durée des
clips, cliquer sur **Générer**. Les clips apparaissent avec un aperçu et un
bouton de téléchargement. Ils sont aussi enregistrés dans `work/clips/`.

## Contrainte VRAM (8 Go)

Whisper `large-v3` et un LLM 8B ne tiennent pas ensemble en 8 Go. Le pipeline
transcrit d'abord, **libère la VRAM** (`Transcriber.unload()`), puis appelle
Ollama. Aucune action manuelle nécessaire.

## Structure

```
app.py            # Interface Streamlit + orchestration
config.py         # Constantes (modèles, dimensions, dossiers)
core/
  downloader.py   # yt-dlp
  transcriber.py  # faster-whisper (+ unload VRAM)
  highlighter.py  # Ollama : score viral + métadonnées (+ repli heuristique)
  editor.py       # montage auto : coupe silences/tics + remap des timings
  reframe.py      # analyse visages : suivi locuteur + décision split-screen
  broll.py        # B-roll auto : planification + provider Pexels (optionnel)
  clipper.py      # FFmpeg : concat + crop dynamique/split-screen + burn ASS + overlay B-roll
  subtitles.py    # .ass animé : pop mot-à-mot, templates, mots-clés
  pipeline.py     # enchaînement des étapes
work/             # téléchargements, transcriptions, clips (gitignored)
```

## ⚠️ Aspect légal

Ne clippe que des vidéos dont tu as le droit : contenu que tu possèdes, sous
licence Creative Commons, ou avec l'autorisation de l'auteur.
