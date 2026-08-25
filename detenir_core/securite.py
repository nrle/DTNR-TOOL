"""Contrôles communs pour les opérations disque sensibles."""
import os


def verifier_chemin_dans_racine(path, racine, *, autoriser_racine=False):
    """Résout ``path`` et garantit qu'il reste dans ``racine``.

    Ce garde-fou générique sert aux opérations de maintenance qui ne portent
    pas sur un Exemplaire. Il ne crée rien et ne suit pas volontairement un
    chemin hors de la racine autorisée.
    """
    if not path or not racine:
        raise ValueError("Chemin ou racine manquant")
    racine_reelle = os.path.realpath(os.path.abspath(racine))
    candidat = os.path.realpath(os.path.abspath(path))
    try:
        autorise = os.path.commonpath([racine_reelle, candidat]) == racine_reelle
    except ValueError as erreur:
        raise ValueError("Chemin invalide") from erreur
    if not autorise or (candidat == racine_reelle and not autoriser_racine):
        raise ValueError("Opération refusée hors de la racine autorisée")
    return candidat


def racine_exemplaires(racine_donnees):
    """Retourne la racine réelle des exemplaires gérés par Détenir."""
    return os.path.realpath(os.path.join(os.path.abspath(racine_donnees), "exemplaires"))


def verifier_chemin_exemplaire_autorise(path, racine_donnees):
    """Refuse tout chemin hors de ``<racine_donnees>/exemplaires``.

    La résolution réelle empêche également qu'un lien symbolique placé dans
    cette racine désigne un dossier extérieur. Cette fonction ne crée ni ne
    modifie de fichier ; les appelants restent responsables de vérifier que
    la cible existe lorsque leur opération l'exige.
    """
    if not path:
        raise ValueError("Chemin d’exemplaire manquant")
    racine = racine_exemplaires(racine_donnees)
    candidat = os.path.realpath(os.path.abspath(path))
    try:
        autorise = os.path.commonpath([racine, candidat]) == racine
    except ValueError as erreur:
        raise ValueError("Chemin d’exemplaire invalide") from erreur
    if not autorise or candidat == racine:
        raise ValueError("Opération refusée hors de l’espace d’exemplaires Détenir")
    return candidat
