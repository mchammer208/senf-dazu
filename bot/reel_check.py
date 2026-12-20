"""Reel-Check: prüft, ob Instagram ein Test-Reel annimmt – OHNE es zu veröffentlichen.

Rendert ein Probe-Reel, lädt es hoch und legt bei Instagram nur den Container an.
Ist der Container fertig verarbeitet, passt alles. Veröffentlicht wird nichts; der
Container verfällt nach 24 Stunden von selbst.
"""
import sys
import tempfile
import traceback

import insta
import store
import telegram
from reel import render_reel


def main():
    tmp = tempfile.mkdtemp()
    post = {"nummer": 0, "hook": "Probe-Reel: Wenn du das liest, klappt die Technik.",
            "cta_frage": "Stimmt oder Quatsch?", "handle": "@" + insta.me()["username"]}
    pfad, cover = render_reel(post, f"{tmp}/probe.mp4")
    url = store.upload(pfad, "reel-check/probe.mp4", content_type="video/mp4")
    print("Hochgeladen:", url)
    uid = insta.me()["user_id"]
    container = insta._req("POST", f"{uid}/media", media_type="REELS", video_url=url,
                           caption="Probe", share_to_feed="false", thumb_offset=cover)["id"]
    print("Container:", container)
    insta._warten(container, versuche=72)
    print("Container FINISHED – Instagram nimmt das Reel an. Nichts veröffentlicht.")
    telegram.send("🎬 <b>Reel-Check bestanden</b> – Instagram nimmt die Reels an. "
                  "(Nur geprüft, nichts veröffentlicht.)")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        traceback.print_exc()
        telegram.send(f"🚨 <b>Reel-Check fehlgeschlagen</b>\n{telegram.esc(str(e))[:900]}")
        sys.exit(1)
