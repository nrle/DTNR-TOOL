import os

from .structure_exemplaire import dossier_physique

TYPES_VALIDES = {"fondamental", "officiel", "documentaire", "media", "communautaire", "memoire"}
CRITERES_PAR_NOM = {
    "Cohérence": "coherence",
    "Provenance": "provenance",
    "Complétude": "completude",
    "Intégrité": "integrite",
    "Contenu minimal": "contenu_minimal",
}


def _base_reelle(dossier_exemplaire):
    if os.path.isdir(os.path.join(dossier_exemplaire, "data")):
        return os.path.join(dossier_exemplaire, "data")
    return dossier_exemplaire


def valider(dossier_exemplaire, composants):
    resultats = []
    composants = composants if isinstance(composants, list) else []
    checked = [c for c in composants if isinstance(c, dict) and c.get("checked", True)]

    au_moins_un_composant = len(checked) > 0
    resultats.append({"nom": "Contenu minimal", "ok": au_moins_un_composant,
        "detail": "Au moins un composant sélectionné." if au_moins_un_composant
                  else "Aucun composant sélectionné — un exemplaire ne peut pas être vide."})

    base = _base_reelle(dossier_exemplaire)

    coherent = all(isinstance(c, dict) and c.get("type") in TYPES_VALIDES for c in composants)
    resultats.append({"nom": "Cohérence", "ok": coherent,
        "detail": "Types de composants valides." if coherent else "Type de composant invalide détecté."})

    provenance_ok = all(c.get("provenance") for c in checked)
    resultats.append({"nom": "Provenance", "ok": provenance_ok,
        "detail": "Toutes les provenances sont renseignées." if provenance_ok else "Provenance manquante."})

    manquants = []
    for c in checked:
        if c.get("obligatoire"):
            if c.get("chemin_final"):
                chemins_finaux = [c["chemin_final"]]
            else:
                nom = os.path.basename(c["nom"])
                chemins_finaux = [
                    os.path.join(c["type"], nom),
                    os.path.join(dossier_physique(c["type"]), nom),
                ]
            chemins_attendus = [os.path.realpath(os.path.join(base, chemin)) for chemin in chemins_finaux]
            autorises = [
                chemin for chemin in chemins_attendus
                if os.path.commonpath([os.path.realpath(base), chemin]) == os.path.realpath(base)
            ]
            if not autorises or not any(os.path.exists(chemin) for chemin in autorises):
                manquants.append(c["nom"])
    resultats.append({"nom": "Complétude", "ok": len(manquants) == 0,
        "detail": "Tous les composants obligatoires sont présents sur disque." if not manquants
                  else f"Manquant réellement sur disque : {', '.join(manquants)}"})

    try:
        import bagit
    except ImportError:
        integre = False
        detail = "Dépendance BagIt indisponible : l'intégrité ne peut pas être vérifiée."
    else:
        try:
            bag = bagit.Bag(dossier_exemplaire)
            integre = bag.is_valid()
            detail = "Empreintes BagIt vérifiées." if integre else "Échec de la vérification BagIt."
        except Exception as error:
            integre = False
            detail = f"BagIt invalide ou illisible : {error}"
    resultats.append({"nom": "Intégrité", "ok": integre, "detail": detail})

    return resultats
