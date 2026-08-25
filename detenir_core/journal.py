import json
import os
import tempfile
from datetime import date, datetime, timezone

from .modeles import JournalEvent


def _ecrire_json_atomique(chemin, donnees):
    """Écrit un document JSON sans remplacer une version valide par un écrit partiel."""
    dossier = os.path.dirname(os.path.abspath(chemin))
    os.makedirs(dossier, exist_ok=True)
    temporaire = None
    try:
        descripteur, temporaire = tempfile.mkstemp(prefix=".metadata-", suffix=".json", dir=dossier)
        with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
            json.dump(donnees, fichier, indent=2, ensure_ascii=False)
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(temporaire, chemin)
    finally:
        if temporaire and os.path.exists(temporaire):
            os.unlink(temporaire)


def _lire_json_structured(chemin, cle):
    try:
        with open(chemin, "r", encoding="utf-8") as fichier:
            donnees = json.load(fichier)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as erreur:
        raise RuntimeError(f"Document structuré illisible : {chemin}") from erreur
    if not isinstance(donnees, dict) or not isinstance(donnees.get(cle), list):
        raise RuntimeError(f"Document structuré invalide : {chemin}")
    return donnees


def ajouter_entree(chemin_journal, titre_evenement, details):
    entete = "# Journal d'exemplaire\n\n" if not os.path.exists(chemin_journal) else ""
    entree = f"## {date.today().isoformat()} — {titre_evenement}\n{details}\n\n"
    with open(chemin_journal, "a", encoding="utf-8") as f:
        f.write(entete + entree)
    return entree


def lire(chemin_journal):
    if not os.path.exists(chemin_journal):
        return ""
    with open(chemin_journal, encoding="utf-8") as f:
        return f.read()


def _chemin_metadata(dossier_exemplaire):
    if not dossier_exemplaire:
        return None
    base = os.path.abspath(dossier_exemplaire)
    meta_dir = os.path.join(base, "metadata")
    os.makedirs(meta_dir, exist_ok=True)
    return meta_dir


def _chemin_journal_structured(dossier_exemplaire):
    meta_dir = _chemin_metadata(dossier_exemplaire)
    if not meta_dir:
        return None
    return os.path.join(meta_dir, "journal.json")


def _chemin_states_structured(dossier_exemplaire):
    meta_dir = _chemin_metadata(dossier_exemplaire)
    if not meta_dir:
        return None
    return os.path.join(meta_dir, "states.json")


def lire_evenements(dossier_exemplaire):
    chemin = _chemin_journal_structured(dossier_exemplaire)
    if not chemin or not os.path.exists(chemin):
        return []
    donnees = _lire_json_structured(chemin, "events")
    return [JournalEvent.from_dict(item) for item in donnees["events"] if isinstance(item, dict)]


def ecrire_evenement(chemin_journal, evenement):
    if not isinstance(evenement, JournalEvent):
        evenement = JournalEvent.from_dict(evenement)
    if chemin_journal.endswith(".md"):
        with open(chemin_journal, "a", encoding="utf-8") as fichier:
            if not os.path.exists(chemin_journal) or os.path.getsize(chemin_journal) == 0:
                fichier.write("# Journal d'exemplaire\n\n")
            fichier.write(f"## {evenement.date} — {evenement.type}\n")
            fichier.write(f"{evenement.message}\n")
            if evenement.before_state_id:
                fichier.write(f"before_state: {evenement.before_state_id}\n")
            if evenement.after_state_id:
                fichier.write(f"after_state: {evenement.after_state_id}\n")
            fichier.write("\n")
        return evenement

    donnees = {"events": []}
    if os.path.exists(chemin_journal):
        donnees = _lire_json_structured(chemin_journal, "events")
    donnees["events"].append(evenement.to_dict())
    _ecrire_json_atomique(chemin_journal, donnees)
    return evenement


def enregistrer_etat_exemplaire(dossier_exemplaire, state):
    chemin = _chemin_states_structured(dossier_exemplaire)
    if not chemin:
        return None
    donnees = {"schema_version": 1, "states": []}
    if os.path.exists(chemin):
        donnees = _lire_json_structured(chemin, "states")
    donnees["states"].append(state.to_dict())
    _ecrire_json_atomique(chemin, donnees)
    return state


def charger_etats_exemplaire(dossier_exemplaire):
    chemin = _chemin_states_structured(dossier_exemplaire)
    if not chemin or not os.path.exists(chemin):
        return []
    donnees = _lire_json_structured(chemin, "states")
    return [state for state in donnees["states"] if isinstance(state, dict)]
