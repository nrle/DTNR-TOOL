from datetime import date
from html import unescape
import re


_CHAMPS_METADATA = (
    "title",
    "developer",
    "publisher",
    "release_date",
    "summary",
    "external_ids",
    "genres",
    "platforms",
)

_LIBELLES_METADATA = {
    "title": "Titre",
    "developer": "Développeur",
    "publisher": "Éditeur",
    "release_date": "Date de sortie",
    "summary": "Résumé",
    "external_ids": "Identifiants externes",
    "genres": "Genres",
    "platforms": "Plateformes",
}

_LIBELLES_PROVIDERS = {
    "steam": "Steam Store",
    "pcgamingwiki": "PCGamingWiki",
}

_LIBELLES_CONFIANCE = {
    "high": "élevée",
    "medium": "moyenne",
    "low": "faible",
    "unknown": "inconnue",
}


def _texte_metadata(value):
    if isinstance(value, dict):
        value = " · ".join(
            f"{cle}: {item}" for cle, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        )
    elif isinstance(value, (list, tuple, set)):
        value = ", ".join(str(item) for item in value)
    texte = unescape(str(value or ""))
    texte = re.sub(r"<[^>]*>", " ", texte)
    return re.sub(r"\s+", " ", texte).strip()


def _lignes_metadata_choisies(plan):
    metadata_ui = plan.get("metadata_ui") if isinstance(plan.get("metadata_ui"), dict) else {}
    champs = metadata_ui.get("fields") if isinstance(metadata_ui.get("fields"), dict) else {}
    provenance = metadata_ui.get("provenance") if isinstance(metadata_ui.get("provenance"), dict) else {}
    noms = [nom for nom in _CHAMPS_METADATA if _texte_metadata(champs.get(nom))]
    noms.extend(sorted(nom for nom in champs if nom not in _CHAMPS_METADATA and _texte_metadata(champs[nom])))
    if not noms:
        return []

    lignes = [
        "",
        "## Métadonnées descriptives choisies",
        "",
        "Ces informations ont été validées explicitement lors de l’enrichissement ; elles ne remplacent pas les preuves locales.",
    ]
    for nom in noms:
        lignes.extend([
            "",
            f"### {_LIBELLES_METADATA.get(nom, nom.replace('_', ' ').capitalize())}",
            f"Valeur : {_texte_metadata(champs[nom])}",
        ])
        source = provenance.get(nom) if isinstance(provenance.get(nom), dict) else {}
        provider = str(source.get("provider") or "").strip().lower()
        confiance = str(source.get("confidence") or "").strip().lower()
        if provider:
            lignes.append(f"Provider : {_LIBELLES_PROVIDERS.get(provider, provider)}")
        if confiance:
            lignes.append(f"Confiance : {_LIBELLES_CONFIANCE.get(confiance, confiance)}")
        if source.get("external_id"):
            lignes.append(f"Identifiant externe : {_texte_metadata(source['external_id'])}")
        source_url = str(source.get("source_url") or "").strip()
        if source_url.lower().startswith("https://") and not re.search(r"\s", source_url):
            lignes.append(f"Source : {source_url}")
        if source.get("retrieved_at"):
            lignes.append(f"Récupérée le : {_texte_metadata(source['retrieved_at'])}")
    return lignes


def _libelle_type_source(source):
    type_source = source.get("source_type") or source.get("type") or "unknown"
    return {
        "local_installation": "Installation locale",
        "offline_installer": "Installateur GOG",
        "probable_gog_installer": "Installateur GOG probable",
        "local_installer": "Installateur local",
        "manual_file": "Documentation ajoutée manuellement",
    }.get(type_source, type_source.replace("_", " ").capitalize())


def generer(plan, composants_retenus):
    oeuvre = plan.get("oeuvre", {})
    titre = oeuvre.get("titre", "Exemplaire sans titre")
    sources = plan.get("sources", []) or plan.get("sources_donnees", [])
    lignes = [
        f"# Passeport — {titre}",
        "",
        f"Identité : {titre}",
        f"Variation : {plan.get('variation', '')}",
        f"Sources : {len(sources)}" if len(sources) > 1 else f"Source : {plan.get('source', '')}",
        f"Support de matérialisation : {plan.get('support_materialisation', '')}",
        f"Date de création de l'exemplaire : {date.today().isoformat()}",
        "",
        "## Composition",
    ]
    for c in composants_retenus:
        oblig = "obligatoire" if c.get("obligatoire") else "optionnel"
        source = c.get("source_id")
        destination = c.get("chemin_final")
        detail = f"- {c['nom']} ({c['type']}, {oblig})"
        if source:
            detail += f" — source : {source}"
        if destination:
            detail += f" — conservé : data/{destination}"
        lignes.append(detail)
    if sources:
        lignes.extend(["", "## Sources de données"])
        for source in sources:
            nom = source.get("name") or source.get("nom") or _libelle_type_source(source)
            plateforme = source.get("platform") or source.get("plateforme") or "local / inconnue"
            lignes.extend([
                "",
                f"### {nom}",
                f"Type : {_libelle_type_source(source)}",
                f"Plateforme : {str(plateforme).upper() if plateforme != 'local / inconnue' else plateforme}",
                f"Identifiant de source : {source.get('id') or source.get('source_id') or 'inconnu'}",
                f"Confiance : {source.get('confidence') or source.get('confiance') or 'inconnue'}",
                f"Détection : {source.get('detected_by') or source.get('methode') or 'non documentée'}",
            ])
            if source.get("product_id"):
                lignes.append(f"Identifiant produit : {source['product_id']}")
            if source.get("path") or source.get("chemin"):
                lignes.append(f"Emplacement d’origine : {source.get('path') or source.get('chemin')}")
            preuves = source.get("evidence") or []
            if preuves:
                if not isinstance(preuves, list):
                    preuves = [preuves]
                lignes.append(f"Preuves : {', '.join(str(item) for item in preuves)}")
            donnees_locales = source.get("donnees_locales")
            if isinstance(donnees_locales, dict):
                meta = donnees_locales.get("metadonnees", {})
                detail = donnees_locales.get("source", "manifeste local")
                if meta.get("titre"):
                    detail += f" — {meta['titre']}"
                if meta.get("version"):
                    detail += f" — version {meta['version']}"
                lignes.append(f"Métadonnées locales : {detail}")
            enrichissement = source.get("enrichissement")
            if isinstance(enrichissement, dict):
                lignes.append(
                    f"Métadonnées : {enrichissement.get('source', 'source distante')}, "
                    f"collectées le {enrichissement.get('collecte_le', 'date inconnue')}"
                )
    lignes.extend(_lignes_metadata_choisies(plan))
    return "\n".join(lignes)
