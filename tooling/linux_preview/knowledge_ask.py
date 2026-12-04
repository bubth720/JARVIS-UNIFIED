"""Private question-to-evidence pipeline over the existing local ZIM index."""
import argparse
import json
from pathlib import Path
import re
import sys
import unicodedata

from kiwix_search import MAX_QUERY_BYTES, SearchError, search

STOP = {
    "a", "and", "annee", "au", "aux", "c", "ce", "ces", "cet", "cette", "combien", "comment",
    "d", "dans", "de", "des", "du", "elle", "ete", "elles", "en", "est", "et", "il",
    "ils", "l", "la", "le", "les", "me", "near", "not", "nous", "on", "or", "ou", "par", "peux", "pour",
    "pourquoi", "q", "qu", "quand", "que", "quel", "quelle", "quelles", "quels",
    "qui", "quoi", "s", "sa", "se", "ses", "son", "sont", "sur", "t", "tu",
    "un", "une", "vous", "xor", "y",
}
MAX_WORDS = 18
MAX_MATCHES_PER_QUERY = 5
MAX_SOURCES = 3


def folded(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold())
                   if not unicodedata.combining(c))


def keywords(value):
    return list(dict.fromkeys(t for t in re.findall(r"[^\W_]+", folded(value))
                              if len(t) > 1 and t not in STOP))


def variants(question, terms):
    words = re.findall(r"[^\W_]+", question, re.UNICODE)
    # Search syntax cannot come from operators or quote characters in the input.
    filtered = [word for word in words if folded(word) in terms]
    # Keep case and accents in the two preferred searches, normalize as fallback.
    return list(dict.fromkeys(filter(None, (" ".join(filtered), " ".join(filtered[:2]),
                                           " ".join(filtered[-2:])))))[:3]


def gather(zim, question):
    terms = keywords(question)[:MAX_WORDS]
    if not terms:
        return {"status": "clarify", "sources": []}
    target = set(terms)
    seen = {}
    out = None
    for variant in variants(question, terms):
        response = search(zim, variant, MAX_MATCHES_PER_QUERY)
        archive = (response["archive"], response["archive_uuid"])
        if out is None:
            out = {"archive": archive[0], "archive_uuid": archive[1]}
        elif archive != (out["archive"], out["archive_uuid"]):
            raise SearchError("L’archive a changé pendant la recherche.")
        for item in response["results"]:
            title = target.intersection(keywords(item["title"]))
            body = target.intersection(keywords(item["excerpt"]))
            required = 1 if len(target) == 1 else 2
            if len(title | body) < required or not body:
                continue
            score = 4 * len(title | body) + 2 * len(title) + len(body)
            path = item["entry_path"]
            if path not in seen or score > seen[path][0]:
                seen[path] = (score, {k: item[k] for k in ("title", "entry_path", "excerpt")})
    ranked = [item for _, item in sorted(seen.values(), key=lambda p: -p[0])[:MAX_SOURCES]]
    return {**(out or {}), "status": "ok" if ranked else "no_source",
            "sources": [{"citation": i, **item} for i, item in enumerate(ranked, 1)]}


def answer(zim, question):
    value = gather(zim, question)
    sources = value["sources"]
    if not sources:
        value["answer"] = ("Précise le sujet de ta question." if value["status"] == "clarify" else
                           "Je n’ai pas trouvé de passage suffisamment pertinent dans cette édition de Wikipédia.")
        return value
    item = sources[0]
    value["selection"] = "lexical"
    value["answer"] = f'{item["excerpt"]} [{item["citation"]}]'
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zim", required=True, type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(MAX_QUERY_BYTES + 1)
        if not raw or len(raw) > MAX_QUERY_BYTES:
            raise SearchError("Question vide ou supérieure à 512 octets.")
        question = raw.decode("utf-8").strip()
        if not question or any(unicodedata.category(c).startswith("C") for c in question):
            raise SearchError("Une seule ligne UTF-8 est autorisée.")
        value = answer(args.zim, question)
        if args.json:
            print(json.dumps(value, ensure_ascii=False))
        else:
            print(("Extrait trouvé : " if value["sources"] else "") + value["answer"])
            if value["sources"]:
                print(f'\nSource locale : {value["archive"]} ({value["archive_uuid"]})')
                for item in value["sources"]:
                    print(f'[{item["citation"]}] {item["title"]} — {item["entry_path"]}')
    except (SearchError, UnicodeError, OSError, RuntimeError, ValueError):
        print("JARVIS : question invalide, ou fichier ZIM local/index plein texte inaccessible.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
