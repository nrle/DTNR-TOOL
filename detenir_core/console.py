"""Console d'activité en mémoire pour l'interface Détenir.

Ce module ne lit ni n'écrit aucun fichier. Il fournit un flux borné
d'événements humains, distinct du JOURNAL.md durable des Exemplaires.
"""

from collections import deque
from copy import deepcopy
from datetime import datetime
import re
import threading


NIVEAUX_CONSOLE = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "SUCCESS"})
CATEGORIES_CONSOLE = frozenset({
    "application",
    "analyse",
    "creation",
    "audit",
    "versions",
    "restauration",
    "materialisation",
    "maintenance",
    "metadata",
    "external_tool",
})

_CLE_SECRETE = re.compile(
    r"(?i)(password|passwd|mot[_ -]?de[_ -]?passe|token|api[_ -]?key|secret|cookie|authorization)"
)
_SECRET_DANS_TEXTE = re.compile(
    r"(?i)([\"']?(?:--)?(?:password|passwd|mot[_ -]?de[_ -]?passe|token|api[_ -]?key|secret|cookie|authorization)[\"']?)"
    r"(\s*(?:[:=]|\s)\s*)([\"']?)([^\s,;}\]\"']+)([\"']?)"
)
_JETON_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_IDENTIFIANTS_URL = re.compile(r"(?P<scheme>https?://)[^/@\s:]+:[^/@\s]+@")
_LONGUEUR_TEXTE_MAX = 4000


def _nettoyer_texte(valeur):
    texte = str(valeur)
    # Masquer d'abord le couple Bearer + jeton évite que le filtre de clé
    # ne consomme que le mot « Bearer » en laissant le jeton visible.
    texte = _JETON_BEARER.sub("Bearer [MASQUÉ]", texte)
    texte = _SECRET_DANS_TEXTE.sub(
        lambda correspondance: (
            f"{correspondance.group(1)}{correspondance.group(2)}"
            f"{correspondance.group(3)}[MASQUÉ]{correspondance.group(5)}"
        ),
        texte,
    )
    texte = _IDENTIFIANTS_URL.sub(r"\g<scheme>[MASQUÉ]@", texte)
    if len(texte) > _LONGUEUR_TEXTE_MAX:
        return texte[:_LONGUEUR_TEXTE_MAX] + "… [tronqué]"
    return texte


def sanitiser_console(valeur, cle=None):
    """Masque les secrets usuels sans exposer ou interpréter leur contenu."""
    if cle is not None and _CLE_SECRETE.search(str(cle)):
        return "[MASQUÉ]"
    if isinstance(valeur, dict):
        return {
            str(nom): sanitiser_console(contenu, cle=nom)
            for nom, contenu in valeur.items()
        }
    if isinstance(valeur, (list, tuple, set)):
        return [sanitiser_console(contenu) for contenu in valeur]
    if valeur is None or isinstance(valeur, (bool, int, float)):
        return valeur
    return _nettoyer_texte(valeur)


class ConsoleBuffer:
    """Flux d'événements chronologique, thread-safe et strictement borné."""

    def __init__(self, max_entries=1000):
        taille = int(max_entries)
        if taille < 1:
            raise ValueError("La Console doit pouvoir conserver au moins une entrée")
        self.max_entries = taille
        self._entries = deque(maxlen=taille)
        self._next_id = 1
        self._lock = threading.RLock()

    def add(self, level, category, message, details=None, operation_id=None):
        niveau = str(level or "INFO").upper()
        categorie = str(category or "application").lower()
        if niveau not in NIVEAUX_CONSOLE:
            raise ValueError(f"Niveau de Console inconnu : {niveau}")
        if categorie not in CATEGORIES_CONSOLE:
            raise ValueError(f"Catégorie de Console inconnue : {categorie}")

        with self._lock:
            entree = {
                "id": self._next_id,
                "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                "level": niveau,
                "category": categorie,
                "message": sanitiser_console(message),
            }
            if details not in (None, "", {}, []):
                entree["details"] = sanitiser_console(details)
            if operation_id:
                entree["operation_id"] = sanitiser_console(operation_id)
            self._next_id += 1
            self._entries.append(entree)
            return deepcopy(entree)

    def get_entries(self, after_id=0, limit=200, level=None, category=None):
        try:
            dernier_id = max(0, int(after_id or 0))
        except (TypeError, ValueError):
            dernier_id = 0
        try:
            limite = int(limit)
        except (TypeError, ValueError):
            limite = 200
        limite = min(max(limite, 1), 500)

        niveau = str(level).upper() if level else None
        categorie = str(category).lower() if category else None
        if niveau and niveau not in NIVEAUX_CONSOLE:
            return []
        if categorie and categorie not in CATEGORIES_CONSOLE:
            return []

        with self._lock:
            selection = [
                entree for entree in self._entries
                if entree["id"] > dernier_id
                and (not niveau or entree["level"] == niveau)
                and (not categorie or entree["category"] == categorie)
            ]
            # Sans curseur, l'interface demande les dernières entrées. Avec
            # un curseur, elle consomme le flux suivant par lots successifs.
            lot = selection[-limite:] if dernier_id == 0 else selection[:limite]
            return deepcopy(lot)

    def clear(self):
        with self._lock:
            nombre = len(self._entries)
            self._entries.clear()
            return nombre

    def __len__(self):
        with self._lock:
            return len(self._entries)
