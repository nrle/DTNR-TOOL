import os
import json
import re
from .connecteur import scanner_dossier
from .modeles import Source, creer_plan_composition
from .sources import detecter_sources

INDICATEURS_DEPENDANCE = {
    "steam_api.dll": "Steam (steam_api.dll détecté)",
    "steam_api64.dll": "Steam (steam_api64.dll détecté)",
    "eossdk-win32-shipping.dll": "Epic Online Services (EOSSDK détecté)",
    "eossdk-win64-shipping.dll": "Epic Online Services (EOSSDK détecté)",
}

def detecter_dependances(fichiers):
    trouves = set()
    for f in fichiers:
        nom = os.path.basename(f).lower()
        if nom in INDICATEURS_DEPENDANCE:
            trouves.add(INDICATEURS_DEPENDANCE[nom])
    return sorted(trouves)

def trouver_manifeste_gog(fichiers):
    """Retourne un manifeste GOG déterministe lorsque son contenu est inaccessible."""
    candidats = sorted(
        f for f in fichiers
        if os.path.basename(f).lower().startswith("goggame-")
        and os.path.basename(f).lower().endswith(".info")
    )
    return candidats[0] if candidats else None


def trouver_manifeste_gog_principal(dossier_source, fichiers):
    """Identifie le jeu racine grâce à rootGameId, indépendamment de l'ordre du scan."""
    candidats = [
        relatif for relatif in fichiers
        if os.path.basename(relatif).lower().startswith("goggame-")
        and os.path.basename(relatif).lower().endswith(".info")
    ]
    premier_valide = None
    for relatif in sorted(candidats):
        manifeste = lire_manifeste_gog(dossier_source, relatif)
        if not isinstance(manifeste, dict):
            continue
        premier_valide = premier_valide or relatif
        identifiant = str(manifeste.get("gameId") or manifeste.get("gameid") or "")
        racine = str(manifeste.get("rootGameId") or identifiant)
        if identifiant and identifiant == racine:
            return relatif
    return premier_valide or trouver_manifeste_gog(fichiers)

def lire_manifeste_gog(dossier_source, chemin_relatif):
    try:
        with open(os.path.join(dossier_source, chemin_relatif), encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return None

def lire_acf(chemin):
    """Lit un fichier .acf Steam (format VDF, pas JSON) et en extrait les champs simples."""
    try:
        with open(chemin, encoding="utf-8", errors="ignore") as fp:
            contenu = fp.read()
        paires = dict(re.findall(r'"(\w+)"\s+"([^"]*)"', contenu))
        return paires if "appid" in paires else None
    except Exception:
        return None


def detecter_manifeste_steam(dossier_jeu):
    """Cherche un appmanifest_*.acf dans steamapps/, en remontant depuis
    steamapps/common/<jeu>/ (structure standard de Steam), et vérifie
    qu'il correspond bien à ce dossier précis via 'installdir'."""
    nom_dossier_jeu = os.path.basename(os.path.normpath(dossier_jeu))
    steamapps_probable = os.path.dirname(os.path.dirname(os.path.normpath(dossier_jeu)))

    if not os.path.isdir(steamapps_probable):
        return None

    for f in os.listdir(steamapps_probable):
        if f.startswith("appmanifest_") and f.endswith(".acf"):
            data = lire_acf(os.path.join(steamapps_probable, f))
            if data and data.get("installdir") == nom_dossier_jeu:
                return data
    return None

def executable_principal(manifeste):
    if not manifeste:
        return None
    for tache in manifeste.get("playTasks", []):
        if tache.get("isPrimary"):
            return tache.get("path")
    return None

def analyser(dossier_source, progress_callback=None):
    """Analyse les fichiers d'un dossier et génère un plan d'exemplaire."""
    if progress_callback:
        progress_callback("Scan du dossier…", 1, 3)
    fichiers = scanner_dossier(dossier_source)
    nom_dossier = os.path.basename(os.path.normpath(dossier_source))

    # Détection GOG en priorité, avant la classification heuristique
    chemin_manifeste = trouver_manifeste_gog_principal(dossier_source, fichiers)
    if progress_callback and chemin_manifeste:
        progress_callback("Lecture du manifeste…", 2, 3)
    manifeste = lire_manifeste_gog(dossier_source, chemin_manifeste) if chemin_manifeste else None
    exe_principal = executable_principal(manifeste)

    manifeste_steam = None if manifeste else detecter_manifeste_steam(dossier_source)

    sources_donnees = detecter_sources(
        dossier_source,
        fichiers,
        manifeste_steam=manifeste_steam,
    )
    source_epic = next(
        (item for item in sources_donnees if item.get("plateforme") == "epic"),
        None,
    )
    source_installateur_gog = next(
        (item for item in sources_donnees if item.get("source_type") == "offline_installer"),
        None,
    )
    source_gog_probable = next(
        (item for item in sources_donnees if item.get("source_type") == "probable_gog_installer"),
        None,
    )
    source_installateur_local = next(
        (item for item in sources_donnees if item.get("source_type") == "local_installer"),
        None,
    )
    source_executable_inconnu = next(
        (item for item in sources_donnees if item.get("source_type") == "unknown_executable"),
        None,
    )
    meta_epic = (
        source_epic.get("donnees_locales", {}).get("metadonnees", {})
        if source_epic else {}
    )

    titre_par_defaut = nom_dossier.replace('_', ' ').replace('-', ' ').title()
    if manifeste:
        titre = manifeste.get("name", titre_par_defaut)
        source = "GOG (manifeste détecté automatiquement)"
    elif manifeste_steam:
        titre = manifeste_steam.get("name", titre_par_defaut)
        source = f"Steam (appid {manifeste_steam.get('appid', '?')}, manifeste .acf détecté)"
    elif source_epic:
        titre = meta_epic.get("titre", titre_par_defaut)
        source = "Epic Games Store (manifeste détecté automatiquement)"
    elif source_installateur_gog:
        titre = titre_par_defaut
        source = "GOG (installateur offline détecté par métadonnées internes)"
    elif source_gog_probable:
        titre = titre_par_defaut
        source = "GOG probable (installateur à confirmer)"
    elif source_installateur_local:
        titre = titre_par_defaut
        source = "Installateur local non identifié"
    elif source_executable_inconnu:
        titre = titre_par_defaut
        source = "Exécutable local non identifié"
    else:
        titre = titre_par_defaut
        source = "Dossier local non identifié"

    if progress_callback:
        progress_callback("Classification des fichiers…", 3 if chemin_manifeste else 2, 3 if chemin_manifeste else 2)
    composants = []
    source_objects = []
    for entry in sources_donnees:
        source_obj = Source.from_legacy(entry)
        if source_obj:
            source_objects.append(source_obj)

    if not source_objects:
        source_objects.append(Source(
            id="source_legacy_001",
            name=source,
            type="legacy",
            platform="unknown",
            detected_by="legacy",
            confidence="unknown",
            metadata={"legacy": True},
        ))

    for f in fichiers:
        nom_f_base = os.path.basename(f)
        if nom_f_base.startswith("goggame-"):
            continue

        ext = os.path.splitext(f)[1].lower()
        nom_f = nom_f_base.lower()
        est_exe_principal = exe_principal is not None and f.replace("\\", "/") == exe_principal.replace("\\", "/")

        if ext in ['.exe', '.bin', '.iso', '.cue', '.rom', '.app', '.pkg', '.dmg', '.msi', '.deb', '.rpm'] or any(k in nom_f for k in ['installer', 'setup', 'install']):
            comp_type = 'fondamental'
            obligatoire = True
        elif ext in ['.sav', '.save']:
            comp_type = 'memoire'
            obligatoire = False
        elif ext in ['.pdf', '.txt', '.doc', '.docx', '.rtf', '.epub'] or any(k in nom_f for k in ['manual', 'lisezmoi', 'readme', 'guide']):
            comp_type = 'documentaire'
            obligatoire = False
        elif ext in ['.jpg', '.jpeg', '.png', '.bmp', '.mp4', '.mp3', '.flac', '.ogg', '.wav', '.ttf', '.otf'] or any(k in nom_f for k in ['wallpaper', 'avatar', 'art', 'soundtrack']):
            comp_type = 'media'
            obligatoire = False
        elif ext == '.zip':
            if any(k in nom_f for k in ['art', 'wallpaper', 'avatar', 'ost', 'soundtrack', 'media']):
                comp_type = 'media'
            elif any(k in nom_f for k in ['manual', 'doc', 'guide']):
                comp_type = 'documentaire'
            else:
                comp_type = 'officiel'
            obligatoire = False
        else:
            comp_type = 'officiel'
            obligatoire = False

        if est_exe_principal:
            comp_type = 'fondamental'
            obligatoire = True

        composant = {
            "nom": f,
            "chemin": f,
            "type": comp_type,
            "provenance": source,
            "obligatoire": obligatoire,
            "checked": True,
        }
        if source_objects:
            composant["source_id"] = source_objects[0].id
            composant["source_name"] = source_objects[0].name
        composants.append(composant)

    dependances = detecter_dependances(fichiers)
    plan_legacy = {
        "dossier_source": dossier_source,
        "oeuvre": {
            "titre": titre,
            "developpeur": "Éditeur / Développeur Inconnu"
        },
        "source": source,
        "statut": "part" if dependances else "full",
        "dependances_detectees": dependances,
        "sources_donnees": sources_donnees,
        "composants": composants,
        "sources": [source.to_legacy() for source in source_objects],
    }
    return plan_legacy
