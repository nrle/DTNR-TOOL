"""Contrat physique stable des Exemplaires produits par Détenir.

Les types de composants restent historiques et sémantiques afin que les
anciens Exemplaires continuent d'être lisibles. Seul leur dossier physique
change pour les nouvelles constructions.
"""

STRUCTURE_VERSION = 2
CHAMP_VERSION_BAGIT = "Detenir-Structure-Version"

CATEGORIES_PHYSIQUES_V2 = {
    "fondamental": "Jeu",
    "officiel": "Jeu",
    "documentaire": "Documentation",
    "media": "Médias",
    "communautaire": "Mods",
    "memoire": "Bonus",
}

LIBELLES_CATEGORIES = {
    "fondamental": "Jeu",
    "officiel": "Bonus officiels",
    "documentaire": "Documentation",
    "media": "Médias",
    "communautaire": "Mods",
    "memoire": "Bonus",
}


def dossier_physique(type_composant, version=STRUCTURE_VERSION):
    """Retourne le dossier payload sans modifier le type métier du composant."""
    if int(version or 1) >= 2:
        return CATEGORIES_PHYSIQUES_V2.get(type_composant, str(type_composant))
    return str(type_composant)


def lire_moi(titre):
    """Document d'accueil bilingue, autonome et protégé par le tagmanifest."""
    titre = str(titre or "cet Exemplaire")
    return f"""# Lire cet Exemplaire / Understanding this Exemplar

## Français — {titre}

Les fichiers préservés se trouvent dans `data/` : le jeu dans `Jeu/`, les
documents dans `Documentation/`, les visuels dans `Médias/`, et les éventuels
compléments dans `Bonus/` ou `Mods/`. Seuls les dossiers utiles sont présents.

Ce dossier suit le format d’archive BagIt. Les fichiers `bagit.txt`,
`bag-info.txt`, `manifest-*.txt` et `tagmanifest-*.txt` servent à vérifier son
intégrité : ne les supprimez pas et ne les renommez pas.

`PASSEPORT.md` décrit le contenu et ses sources. `JOURNAL.md` retrace les
opérations durables. Pour contrôler l’Exemplaire, ouvrez Détenir puis utilisez
« Vérifier l’exemplaire ».

## English — {titre}

Preserved files are under `data/`: the game in `Jeu/`, documents in
`Documentation/`, media in `Médias/`, and optional additions in `Bonus/` or
`Mods/`. Only folders that contain selected material are present. These stable
physical names do not depend on the Détenir interface language.

This folder follows the BagIt archival format. `bagit.txt`, `bag-info.txt`,
`manifest-*.txt`, and `tagmanifest-*.txt` are used to verify its integrity: do
not delete or rename them.

`PASSEPORT.md` describes the content and its sources. `JOURNAL.md` records
durable operations. To check this Exemplar, open Détenir and choose “Check
exemplar”.
"""
