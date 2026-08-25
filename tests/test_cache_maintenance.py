import os
from pathlib import Path

import pytest

from detenir_core.chemins import CheminsDonnees
from detenir_core.maintenance import mesurer_caches_reconstruisibles, vider_caches_reconstruisibles
from detenir_core.metadata.cache import MetadataCache
from detenir_core.securite import verifier_chemin_dans_racine
from detenir_core.sources.cache import CacheSources


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_cache_vide_est_idempotent_et_ne_cree_pas_la_racine(tmp_path):
    chemins = CheminsDonnees.creer(tmp_path / "donnees-absentes")

    premier = vider_caches_reconstruisibles(chemins)
    second = vider_caches_reconstruisibles(chemins)

    assert premier == second
    assert premier["ok"] is True
    assert premier["succes"] is True
    assert premier["files_removed"] == 0
    assert premier["bytes_freed"] == 0
    assert not chemins.racine.exists()


def test_nettoyage_supprime_seulement_les_caches_reconstruisibles(tmp_path):
    chemins = CheminsDonnees.creer(tmp_path / "donnees")
    caches = {
        chemins.cache_metadata / "postal" / "metadata.json": b"metadata",
        chemins.cache_sources / "gog" / "postal.json": b"source-cache",
        chemins.cache_exemplaires / "postal" / "index.json": b"legacy-index",
    }
    proteges = {
        chemins.collection: b"collection-utilisateur",
        chemins.parametres: b"parametres-utilisateur",
        chemins.audits: b"audits-utilisateur",
        chemins.exemplaires / "postal" / "PASSEPORT.md": b"passeport",
        chemins.exemplaires / "postal" / "JOURNAL.md": b"journal",
        chemins.versions / "postal" / "blobs" / "aa": b"blob-version",
        chemins.sauvegardes / "sauvegarde.zip": b"sauvegarde",
        chemins.rapports / "audit.md": b"rapport",
        chemins.cache_outils_tiers / "staging" / "transaction.json": b"recuperation",
    }
    for path, content in {**caches, **proteges}.items():
        _write(path, content)

    mesure_avant = mesurer_caches_reconstruisibles(chemins)
    assert mesure_avant["succes"] is True
    assert mesure_avant["files"] == len(caches)
    assert mesure_avant["bytes"] == sum(len(content) for content in caches.values())

    resultat = vider_caches_reconstruisibles(chemins)

    assert resultat["ok"] is True
    assert resultat["succes"] is True
    assert resultat["files_removed"] == len(caches)
    assert resultat["bytes_freed"] == sum(len(content) for content in caches.values())
    assert resultat["caches"] == ["metadata", "sources", "exemplaires"]
    assert resultat["protected"] == ["third_party"]
    assert resultat["errors"] == []
    assert all(not path.exists() for path in caches)
    assert all(path.read_bytes() == content for path, content in proteges.items())

    resultat_absent = vider_caches_reconstruisibles(chemins)
    assert resultat_absent["succes"] is True
    assert resultat_absent["files_removed"] == 0
    mesure_apres = mesurer_caches_reconstruisibles(chemins)
    assert mesure_apres["succes"] is True
    assert mesure_apres["files"] == 0
    assert mesure_apres["bytes"] == 0


def test_nettoyage_refuse_un_lien_symbolique_hors_racine_sans_rien_supprimer(tmp_path):
    if not hasattr(os, "symlink"):
        pytest.skip("Liens symboliques indisponibles")
    chemins = CheminsDonnees.creer(tmp_path / "donnees")
    exterieur = tmp_path / "exterieur"
    _write(exterieur / "secret.txt", b"hors-racine")
    chemins.cache.mkdir(parents=True)
    chemins.cache_metadata.symlink_to(exterieur, target_is_directory=True)
    _write(chemins.cache_sources / "gog" / "conserve.json", b"cache-conserve")

    resultat = vider_caches_reconstruisibles(chemins)

    assert resultat["ok"] is False
    assert resultat["succes"] is False
    assert resultat["errors"]
    assert (exterieur / "secret.txt").read_bytes() == b"hors-racine"
    assert (chemins.cache_sources / "gog" / "conserve.json").read_bytes() == b"cache-conserve"


def test_garde_fou_generique_refuse_un_chemin_hors_racine(tmp_path):
    racine = tmp_path / "racine"
    with pytest.raises(ValueError, match="hors de la racine"):
        verifier_chemin_dans_racine(tmp_path / "ailleurs", racine)


def test_caches_se_reconstruisent_normalement_apres_suppression(tmp_path):
    chemins = CheminsDonnees.creer(tmp_path / "donnees")
    metadata = MetadataCache(chemins.cache_metadata)
    sources = CacheSources(chemins.cache_sources)
    metadata.save_search("postal", {"title": "Postal"}, {"matches": []})
    sources.ecrire("gog", "postal", {"titre": "Postal"})

    assert vider_caches_reconstruisibles(chemins)["succes"] is True
    assert metadata.read("postal") is None
    assert sources.lire("gog", "postal") is None

    metadata.save_search("postal", {"title": "Postal"}, {"matches": ["recree"]})
    sources.ecrire("gog", "postal", {"titre": "Postal reconstruit"})
    assert metadata.read("postal")["search"]["matches"] == ["recree"]
    assert sources.lire("gog", "postal")["contenu"]["titre"] == "Postal reconstruit"


def test_operation_api_est_disponible_et_retourne_le_contrat_structure(tmp_path):
    from main import Api

    api = Api(data_root=tmp_path / "donnees-api", migrate_legacy=False)
    try:
        _write(api.data_paths.cache_metadata / "postal" / "metadata.json", b"cache-api")
        taille = api.get_cache_size()
        resultat = api.vider_cache()
        taille_apres = api.get_cache_size()
    finally:
        api.close()

    assert resultat["ok"] is True
    assert resultat["succes"] is True
    assert resultat["files_removed"] == 1
    assert resultat["bytes_freed"] == len(b"cache-api")
    assert resultat["errors"] == []
    assert taille["bytes"] == len(b"cache-api")
    assert taille_apres["bytes"] == 0
