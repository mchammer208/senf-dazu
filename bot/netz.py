"""Gemeinsame HTTP-Verbindung mit Wiederholversuchen.

Im Netz reißt ab und zu eine Verbindung ab („Connection reset by peer“). Früher hat
das den ganzen Lauf gekippt und einen Alarm ausgelöst. Jetzt versucht es die Session
erst selbst noch einmal:

- Fehler beim Verbindungsaufbau: immer wiederholen, die Anfrage ist da noch nicht
  beim Server angekommen.
- Abbruch beim Lesen der Antwort und 502/503/504: nur bei Abfragen (GET usw.)
  wiederholen. Ein POST wie „Post veröffentlichen“ wird bewusst NICHT automatisch
  wiederholt – sonst könnte ein Beitrag doppelt online gehen.

Hinweis: Die Datei heißt absichtlich nicht http.py, sonst würde sie Pythons
eingebautes http-Modul verdecken.
"""
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_retry = Retry(
    total=4,
    connect=3,
    read=2,
    status=2,
    status_forcelist=(502, 503, 504),
    allowed_methods=Retry.DEFAULT_ALLOWED_METHODS,  # GET, HEAD, PUT, DELETE, OPTIONS, TRACE
    backoff_factor=2,          # Pausen von ein paar Sekunden zwischen den Versuchen
    raise_on_status=False,     # bei Dauerfehler die letzte Antwort zurückgeben, Prüfung macht der Aufrufer
)

session = requests.Session()
_adapter = HTTPAdapter(max_retries=_retry)
session.mount("https://", _adapter)
session.mount("http://", _adapter)
