#!/usr/bin/env python3
"""Read-only, bounded text retrieval from an operator-selected local ZIM archive."""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import unicodedata

MAX_QUERY_BYTES = 512
MAX_RESULTS = 5
MAX_ARTICLE_BYTES = 1024 * 1024
MAX_EXCERPT = 480
SKIP_TAGS = {"script", "style", "noscript", "template", "nav", "footer", "head"}
BREAK_TAGS = {"p", "div", "section", "li", "h1", "h2", "h3", "h4", "br", "blockquote", "tr"}


class SearchError(Exception):
    """Fixed diagnostic safe to show in the terminal."""


def visible(text):
    return " ".join("".join(
        char if not unicodedata.category(char).startswith("C") else " "
        for char in text
    ).split())


class ArticleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.hidden.append(tag)
        elif not self.hidden and tag in BREAK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag in BREAK_TAGS:
            self.parts.append("\n")

    def handle_data(self, text):
        if not self.hidden:
            self.parts.append(text)


def excerpt(item, query):
    kind = item.mimetype.split(";", 1)[0].strip().lower()
    if kind not in {"text/html", "application/xhtml+xml", "text/plain"}:
        return None
    if item.size > MAX_ARTICLE_BYTES:
        return None
    article = bytes(item.content).decode("utf-8", errors="replace")
    if kind != "text/plain":
        parser = ArticleText()
        parser.feed(article)
        parser.close()
        article = "".join(parser.parts)
    passages = [clean for part in article.splitlines() if (clean := visible(part))]
    if not passages:
        return None
    terms = set(re.findall(r"[^\W_]+", query.casefold()))
    best = max(
        passages,
        key=lambda text: (len(terms.intersection(re.findall(r"[^\W_]+", text.casefold()))),
                          len(text) >= 60),
    )
    if len(best) <= MAX_EXCERPT:
        return best
    # Keep one contiguous excerpt. Prefer starting near the first matching query term.
    match = next((token for token in re.finditer(r"[^\W_]+", best)
                  if token.group().casefold() in terms), None)
    start = max(0, match.start() - MAX_EXCERPT // 3) if match else 0
    if start:
        space = best.rfind(" ", 0, start)
        if space >= 0:
            start = space + 1
    end = min(len(best), start + MAX_EXCERPT - 2)
    if end < len(best):
        space = best.rfind(" ", start, end)
        if space > start:
            end = space
    return ("…" if start else "") + best[start:end] + ("…" if end < len(best) else "")


def search(path, query, limit):
    try:
        from libzim.reader import Archive
        from libzim.search import Query, Searcher
    except ImportError as error:
        raise SearchError("libzim absent : voir KIWIX.md pour l'installation hors exécution.") from error
    if path.suffix.casefold() != ".zim" or not path.is_file():
        raise SearchError("Fichier local .zim introuvable ou invalide.")
    archive = Archive(path)
    if not archive.has_fulltext_index:
        raise SearchError("Cette archive n'a pas d'index plein texte ; utiliser une édition ZIM indexée.")
    matches = Searcher(archive).search(Query().set_query(query))
    results = []
    seen = set()
    for hit in matches.get_results(0, limit * 3):
        try:
            entry = archive.get_entry_by_path(hit.path)
            key = entry.path
            if (not key or key in seen or len(key) > 1024
                    or any(unicodedata.category(char).startswith("C") for char in key)):
                continue
            title = visible(entry.title)[:200]
            if not title:
                continue
            passage = excerpt(entry.get_item(), query)
        except (KeyError, RuntimeError, ValueError):
            continue
        if not passage:
            continue
        seen.add(key)
        results.append({"citation": len(results) + 1, "title": title, "entry_path": key, "excerpt": passage})
        if len(results) == limit:
            break
    return {
        "status": "ok" if results else "no_extractable_results",
        "archive": visible(path.name)[:255],
        "archive_uuid": str(archive.uuid),
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zim", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=3, choices=range(1, MAX_RESULTS + 1))
    args = parser.parse_args()
    raw = sys.stdin.buffer.read(MAX_QUERY_BYTES + 1)
    if not raw or len(raw) > MAX_QUERY_BYTES:
        print("JARVIS ZIM : requête vide ou supérieure à 512 octets.", file=sys.stderr)
        return 2
    try:
        query = raw.decode("utf-8").strip()
        if not query or any(unicodedata.category(char).startswith("C") for char in query):
            raise SearchError("La recherche doit tenir sur une ligne UTF-8 sans caractère de contrôle.")
        result = search(args.zim, query, args.limit)
    except SearchError as error:
        print(f"JARVIS ZIM : {error}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError):
        print("JARVIS ZIM : lecture de l'archive, de son index ou de la requête impossible.", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
