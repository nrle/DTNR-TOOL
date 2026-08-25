import hashlib
import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from .fichiers_systeme import est_fichier_systeme_non_significatif

AUDIT_SCHEMA_VERSION = 1
HISTORIQUE_MAX_PAR_EXEMPLAIRE = 20
_HISTORIQUE_LOCK = threading.Lock()


def _maintenant_iso():
    return datetime.now(timezone.utc).isoformat()


def _taille_et_nombre(dossier):
    nombre = 0
    taille = 0
    for racine, dossiers, fichiers in os.walk(dossier):
        if os.path.basename(racine) == "metadata":
            continue
        for nom in fichiers:
            if est_fichier_systeme_non_significatif(nom):
                continue
            chemin = os.path.join(racine, nom)
            if os.path.relpath(chemin, dossier).replace(os.sep, "/").startswith("metadata/"):
                continue
            try:
                taille += os.path.getsize(chemin)
                nombre += 1
            except OSError:
                continue
    return nombre, taille


def _lire_manifeste(chemin, exiger_payload=True):
    attendus = {}
    with open(chemin, encoding="utf-8") as fichier:
        for numero, ligne in enumerate(fichier, 1):
            ligne = ligne.rstrip("\r\n")
            if not ligne:
                continue
            parties = ligne.split(None, 1)
            if len(parties) != 2:
                raise ValueError(f"ligne {numero} invalide")
            empreinte, relatif = parties
            relatif = relatif.lstrip("*").replace("\\", "/")
            if (
                Path(relatif).is_absolute()
                or ".." in Path(relatif).parts
                or (exiger_payload and not relatif.startswith("data/"))
            ):
                raise ValueError(f"chemin non sûr à la ligne {numero}")
            attendus[relatif] = empreinte.lower()
    if not attendus:
        raise ValueError("manifeste vide")
    return attendus


def _calculer_empreinte(chemin, algorithme):
    hachage = hashlib.new(algorithme)
    with open(chemin, "rb") as fichier:
        while True:
            bloc = fichier.read(1024 * 1024)
            if not bloc:
                break
            hachage.update(bloc)
    return hachage.hexdigest()


def _fichiers_payload(dossier):
    payload = os.path.join(dossier, "data")
    trouves = set()
    if not os.path.isdir(payload):
        return trouves
    for racine, _, fichiers in os.walk(payload):
        for nom in fichiers:
            if est_fichier_systeme_non_significatif(nom):
                continue
            relatif = os.path.relpath(os.path.join(racine, nom), dossier)
            if relatif.startswith("metadata/"):
                continue
            trouves.add(relatif.replace(os.sep, "/"))
    return trouves


def _est_fichier_metadata_detenir(relatif):
    return bool(relatif) and relatif.startswith("metadata/")


def _est_fichier_humain_ignorable(relatif):
    return bool(relatif) and os.path.basename(relatif) == "JOURNAL.md"


def _fichiers_tags(dossier):
    trouves = set()
    for racine, dossiers, fichiers in os.walk(dossier):
        relatif_racine = os.path.relpath(racine, dossier).replace(os.sep, "/")
        if relatif_racine == "." and "data" in dossiers:
            dossiers.remove("data")
        if os.path.basename(racine) == "metadata":
            continue
        for nom in fichiers:
            if est_fichier_systeme_non_significatif(nom):
                continue
            relatif = os.path.relpath(os.path.join(racine, nom), dossier).replace(os.sep, "/")
            if _est_fichier_metadata_detenir(relatif):
                continue
            if _est_fichier_humain_ignorable(relatif):
                continue
            if relatif.startswith("tagmanifest-") and relatif.endswith(".txt"):
                continue
            trouves.add(relatif)
    return trouves


def auditer_exemplaire(exemplaire):
    """Vérifie un exemplaire en lecture seule et retourne un rapport structuré."""
    item_id = str(exemplaire.get("id", ""))
    titre = exemplaire.get("titre") or "Exemplaire sans titre"
    dossier = exemplaire.get("dossier_exemplaire") or ""
    base = {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "exemplaire_id": item_id,
        "titre": titre,
        "dossier_exemplaire": dossier,
        "audite_le": _maintenant_iso(),
        "statut": "erreur",
        "resume": "",
        "algorithme": None,
        "nombre_fichiers": 0,
        "taille_octets": 0,
        "manquants": [],
        "modifies": [],
        "supplementaires": [],
        "deplacements": [],
        "tags_manquants": [],
        "tags_modifies": [],
        "tags_supplementaires": [],
        "erreurs": [],
    }

    if not dossier or not os.path.exists(dossier):
        base.update(
            statut="introuvable",
            resume="Le dossier de l’exemplaire est introuvable.",
        )
        return base
    if not os.path.isdir(dossier):
        base.update(statut="erreur", resume="Le chemin de l’exemplaire n’est pas un dossier.")
        return base

    try:
        # os.walk peut ignorer silencieusement certaines erreurs d'accès.
        # Cette ouverture force un diagnostic explicite dès la racine.
        with os.scandir(dossier) as entrees:
            next(entrees, None)
        base["nombre_fichiers"], base["taille_octets"] = _taille_et_nombre(dossier)
        choix = [
            ("sha512", os.path.join(dossier, "manifest-sha512.txt")),
            ("sha256", os.path.join(dossier, "manifest-sha256.txt")),
        ]
        algorithme, manifeste = next(
            ((algo, chemin) for algo, chemin in choix if os.path.isfile(chemin)),
            (None, None),
        )
        if not manifeste:
            base.update(
                statut="erreur",
                resume="Aucun manifeste BagIt SHA-512 ou SHA-256 n’a été trouvé.",
            )
            return base

        base["algorithme"] = algorithme
        attendus = {
            relatif: empreinte
            for relatif, empreinte in _lire_manifeste(manifeste).items()
            if not est_fichier_systeme_non_significatif(relatif)
        }
        actuels = _fichiers_payload(dossier)
        base["manquants"] = sorted(set(attendus) - actuels)
        base["supplementaires"] = sorted(actuels - set(attendus))

        # Un fichier absent et un nouveau fichier ayant la même empreinte
        # représentent vraisemblablement un renommage ou un déplacement.
        manquants_par_empreinte = {}
        for relatif in base["manquants"]:
            manquants_par_empreinte.setdefault(attendus[relatif], []).append(relatif)
        deplacements = []
        supplementaires_restants = []
        manquants_deplaces = set()
        for relatif in base["supplementaires"]:
            chemin = os.path.join(dossier, *relatif.split("/"))
            empreinte = _calculer_empreinte(chemin, algorithme)
            candidats = manquants_par_empreinte.get(empreinte, [])
            ancien = next((item for item in candidats if item not in manquants_deplaces), None)
            if ancien:
                manquants_deplaces.add(ancien)
                deplacements.append({"ancien": ancien, "nouveau": relatif})
            else:
                supplementaires_restants.append(relatif)
        base["deplacements"] = deplacements
        base["manquants"] = [
            relatif for relatif in base["manquants"] if relatif not in manquants_deplaces
        ]
        base["supplementaires"] = supplementaires_restants

        for relatif in sorted(set(attendus) & actuels):
            chemin = os.path.join(dossier, *relatif.split("/"))
            if _calculer_empreinte(chemin, algorithme) != attendus[relatif]:
                base["modifies"].append(relatif)

        tagmanifeste = os.path.join(dossier, f"tagmanifest-{algorithme}.txt")
        if os.path.isfile(tagmanifeste):
            tags_attendus = {
                relatif: empreinte
                for relatif, empreinte in _lire_manifeste(tagmanifeste, exiger_payload=False).items()
                if not _est_fichier_humain_ignorable(relatif)
                and not est_fichier_systeme_non_significatif(relatif)
            }
            tags_actuels = _fichiers_tags(dossier)
            base["tags_manquants"] = sorted(set(tags_attendus) - tags_actuels)
            base["tags_supplementaires"] = sorted(tags_actuels - set(tags_attendus))
            for relatif in sorted(set(tags_attendus) & tags_actuels):
                chemin = os.path.join(dossier, *relatif.split("/"))
                if _calculer_empreinte(chemin, algorithme) != tags_attendus[relatif]:
                    base["tags_modifies"].append(relatif)
        else:
            base["tags_manquants"] = [os.path.basename(tagmanifeste)]

        champs_anomalies = (
            "manquants", "modifies", "supplementaires",
            "tags_manquants", "tags_modifies", "tags_supplementaires",
        )
        if base["deplacements"] or any(base[cle] for cle in champs_anomalies):
            anomalies = (
                len(base["manquants"])
                + len(base["modifies"])
                + len(base["supplementaires"])
                + len(base["tags_manquants"])
                + len(base["tags_modifies"])
                + len(base["tags_supplementaires"])
                + len(base["deplacements"])
            )
            base.update(
                statut="altere",
                resume=f"{anomalies} anomalie(s) détectée(s) dans le contenu.",
            )
            return base

        try:
            import bagit
            bag = bagit.Bag(dossier)
            fichiers_payload = bag.payload_files
            payload_complet = tuple(fichiers_payload())
            payload_significatif = tuple(
                relatif for relatif in payload_complet
                if not est_fichier_systeme_non_significatif(relatif)
            )
            entrees_filtrees = {
                relatif: empreinte
                for relatif, empreinte in bag.entries.items()
                if not est_fichier_systeme_non_significatif(relatif)
            }
            parasites_payload_dans_manifeste = any(
                relatif.startswith(f"data{os.sep}")
                and est_fichier_systeme_non_significatif(relatif)
                for relatif in bag.entries
            )
            bag.entries = entrees_filtrees
            bag.payload_files = lambda: iter(payload_significatif)
            if (
                parasites_payload_dans_manifeste
                or len(payload_significatif) != len(payload_complet)
            ):
                taille_payload = sum(
                    os.path.getsize(os.path.join(dossier, relatif))
                    for relatif in payload_significatif
                )
                bag.info["Payload-Oxum"] = f"{taille_payload}.{len(payload_significatif)}"
            valide = bag.is_valid()
        except Exception as erreur:
            base["erreurs"].append(str(erreur))
            valide = False
        if not valide:
            base.update(
                statut="altere",
                resume="Le contenu est intact, mais la structure ou les fichiers de contrôle BagIt sont invalides.",
            )
            return base

        base.update(
            statut="sain",
            resume=f"{len(attendus)} fichier(s) de contenu vérifié(s).",
        )
        return base
    except PermissionError as erreur:
        base["erreurs"].append(str(erreur))
        base.update(statut="inaccessible", resume="Le support ou le dossier n’est pas accessible.")
        return base
    except Exception as erreur:
        base["erreurs"].append(str(erreur))
        base.update(statut="erreur", resume=f"Audit impossible : {erreur}")
        return base


class HistoriqueAudits:
    def __init__(self, filepath):
        self.filepath = os.path.abspath(filepath)

    def charger(self):
        if not os.path.exists(self.filepath):
            return {"schema_version": AUDIT_SCHEMA_VERSION, "audits": {}}
        try:
            with open(self.filepath, encoding="utf-8") as fichier:
                donnees = json.load(fichier)
            if not isinstance(donnees, dict) or not isinstance(donnees.get("audits"), dict):
                raise ValueError("format d’historique invalide")
            return donnees
        except (OSError, ValueError, json.JSONDecodeError) as erreur:
            raise RuntimeError(f"Historique d’audits illisible : {erreur}") from erreur

    def sauvegarder(self, donnees):
        dossier = os.path.dirname(self.filepath)
        os.makedirs(dossier, exist_ok=True)
        temporaire = None
        try:
            descripteur, temporaire = tempfile.mkstemp(
                prefix=".audits-", suffix=".json", dir=dossier
            )
            with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
                json.dump(donnees, fichier, indent=2, ensure_ascii=False)
                fichier.flush()
                os.fsync(fichier.fileno())
            os.replace(temporaire, self.filepath)
        finally:
            if temporaire and os.path.exists(temporaire):
                os.unlink(temporaire)

    def ajouter(self, rapport):
        with _HISTORIQUE_LOCK:
            donnees = self.charger()
            item_id = str(rapport.get("exemplaire_id", ""))
            historique = donnees["audits"].setdefault(item_id, [])
            historique.append(rapport)
            donnees["audits"][item_id] = historique[-HISTORIQUE_MAX_PAR_EXEMPLAIRE:]
            donnees["mis_a_jour_le"] = _maintenant_iso()
            self.sauvegarder(donnees)
        return rapport

    def derniers(self):
        donnees = self.charger()
        return {
            item_id: historique[-1]
            for item_id, historique in donnees["audits"].items()
            if isinstance(historique, list) and historique
        }

    def supprimer_exemplaire(self, exemplaire_id):
        """Retire atomiquement les audits associés à un exemplaire."""
        with _HISTORIQUE_LOCK:
            donnees = self.charger()
            historique = donnees["audits"].pop(str(exemplaire_id), [])
            if historique:
                donnees["mis_a_jour_le"] = _maintenant_iso()
                self.sauvegarder(donnees)
            return len(historique) if isinstance(historique, list) else 0


def resumer_audits(rapports):
    compteurs = {"sain": 0, "altere": 0, "introuvable": 0, "inaccessible": 0, "erreur": 0}
    for rapport in rapports:
        statut = rapport.get("statut", "erreur")
        compteurs[statut if statut in compteurs else "erreur"] += 1
    return {"total": len(rapports), **compteurs}


def exporter_rapports(rapports, dossier):
    os.makedirs(dossier, exist_ok=True)
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    chemin_json = os.path.join(dossier, f"audit-collection-{horodatage}.json")
    chemin_md = os.path.join(dossier, f"audit-collection-{horodatage}.md")
    enveloppe = {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "genere_le": _maintenant_iso(),
        "resume": resumer_audits(rapports),
        "rapports": rapports,
    }
    with open(chemin_json, "w", encoding="utf-8") as fichier:
        json.dump(enveloppe, fichier, indent=2, ensure_ascii=False)

    resume = enveloppe["resume"]
    lignes = [
        "# Rapport de santé de la collection",
        "",
        f"Généré le : {enveloppe['genere_le']}",
        "",
        f"- Total : {resume['total']}",
        f"- Sains : {resume['sain']}",
        f"- Altérés : {resume['altere']}",
        f"- Introuvables : {resume['introuvable']}",
        f"- Inaccessibles : {resume['inaccessible']}",
        f"- Erreurs : {resume['erreur']}",
        "",
        "## Exemplaires",
        "",
    ]
    for rapport in rapports:
        lignes.extend([
            f"### {rapport.get('titre', 'Sans titre')}",
            "",
            f"- État : {rapport.get('statut', 'erreur')}",
            f"- Contrôlé le : {rapport.get('audite_le', '')}",
            f"- Résultat : {rapport.get('resume', '')}",
            f"- Fichiers : {rapport.get('nombre_fichiers', 0)}",
            f"- Volume : {rapport.get('taille_octets', 0)} octets",
        ])
        for cle, libelle in (
            ("manquants", "Manquants"),
            ("modifies", "Modifiés"),
            ("supplementaires", "Supplémentaires"),
            ("tags_manquants", "Documents de contrôle manquants"),
            ("tags_modifies", "Documents de contrôle modifiés"),
            ("tags_supplementaires", "Documents de contrôle ajoutés"),
            ("erreurs", "Erreurs"),
        ):
            valeurs = rapport.get(cle) or []
            if valeurs:
                lignes.append(f"- {libelle} : {', '.join(valeurs)}")
        for deplacement in rapport.get("deplacements") or []:
            lignes.append(
                f"- Déplacement : {deplacement.get('ancien', '')} → "
                f"{deplacement.get('nouveau', '')}"
            )
        lignes.append("")
    with open(chemin_md, "w", encoding="utf-8") as fichier:
        fichier.write("\n".join(lignes))
    return {"json": chemin_json, "markdown": chemin_md}
