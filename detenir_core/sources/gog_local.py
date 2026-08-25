import hashlib
import json
import os
import re
import shutil
import struct
import subprocess


MANIFESTE_GOG = re.compile(r"^goggame-(\d+)\.info$", re.IGNORECASE)
_GOG_ID_INTERNE = re.compile(
    r"(?:goggame[-_ ]?|(?:game|product)[ _-]?id[^0-9]{0,32})(\d{3,12})",
    re.IGNORECASE,
)
_GOG_URL_ID = re.compile(r"https?://[^\s\x00]*gog\.com/(?:game|games)/[^\s\x00/]+/(\d{3,12})", re.IGNORECASE)
_GOG_URL = re.compile(r"https?://[^\s\x00]*gog\.com", re.IGNORECASE)
_INNO_SIGNATURE = b"Inno Setup Setup Data"
_LECTURE_MAX_OCTETS = 8 * 1024 * 1024
_NOM_INSTALLATEUR_GOG = re.compile(r"^setup_[a-z0-9_]+_.+\(\d+\)\.exe$", re.IGNORECASE)
_CHAMPS_VERSION_PE = (
    "CompanyName", "ProductName", "FileDescription", "ProductVersion",
    "LegalCopyright", "OriginalFilename",
)


def lire_manifeste(chemin):
    """Lit un manifeste GOG et conserve une empreinte de ses octets exacts."""
    try:
        with open(chemin, "rb") as fichier:
            contenu = fichier.read()
        manifeste = json.loads(contenu.decode("utf-8-sig"))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(manifeste, dict):
        return None
    return manifeste, hashlib.sha256(contenu).hexdigest()


def _taches_lancement(manifeste):
    taches = []
    for tache in manifeste.get("playTasks", []):
        if not isinstance(tache, dict):
            continue
        valeurs = {
            cle: tache[cle]
            for cle in ("path", "arguments", "workingDir", "isPrimary", "type")
            if cle in tache
        }
        if valeurs:
            taches.append(valeurs)
    return taches


def normaliser(manifeste):
    identifiant = str(
        manifeste.get("gameId")
        or manifeste.get("gameid")
        or manifeste.get("productId")
        or ""
    )
    racine = str(manifeste.get("rootGameId") or identifiant)
    metadonnees = {
        "titre": manifeste.get("name") or manifeste.get("title"),
        "identifiant_jeu_principal": racine or None,
        "type_produit": "dlc" if identifiant and racine and identifiant != racine else "jeu",
        "version": manifeste.get("version"),
        "langue": manifeste.get("language"),
        "langues": manifeste.get("languages") or manifeste.get("supportedLanguages"),
        "lancement": _taches_lancement(manifeste),
    }
    return {
        cle: valeur
        for cle, valeur in metadonnees.items()
        if valeur not in (None, "", [], {})
    }


def source_depuis_manifeste(chemin, preuve=None):
    lecture = lire_manifeste(chemin)
    if not lecture:
        return None
    manifeste, empreinte = lecture
    correspondance = MANIFESTE_GOG.match(os.path.basename(chemin))
    identifiant = (
        manifeste.get("gameId")
        or manifeste.get("gameid")
        or manifeste.get("productId")
        or (correspondance.group(1) if correspondance else None)
    )
    if not str(identifiant or "").isdigit():
        return None
    return {
        "id": f"gog_installed_{identifiant}",
        "plateforme": "gog",
        "platform": "gog",
        "identifiant": str(identifiant),
        "product_id": str(identifiant),
        "source_type": "installed_game",
        "type": "installed_game",
        "methode": "manifeste GOG local",
        "detected_by": "gog_local_manifest",
        "preuve": preuve or chemin,
        "confiance": "élevée",
        "confidence": "élevée",
        "evidence": ["manifeste_gog_local", f"product_id:{identifiant}"],
        "donnees_locales": {
            "source": "Manifeste GOG local",
            "empreinte_sha256": empreinte,
            "metadonnees": normaliser(manifeste),
            "manifeste_brut": manifeste,
        },
        "enrichissement": None,
    }


def _lire_echantillon(chemin, limite=_LECTURE_MAX_OCTETS):
    """Lit une portion bornée d'un exécutable, sans jamais l'exécuter."""
    try:
        with open(chemin, "rb") as fichier:
            return fichier.read(limite)
    except OSError:
        return b""


def _texte_binaire(contenu):
    """Expose les chaînes ASCII et UTF-16LE présentes dans un binaire PE."""
    if not contenu:
        return ""
    return "\n".join((
        contenu.decode("latin-1", errors="ignore"),
        contenu.decode("utf-16le", errors="ignore"),
        contenu[1:].decode("utf-16le", errors="ignore"),
    ))


def _rva_vers_offset(rva, sections):
    for adresse, taille, brut in sections:
        if adresse <= rva < adresse + max(taille, 1):
            return brut + (rva - adresse)
    return None


def _ressource_version_pe(contenu):
    """Retourne la ressource VERSION d'un PE, sans bibliothèque externe."""
    try:
        if contenu[:2] != b"MZ":
            return b""
        pe = struct.unpack_from("<I", contenu, 0x3C)[0]
        if contenu[pe:pe + 4] != b"PE\0\0":
            return b""
        nombre_sections = struct.unpack_from("<H", contenu, pe + 6)[0]
        taille_optionnel = struct.unpack_from("<H", contenu, pe + 20)[0]
        optionnel = pe + 24
        magic = struct.unpack_from("<H", contenu, optionnel)[0]
        if magic not in (0x10B, 0x20B):
            return b""
        directories = optionnel + (96 if magic == 0x10B else 112)
        rva_ressources, _ = struct.unpack_from("<II", contenu, directories + 16)
        sections = []
        debut_sections = optionnel + taille_optionnel
        for index in range(nombre_sections):
            entree = debut_sections + index * 40
            taille_virtuelle, adresse, taille_brute, brut = struct.unpack_from(
                "<IIII", contenu, entree + 8
            )
            sections.append((adresse, max(taille_virtuelle, taille_brute), brut))
        base = _rva_vers_offset(rva_ressources, sections)
        if base is None:
            return b""

        def entrees(repertoire):
            nommes, identifiants = struct.unpack_from("<HH", contenu, repertoire + 12)
            return [struct.unpack_from("<II", contenu, repertoire + 16 + index * 8)
                    for index in range(nommes + identifiants)]

        courant = base
        for niveau in range(3):
            candidats = entrees(courant)
            if niveau == 0:
                candidats = [item for item in candidats if (item[0] & 0xFFFF) == 16]
            if not candidats:
                return b""
            _, cible = candidats[0]
            offset = base + (cible & 0x7FFFFFFF)
            if cible & 0x80000000:
                courant = offset
                continue
            rva, taille = struct.unpack_from("<II", contenu, offset)
            debut = _rva_vers_offset(rva, sections)
            return contenu[debut:debut + taille] if debut is not None else b""
    except (IndexError, struct.error):
        return b""
    return b""


def lire_version_pe(contenu):
    """Lit les champs VERSIONINFO utiles depuis la ressource PE authentifiée."""
    ressource = _ressource_version_pe(contenu)
    if not ressource:
        return {}
    texte = ressource.decode("utf-16le", errors="ignore")
    resultat = {}
    for champ in _CHAMPS_VERSION_PE:
        index = texte.find(champ + "\0")
        if index < 0:
            continue
        index += len(champ) + 1
        while index < len(texte) and not texte[index].isprintable():
            index += 1
        fin = texte.find("\0", index)
        valeur = texte[index:] if fin < 0 else texte[index:fin]
        valeur = valeur.strip()
        if valeur:
            resultat[champ] = valeur
    return resultat


def _executer_innoextract(executable, options, chemin):
    try:
        return subprocess.run(
            [executable, *options, chemin],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def inspect_inno_installer(chemin, executable=None):
    """Interroge innoextract sans extraction ni exécution du setup.

    ``--gog-game-id`` est la preuve la plus fiable offerte par innoextract.
    L'outil est entièrement optionnel : toutes les valeurs restent inconnues
    lorsqu'il n'est pas présent ou que l'installateur est illisible.
    """
    executable = executable if executable is not None else shutil.which("innoextract")
    if not executable:
        return {"available": False, "is_inno": False, "is_gog": False, "gog_game_id": None,
                "publisher": None, "url": None, "evidence": []}
    info = _executer_innoextract(executable, ["--info", "--silent"], chemin)
    game_id = _executer_innoextract(executable, ["--gog-game-id", "--silent"], chemin)
    sorties = [resultat for resultat in (info, game_id) if resultat and resultat.returncode == 0]
    texte = "\n".join(f"{resultat.stdout}\n{resultat.stderr}" for resultat in sorties)
    identifiant = _identifiant_gog(texte)
    if not identifiant and game_id and game_id.returncode == 0:
        candidat = game_id.stdout.strip()
        if re.fullmatch(r"\d{3,12}", candidat):
            identifiant = candidat
    publisher = "GOG.com" if re.search(r"gog(?:\.com)?", texte, re.IGNORECASE) else None
    url_match = _GOG_URL.search(texte)
    preuves = []
    if sorties:
        preuves.append("innoextract_info")
    if identifiant:
        preuves.append(f"innoextract_gog_game_id:{identifiant}")
    return {
        "available": True,
        "is_inno": bool(sorties),
        "is_gog": bool(identifiant),
        "gog_game_id": identifiant,
        "publisher": publisher,
        "url": url_match.group(0) if url_match else None,
        "evidence": preuves,
    }


def _identifiant_gog(texte):
    correspondance = _GOG_URL_ID.search(texte) or _GOG_ID_INTERNE.search(texte)
    return correspondance.group(1) if correspondance else None


def inspecter_installateur(chemin, preuve=None, innoextract_executable=None):
    """Détecte prudemment la provenance d'un exécutable d'installation.

    Les seules données lues sont des chaînes internes, VERSIONINFO PE et, si
    présent, les métadonnées non destructives d'innoextract. Le nom du fichier
    n'est jamais utilisé seul pour attribuer la plateforme GOG.
    """
    contenu = _lire_echantillon(chemin)
    if not contenu:
        return None
    texte = _texte_binaire(contenu)
    version_pe = lire_version_pe(contenu)
    inno = inspect_inno_installer(chemin, executable=innoextract_executable)
    texte_minuscule = texte.lower()

    est_inno = _INNO_SIGNATURE in contenu or "inno setup" in texte_minuscule or inno["is_inno"]
    url_gog = bool(_GOG_URL.search(texte)) or bool(inno["url"])
    publisher = version_pe.get("CompanyName") or inno["publisher"]
    publisher_gog = bool(publisher and re.search(r"\bgog(?:\.com)?\b", publisher, re.IGNORECASE))
    identifiant = inno["gog_game_id"] or _identifiant_gog(texte)
    nom_compatible = bool(_NOM_INSTALLATEUR_GOG.match(os.path.basename(chemin)))
    titre = version_pe.get("ProductName") or version_pe.get("FileDescription")
    preuves = []
    if est_inno:
        preuves.append("inno_setup_structure")
    preuves.extend(inno["evidence"])
    if url_gog:
        preuves.append("gog_url_internal")
    if publisher_gog:
        preuves.append(f"pe_company_name:{publisher}")
    if titre:
        preuves.append("pe_product_name")
    if nom_compatible:
        preuves.append("gog_filename_pattern")
    if identifiant:
        preuves.append(f"gog_product_id:{identifiant}")

    # Un ID retourné directement par innoextract est décisif. Un ID trouvé
    # dans le binaire doit être corroboré par une preuve GOG distincte.
    preuve_gog_forte = inno["is_gog"] or bool(identifiant and (url_gog or publisher_gog))
    preuve_gog_moyenne = bool(est_inno and publisher_gog and (nom_compatible or titre))
    if preuve_gog_forte:
        plateforme, source_type, confiance, methode = (
            "gog", "offline_installer", "élevée",
            "innoextract_gog_game_id" if inno["is_gog"] else "binary_metadata",
        )
    elif preuve_gog_moyenne or (url_gog and publisher_gog):
        plateforme, source_type, confiance, methode = (
            "gog", "probable_gog_installer", "moyenne", "pe_version_info",
        )
    elif est_inno or os.path.basename(chemin).lower().endswith(("setup.exe", "installer.exe")):
        plateforme, source_type, confiance, methode = (
            "unknown", "local_installer", "faible", "inno_structure" if est_inno else "executable_heuristic",
        )
    else:
        plateforme, source_type, confiance, methode = (
            "unknown", "unknown_executable", "unknown", "executable_heuristic",
        )

    identifiant_source = identifiant or hashlib.sha256(
        os.path.abspath(chemin).encode("utf-8")
    ).hexdigest()[:16]
    prefixe = "gog_installer" if plateforme == "gog" else "local_executable"
    nom_source = titre or (
        "Installateur Inno Setup — provenance non confirmée"
        if est_inno else "Exécutable local non identifié"
    )
    return {
        "id": f"{prefixe}_{identifiant_source}",
        "name": nom_source,
        "plateforme": plateforme,
        "platform": plateforme,
        "identifiant": str(identifiant or identifiant_source),
        "product_id": str(identifiant) if identifiant else None,
        "source_type": source_type,
        "type": source_type,
        "methode": methode,
        "detected_by": methode,
        "preuve": preuve or chemin,
        "confiance": confiance,
        "confidence": confiance,
        "evidence": preuves,
        "donnees_locales": {
            "source": "Inspection locale de l'installateur",
            "innoextract_disponible": inno["available"],
            "metadonnees": {
                **version_pe,
                **({"product_id": str(identifiant)} if identifiant else {}),
            },
        },
        "enrichissement": None,
    }
