import hashlib
import json
import os
import sys


def lire_manifeste(chemin):
    """Lit un manifeste texte Epic .item/.manifest et empreinte sa preuve."""
    try:
        with open(chemin, "rb") as fichier:
            contenu = fichier.read()
        manifeste = json.loads(contenu.decode("utf-8-sig"))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(manifeste, dict):
        return None
    return manifeste, hashlib.sha256(contenu).hexdigest()


def normaliser_chemin(chemin):
    """Compare également les chemins Windows lorsque Détenir est testé ailleurs."""
    return str(chemin or "").strip().replace("\\", "/").rstrip("/").casefold()


def correspond_au_dossier(manifeste, dossier_source):
    installation = manifeste.get("InstallLocation") or manifeste.get("installLocation")
    return bool(installation) and normaliser_chemin(installation) == normaliser_chemin(
        os.path.abspath(dossier_source)
    )


def repertoires_manifestes():
    """Retourne uniquement les emplacements standards connus du Launcher Epic."""
    candidats = []
    program_data = os.environ.get("PROGRAMDATA")
    if program_data:
        candidats.append(os.path.join(
            program_data, "Epic", "EpicGamesLauncher", "Data", "Manifests"
        ))
    if sys.platform == "darwin":
        candidats.append(os.path.expanduser(os.path.join(
            "~", "Library", "Application Support", "Epic",
            "EpicGamesLauncher", "Data", "Manifests",
        )))
        # Conservé comme emplacement secondaire pour certaines installations
        # partagées du Launcher et d'Unreal Engine.
        candidats.append("/Users/Shared/Epic Games/Launcher/Data/Manifests")
    resultats = []
    for chemin in candidats:
        chemin_absolu = os.path.abspath(chemin)
        if chemin_absolu not in resultats:
            resultats.append(chemin_absolu)
    return resultats


def normaliser(manifeste):
    champs = {
        "titre": manifeste.get("DisplayName") or manifeste.get("displayName"),
        "nom_application": manifeste.get("AppName") or manifeste.get("appName"),
        "identifiant_catalogue": (
            manifeste.get("CatalogItemId") or manifeste.get("catalogItemId")
        ),
        "espace_catalogue": (
            manifeste.get("CatalogNamespace")
            or manifeste.get("Namespace")
            or manifeste.get("namespace")
        ),
        "version": manifeste.get("AppVersion") or manifeste.get("appVersion"),
        "dossier_installation": (
            manifeste.get("InstallLocation") or manifeste.get("installLocation")
        ),
        "executable": (
            manifeste.get("LaunchExecutable") or manifeste.get("launchExecutable")
        ),
        "arguments": manifeste.get("LaunchCommand") or manifeste.get("launchCommand"),
        "emplacement_manifeste": (
            manifeste.get("ManifestLocation") or manifeste.get("manifestLocation")
        ),
        "emplacement_staging": (
            manifeste.get("StagingLocation") or manifeste.get("stagingLocation")
        ),
    }
    return {
        cle: valeur
        for cle, valeur in champs.items()
        if valeur not in (None, "", [], {})
    }


def source_depuis_manifeste(chemin, preuve=None, dossier_source=None):
    lecture = lire_manifeste(chemin)
    if not lecture:
        return None
    manifeste, empreinte = lecture
    if dossier_source and not correspond_au_dossier(manifeste, dossier_source):
        return None
    identifiant = (
        manifeste.get("CatalogItemId")
        or manifeste.get("catalogItemId")
        or manifeste.get("AppName")
        or manifeste.get("appName")
    )
    if not identifiant:
        return None
    return {
        "plateforme": "epic",
        "identifiant": str(identifiant),
        "methode": "manifeste Epic local",
        "preuve": preuve or chemin,
        "confiance": "élevée",
        "donnees_locales": {
            "source": "Manifeste Epic local",
            "empreinte_sha256": empreinte,
            "metadonnees": normaliser(manifeste),
            "manifeste_brut": manifeste,
        },
        "enrichissement": None,
    }


def detecter_manifestes_externes(dossier_source, repertoires=None):
    resultats = []
    for repertoire in repertoires if repertoires is not None else repertoires_manifestes():
        if not os.path.isdir(repertoire):
            continue
        try:
            noms = os.listdir(repertoire)
        except OSError:
            continue
        for nom in noms:
            if not nom.lower().endswith(".item"):
                continue
            chemin = os.path.join(repertoire, nom)
            source = source_depuis_manifeste(
                chemin,
                preuve=os.path.abspath(chemin),
                dossier_source=dossier_source,
            )
            if source:
                resultats.append(source)
    return resultats
