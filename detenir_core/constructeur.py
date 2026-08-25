import os
import shutil
import re
import zipfile
import tempfile
import uuid
import json
import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional

from .fichiers_systeme import est_fichier_systeme_non_significatif
from .chemins import CheminsDonnees
from .modeles import Component, CompositionPlan, Source
from .structure_exemplaire import (
    CHAMP_VERSION_BAGIT,
    STRUCTURE_VERSION,
    dossier_physique,
    lire_moi,
)

MAX_ENTREES_ZIP = 10_000
MAX_TAILLE_ZIP_DECOMPRESSEE = 2 * 1024 * 1024 * 1024


@dataclass
class TransactionExemplaire:
    """Publication réversible d'un exemplaire préparé dans un dossier staging."""

    dossier_staging: str
    dossier_exemplaire: str
    sauvegarde: Optional[str] = None
    publie: bool = False
    finalise: bool = False
    validation: Optional[list] = None

    def publier(self):
        if self.publie:
            return self.dossier_exemplaire

        parent = os.path.dirname(self.dossier_exemplaire)
        if os.path.exists(self.dossier_exemplaire):
            self.sauvegarde = os.path.join(
                parent,
                f".{os.path.basename(self.dossier_exemplaire)}.backup-{uuid.uuid4().hex}",
            )
            os.replace(self.dossier_exemplaire, self.sauvegarde)
        try:
            os.replace(self.dossier_staging, self.dossier_exemplaire)
        except Exception:
            if self.sauvegarde and os.path.exists(self.sauvegarde):
                os.replace(self.sauvegarde, self.dossier_exemplaire)
            raise
        self.publie = True
        return self.dossier_exemplaire

    def finaliser(self):
        if not self.publie:
            raise RuntimeError("Impossible de finaliser une transaction non publiée")
        if self.sauvegarde and os.path.exists(self.sauvegarde):
            shutil.rmtree(self.sauvegarde)
        self.finalise = True

    def annuler(self):
        """Annule une publication non finalisée et restaure l'état précédent."""
        if self.finalise:
            raise RuntimeError("Une transaction finalisée ne peut plus être annulée")
        if self.publie and os.path.exists(self.dossier_exemplaire):
            shutil.rmtree(self.dossier_exemplaire)
        if self.sauvegarde and os.path.exists(self.sauvegarde):
            os.replace(self.sauvegarde, self.dossier_exemplaire)
        if os.path.exists(self.dossier_staging):
            shutil.rmtree(self.dossier_staging, ignore_errors=True)


@dataclass
class ResolvedComponent:
    """Composant validé et relié à son objet physique avant le staging."""

    component_id: str
    source_id: str
    source_type: str
    source_root: str
    physical_path: str
    relative_path: Optional[str]
    destination: str
    provenance: Dict[str, Any]
    component: Dict[str, Any]
    source: Dict[str, Any]
    snapshot: Dict[str, Any]
    validation_status: str = "validated"
    legacy_archive_member: bool = False
    use_legacy_copy: bool = False

def assainir_nom_dossier(nom: str) -> str:
    if not nom:
        return ""
    nom_propre = re.sub(r'[^\w\s-]', '', nom).strip()
    return re.sub(r'[-\s]+', '_', nom_propre)

def resoudre_dossier_exemplaire(destination_racine=None, nom_custom=None) -> str:
    if not destination_racine:
        destination_racine = str(CheminsDonnees.creer().exemplaires)

    os.makedirs(destination_racine, exist_ok=True)

    if nom_custom and nom_custom.strip():
        nom_dossier = assainir_nom_dossier(nom_custom)
    else:
        existants = [
            d for d in os.listdir(destination_racine)
            if os.path.isdir(os.path.join(destination_racine, d))
        ]
        nom_dossier = f"ex{len(existants) + 1:03d}"

    return os.path.join(destination_racine, nom_dossier)


def _chemin_source_securise(dossier_source: str, chemin_relatif: str) -> str:
    """Résout un chemin de composant sans autoriser de sortie du dossier source."""
    chemin_portable = PurePosixPath(str(chemin_relatif).replace("\\", "/"))
    if chemin_portable.is_absolute() or ".." in chemin_portable.parts:
        raise ValueError(f"Chemin de composant hors du dossier source : {chemin_relatif}")
    base = os.path.realpath(dossier_source)
    candidat = os.path.realpath(os.path.join(base, chemin_relatif))
    try:
        dans_source = os.path.commonpath([base, candidat]) == base
    except ValueError:
        dans_source = False
    if not dans_source:
        raise ValueError(f"Chemin de composant hors du dossier source : {chemin_relatif}")
    return candidat


def _nom_destination_source(source_id: str) -> str:
    """Nom de dossier stable, sans laisser un identifiant devenir un chemin."""
    nom = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(source_id)).strip("._")
    if not nom:
        raise ValueError("Identifiant de source inexploitable pour la destination")
    return nom


def _empreinte_fichier(chemin: str) -> str:
    digest = hashlib.sha256()
    with open(chemin, "rb") as fichier:
        for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
            digest.update(bloc)
    return digest.hexdigest()


def _instantane_source(chemin: str) -> Dict[str, Any]:
    """Capture un état léger mais récursif pour détecter un changement évident."""
    statut = os.stat(chemin)
    if os.path.isfile(chemin):
        return {"kind": "file", "size": statut.st_size, "mtime_ns": statut.st_mtime_ns}
    entrees = []
    for racine, dossiers, fichiers in os.walk(chemin, followlinks=False):
        dossiers.sort()
        fichiers.sort()
        for nom in dossiers + fichiers:
            cible = os.path.join(racine, nom)
            relatif = os.path.relpath(cible, chemin).replace(os.sep, "/")
            etat = os.lstat(cible)
            entrees.append((relatif, etat.st_mode, etat.st_size, etat.st_mtime_ns))
    return {
        "kind": "directory",
        "mtime_ns": statut.st_mtime_ns,
        "entries": entrees,
    }


def _verifier_liens_dans_source(racine_source: str, chemin: str):
    """Refuse tout lien d'un composant dossier qui sortirait de sa source."""
    if not os.path.isdir(chemin):
        return
    racine_reelle = os.path.realpath(racine_source)
    for racine, dossiers, fichiers in os.walk(chemin, followlinks=False):
        for nom in dossiers + fichiers:
            candidat = os.path.join(racine, nom)
            if not os.path.islink(candidat):
                continue
            cible = os.path.realpath(candidat)
            try:
                autorisee = os.path.commonpath([racine_reelle, cible]) == racine_reelle
            except ValueError:
                autorisee = False
            if not autorisee:
                raise ValueError(f"Lien symbolique hors du dossier source : {candidat}")


def _est_plan_multisource(plan: CompositionPlan) -> bool:
    source_ids = {component.source_id for component in plan.components if component.checked and component.source_id}
    return len(source_ids) > 1 or (len(plan.sources) > 1 and not plan.dossier_source)


def _source_legacy(source: Source) -> Dict[str, Any]:
    resultat = source.to_legacy()
    resultat["id"] = source.id
    resultat["source_id"] = source.id
    return resultat


def _sources_physiques(plan: CompositionPlan, multi_source: bool) -> Dict[str, Dict[str, Any]]:
    """Prévalide toutes les sources physiques d'un plan canonique."""
    resultat: Dict[str, Dict[str, Any]] = {}
    dossier_legacy = plan.dossier_source if plan.dossier_source and not multi_source else None
    for source in plan.sources:
        if source.id in resultat:
            raise ValueError(f"Identifiant de source dupliqué : {source.id}")
        chemin = source.path
        if dossier_legacy:
            # Dans un plan historique, les entrées ``sources`` décrivent des
            # détections. Leur preuve peut être un manifeste : la racine de
            # copie reste le dossier analysé.
            chemin = dossier_legacy
        if not isinstance(chemin, str) or not chemin.strip():
            raise ValueError(f"Source {source.id} sans chemin physique")
        chemin_absolu = os.path.abspath(chemin)
        if not os.path.exists(chemin_absolu):
            raise FileNotFoundError(f"Source indisponible : {chemin}")
        if not os.access(chemin_absolu, os.R_OK):
            raise PermissionError(f"Source illisible : {chemin}")
        type_source = source.type or "unknown"
        if multi_source and type_source in {"folder", "local_installation"} and not os.path.isdir(chemin_absolu):
            raise ValueError(f"La source {source.id} doit être un dossier d’installation")
        if multi_source and type_source in {
            "installer", "offline_installer", "probable_gog_installer", "local_installer",
            "manual", "manual_file", "unknown_executable",
        } and not os.path.isfile(chemin_absolu):
            raise ValueError(f"La source {source.id} doit être un fichier")
        source_dict = _source_legacy(source)
        source_dict["path"] = chemin_absolu
        source_dict["chemin"] = chemin_absolu
        resultat[source.id] = source_dict
    return resultat


def _valider_reference(composant: Component, chemin: str):
    metadata = composant.metadata or {}
    taille_attendue = metadata.get("source_size", metadata.get("size", metadata.get("taille_octets")))
    if taille_attendue is not None and os.path.isfile(chemin):
        if os.path.getsize(chemin) != int(taille_attendue):
            raise RuntimeError(f"La taille du fichier a changé depuis l’analyse : {composant.name}")
    mtime_attendu = metadata.get("source_mtime_ns")
    if mtime_attendu is not None and os.stat(chemin).st_mtime_ns != int(mtime_attendu):
        raise RuntimeError(f"Le fichier a changé depuis l’analyse : {composant.name}")
    hash_attendu = metadata.get("source_sha256") or metadata.get("sha256")
    if hash_attendu and os.path.isfile(chemin) and _empreinte_fichier(chemin) != str(hash_attendu):
        raise RuntimeError(f"Le contenu du fichier a changé depuis l’analyse : {composant.name}")


def _provenance_composant(source: Dict[str, Any], composant: Component) -> Dict[str, Any]:
    metadata = source
    preuve = metadata.get("evidence") or []
    if not isinstance(preuve, list):
        preuve = [preuve]
    return {
        "source_id": source["id"],
        "source_type": source.get("source_type") or source.get("type"),
        "source_path": source.get("path"),
        "original_path": composant.path,
        "platform": source.get("platform") or source.get("plateforme"),
        "product_id": source.get("product_id"),
        "confidence": source.get("confidence") or source.get("confiance"),
        "detected_by": source.get("detected_by") or source.get("methode"),
        "evidence": preuve,
    }


def _preparer_composants_a_copier(
    dossier_source: str, plan: CompositionPlan
) -> List[ResolvedComponent]:
    """Résout et prévalide tout le plan avant la création du staging."""
    validation = plan.validate()
    if validation["errors"]:
        raise ValueError("Plan de composition invalide : " + " ; ".join(item["detail"] for item in validation["errors"]))
    from .validateur import TYPES_VALIDES
    types_invalides = sorted({component.type for component in plan.components if component.type not in TYPES_VALIDES})
    if types_invalides:
        raise ValueError("Types de composants invalides : " + ", ".join(types_invalides))
    multi_source = _est_plan_multisource(plan)
    sources = _sources_physiques(plan, multi_source)
    preparations: List[ResolvedComponent] = []
    for composant in plan.components:
        if not composant.checked:
            continue
        nom = composant.path or composant.name
        if not isinstance(nom, str) or not nom.strip():
            raise ValueError("Composant sans chemin exploitable")
        source_id = composant.source_id
        if sources:
            if not source_id or source_id not in sources:
                raise ValueError(f"Source introuvable pour le composant {composant.name}")
            source = sources[source_id]
            racine = os.path.realpath(source["path"])
            if os.path.isdir(racine):
                chemin = _chemin_source_securise(racine, nom)
                legacy_archive_member = False
                if not os.path.exists(chemin):
                    # Seul le parcours mono-source historique accepte encore
                    # un membre virtuel d'une archive ZIP.
                    legacy_archive_member = not multi_source
                    if not legacy_archive_member:
                        raise FileNotFoundError(f"Composant introuvable : {nom}")
                physique = chemin
            else:
                if os.path.isabs(nom) or ".." in PurePosixPath(nom.replace("\\", "/")).parts:
                    raise ValueError(f"Chemin de composant hors de sa source : {nom}")
                declare = composant.metadata.get("source_path")
                if declare and os.path.realpath(str(declare)) != racine:
                    raise ValueError(f"Le composant ne correspond pas à la source {source_id}")
                if os.path.basename(nom) != os.path.basename(racine):
                    raise ValueError(f"Le composant ne correspond pas au fichier source {source_id}")
                chemin, physique = racine, racine
                legacy_archive_member = False
        else:
            if not dossier_source:
                raise ValueError("Dossier source absent")
            racine = os.path.realpath(dossier_source)
            if not os.path.isdir(racine):
                raise FileNotFoundError(f"Source indisponible : {dossier_source}")
            chemin = _chemin_source_securise(racine, nom)
            legacy_archive_member = not os.path.exists(chemin)
            physique = chemin
            source_id = source_id or "source_monosource"
            source = {"id": source_id, "type": "legacy", "path": racine}

        if not legacy_archive_member:
            if not os.path.exists(physique):
                raise FileNotFoundError(f"Composant introuvable : {nom}")
            if not os.access(physique, os.R_OK):
                raise PermissionError(f"Composant illisible : {nom}")
            _verifier_liens_dans_source(racine, physique)
            _valider_reference(composant, physique)
            instantane = _instantane_source(physique)
        else:
            instantane = {}
        destination = os.path.join(
            dossier_physique(composant.type), os.path.basename(nom)
        )
        preparations.append(ResolvedComponent(
            component_id=composant.id,
            source_id=str(source_id),
            source_type=str(source.get("source_type") or source.get("type") or "unknown"),
            source_root=racine,
            physical_path=physique,
            relative_path=nom if os.path.isdir(racine) else None,
            destination=destination,
            provenance=_provenance_composant(source, composant),
            component=composant.to_legacy(),
            source=source,
            snapshot=instantane,
            legacy_archive_member=legacy_archive_member,
            use_legacy_copy=not multi_source and os.path.isdir(racine),
        ))

    groupes: Dict[str, List[ResolvedComponent]] = {}
    for preparation in preparations:
        groupes.setdefault(preparation.destination, []).append(preparation)
    for destination_initiale, groupe in groupes.items():
        if len(groupe) == 1:
            continue
        noms_sources = {item.source_id for item in groupe}
        if len(noms_sources) != len(groupe):
            fichiers = [item for item in groupe if os.path.isfile(item.physical_path)]
            identiques = len(fichiers) == len(groupe) and len({_empreinte_fichier(item.physical_path) for item in fichiers}) == 1
            if identiques:
                raise ValueError(f"Duplication de contenu vers la même destination : {destination_initiale}")
            raise ValueError(f"Collision de destination : {destination_initiale}")
        for preparation in groupe:
            type_comp, nom = os.path.split(destination_initiale)
            preparation.destination = os.path.join(type_comp, "sources", _nom_destination_source(preparation.source_id), nom)
    destinations = [os.path.normcase(os.path.normpath(item.destination)) for item in preparations]
    if len(destinations) != len(set(destinations)):
        raise ValueError("Collision de destination après résolution des sources")
    return preparations


def _verifier_source_inchangee(preparation: ResolvedComponent):
    if preparation.legacy_archive_member:
        return
    if not os.path.exists(preparation.physical_path):
        raise FileNotFoundError(f"Source supprimée après analyse : {preparation.physical_path}")
    if not os.access(preparation.physical_path, os.R_OK):
        raise PermissionError(f"Source devenue illisible : {preparation.physical_path}")
    if _instantane_source(preparation.physical_path) != preparation.snapshot:
        raise RuntimeError(f"La source a changé entre la prévalidation et la copie : {preparation.physical_path}")


def _copier_composant_prepare(preparation: ResolvedComponent, dossier_exemplaire: str):
    """Copie un composant résolu sans jamais écraser un payload déjà écrit."""
    comp = preparation.component
    if preparation.use_legacy_copy:
        _verifier_source_inchangee(preparation)
        copier_ou_extraire_composant(
            preparation.source_root,
            comp,
            dossier_exemplaire,
            dossier_categorie=os.path.dirname(preparation.destination),
        )
        _verifier_source_inchangee(preparation)
        return
    if preparation.legacy_archive_member:
        return copier_ou_extraire_composant(
            preparation.source_root,
            comp,
            dossier_exemplaire,
            dossier_categorie=os.path.dirname(preparation.destination),
        )
    _verifier_source_inchangee(preparation)
    chemin = preparation.physical_path
    destination = os.path.join(dossier_exemplaire, preparation.destination)
    if os.path.exists(destination):
        raise FileExistsError(f"Collision de destination refusée : {preparation.destination}")
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    if os.path.isdir(chemin):
        shutil.copytree(chemin, destination)
    else:
        # Une source fichier sélectionnée (installateur, manuel, archive) est
        # conservée comme fichier ; elle n'est jamais traitée comme une racine.
        shutil.copy2(chemin, destination)
    _verifier_source_inchangee(preparation)


def _documenter_composant_resolu(preparation: ResolvedComponent) -> Dict[str, Any]:
    composant = dict(preparation.component)
    provenance_originale = composant.get("provenance")
    composant.update({
        "source_id": preparation.source_id,
        "source_type": preparation.source_type,
        "source_path": preparation.source_root,
        "original_path": preparation.relative_path or preparation.physical_path,
        "chemin_final": preparation.destination.replace(os.sep, "/"),
        "provenance": dict(preparation.provenance) if provenance_originale else provenance_originale,
        "validation_status": preparation.validation_status,
    })
    for cle in ("platform", "product_id", "confidence", "detected_by", "evidence"):
        valeur = preparation.provenance.get(cle)
        if valeur not in (None, "", []):
            composant[cle] = valeur
    return composant


def _membre_zip_securise(nom: str) -> Optional[str]:
    """Retourne un chemin ZIP relatif sûr, ou None pour un membre à ignorer."""
    chemin = PurePosixPath(nom.replace("\\", "/"))
    if chemin.is_absolute() or ".." in chemin.parts or not chemin.name:
        return None
    return str(chemin)


def _verifier_archive_zip(archive: zipfile.ZipFile):
    """Refuse les archives disproportionnées avant toute extraction."""
    infos = archive.infolist()
    taille = sum(info.file_size for info in infos)
    if len(infos) > MAX_ENTREES_ZIP:
        raise ValueError(f"Archive ZIP trop volumineuse : plus de {MAX_ENTREES_ZIP} entrées")
    if taille > MAX_TAILLE_ZIP_DECOMPRESSEE:
        raise ValueError("Archive ZIP trop volumineuse après décompression")


def copier_ou_extraire_composant(
    dossier_source: str, comp: dict, dossier_exemplaire: str,
    dossier_categorie: Optional[str] = None,
):
    nom_comp = comp.get("chemin") or comp.get("nom")
    type_comp = comp.get("type", "inconnu")
    if not isinstance(nom_comp, str) or not nom_comp:
        raise ValueError("Composant sans chemin exploitable")

    # L'appel direct de cette primitive conserve son contrat historique. Le
    # constructeur V2 transmet toujours explicitement le dossier physique.
    dossier_destination = os.path.join(dossier_exemplaire, dossier_categorie or type_comp)
    os.makedirs(dossier_destination, exist_ok=True)

    chemin_source_direct = _chemin_source_securise(dossier_source, nom_comp)

    # Fichier ou archive physique
    if os.path.exists(chemin_source_direct):
        if zipfile.is_zipfile(chemin_source_direct):
            print(f"  [ZIP] Extraction de l'archive : {os.path.basename(nom_comp)}...")
            with zipfile.ZipFile(chemin_source_direct, 'r') as zf:
                _verifier_archive_zip(zf)
                for member in zf.infolist():
                    chemin_membre = _membre_zip_securise(member.filename)
                    if (member.is_dir() or chemin_membre is None
                            or chemin_membre.startswith('__MACOSX/')
                            or any(
                                est_fichier_systeme_non_significatif(partie)
                                for partie in PurePosixPath(chemin_membre).parts
                            )):
                        continue
                    cible = os.path.join(dossier_destination, chemin_membre)
                    os.makedirs(os.path.dirname(cible), exist_ok=True)
                    with zf.open(member) as src, open(cible, "wb") as dst:
                        shutil.copyfileobj(src, dst, length=1024 * 1024)
            return

        dest_file = os.path.join(dossier_destination, os.path.basename(nom_comp))
        if os.path.isdir(chemin_source_direct):
            print(f"  [DOSSIER] Copie du dossier : {os.path.basename(nom_comp)}...")
            shutil.copytree(chemin_source_direct, dest_file, dirs_exist_ok=True)
        else:
            print(f"  [FICHIER] Copie de : {os.path.basename(nom_comp)}...")
            shutil.copy2(chemin_source_direct, dest_file)
        return

    # Fichier virtuel dans une archive ZIP
    parties = nom_comp.replace('\\', '/').split('/')
    chemin_test = os.path.abspath(dossier_source)

    for i, partie in enumerate(parties):
        chemin_test = _chemin_source_securise(dossier_source, "/".join(parties[:i + 1]))
        if os.path.isfile(chemin_test) and zipfile.is_zipfile(chemin_test):
            chemin_interne = "/".join(parties[i + 1:])
            chemin_interne_securise = _membre_zip_securise(chemin_interne)
            if chemin_interne_securise is None:
                raise ValueError(f"Chemin interne ZIP invalide : {chemin_interne}")
            dest_file = os.path.join(dossier_destination, chemin_interne_securise)
            os.makedirs(os.path.dirname(dest_file), exist_ok=True)

            print(f"  [ZIP-INTERNE] Extraction de : {chemin_interne}...")
            with zipfile.ZipFile(chemin_test, 'r') as zf:
                _verifier_archive_zip(zf)
                for m in zf.namelist():
                    if m.replace('\\', '/') == chemin_interne or os.path.basename(m) == os.path.basename(chemin_interne):
                        with zf.open(m) as src, open(dest_file, "wb") as dst:
                            shutil.copyfileobj(src, dst, length=1024*1024)
                        return

    raise FileNotFoundError(f"Impossible de localiser le composant : {nom_comp}")


def finaliser_metadonnees_exemplaire(
    dossier_exemplaire, plan_documentation, composants_retenus, nom_custom=None,
    exemplar_id=None,
):
    """Crée l'état documentaire initial dans le staging d'un exemplaire.

    Cette étape est exécutée avant la validation et la publication, quel que
    soit le mode de publication demandé. Ainsi le chemin API transactionnel
    (``publier=False``) et le chemin historique direct produisent le même
    contenu d'exemplaire.
    """
    from .journal import _chemin_journal_structured, ecrire_evenement, enregistrer_etat_exemplaire
    from .modeles import ExemplarState, JournalEvent

    oeuvre = plan_documentation.get("oeuvre") or {}
    source_ids = {item.get("source_id") for item in composants_retenus if item.get("source_id")}
    etat_initial = ExemplarState.from_exemplar(
        # Le staging a un nom temporaire : l'identifiant doit rester celui du
        # futur exemplaire publié, pas celui du dossier de travail.
        exemplar_id=exemplar_id or os.path.basename(dossier_exemplaire),
        dossier=dossier_exemplaire,
        game_version=oeuvre.get("version") or oeuvre.get("titre"),
        components=composants_retenus,
        metadata={
            "titre": oeuvre.get("titre") or nom_custom or "Exemplaire sans titre",
            "source": plan_documentation.get("source"),
            "sources_donnees": plan_documentation.get("sources_donnees", []),
            "sources": plan_documentation.get("sources", []),
            "source_count": len(source_ids),
            "component_count": len(composants_retenus),
            "dependances_detectees": plan_documentation.get("dependances_detectees", []),
            "platform_variants": plan_documentation.get("platform_variants", []),
            "dependencies": plan_documentation.get("dependances_detectees", []),
        },
    )
    enregistrer_etat_exemplaire(dossier_exemplaire, etat_initial)
    evenement_creation = JournalEvent(
        id=f"evt-{etat_initial.id.lower()}",
        type="EXEMPLAR_CREATED",
        date=etat_initial.created_at,
        message=f"Exemplaire créé : {etat_initial.id}",
        after_state_id=etat_initial.id,
        metadata={
            "exemplar_id": etat_initial.exemplar_id,
            "titre": etat_initial.metadata.get("titre"),
            "source_count": etat_initial.metadata.get("source_count", 0),
            "component_count": etat_initial.metadata.get("component_count", 0),
        },
        origin="constructeur",
    )
    ecrire_evenement(_chemin_journal_structured(dossier_exemplaire), evenement_creation)
    return etat_initial

def construire_bag(
    dossier_source,
    plan_ou_composants=None,
    fichiers_relatifs=None,
    composants=None,
    metadonnees=None,
    dossier_exemplaire=None,
    destination_racine=None,
    nom_custom=None,
    publier=True,
    progress_callback=None,
    criteres_actifs=None,
    **kwargs
):
    if not dossier_exemplaire:
        dossier_exemplaire = resoudre_dossier_exemplaire(
            destination_racine=destination_racine,
            nom_custom=nom_custom
        )
    dossier_exemplaire = os.path.abspath(dossier_exemplaire)
    dossier_parent = os.path.dirname(dossier_exemplaire)
    os.makedirs(dossier_parent, exist_ok=True)

    plan_canonique = None
    target_composants = []
    if isinstance(plan_ou_composants, CompositionPlan):
        plan_canonique = plan_ou_composants
        plan_documentation = plan_canonique.to_legacy()
        target_composants = plan_documentation.get("composants", [])
        metadonnees = metadonnees or {
            "Title": (plan_documentation.get("oeuvre") or {}).get("titre", "Inconnu"),
            "Source-Organization": (plan_documentation.get("oeuvre") or {}).get("developpeur", "Inconnu"),
        }
    elif isinstance(plan_ou_composants, dict):
        plan_documentation = plan_ou_composants
        plan_canonique = (
            CompositionPlan.from_dict(plan_ou_composants)
            if "components" in plan_ou_composants and "composants" not in plan_ou_composants
            else CompositionPlan.from_legacy(plan_ou_composants)
        )
        target_composants = plan_documentation.get("composants", []) or [
            component.to_legacy() for component in plan_canonique.components
        ]
        metadonnees = metadonnees or {
            "Title": plan_ou_composants.get("oeuvre", {}).get("titre", "Inconnu"),
            "Source-Organization": plan_ou_composants.get("oeuvre", {}).get("developpeur", "Inconnu"),
        }
        support = plan_ou_composants.get("support_materialisation", "").strip()
        if support:
            metadonnees["Materialization-Support"] = support
    elif isinstance(plan_ou_composants, list):
        target_composants = plan_ou_composants

    metadonnees = dict(metadonnees or {})
    metadonnees[CHAMP_VERSION_BAGIT] = str(STRUCTURE_VERSION)
    if plan_canonique is None:
        composants_legacy = [Component.from_legacy(item) for item in target_composants if isinstance(item, dict)]
        source_legacy = Source(
            id="source_monosource", name="Dossier local", type="local_installation",
            platform="unknown", path=dossier_source, detected_by="legacy", confidence="unknown",
        )
        for component in composants_legacy:
            component.source_id = component.source_id or source_legacy.id
        plan_canonique = CompositionPlan(
            dossier_source=dossier_source, sources=[source_legacy], components=composants_legacy,
            jeu={"titre": nom_custom or "Exemplaire sans titre"}, source="Dossier local",
        )
        plan_documentation = plan_canonique.to_legacy()

    # Le mono-source historique sans tableau ``sources`` devient un plan
    # canonique minimal. Cette inférence n'est jamais appliquée au multi-source.
    if not plan_canonique.sources and dossier_source:
        source_implicite = Source(
            id="source_monosource", name="Dossier local", type="local_installation",
            platform="unknown", path=dossier_source, detected_by="legacy", confidence="unknown",
        )
        plan_canonique.sources = [source_implicite]
        for component in plan_canonique.components:
            component.source_id = component.source_id or source_implicite.id

    # Aucun staging n'est créé avant d'avoir vérifié chaque relation
    # composant → source. Une source absente ou un chemin dangereux ne laisse
    # donc aucune publication partielle, même temporaire.
    preparations = _preparer_composants_a_copier(
        dossier_source, plan_canonique,
    )
    dossier_staging = tempfile.mkdtemp(
        prefix=f".{os.path.basename(dossier_exemplaire)}.staging-",
        dir=dossier_parent,
    )

    print(f"\n🚀 DÉBUT DE LA CRÉATION DE L'EXEMPLAIRE dans : {dossier_staging}")

    erreurs_copie = []
    tot_comps = len(target_composants)

    # 1. COPIE DES COMPOSANTS
    if progress_callback:
        progress_callback("Copie des composants sélectionnés…", 1, 5)
    composants_retenus = []
    for idx, preparation in enumerate(preparations, 1):
        comp = preparation.component

        print(f"📦 Traitement [{idx}/{tot_comps}]...")
        try:
            _copier_composant_prepare(preparation, dossier_staging)
            composants_retenus.append(_documenter_composant_resolu(preparation))
        except Exception as e:
            nom_err = comp.get('nom', 'Inconnu')
            print(f"❌ Erreur sur {nom_err} : {e}")
            erreurs_copie.append(f"{nom_err} : {e}")

    try:
        if erreurs_copie:
            raise RuntimeError("Copie incomplète : " + " ; ".join(erreurs_copie))

        # 2. GÉNÉRATION DES EMPREINTES HACHAGE / BAGIT
        if progress_callback:
            progress_callback("Construction du bag BagIt…", 2, 5)
        print("\n🔒 Calcul des empreintes SHA-256 (Génération BagIt)...")
        try:
            import bagit
        except ImportError as error:
            raise RuntimeError("La dépendance 'bagit' est obligatoire pour créer un exemplaire valide") from error
        bagit.make_bag(dossier_staging, metadonnees)

        # Ces documents sont des tag files : ils décrivent le bag sans faire
        # partie de son payload, puis sont inclus au tagmanifest par save().
        from .passeport import generer
        if progress_callback:
            progress_callback("Génération du passeport…", 3, 5)
        with open(os.path.join(dossier_staging, "PASSEPORT.md"), "w", encoding="utf-8") as fichier:
            fichier.write(generer(plan_documentation, composants_retenus) + "\n")
        with open(os.path.join(dossier_staging, "LIRE-MOI.md"), "w", encoding="utf-8") as fichier:
            fichier.write(lire_moi((plan_documentation.get("oeuvre") or {}).get("titre")))
        sources_donnees = plan_documentation.get("sources_donnees", [])
        sources_physiques = [_source_legacy(source) for source in plan_canonique.sources]
        sources_documentees = (
            sources_physiques
            if _est_plan_multisource(plan_canonique)
            else sources_donnees if sources_donnees and sources_donnees != plan_documentation.get("sources", [])
            else sources_physiques or sources_donnees
        )
        if sources_donnees or sources_physiques:
            with open(os.path.join(dossier_staging, "SOURCES.json"), "w", encoding="utf-8") as fichier:
                json.dump(
                    {
                        "schema_version": 1,
                        "detenir_structure_version": STRUCTURE_VERSION,
                        "composition_schema_version": 2,
                        "sources": sources_documentees,
                        "sources_donnees": sources_donnees,
                        "components": [{
                            "component_id": comp.get("id"),
                            "name": comp.get("nom"),
                            "source_id": comp.get("source_id"),
                            "source_type": comp.get("source_type"),
                            "source_path": comp.get("source_path"),
                            "original_path": comp.get("original_path"),
                            "final_path": comp.get("chemin_final"),
                            "platform": comp.get("platform"),
                            "product_id": comp.get("product_id"),
                            "confidence": comp.get("confidence"),
                            "detected_by": comp.get("detected_by"),
                            "evidence": comp.get("evidence", []),
                            "provenance": comp.get("provenance"),
                        } for comp in composants_retenus],
                    },
                    fichier,
                    indent=2,
                    ensure_ascii=False,
                )
        # JOURNAL.md est un tag file : il doit exister avant la dernière
        # génération du tagmanifest. Les JSON structurés suivent juste après
        # ce calcul car bagit.py ne sait pas les rebalayer de façon portable
        # dans certains chemins temporaires macOS.
        from .journal import ajouter_entree
        ajouter_entree(
            os.path.join(dossier_staging, "JOURNAL.md"),
            "Création de l'exemplaire",
            f"Exemplaire créé à partir de {len({item.get('source_id') for item in composants_retenus if item.get('source_id')})} source(s) et {len(composants_retenus)} composant(s).",
        )
        if progress_callback:
            progress_callback("Écriture du journal…", 4, 5)
        bagit.Bag(dossier_staging).save(manifests=False)
        finaliser_metadonnees_exemplaire(
            dossier_staging, plan_documentation, composants_retenus, nom_custom,
            exemplar_id=os.path.basename(dossier_exemplaire),
        )

        # Un bag techniquement généré mais incomplet ne doit jamais remplacer
        # l'exemplaire précédent.
        from .validateur import CRITERES_PAR_NOM, valider
        if progress_callback:
            progress_callback("Vérification de la validation…", 5, 5)
        validation = valider(dossier_staging, composants_retenus)
        criteres_actifs = criteres_actifs or {}
        echecs = [
            resultat["detail"] for resultat in validation
            if not resultat["ok"] and criteres_actifs.get(CRITERES_PAR_NOM.get(resultat["nom"]), True)
        ]
        if echecs:
            raise RuntimeError("Validation échouée : " + " ; ".join(echecs))

        transaction = TransactionExemplaire(dossier_staging, dossier_exemplaire, validation=validation)
        if not publier:
            return transaction
        try:
            transaction.publier()
            transaction.finaliser()
        except Exception:
            transaction.annuler()
            raise

        print("✅ EXEMPLAIRE CRÉÉ AVEC SUCCÈS !\n")
        return True, dossier_exemplaire
    except Exception:
        shutil.rmtree(dossier_staging, ignore_errors=True)
        raise

def construire_paquet(config):
    """Point d'entrée appelé par main.py / l'API GUI."""
    print("▶️ Début du traitement dans 'construire_paquet'...", flush=True)
    try:
        # Recherche du dossier source dans les clés possibles du JS
        dossier_source = config.get("dossier_source") or config.get("dossierSource") or config.get("path")

        print(f"📁 Vérification du dossier source : '{dossier_source}'", flush=True)

        if not dossier_source or not os.path.exists(dossier_source):
            msg = f"Le dossier source '{dossier_source}' est introuvable ou inexistant."
            print(f"❌ {msg}", flush=True)
            return {"error": msg}

        titre = config.get("oeuvre", {}).get("titre")

        succes, chemin_exemplaire = construire_bag(
            dossier_source=dossier_source,
            plan_ou_composants=config,
            nom_custom=titre
        )

        return {
            "success": succes,
            "dossier_exemplaire": chemin_exemplaire,
            "message": "Exemplaire BagIt généré avec succès !"
        }
    except Exception as e:
        print(f"❌ ERREUR GLOBALE : {e}", flush=True)
        return {"error": f"Erreur lors de la construction du paquet : {str(e)}"}
