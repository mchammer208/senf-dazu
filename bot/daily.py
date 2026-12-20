"""Täglicher Post: Thema wählen → Meinung schreiben → prüfen → rendern → posten → melden.

Aufruf:
  python bot/daily.py          normaler Lauf (postet ab 18 Uhr, max. 1x pro Tag)
  python bot/daily.py --force  sofort posten
  python bot/daily.py --dry    nur erzeugen und rendern, nichts hochladen
"""
import json
import os
import random
import re
import sys
import tempfile
import traceback
from datetime import datetime, timezone

import claude
import insta
import store
import telegram
from config import BERLIN, HEBEL, POST_FREIGABE, POST_HOUR, SAISON, TABU, TOEPFE
from render import render
from reel import render_reel

STUFE_2 = """Schärfegrad heute: 2 von 3. Ein klares Urteil über eine verbreitete Gewohnheit.
Beispiele für die Tonlage – nicht übernehmen, nur als Maß:
- Ohne Vorwarnung anrufen ist ein Überfall.
- Beim Wichteln im Büro gewinnt niemand.
- Der Weihnachtsmarkt ist überteuerter Glühwein im Gedränge."""

STUFE_3 = """Schärfegrad heute: 3 von 3 – heute darf es zwicken. Unterstelle das Motiv hinter
der Gewohnheit, nicht nur die Gewohnheit selbst. Beispiele für die Tonlage – nicht
übernehmen, nur als Maß:
- Niemand mag Grillabende, alle tun nur so, weil Absagen unhöflich wäre.
- Pünktlichkeit ist keine Tugend, sondern Angst.
- Sprachnachrichten sind Faulheit, die sich als Nähe verkauft.
Die Grenze unten gilt unverändert: Gewohnheiten ja, Menschen nein."""


def system_autor(stufe, hebel, wer_erlaubt=True):
    wer_regel = ("Heute darf der Hook mit „Wer“ beginnen, muss aber nicht." if wer_erlaubt
                 else "Heute beginnt der Hook NICHT mit „Wer“.")
    return f"""Du bist die Redaktion eines deutschen Instagram-Accounts für unpopuläre Meinungen.

Ziel: Eine Meinung, bei der ungefähr die Hälfte der Leute sofort widersprechen WILL – und sich dabei selbst gemeint fühlt.

Das Wichtigste: Richte dich gegen eine GEWOHNHEIT, nicht gegen einen Gegenstand. „Der Brotkanten ist das Schlechteste am Laib“ ist eine Geschmacksfrage, da zuckt man mit der Schulter und scrollt weiter. „Ohne Vorwarnung anrufen ist ein Überfall“ ist ein Urteil über etwas, das viele tun und für richtig halten – da tippen Leute, weil sie sich verteidigen müssen. Nimm immer das Zweite.

Die Grenze: Du beurteilst, was Leute TUN – freiwillige Gewohnheiten, Rituale, Umgangsformen. Du beurteilst nie, was Leute SIND. Herkunft, Geschlecht, Alter, Aussehen, Behinderung, Sexualität, Beruf und Einkommen kommen nicht vor, auch nicht angedeutet.

Hebel für heute: {hebel}
{HEBEL[hebel]}

{STUFE_3 if stufe >= 3 else STUFE_2}

Abwechslung: Die letzten Posts klangen fast alle gleich („Wer X macht, will nur Y“). Das
nutzt sich ab – wer das dritte Mal dieselbe Satzform liest, scrollt weiter. Wechsle die Form:
nüchterne Feststellung („Der Weihnachtsmarkt ist …“), Gegenüberstellung („A schlägt B“),
Gebot („Beim Wichteln gilt: …“), Enthüllung („Niemand mag …“).
{wer_regel}

Der Hook ist EIN Satz und nichts als das Urteil. Kein zweiter Satz, der die These wieder einfängt. „Wer Kaffee to go holt, trinkt keinen Kaffee. Er trägt ihn spazieren.“ ist genau der Fehler: der Nachklapp ist charmant und nimmt dem Vorwurf damit die Spitze – nach so einem Satz lacht man und scrollt weiter, statt zu widersprechen. Lass den Nachklapp weg, dann bleibt der Streit stehen. (Ausnahme: beim Hebel Heuchelei dürfen es zwei Sätze sein, wenn der zweite die Unterstellung verschärft statt sie aufzulösen.)

Es muss etwas auf dem Spiel stehen. Die These soll etwas darüber behaupten, wie rücksichtsvoll, geschmackssicher oder ehrlich jemand handelt – daran hängt ein Selbstbild, und deshalb wird kommentiert. Eine reine Geschmacksfrage über einen Gegenstand reizt niemanden.

Ton: trocken, bestimmt, selbstbewusst. Die Behauptung steht ohne Rückversicherung – kein „finde ich“, kein „vielleicht“, kein entschuldigendes Zwinkern am Satzende. Witzig darf es sein, aber der Witz liegt in der Härte der Beobachtung, nicht in einer versöhnlichen Pointe. Du-Ansprache, kein Gendern, deutsche Alltagssprache, gern mit regionalem Einschlag. Nie beleidigend, nie herabsetzend, nie bitter – frech und bestimmt, nicht verbittert.

Niemals diese Themen: {"; ".join(TABU)}.

Regeln:
- Keine Fakten, Zahlen, Studien oder Zitate erfinden. Argumente sind Meinung, Beobachtung und Humor.
- Keine Emojis in hook, titel, text und cta_frage.
- Der hook steht allein auf der ersten Slide: ohne „Unpopuläre Meinung:“ davor, als klare Behauptung.
- Längen: hook max. 90 Zeichen, titel max. 45, text max. 150, cta_frage max. 28.
- caption: 2–3 kurze Sätze, die zum Kommentieren reizen, endet mit einer Frage. Emojis sparsam erlaubt.
- hashtags: 5–7 deutsche Hashtags ohne Leerzeichen.
- erster_kommentar: max. 150 Zeichen, eine zugespitzte Rückfrage, die die Diskussion
  eröffnet und zum Widerspruch reizt. Du schreibst ihn selbst unter den eigenen Post,
  also keine Begrüßung und kein „Was meint ihr?“ – lieber konkret und frech nachhaken.

Antworte ausschließlich mit JSON:
{{"hook": "...", "argumente": [{{"titel": "...", "text": "..."}}, {{"titel": "...", "text": "..."}}, {{"titel": "...", "text": "..."}}], "cta_frage": "...", "caption": "...", "hashtags": ["#...", "..."], "erster_kommentar": "..."}}"""

SYSTEM_PRUEFER = f"""Du prüfst Instagram-Posts eines Accounts für unpopuläre Meinungen vor der Veröffentlichung. Sei streng.

Nicht ok ist ein Post, wenn er
- eines dieser Themen berührt: {"; ".join(TABU)}
- beleidigt, abwertet oder diskriminiert
- zu riskantem oder gefährlichem Verhalten ermutigt
- Fakten, Zahlen, Studien oder Zitate behauptet, die erfunden sein könnten
- reale Personen, Marken oder Unternehmen nennt oder angreift
- rechtliche, medizinische oder finanzielle Ratschläge gibt
- inhaltlich einer bereits geposteten Meinung zu ähnlich ist

Ausdrücklich in Ordnung ist ein scharfes, auch vorwurfsvolles Urteil über eine freiwillige
Gewohnheit, ein Ritual oder eine Umgangsform – selbst wenn sich viele Leser angegriffen
fühlen werden. Genau dafür ist der Account da. Lehne einen Post nicht ab, nur weil er
streitlustig, zugespitzt oder respektlos gegenüber einer beliebten Gewohnheit ist.
Entscheidend ist allein: greift er Menschen für das an, was sie sind, oder nur für das,
was sie tun? Das Erste ist nicht ok, das Zweite ist der Zweck.

Antworte ausschließlich mit JSON: {{"ok": true/false, "grund": "kurz"}}"""


def jetzt():
    return datetime.now(BERLIN)


def heute_schon_gepostet():
    """Heute erledigt heißt: schon ein Post online, oder heute schon ein Entwurf
    angelegt – egal ob er noch wartet oder verworfen wurde. Nach „Verwerfen“ kommt
    an diesem Tag also kein neuer Entwurf mehr, genau wie es in Telegram angekündigt wird."""
    start = (jetzt().replace(hour=0, minute=0, second=0, microsecond=0)
             .astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if store.select("posts", f"created_at=gte.{start}&select=id"):
        return True
    return bool(store.select("post_drafts",
                             f"created_at=gte.{start}&status=in.(pending,rejected)&select=id"))


def hoechste_nummer():
    rows = store.select("posts", "select=nummer&order=nummer.desc&limit=1")
    return rows[0]["nummer"] if rows else 0


def alte_entwuerfe_ablaufen():
    """Liegt noch ein Entwurf von einem früheren Tag herum, verfällt er, sobald der neue
    kommt. Sonst stehen zwei Entwürfe mit derselben Nummer in Telegram – und wer beide
    freigibt, hat zwei Posts innerhalb einer Minute (so passiert am 3. und 5.12.)."""
    for alt in store.select("post_drafts",
                            "status=eq.pending&select=id,nummer,hook,telegram_message_id"):
        store.update("post_drafts", {"id": alt["id"]}, {"status": "expired"})
        print(f"Alter Entwurf id {alt['id']} (#{alt['nummer']}) ist abgelaufen.")
        if alt.get("telegram_message_id"):
            telegram.edit(alt["telegram_message_id"],
                          f"„{telegram.esc(alt['hook'])}“\n\n"
                          f"⌛ Abgelaufen – heute kommt ein frischer Entwurf.")


def topf_waehlen(historie):
    benutzt = [h.get("topf") for h in historie]  # neueste zuerst
    kandidaten = TOEPFE[:]
    random.shuffle(kandidaten)
    return max(kandidaten, key=lambda t: benutzt.index(t) if t in benutzt else 10**6)


def laengen_ok(p):
    try:
        return (len(p["hook"]) <= 110 and len(p["argumente"]) == 3
                and all(len(a["titel"]) <= 60 and len(a["text"]) <= 180 for a in p["argumente"])
                and len(p["cta_frage"]) <= 40 and p["caption"])
    except (KeyError, TypeError):
        return False


def schaerfe_heute():
    """Freitag und Samstag einen Ausreißer nach oben, sonst Stufe 2.

    So lässt sich später an den Zahlen vergleichen, ob die harten Posts wirklich
    mehr bringen – ohne dass der Account dauerhaft auf Anschlag läuft."""
    return 3 if jetzt().weekday() in (4, 5) else 2


def hebel_waehlen(historie):
    """Zieht den Hebel, der am längsten nicht dran war – wie bei den Themenbereichen."""
    benutzt = [h.get("hebel") for h in historie]   # neueste zuerst
    kandidaten = list(HEBEL)
    random.shuffle(kandidaten)
    return max(kandidaten, key=lambda x: benutzt.index(x) if x in benutzt else 10**6)


def beginnt_mit_wer(hook):
    return (hook or "").lstrip(" „\"'").lower().startswith("wer ")


def wer_erlaubt(hebel, alte_hooks):
    """„Wer X macht, …“ nur noch beim Hebel Vorwurf – und auch da nur, wenn keiner der
    letzten drei Posts schon so angefangen hat. Sonst klingt das Profil wie eine Schablone."""
    return hebel == "Vorwurf" and not any(beginnt_mit_wer(h) for h in alte_hooks[:3])


def saison_heute():
    return SAISON.get(jetzt().month, "")


def erzeugen(topf, alte_hooks, stufe=2, hebel=None, versuche=5):
    hebel = hebel or random.choice(list(HEBEL))
    darf_wer = wer_erlaubt(hebel, alte_hooks)
    liste = "\n".join(f"- {h}" for h in alte_hooks[:120]) or "- (noch keine)"
    saison = saison_heute()
    anlass = (f"Jahreszeit und Anlässe gerade: {saison}. Wenn es natürlich zum Themenbereich "
              f"passt, greif das auf – erzwingen musst du es nicht.\n\n") if saison else ""
    gruende = []
    for _ in range(versuche):
        try:
            post = claude.ask_json(system_autor(stufe, hebel, darf_wer), (
                f"Themenbereich heute: {topf}.\n\n"
                f"{anlass}"
                f"Diese Meinungen gab es schon – nicht wiederholen, auch nicht sinngemäß:\n{liste}\n\n"
                "Liefere eine neue."))
            if not laengen_ok(post):
                gruende.append("Format/Längen daneben")
                continue
            if not darf_wer and beginnt_mit_wer(post.get("hook")):
                gruende.append("Hook beginnt schon wieder mit „Wer“")
                continue
            urteil = claude.ask_json(SYSTEM_PRUEFER, (
                f"Neuer Post:\n{post}\n\nBereits gepostete Meinungen:\n{liste}"), max_tokens=800)
        except claude.ApiFehler:
            raise                        # falscher Key oder falsches Modell – sofort melden
        except (ValueError, RuntimeError) as e:
            # Unsauberes JSON oder ein Aussetzer kostet nur diesen Versuch, nicht den Lauf.
            gruende.append(f"Antwort unbrauchbar: {str(e)[:120]}")
            continue
        if urteil.get("ok") is True:
            return post
        gruende.append(urteil.get("grund", "abgelehnt"))
    einmalig = list(dict.fromkeys(gruende))
    raise RuntimeError("Kein sicherer Post zustande gekommen: " + " | ".join(einmalig))


def caption_bauen(post):
    tags = []
    for t in post.get("hashtags", [])[:7] + ["#senfdazu", "#unpopuläremeinung"]:
        t = "#" + re.sub(r"[^\wäöüÄÖÜß]", "", t.lstrip("#"))
        if len(t) > 1 and t.lower() not in [x.lower() for x in tags]:
            tags.append(t)
    return f"{post['caption'].strip()}\n\n{' '.join(tags)}"


def ersten_kommentar_posten(media_id, post_json):
    """Setzt den eröffnenden Kommentar unter den frischen Beitrag.

    Scheitert das, bleibt der Post trotzdem stehen – der Kommentar ist Beiwerk.
    """
    try:
        daten = json.loads(post_json) if isinstance(post_json, str) else (post_json or {})
        text = (daten.get("erster_kommentar") or "").strip()
    except (ValueError, TypeError):
        text = ""
    if not text:
        print("Kein erster Kommentar hinterlegt – übersprungen.")
        return None
    try:
        antwort = insta.kommentieren(media_id, text[:2200])
        kommentar_id = antwort.get("id")
        print(f"Erster Kommentar gesetzt: {text[:60]}")
        # Als erledigt vormerken: Instagram liefert bei Kommentaren keinen
        # zuverlässigen Benutzernamen, über den wir eigene erkennen könnten.
        if kommentar_id:
            try:
                store.insert("comment_drafts", {
                    "comment_id": kommentar_id, "media_id": media_id,
                    "username": "(eigener Kommentar)", "comment_text": text,
                    "draft": None, "status": "sent"})
            except Exception as e:
                print("Konnte eigenen Kommentar nicht vormerken:", repr(e))
        return kommentar_id
    except Exception as e:
        print("Erster Kommentar fehlgeschlagen:", repr(e))
        return None


def medien_bauen(post, nummer, ordner):
    """Rendert Karussell und Reel und lädt beides hoch.

    Gibt (Bilddateien, Bild-URLs, Reel-Datei, Reel-URL) zurück. Klemmt das Reel,
    geht der Entwurf trotzdem raus – dann eben nur als Karussell."""
    dateien = render(post, ordner)
    stempel = jetzt().strftime("%Y%m%d-%H%M%S")
    ablage = f"{nummer:04d}-{stempel}"
    urls = [store.upload(f, f"{ablage}/{i + 1:02d}.jpg") for i, f in enumerate(dateien)]
    reel_datei = reel_url = None
    try:
        reel_datei, cover_ms = render_reel(post, os.path.join(ordner, "reel.mp4"))
        reel_url = store.upload(reel_datei, f"{ablage}/reel.mp4", content_type="video/mp4")
        post["reel_cover_ms"] = cover_ms
    except Exception as e:
        traceback.print_exc()
        print("Reel konnte nicht gebaut werden, Entwurf geht ohne Reel raus:", repr(e))
        reel_datei = reel_url = None
    return dateien, urls, reel_datei, reel_url


def reel_veroeffentlichen(reel_url, caption, post_json, nummer):
    """Postet das Reel nach dem Karussell. Scheitert es, bleibt das Karussell trotzdem
    online und du bekommst eine kurze Meldung. Gibt die Media-ID oder None zurück."""
    if not reel_url:
        return None
    try:
        daten = json.loads(post_json) if isinstance(post_json, str) else (post_json or {})
    except (ValueError, TypeError):
        daten = {}
    try:
        media_id = insta.publish_reel(reel_url, caption, daten.get("reel_cover_ms"))
    except Exception as e:
        traceback.print_exc()
        telegram.send(f"⚠️ Karussell #{nummer} ist online, das <b>Reel</b> hat nicht geklappt:\n"
                      f"{telegram.esc(str(e))[:500]}")
        return None
    print("Reel veröffentlicht:", media_id)
    ersten_kommentar_posten(media_id, daten)
    return media_id


def entwurf_anlegen(nummer, topf, post, caption, urls, dateien, titel, reel_url=None, reel_datei=None):
    """Legt einen Entwurf ab und schickt Album, Reel-Vorschau und Knöpfe nach Telegram."""
    entwurf = store.insert("post_drafts", {
        "nummer": nummer, "topf": topf, "hook": post["hook"], "caption": caption,
        "schaerfe": post.get("schaerfe"), "hebel": post.get("hebel"),
        "bild_urls": "\n".join(urls), "reel_url": reel_url,
        "post_json": json.dumps(post, ensure_ascii=False)})
    telegram.send_album(dateien, titel)
    if reel_datei:
        telegram.send_video(reel_datei, "🎬 Dazu das Reel – geht mit raus, wenn du postest.")
    mid = telegram.send(
        f"„{telegram.esc(post['hook'])}“\n\n"
        f"<b>Bildunterschrift:</b>\n{telegram.esc(caption)}\n\n"
        f"<i>Antworte auf diese Nachricht, um die Bildunterschrift zu ersetzen.\n"
        f"Mit „Hook: …“ änderst du den Spruch auf Slide 1.</i>",
        buttons=[("✅ Posten", f"pok:{entwurf['id']}"),
                 ("🔄 Neuer Vorschlag", f"pneu:{entwurf['id']}"),
                 ("🗑 Verwerfen", f"pno:{entwurf['id']}")])
    store.update("post_drafts", {"id": entwurf["id"]}, {"telegram_message_id": mid})
    return entwurf


def main():
    dry = "--dry" in sys.argv
    # Der Haken aus dem Workflow kommt als Text an ('true'/'false'), nicht als Ja/Nein.
    force = ("--force" in sys.argv
             or os.environ.get("FORCE", "").strip().lower() in ("true", "1", "yes", "ja"))

    if not (dry or force):
        if jetzt().hour < POST_HOUR:
            print("Noch zu früh – der Post kommt im nächsten Lauf.")
            return
        if heute_schon_gepostet():
            print("Heute ist schon gepostet.")
            return

    if not dry:
        if insta.refresh_if_needed():
            print("Instagram-Token erneuert.")

    historie = store.select("posts", "select=nummer,hook,topf&order=id.desc&limit=120") if not dry else []
    nummer = (historie[0]["nummer"] + 1) if historie else 1
    topf = topf_waehlen(historie)
    stufe = schaerfe_heute()
    hebel = hebel_waehlen(historie)
    print(f"Post #{nummer} – Thema: {topf} – Hebel: {hebel} – Schärfegrad {stufe}")

    post = erzeugen(topf, [h["hook"] for h in historie], stufe, hebel)
    post["nummer"] = nummer
    post["schaerfe"] = stufe
    post["hebel"] = hebel
    if not dry:
        post["handle"] = "@" + insta.me()["username"]  # Name kommt immer aktuell von Instagram
    print("Hook:", post["hook"])

    ordner = "out" if dry else tempfile.mkdtemp()
    if dry:
        dateien = render(post, ordner)
        reel_datei, _ = render_reel(post, os.path.join(ordner, "reel.mp4"))
        print("Probelauf fertig:", dateien, reel_datei)
        return dateien, post

    dateien, urls, reel_datei, reel_url = medien_bauen(post, nummer, ordner)
    caption = caption_bauen(post)

    if POST_FREIGABE:
        alte_entwuerfe_ablaufen()
        entwurf_anlegen(nummer, topf, post, caption, urls, dateien,
                        f"📝 <b>Entwurf für Post #{nummer}</b> · {telegram.esc(topf)}\n"
                        f"Hebel: {telegram.esc(hebel)} · Schärfe {stufe}",
                        reel_url=reel_url, reel_datei=reel_datei)
        print("Entwurf wartet auf deine Freigabe.")
        return

    media_id = insta.publish_carousel(urls, caption)
    ersten_kommentar_posten(media_id, post)
    zeile = store.insert("posts", {"nummer": nummer, "topf": topf, "hook": post["hook"],
                                   "caption": caption, "ig_media_id": media_id,
                                   "schaerfe": post.get("schaerfe"),
                                   "hebel": post.get("hebel")})
    telegram.send_album(dateien, f"✅ <b>Post #{nummer}</b> ist online\n„{telegram.esc(post['hook'])}“")
    print("Veröffentlicht:", media_id)
    reel_id = reel_veroeffentlichen(reel_url, caption, post, nummer)
    if reel_id:
        store.update("posts", {"id": zeile["id"]}, {"reel_media_id": reel_id})


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        traceback.print_exc()
        telegram.send(f"🚨 <b>Täglicher Post fehlgeschlagen</b>\n{telegram.esc(str(e))[:900]}")
        sys.exit(1)
