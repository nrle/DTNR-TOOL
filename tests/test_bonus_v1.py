import json
from pathlib import Path
from unittest import mock

import pytest

from detenir_core.support import diagnostic_exportable, ecrire_diagnostic_export
from detenir_core.version import APP_LICENSE_STATUS, APP_RELEASE_STATUS, APP_VERSION
from main import Api, DOCUMENTS_MARKDOWN_AIDE


def test_about_expose_version_rc_licence_et_racine_active(tmp_path):
    api = Api(data_root=tmp_path / "donnees", migrate_legacy=False)
    try:
        resultat = api.get_about()
    finally:
        api.close()
    assert resultat["nom"] == "Détenir"
    assert resultat["version"] == APP_VERSION
    assert resultat["statut"] == APP_RELEASE_STATUS
    assert resultat["dossier_donnees"] == str((tmp_path / "donnees").resolve())
    assert resultat["statut"] == "Release Candidate"
    assert resultat["licence"] == "Licence du projet : GNU GPL v3 ou ultérieure (GPL-3.0-or-later)"


def test_quatre_documents_about_sont_lus_depuis_la_liste_blanche(tmp_path):
    assert DOCUMENTS_MARKDOWN_AIDE == {
        "COMPRENDRE_MON_EXEMPLAIRE.md", "UNDERSTANDING_YOUR_EXEMPLAR.md",
        "INSTALLATION.md", "DEVELOPPEMENT.md",
    }
    api = Api(data_root=tmp_path / "donnees", migrate_legacy=False)
    try:
        for document in DOCUMENTS_MARKDOWN_AIDE:
            assert api.lire_document_aide(document)["succes"] is True
        assert api.lire_document_aide("../README.md")["succes"] is False
    finally:
        api.close()


def test_ouvrir_donnees_utilise_uniquement_chemins_donnees(tmp_path):
    api = Api(data_root=tmp_path / "donnees", migrate_legacy=False)
    try:
        with mock.patch("main.subprocess.Popen") as ouvrir:
            resultat = api.ouvrir_dossier_donnees()
    finally:
        api.close()
    assert resultat["succes"] is True
    assert resultat["dossier"] == str((tmp_path / "donnees").resolve())
    assert ouvrir.call_args.args[0][-1] == resultat["dossier"]


def test_diagnostic_exportable_exclut_secrets_chemins_et_erreurs_brutes(tmp_path):
    racine = tmp_path / "donnees-privees"
    diagnostic = {
        "version_python": "3.13.1",
        "systeme": {"nom": "TestOS", "version": "1", "architecture": "arm64"},
        "dossier_donnees": str(racine),
        "racine": {"existe": True, "lecture": True, "ecriture": False, "erreur_ecriture": "token=secret"},
        "collection": {"presente": True, "lisible": False, "erreur": f"{racine}/collection.json token=secret"},
        "exemplaires_indexes": None,
        "recuperations_a_examiner": 2,
        "dependances": {"webview": {"paquet": "pywebview", "disponible": True, "version": "6.1"}},
        "token": "secret",
    }
    export = diagnostic_exportable(diagnostic)
    serialise = json.dumps(export, ensure_ascii=False)
    assert export["application"]["version"] == APP_VERSION
    assert export["systeme"]["nom"] == "TestOS"
    assert export["donnees"]["emplacement_logique"] == "racine de données Détenir"
    assert export["collection"]["lisible"] is False
    assert export["recuperations_a_examiner"] == 2
    assert "secret" not in serialise
    assert str(racine) not in serialise
    assert "executable" not in serialise


def test_export_diagnostic_est_atomique_hors_racine_et_api_sans_chemin_client(tmp_path):
    racine = tmp_path / "donnees"
    api = Api(data_root=racine, migrate_legacy=False)
    destination = tmp_path / "support" / "diagnostic-support"
    destination.parent.mkdir()
    api._choisir_destination_diagnostic = lambda: str(destination)
    try:
        resultat = api.exporter_diagnostic()
    finally:
        api.close()
    chemin = Path(resultat["chemin"])
    assert resultat["succes"] is True
    assert chemin == destination.with_suffix(".json")
    contenu = json.loads(chemin.read_text(encoding="utf-8"))
    assert contenu["application"]["nom"] == "Détenir"
    assert contenu["donnees"]["emplacement_logique"] == "racine de données Détenir"
    assert "dossier_donnees" not in contenu
    with pytest.raises(ValueError, match="hors de la racine"):
        ecrire_diagnostic_export({}, racine / "diagnostic.json", racine)


def test_fermeture_ne_confirme_que_pendant_une_operation_active(tmp_path):
    api = Api(data_root=tmp_path / "donnees", migrate_legacy=False)

    class Fenetre:
        def __init__(self, choix):
            self.choix = choix
            self.appels = []

        def create_confirmation_dialog(self, titre, message):
            self.appels.append((titre, message))
            return self.choix

    try:
        inactive = Fenetre(False)
        assert api.confirmer_fermeture_si_operation(inactive) is True
        assert inactive.appels == []
        with api._operations_lock:
            api._operations["longue"] = {"statut": "en_cours"}
        annuler = Fenetre(False)
        fermer = Fenetre(True)
        assert api.confirmer_fermeture_si_operation(annuler) is False
        assert api.confirmer_fermeture_si_operation(fermer) is True
        assert "Une opération est encore en cours" in annuler.appels[0][1]
        with api._operations_lock:
            api._operations["longue"]["statut"] = "terminee"
        assert api.confirmer_fermeture_si_operation(Fenetre(False)) is True
    finally:
        api.close()
