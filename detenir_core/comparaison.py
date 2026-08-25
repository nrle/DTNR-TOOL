import hashlib
import os
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .audit import _calculer_empreinte
from .fichiers_systeme import est_fichier_systeme_non_significatif
from .journal import ecrire_evenement
from .modeles import ComparisonDifference, ComparisonResult, ExemplarState, JournalEvent


def _iter_actual_files(dossier_exemplaire: str) -> Dict[str, str]:
    if not dossier_exemplaire or not os.path.isdir(dossier_exemplaire):
        return {}
    resultat: Dict[str, str] = {}
    for racine, dossiers, fichiers in os.walk(dossier_exemplaire):
        dossiers[:] = [d for d in dossiers if d != "metadata"]
        for nom in fichiers:
            if est_fichier_systeme_non_significatif(nom):
                continue
            if nom.startswith("manifest-") or nom.startswith("tagmanifest-") or nom in {"bag-info.txt", "fetch.txt", "checksum.txt", "JOURNAL.md", "PASSEPORT.md", "LIRE-MOI.md", "SOURCES.json", "CHANGEMENTS.json"}:
                continue
            chemin = os.path.join(racine, nom)
            try:
                relatif = os.path.relpath(chemin, dossier_exemplaire).replace(os.sep, "/")
            except ValueError:
                continue
            if relatif.startswith("../"):
                continue
            resultat[relatif] = chemin
    return resultat


def _expected_map(state: ExemplarState) -> Dict[str, Dict[str, object]]:
    expected: Dict[str, Dict[str, object]] = {}
    for item in state.tracked_files:
        if not isinstance(item, dict):
            continue
        chemin = item.get("path")
        if not isinstance(chemin, str) or not chemin:
            continue
        if est_fichier_systeme_non_significatif(chemin):
            continue
        expected[chemin.replace("\\", "/")] = item
    return expected


def _hash_expected(path: str, expected_hash: Optional[str]) -> Tuple[Optional[str], str]:
    if not expected_hash:
        return None, "UNSPECIFIED"
    try:
        return _calculer_empreinte(path, "sha256"), "SHA256"
    except OSError:
        return None, "UNREADABLE"


def comparer_etat_contre_exemplaire(state: ExemplarState, dossier_exemplaire: str) -> ComparisonResult:
    if not isinstance(state, ExemplarState):
        raise ValueError("L’état à comparer doit être un ExemplarState.")
    if not dossier_exemplaire or not os.path.isdir(dossier_exemplaire):
        raise FileNotFoundError(f"Le dossier de l’exemplaire est introuvable : {dossier_exemplaire}")

    expected_by_path = _expected_map(state)
    actual_by_path = _iter_actual_files(dossier_exemplaire)
    differences: List[ComparisonDifference] = []

    for relative_path in sorted(expected_by_path):
        reference = expected_by_path[relative_path]
        actual_path = os.path.join(dossier_exemplaire, *relative_path.split("/"))
        if not os.path.exists(actual_path):
            differences.append(
                ComparisonDifference(
                    path=relative_path,
                    expected_state="PRESENT",
                    observed_state="MISSING",
                    type="MISSING",
                    expected_hash=reference.get("sha256"),
                    expected_size=reference.get("size"),
                    certainty="observed",
                    details="Fichier enregistré dans l’état mais absent sur le disque.",
                )
            )
            continue
        if not os.access(actual_path, os.R_OK):
            differences.append(
                ComparisonDifference(
                    path=relative_path,
                    expected_state="READABLE",
                    observed_state="UNREADABLE",
                    type="UNREADABLE",
                    expected_hash=reference.get("sha256"),
                    expected_size=reference.get("size"),
                    certainty="observed",
                    details="Le fichier est présent mais non lisible.",
                )
            )
            continue
        try:
            observed_hash = hashlib.sha256()
            with open(actual_path, "rb") as fichier:
                for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
                    observed_hash.update(bloc)
            observed_hash_value = observed_hash.hexdigest()
            observed_size = os.path.getsize(actual_path)
        except OSError:
            differences.append(
                ComparisonDifference(
                    path=relative_path,
                    expected_state="READABLE",
                    observed_state="UNREADABLE",
                    type="UNREADABLE",
                    expected_hash=reference.get("sha256"),
                    expected_size=reference.get("size"),
                    certainty="observed",
                    details="Impossible de calculer la preuve d’intégrité du fichier actuel.",
                )
            )
            continue

        expected_hash = reference.get("sha256")
        expected_size = reference.get("size")
        if expected_hash and observed_hash_value != expected_hash:
            differences.append(
                ComparisonDifference(
                    path=relative_path,
                    expected_state="MATCHED",
                    observed_state="DIFFERENT",
                    type="MODIFIED",
                    expected_hash=str(expected_hash),
                    observed_hash=observed_hash_value,
                    expected_size=expected_size,
                    observed_size=observed_size,
                    certainty="observed",
                    details="Le contenu du fichier a changé par rapport à l’état de référence.",
                )
            )
        elif expected_size is not None and observed_size != expected_size:
            differences.append(
                ComparisonDifference(
                    path=relative_path,
                    expected_state="MATCHED",
                    observed_state="DIFFERENT",
                    type="MODIFIED",
                    expected_hash=str(expected_hash) if expected_hash else None,
                    observed_hash=observed_hash_value,
                    expected_size=expected_size,
                    observed_size=observed_size,
                    certainty="observed",
                    details="La taille du fichier diffère de celle enregistrée dans l’état.",
                )
            )
        else:
            pass

    for relative_path in sorted(actual_by_path):
        if relative_path in expected_by_path:
            continue
        actual_path = actual_by_path[relative_path]
        if not os.path.isfile(actual_path):
            continue
        try:
            os.path.getsize(actual_path)
        except OSError:
            continue
        differences.append(
            ComparisonDifference(
                path=relative_path,
                expected_state="ABSENT",
                observed_state="PRESENT",
                type="NEW",
                observed_hash=_calculer_empreinte(actual_path, "sha256"),
                certainty="observed",
                details="Un fichier a été ajouté dans le périmètre réel du dossier, sans figurer dans l’état.",
            )
        )

    sorted_differences = sorted(differences, key=lambda item: item.path)
    result = ComparisonResult(
        reference_state_id=state.id,
        checked_files=len(expected_by_path),
        differences=sorted_differences,
    )
    result.identical_count = sum(1 for item in sorted_differences if item.type == "UNCHANGED")
    result.modified_count = sum(1 for item in sorted_differences if item.type == "MODIFIED")
    result.missing_count = sum(1 for item in sorted_differences if item.type == "MISSING")
    result.new_count = sum(1 for item in sorted_differences if item.type == "NEW")
    result.unreadable_count = sum(1 for item in sorted_differences if item.type == "UNREADABLE")

    # On ne compte que les fichiers identiques à partir des différences explicites ;
    # les fichiers non listés ne sont pas encore “identiques” au sens d’un état de référence.
    if result.checked_files:
        result.identical_count = result.checked_files - (result.modified_count + result.missing_count + result.unreadable_count)
        if result.identical_count < 0:
            result.identical_count = 0
    return result


def resumer_comparaison(result: ComparisonResult) -> str:
    return result.summary()


def verifier_etat_exemplaire(state: ExemplarState, dossier_exemplaire: str, journal_path: Optional[str] = None) -> ComparisonResult:
    result = comparer_etat_contre_exemplaire(state, dossier_exemplaire)
    journal_cible = journal_path or os.path.join(dossier_exemplaire, "JOURNAL.md")
    event = JournalEvent(
        id=f"evt-check-{state.id.lower()}",
        type="INTEGRITY_CHECKED",
        date=state.created_at,
        message=f"Vérification d’intégrité de l’état {state.id}",
        before_state_id=state.id,
        after_state_id=state.id,
        metadata={
            "status": result.global_status,
            "modified_count": result.modified_count,
            "missing_count": result.missing_count,
            "new_count": result.new_count,
            "unreadable_count": result.unreadable_count,
        },
        origin="comparison",
    )
    ecrire_evenement(journal_cible, event)
    metadata_journal = os.path.join(dossier_exemplaire, "metadata", "journal.json")
    ecrire_evenement(metadata_journal, event)
    return result
