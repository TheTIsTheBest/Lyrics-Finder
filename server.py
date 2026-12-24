"""
Serveur backend pour Lyric Finder — version PythonAnywhere.

Endpoints :
  GET /               -> sert index.html
  GET /api/suggest?q=Trois-lettres-minimum
                      -> suggestions de titres (iTunes Search API)
  GET /api/lyrics?artist=Queen&title=Bohemian Rhapsody
                      -> paroles (api.lyrics.ovh)

Déploiement PythonAnywhere :
  1. Fichiers dans /home/TONUSER/lyricsapp/ : app.py + index.html
  2. Console Bash :  pip3.10 install --user flask requests
  3. Onglet Web -> config WSGI :
         import sys
         path = "/home/TONUSER/lyricsapp"
         if path not in sys.path:
             sys.path.insert(0, path)
         from app import app as application
  4. Bouton Reload.
"""

from flask import Flask, jsonify, request, send_from_directory
import requests
from flask_cors import CORS


app = Flask(__name__, static_folder=".")

UA = {"User-Agent": "LyricFinder/1.0"}

# Cache mémoire anti-rate-limit : {cle: (statut_http, reponse_json)}
_CACHE = {}

CORS(app, resources={
    r"/api/*": {
        "origins": [
            "https://thetlyrics-finder.netlify.app"
        ]
    }
})

def _cached(key, fetch):
    if key in _CACHE:
        return _CACHE[key]
    status, payload = fetch()
    if status == 200:
        _CACHE[key] = (status, payload)  # on ne met en cache que les succès
    return status, payload


@app.route("/")
def home():
    return send_from_directory(".", "index.html")


@app.route("/api/suggest")
def suggest():
    """Suggestions de morceaux à partir de 3 caractères (iTunes Search API)."""
    q = (request.args.get("q") or "").strip()
    if len(q) < 3:
        return jsonify({"results": []})

    def fetch():
        try:
            r = requests.get(
                "https://itunes.apple.com/search",
                params={"term": q, "media": "music", "entity": "song", "limit": 8},
                timeout=6,
                headers=UA,
            )
            r.raise_for_status()
            data = r.json()
        except Exception:
            return 502, {"results": []}
        results = [
            {
                "track": item.get("trackName", ""),
                "artist": item.get("artistName", ""),
                "cover": (item.get("artworkUrl100") or "").replace("100x100", "300x300"),
            }
            for item in data.get("results", [])
        ]
        return 200, {"results": results}

    status, payload = _cached("suggest:" + q.lower(), fetch)
    return jsonify(payload), status


@app.route("/api/lyrics")
def lyrics():
    """Récupère les paroles via api.lyrics.ovh (le 'curl' du backend)."""
    artist = (request.args.get("artist") or "").strip()
    title = (request.args.get("title") or "").strip()
    if not artist or not title:
        return jsonify({"error": "artist et title requis"}), 400

    def fetch():
        try:
            r = requests.get(
                f"https://api.lyrics.ovh/v1/{artist}/{title}", timeout=10, headers=UA
            )
        except Exception:
            return 502, {"error": "serveur lyrics.ovh injoignable"}
        if r.status_code == 404:
            return 404, {"error": "paroles introuvables"}
        if r.status_code == 429:
            return 429, {"error": "trop de requêtes, réessaie dans un instant"}
        if r.status_code != 200:
            return 502, {"error": f"erreur upstream ({r.status_code})"}
        text = (r.json().get("lyrics") or "").replace("\r\n", "\n").strip()
        if not text:
            return 404, {"error": "paroles introuvables"}
        return 200, {"artist": artist, "title": title, "lyrics": text}

    status, payload = _cached(f"lyrics:{artist.lower()}:{title.lower()}", fetch)
    return jsonify(payload), status
