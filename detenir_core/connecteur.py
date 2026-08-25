import os

from .fichiers_systeme import est_fichier_systeme_non_significatif

DOSSIERS_IGNORES = {
    "__MACOSX", ".git", ".svn", "__pycache__",
    "tmp", "app", "__redist", "commonappdata",
    "_commonredist", "redist", "directx", "vcredist",
}

def scanner_dossier(dossier_source):
    """Parcourt un dossier et retourne la liste des chemins relatifs valides,
    en excluant les fichiers système et les ressources d'installeur (pas le jeu lui-même)."""
    fichiers_trouves = []
    if not os.path.exists(dossier_source):
        return fichiers_trouves

    for racine, dossiers, fichiers in os.walk(dossier_source):
        dossiers[:] = [
            d for d in dossiers
            if d not in DOSSIERS_IGNORES and d.lower() not in DOSSIERS_IGNORES and not d.startswith('.')
        ]
        for f in fichiers:
            if est_fichier_systeme_non_significatif(f) or f.startswith('.'):
                continue
            chemin_abs = os.path.join(racine, f)
            chemin_rel = os.path.relpath(chemin_abs, dossier_source)
            fichiers_trouves.append(chemin_rel.replace('\\', '/'))

    return fichiers_trouves
