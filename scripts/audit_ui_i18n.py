#!/usr/bin/env python3
"""Repère les chaînes françaises visibles non couvertes par l'i18n frontend.

L'heuristique analyse aussi les template literals et leurs interpolations. Elle
ne cherche pas à remplacer un parseur JavaScript, mais refuse de déclarer
l'interface propre lorsqu'une structure dynamique connue n'a ni modèle de
catalogue ni traitement explicite.
"""

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UI_FILES = [
    ROOT / "static/index.html",
    *(path for path in (ROOT / "static/js").rglob("*.js") if path.name != "i18n.js"),
]
FRENCH_MARKERS = re.compile(
    r"[àâçéèêëîïôùûüÿœ]|\b(?:Accueil|Bibliothèque|Créer|Analyser|Paramètres|"
    r"Exemplaire|Aucun|Choisir|Supprimer|Erreur|Données|Maintenance|Confiance|"
    r"Langue|Exécutable|Prévisualisation|Créés|Modifiés|Supprimés|Audit de)\b",
    re.IGNORECASE,
)
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
LINE_COMMENT = re.compile(r"(^|\s)//.*$", re.MULTILINE)
QUOTED_STRING = re.compile(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"")
TEMPLATE_STRING = re.compile(r"`((?:\\.|[^`\\])*)`", re.DOTALL)
HTML_TAG = re.compile(r"<[^>]*>")


INTENTIONAL = {
    "Réponse de bibliothèque invalide",
    "prévisualisation impossible", "exécution impossible", "opération impossible",
    "échec inconnu", "création impossible", "métadonnées indisponibles",
    "Développeur de démonstration", "Exemplaire remplacé le", "Exemplaire créé le",
    "Jeu", "Documentation", "Médias", "Bonus", "Mods", "Détenir", "supprimé",
}
HANDLED_DYNAMIC_FRAGMENTS = {
    "Audit de": (ROOT / "static/js/views/console.js", "console.audit_named"),
}


def _catalog_patterns(values):
    patterns = []
    for value in values:
        escaped = re.escape(value.strip())
        escaped = re.sub(r"\\\{[a-zA-Z0-9_]+\\\}", r".+?", escaped)
        patterns.append(re.compile(rf"^{escaped}$"))
    return patterns


def _segments(text):
    text = _replace_interpolations(text)
    text = HTML_TAG.sub("\n", text)
    for segment in re.split(r"[\r\n]+", text):
        segment = re.sub(r"\s+", " ", segment).strip(" \t,;|>")
        if segment:
            yield segment


def _replace_interpolations(text):
    output = []
    index = 0
    while index < len(text):
        if not text.startswith("${", index):
            output.append(text[index])
            index += 1
            continue
        depth = 1
        cursor = index + 2
        quote = None
        escaped = False
        while cursor < len(text) and depth:
            character = text[cursor]
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif quote:
                if character == quote:
                    quote = None
            elif character in "'\"`":
                quote = character
            elif character == "{":
                depth += 1
            elif character == "}":
                depth -= 1
            cursor += 1
        output.append("{value}")
        index = cursor
    return "".join(output)


def _strings(source):
    for match in TEMPLATE_STRING.finditer(source):
        yield match.start(), match.group(1)
    for line_start, line in _lines_with_offsets(source):
        if "console.error" in line:
            continue
        for match in QUOTED_STRING.finditer(line):
            absolute = line_start + match.start()
            yield absolute, match.group(0)[1:-1]


def _lines_with_offsets(source):
    offset = 0
    for line in source.splitlines(keepends=True):
        yield offset, line
        offset += len(line)


def candidates():
    french = json.loads((ROOT / "static/locales/fr.json").read_text(encoding="utf-8"))
    english = json.loads((ROOT / "static/locales/en.json").read_text(encoding="utf-8"))
    values = {value.strip() for value in french.values() if isinstance(value, str)}
    patterns = _catalog_patterns(values)
    handled_sources = {
        fragment: path.read_text(encoding="utf-8")
        for fragment, (path, _key) in HANDLED_DYNAMIC_FRAGMENTS.items()
    }
    found = []
    for path in UI_FILES:
        source = path.read_text(encoding="utf-8")
        searchable = LINE_COMMENT.sub("", BLOCK_COMMENT.sub("", source))
        for offset, raw_text in _strings(searchable):
            line_number = searchable.count("\n", 0, offset) + 1
            line_start = searchable.rfind("\n", 0, offset) + 1
            line_end = searchable.find("\n", offset)
            line = searchable[line_start:line_end if line_end >= 0 else None]
            for text in _segments(raw_text):
                if not FRENCH_MARKERS.search(text) or text in INTENTIONAL:
                    continue
                if any(call in line for call in ("DetenirI18n.t(", "traduire(", "traduireCreation(")):
                    continue
                if "${" in text or re.search(r"\b(?:const|return|esc|state|function)\b|\?|['\"}]", text):
                    continue
                if re.fullmatch(r"[a-z0-9_ {}-]+", text, re.IGNORECASE):
                    continue
                if text in values or any(pattern.fullmatch(text) for pattern in patterns):
                    continue
                handled = False
                for fragment, (_handler_path, key) in HANDLED_DYNAMIC_FRAGMENTS.items():
                    if text.startswith(fragment) and key in french and key in english:
                        if key in handled_sources[fragment]:
                            handled = True
                            break
                if handled:
                    continue
                if re.fullmatch(r"[a-z0-9_./#-]+", text, re.IGNORECASE):
                    continue
                found.append((path.relative_to(ROOT), line_number, text))
    return found


if __name__ == "__main__":
    results = candidates()
    if results:
        for path, line, text in results:
            print(f"{path}:{line}: {text}")
        raise SystemExit(1)
    else:
        print("Aucune chaîne UI française candidate après analyse des templates dynamiques.")
