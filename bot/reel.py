"""Macht aus einem Post ein kurzes Text-Reel (1080x1920, MP4) im Senf-Look.

Ablauf im Video:
  1. Der Spruch baut sich Wort für Wort auf (erstes Wort steht schon im ersten Bild,
     damit das Vorschaubild nicht leer ist).
  2. Der ganze Spruch bleibt stehen, lang genug zum Lesen.
  3. Unten erscheint die Aufforderung: „Stimmt oder Quatsch?“ plus Knöpfe.

Reels zeigt Instagram auch Leuten, die dem Account nicht folgen – Karussells fast nur
den Followern. Deshalb gibt es zu jedem Karussell zusätzlich dieses Reel.

Text und Knöpfe bleiben im mittleren Bereich: oben und unten legt Instagram eigene
Bedienelemente über das Video.
"""
import os
import subprocess
import tempfile

from PIL import Image, ImageDraw

from render import BOLD, MONO, REG, SCHWARZ, SENF, CREME, SERIF_I, dezent, fit, font

W, H = 1080, 1920
M = 96
FPS = 30
TEXT_OBEN, TEXT_UNTEN = 430, 1210   # hier steht der Spruch
CTA_Y = 1260                        # ab hier die Aufforderung, endet vor der Instagram-Leiste


def _ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _layout(hook):
    """Zeilen für den kompletten Spruch – fest, damit beim Aufbauen nichts springt."""
    f, lines, s = fit(hook, BOLD, W - 2 * M, TEXT_UNTEN - TEXT_OBEN, 132, minimum=64, lh=1.1)
    hoehe = len(lines) * int(s * 1.1)
    y0 = TEXT_OBEN + max(0, (TEXT_UNTEN - TEXT_OBEN - hoehe) // 2)
    woerter = []   # (zeile, x, text) für jedes Wort in Lesereihenfolge
    for i, zeile in enumerate(lines):
        x = M
        for w in zeile.split():
            woerter.append((y0 + i * int(s * 1.1), x, w))
            x += f.getlength(w + " ")
    return f, woerter


def _rahmen(post, handle):
    im = Image.new("RGB", (W, H), SENF)
    d = ImageDraw.Draw(im)
    fm = font(MONO, 30)
    d.text((M, 250), f"UNPOPULÄRE MEINUNG #{post['nummer']:03d}", font=fm, fill=SCHWARZ)
    d.line((M, 306, W - M, 306), fill=SCHWARZ, width=3)
    fk = font(MONO, 22)
    ki = "KI-generiert"
    d.text((W - M - fk.getlength(ki), 254), ki, font=fk, fill=dezent(SCHWARZ, SENF))
    fh = font(MONO, 28)
    d.text((M, 330), handle, font=fh, fill=dezent(SCHWARZ, SENF, 0.6))
    return im


def _cta(d, frage):
    fs = font(SERIF_I, 64)
    d.text((M, CTA_Y), frage, font=fs, fill=SCHWARZ)
    y = CTA_Y + 100
    bw, bh, gap = (W - 2 * M - 80 - 40) // 2, 120, 40   # rechts Platz für Instagrams Knöpfe
    fb = font(BOLD, 48)
    for j, (lab, fill, col) in enumerate([("STIMMT", SCHWARZ, SENF), ("QUATSCH", CREME, SCHWARZ)]):
        x = M + j * (bw + gap)
        d.rounded_rectangle((x, y, x + bw, y + bh), radius=24, fill=fill)
        bx = fb.getbbox(lab)
        d.text((x + (bw - (bx[2] - bx[0])) / 2 - bx[0], y + (bh - (bx[3] - bx[1])) / 2 - bx[1]),
               lab, font=fb, fill=col)
    fr = font(REG, 38)
    t = "Ab in die Kommentare"
    ty = y + bh + 44
    d.text((M, ty), t, font=fr, fill=SCHWARZ)
    ax, ay = M + fr.getlength(t) + 30, ty + 24          # kleiner Pfeil nach unten
    d.line((ax, ay - 16, ax, ay + 14), fill=SCHWARZ, width=4)
    d.polygon([(ax - 12, ay + 8), (ax + 12, ay + 8), (ax, ay + 24)], fill=SCHWARZ)


def zustaende(post, handle):
    """Liefert die Standbilder samt Anzeigedauer in Sekunden."""
    f, woerter = _layout(post["hook"])
    basis = _rahmen(post, handle)
    bilder = []
    for k in range(1, len(woerter) + 1):
        im = basis.copy()
        d = ImageDraw.Draw(im)
        for y, x, w in woerter[:k]:
            d.text((x, y), w, font=f, fill=SCHWARZ)
        dauer = min(0.34, 0.16 + 0.018 * len(woerter[k - 1][2]))   # lange Wörter etwas länger
        bilder.append((im, dauer))
    voll = bilder[-1][0]
    bilder[-1] = (voll, max(1.6, 0.1 * len(woerter)))               # Zeit zum Lesen
    mit_cta = voll.copy()
    _cta(ImageDraw.Draw(mit_cta), post.get("cta_frage") or "Stimmt oder Quatsch?")
    bilder.append((mit_cta, 3.0))
    return bilder


def render_reel(post, ziel, handle=None):
    """Schreibt das Reel als MP4 nach `ziel`. Gibt (Pfad, Cover-Zeitpunkt in ms) zurück –
    als Vorschaubild nehmen wir das Ende: ganzer Spruch plus Knöpfe."""
    handle = handle or post.get("handle") or ""
    bilder = zustaende(post, handle)
    with tempfile.TemporaryDirectory() as tmp:
        liste = []
        for i, (im, dauer) in enumerate(bilder):
            p = os.path.join(tmp, f"{i:03d}.png")
            im.save(p)
            liste += [f"file '{p}'", f"duration {dauer:.3f}"]
        liste.append(f"file '{p}'")      # letztes Bild nochmal, sonst ignoriert ffmpeg seine Dauer
        konzept = os.path.join(tmp, "liste.txt")
        with open(konzept, "w") as fh:
            fh.write("\n".join(liste))
        gesamt = sum(d for _, d in bilder)
        befehl = [
            _ffmpeg(), "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", konzept,
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-t", f"{gesamt:.2f}",
            "-vf", f"fps={FPS},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", "-shortest",
            ziel,
        ]
        subprocess.run(befehl, check=True)
    return ziel, int((gesamt - 1.0) * 1000)


if __name__ == "__main__":
    from render import BEISPIEL
    os.makedirs("out", exist_ok=True)
    print(render_reel(dict(BEISPIEL, handle="@gib.deinen.senf.dazu"), "out/reel.mp4"))
