"""Copie vérifiée d'un Exemplaire vers un emplacement choisi."""

import os
import shutil
import tempfile

from .audit import auditer_exemplaire


def _est_dans(chemin, racine):
    try:
        return os.path.commonpath([racine, chemin]) == racine
    except ValueError:
        return False


def _taille_dossier(dossier):
    taille = 0
    for racine, dossiers, fichiers in os.walk(dossier, followlinks=False):
        for nom in dossiers + fichiers:
            if os.path.islink(os.path.join(racine, nom)):
                raise ValueError("La matérialisation refuse les liens symboliques.")
        for nom in fichiers:
            taille += os.path.getsize(os.path.join(racine, nom))
    return taille


def preparer_copie(dossier_exemplaire, destination_parent):
    """Valide la destination et calcule la place nécessaire sans rien écrire."""
    source = os.path.realpath(os.path.abspath(dossier_exemplaire or ""))
    destination = os.path.realpath(os.path.abspath(destination_parent or ""))
    if not os.path.isdir(source):
        raise ValueError("Le dossier de l’Exemplaire est introuvable.")
    if not destination_parent or not os.path.isdir(destination):
        raise ValueError("Choisis un dossier de destination accessible.")
    if not os.access(destination, os.R_OK | os.W_OK | os.X_OK):
        raise PermissionError("Le dossier de destination n’est pas accessible en écriture.")
    if destination == source or _est_dans(destination, source):
        raise ValueError("La destination ne peut pas se trouver dans l’Exemplaire.")

    nom = os.path.basename(source)
    cible = os.path.join(destination, nom)
    if os.path.lexists(cible):
        raise FileExistsError(f"La destination contient déjà « {nom} ».")

    taille = _taille_dossier(source)
    espace = shutil.disk_usage(destination)
    return {
        "succes": True,
        "source": source,
        "destination": destination,
        "cible": cible,
        "taille_octets": taille,
        "espace_libre_octets": espace.free,
        "espace_total_octets": espace.total,
        "pret": espace.free >= taille,
        "message": (
            "La copie vérifiée peut être créée. L’original restera géré par Détenir."
            if espace.free >= taille
            else "L’espace disponible est insuffisant pour cette copie."
        ),
    }


def materialiser_copie(dossier_exemplaire, destination_parent, exemplaire=None, progress_callback=None):
    """Copie un bag via un staging local puis vérifie son intégrité avant publication."""
    preparation = preparer_copie(dossier_exemplaire, destination_parent)
    if not preparation["pret"]:
        raise OSError("Espace disque insuffisant pour matérialiser cet Exemplaire.")

    source = preparation["source"]
    destination = preparation["destination"]
    cible = preparation["cible"]
    informations = exemplaire if isinstance(exemplaire, dict) else {}
    identifiant = informations.get("id", "")
    titre = informations.get("titre") or os.path.basename(source)

    if progress_callback:
        progress_callback("Contrôle de l’Exemplaire original…", 1, 4)
    rapport_source = auditer_exemplaire({
        "id": identifiant,
        "titre": titre,
        "dossier_exemplaire": source,
    })
    if rapport_source.get("statut") != "sain":
        raise RuntimeError(
            "L’Exemplaire original doit être sain avant la copie : "
            + rapport_source.get("resume", "contrôle impossible")
        )

    staging = tempfile.mkdtemp(
        prefix=f".{os.path.basename(source)}.materialisation-",
        dir=destination,
    )
    publie = False
    try:
        if progress_callback:
            progress_callback("Copie de l’Exemplaire…", 2, 4)
        # Les Exemplaires produits par Détenir ne contiennent pas de liens.
        # La vérification préalable évite qu'une copie suive une cible externe.
        _taille_dossier(source)
        shutil.copytree(source, staging, dirs_exist_ok=True, copy_function=shutil.copy2)

        if progress_callback:
            progress_callback("Vérification de la copie…", 3, 4)
        rapport_staging = auditer_exemplaire({
            "id": identifiant,
            "titre": titre,
            "dossier_exemplaire": staging,
        })
        if rapport_staging.get("statut") != "sain":
            raise RuntimeError(
                "La copie n’a pas passé le contrôle d’intégrité : "
                + rapport_staging.get("resume", "contrôle impossible")
            )

        if os.path.lexists(cible):
            raise FileExistsError(f"La destination contient déjà « {os.path.basename(cible)} ».")
        os.replace(staging, cible)
        publie = True

        rapport_final = auditer_exemplaire({
            "id": identifiant,
            "titre": titre,
            "dossier_exemplaire": cible,
        })
        if rapport_final.get("statut") != "sain":
            raise RuntimeError("La copie publiée n’est pas saine.")
        if progress_callback:
            progress_callback("Copie vérifiée créée.", 4, 4)
        return {
            "succes": True,
            "destination": cible,
            "taille_octets": preparation["taille_octets"],
            "rapport": rapport_final,
            "message": "Copie vérifiée créée. L’original reste dans Détenir.",
        }
    except Exception:
        if publie and os.path.isdir(cible):
            shutil.rmtree(cible, ignore_errors=True)
        raise
    finally:
        if os.path.isdir(staging):
            shutil.rmtree(staging, ignore_errors=True)
