"""Listening kit for Pandore's original voice: the same sentences in every timbre and every way of speaking.

    python3 voice_audition.py modeles                     # Kokoro files, pinned SHA-256, into $R/models/voice/kokoro
    python3 voice_audition.py ecoute --out ~/pandore-ecoute [--whisper small] [--originalite resnet34.onnx]

Then open <out>/ecoute.html. Part 1 compares the timbres with the same neutral way of speaking (judge the voice);
part 2 plays the four ways of speaking with each timbre (judge the intonation). Timbres are shown as Voix A, B, C in
a random order; their names are revealed at the bottom of the page (--noms to show them at once).

This command only writes into --out, which must be new or empty and outside any Git checkout. It never touches the
palette ($R/state/voice/palette.json), the Pocket server or speaker.py's defaults: Pandore keeps her current voice
until the owner chooses (speaker.py --voix-originale TIMBRE).
"""
import argparse
import html
import json
import os
from pathlib import Path
import random
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import palette as pal  # noqa: E402
import voice_checks as chk  # noqa: E402
import voice_contract as vc  # noqa: E402
import voice_original as vo  # noqa: E402

PHRASES = {
    "p1": "Bonjour, je suis Pandore. J'ai vérifié tes fichiers ce matin : tout est en ordre, sauf deux factures de "
          "mars. Veux-tu que je les mette de côté ?",
    "p2": "Pour éteindre la tour, enregistre d'abord ton travail. Ensuite, ouvre le menu et choisis Arrêter. "
          "Attention, la sauvegarde de 22 h n'est pas encore terminée.",
}
STYLE_ORDER = ("neutre", "chaleureuse", "explicative", "alerte")


class AuditionError(ValueError):
    pass


def check_out(out, root):
    out = Path(out).expanduser().resolve()
    if pal.inside_git(out):
        raise AuditionError("Le dossier d'écoute doit être hors de tout dépôt Git.")
    voice_state = pal.path(root).parent.resolve()
    if out == voice_state or voice_state in out.parents or out in voice_state.parents:
        raise AuditionError("Le dossier d'écoute doit être séparé de l'état vocal de Pandore.")
    if out.exists() and any(out.iterdir()):
        raise AuditionError("Le dossier d'écoute existe déjà et n'est pas vide.")
    return out


def build(out, timbres, backend, styles=STYLE_ORDER, phrases=PHRASES, transcriber=None, embedder=None,
          blind=True, seed=None, log=print):
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    letters = list(timbres)
    if blind:
        rng.shuffle(letters)
    letter = {t.id: chr(ord("A") + i) for i, t in enumerate(letters)}
    report = {"created": time.strftime("%Y-%m-%d %H:%M:%S"), "phrases": phrases, "blind": blind,
              "styles": {s: vars(vc.STYLES[s]) for s in styles}, "timbres": {}, "files": []}
    for t in timbres:
        report["timbres"][t.id] = {"letter": letter[t.id], "label": t.label, "identity_id": t.identity_id,
                                   "description": t.description, "origin": t.origin, "blend": t.blend,
                                   "pitch_semitones": t.pitch_semitones, "formant": t.formant}
        for s in styles:
            for pid, text in phrases.items():
                request = vc.request_for(text, t.identity_id, s)
                pcm, info = vo.render(request, t, backend)
                rel = f"audio/{letter[t.id] if blind else t.id}/{s}-{pid}.wav"
                (out / rel).parent.mkdir(parents=True, exist_ok=True)
                (out / rel).write_bytes(vo.pcm_to_wav(pcm))
                row = {"file": rel, "timbre": t.id, "style": s, "phrase": pid, "contract": json.loads(request.json()), **info}
                row.update(chk.pitch(pcm))
                if transcriber:
                    heard = transcriber(pcm)
                    row["heard"], row["wer"] = heard, round(chk.wer(text, heard), 3)
                report["files"].append(row)
                log(f"{t.id:8} {s:12} {pid}  {info['duration_s']:5.1f} s  F0 {row['f0_median_hz']} Hz"
                    + (f"  WER {row['wer']}" if transcriber else ""))
        if embedder and t.engine == "kokoro":
            # The timbre says P1; each source speaker says another text, so the content does not count.
            mine = vo.render(vc.request_for(PHRASES["p1"], t.identity_id, "neutre"), t, backend)[0]
            sources = {}
            for name in t.blend:
                solo = vo.Timbre(id="source", label=name, identity_id=t.identity_id, engine="kokoro", blend={name: 1.0})
                sources[name] = vo.level(vo.trim(backend.synthesize(solo, chk.ORIGINALITY_TEXT, 1.0)))
            report["timbres"][t.id]["originality"] = chk.originality(embedder, mine, sources)
            o = report["timbres"][t.id]["originality"]
            log(f"{t.id:8} originalité : max {o['max']} avec {o['closest']} -> {'originale' if o['original'] else 'TROP PROCHE'}")
    (out / "rapport.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "ecoute.html").write_text(page(report, styles, phrases), encoding="utf-8")
    return report


def page(report, styles, phrases):
    e = html.escape
    timbres = sorted(report["timbres"].items(), key=lambda kv: kv[1]["letter"])
    files = {(f["timbre"], f["style"], f["phrase"]): f for f in report["files"]}
    blind = report["blind"]

    def name(tid, info):
        return f"Voix {info['letter']}" if blind else info["label"]

    def cell(tid, s, pid):
        f = files[(tid, s, pid)]
        meta = f"{f['duration_s']} s · {f['f0_median_hz']} Hz"
        if "wer" in f:
            meta += f" · {round(100 * (1 - f['wer']))} % compris"
        return f'<td><audio controls preload="none" src="{e(f["file"])}"></audio><small>{e(meta)}</small></td>'

    rows1 = "".join(
        f"<tr><th scope='row'>{e(pid.upper())}</th>" + "".join(cell(tid, "neutre", pid) for tid, _ in timbres) + "</tr>"
        for pid in phrases)
    part2 = ""
    for tid, info in timbres:
        head = "".join(f"<th scope='col'>{e(vc.STYLES[s].label)}</th>" for s in styles)
        body = "".join(f"<tr><th scope='row'>{e(pid.upper())}</th>" + "".join(cell(tid, s, pid) for s in styles) + "</tr>"
                       for pid in phrases)
        part2 += f"<h3>{e(name(tid, info))}</h3><table><tr><th></th>{head}</tr>{body}</table>"
    legend = "".join(f"<li><b>{e(vc.STYLES[s].label)}</b> — intention {e(vc.STYLES[s].intent)}, vitesse "
                     f"{vc.STYLES[s].speed}, intensité {vc.STYLES[s].intensity}, pause {vc.STYLES[s].pause_ms} ms. "
                     f"{e(vc.STYLES[s].summary)}</li>" for s in styles)
    reveal = "".join(
        f"<li><b>Voix {e(i['letter'])}</b> = {e(i['label'])} : {e(i['description'])}"
        + (f" Originalité : similarité max {i['originality']['max']} ({e(i['originality']['closest'])}), seuil "
           f"{i['originality']['threshold']}." if "originality" in i else "") + "</li>" for _, i in timbres)
    texts = "".join(f"<li><b>{e(pid.upper())}</b> — {e(t)}</li>" for pid, t in phrases.items())
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Voix de Pandore — écoute</title><style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1d1d1f;background:#fafaf7}}
h1{{font-size:1.6rem}} h2{{margin-top:2.5rem;border-bottom:1px solid #ddd}} table{{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem}}
th,td{{padding:.4rem;text-align:left;vertical-align:top}} td small{{display:block;color:#666;font-size:.8rem}} audio{{width:100%;min-width:180px}}
.note{{background:#fff;border:1px solid #e5e5e0;border-radius:8px;padding:.8rem 1rem}}
@media (prefers-color-scheme:dark){{body{{background:#161615;color:#eee}}.note{{background:#222;border-color:#333}}td small{{color:#aaa}}}}
</style></head><body>
<h1>Voix de Pandore — écoute comparative</h1>
<p class="note">Voix synthétiques originales, générées en local. Aucune n'a encore remplacé la voix actuelle de Pandore.
Mêmes phrases partout, même volume moyen. Écoute au casque si possible.</p>
<h2>1. Le timbre</h2><p>Les voix disent les mêmes phrases avec la même façon de parler (neutre). Compare la matière de la voix : chaleur, grave, naturel, netteté.</p>
<table><tr><th></th>{"".join(f"<th scope='col'>{e(name(t, i))}</th>" for t, i in timbres)}</tr>{rows1}</table>
<h2>2. L'intonation</h2><p>Chaque voix dit les mêmes phrases de quatre façons. Compare le rythme, les pauses et la mélodie, à timbre égal.</p>
<ul>{legend}</ul>{part2}
<h2>Phrases</h2><ul>{texts}</ul>
<details><summary>Révéler les noms des voix</summary><ul>{reveal}</ul></details>
</body></html>"""


def main(argv=None):
    parser = argparse.ArgumentParser(description="Planche d'écoute de la voix originale de Pandore (locale).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("modeles", help="télécharger les fichiers Kokoro épinglés")
    m.add_argument("--dest")
    a = sub.add_parser("ecoute", help="générer la planche d'écoute")
    a.add_argument("--out", required=True)
    a.add_argument("--timbres", default=",".join(vo.list_timbres()))
    a.add_argument("--models")
    a.add_argument("--whisper", help="modèle faster-whisper pour vérifier l'intelligibilité (ex. small)")
    a.add_argument("--originalite", help="fichier ONNX WeSpeaker ResNet34 pour vérifier l'originalité")
    a.add_argument("--noms", action="store_true", help="afficher les noms des voix au lieu de A, B, C")
    a.add_argument("--graine", type=int)
    args = parser.parse_args(argv)
    root = Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))
    try:
        if args.cmd == "modeles":
            dest = Path(args.dest) if args.dest else vo.model_dir(root)
            print(json.dumps({"dest": str(dest), "files": vo.fetch_models(dest)}, ensure_ascii=False))
            return 0
        out = check_out(args.out, root)
        timbres = [vo.load_timbre(t) for t in args.timbres.split(",") if t]
        backend = vo.KokoroBackend(args.models or vo.model_dir(root))
        transcriber = chk.Transcriber(args.whisper) if args.whisper else None
        embedder = chk.SpeakerEmbedder(args.originalite) if args.originalite else None
        build(out, timbres, backend, transcriber=transcriber, embedder=embedder, blind=not args.noms, seed=args.graine)
        print(f"Ouvre {out / 'ecoute.html'}")
        return 0
    except (AuditionError, vo.VoiceError, vc.ContractError) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
