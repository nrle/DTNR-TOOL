import json
import importlib.util
from pathlib import Path

from detenir_core.parametres import ParametresManager
from detenir_core.structure_exemplaire import CATEGORIES_PHYSIQUES_V2, lire_moi
from main import Api, DOCUMENTS_MARKDOWN_AIDE


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_catalogues_fr_en_sont_locaux_symetriques_et_complets():
    fr = json.loads((PROJECT_ROOT / "static/locales/fr.json").read_text(encoding="utf-8"))
    en = json.loads((PROJECT_ROOT / "static/locales/en.json").read_text(encoding="utf-8"))

    assert set(fr) == set(en)
    assert len(fr) >= 500
    for key in (
        "nav.home", "nav.library", "nav.create", "nav.analyse", "nav.settings",
        "collection.empty", "detail.personal_exemplar", "maintenance.title",
        "settings.language", "third_party.version_unverified",
    ):
        assert fr[key]
        assert en[key]


def test_langue_est_persistee_dans_les_parametres_existants(tmp_path):
    fichier = tmp_path / "parametres.json"
    manager = ParametresManager(str(fichier))

    assert manager.get_parametres()["langue"] == "en"
    assert manager.sauvegarder_parametres({"langue": "en", "theme": "symmetry"})["langue"] == "en"
    assert ParametresManager(str(fichier)).get_parametres()["langue"] == "en"
    assert manager.sauvegarder_parametres({"langue": "fr"})["langue"] == "fr"
    assert ParametresManager(str(fichier)).get_parametres()["langue"] == "fr"
    assert manager.sauvegarder_parametres({"langue": "de"})["langue"] == "en"


def test_api_charge_uniquement_les_deux_catalogues_embarques():
    api = Api.__new__(Api)
    locales = api.get_locales()

    assert set(locales) == {"fr", "en"}
    assert locales["fr"]["nav.library"] == "Bibliothèque"
    assert locales["en"]["nav.library"] == "Library"


def test_document_anglais_est_autorise_et_embarque():
    assert "UNDERSTANDING_YOUR_EXEMPLAR.md" in DOCUMENTS_MARKDOWN_AIDE
    api = Api.__new__(Api)
    document = api.lire_document_aide("UNDERSTANDING_YOUR_EXEMPLAR.md")

    assert document["succes"] is True
    assert document["contenu"].startswith("# Understanding your Exemplar")


def test_lire_moi_est_bilingue_sans_dependre_de_la_langue_ui():
    contenu = lire_moi("POSTAL")

    assert "## Français — POSTAL" in contenu
    assert "## English — POSTAL" in contenu
    assert "`PASSEPORT.md`" in contenu
    assert "`JOURNAL.md`" in contenu
    assert CATEGORIES_PHYSIQUES_V2 == {
        "fondamental": "Jeu",
        "officiel": "Jeu",
        "documentaire": "Documentation",
        "media": "Médias",
        "communautaire": "Mods",
        "memoire": "Bonus",
    }


def test_catalogue_ne_traduit_pas_les_fixtures_metadata():
    en = json.loads((PROJECT_ROOT / "static/locales/en.json").read_text(encoding="utf-8"))
    serialise = json.dumps(en, ensure_ascii=False)

    assert "POSTAL" not in serialise
    assert "Running With Scissors" not in serialise
    assert "metadata_ui" not in serialise


def test_audit_ui_couvre_les_templates_dynamiques_sans_candidat_francais():
    chemin = PROJECT_ROOT / "scripts/audit_ui_i18n.py"
    specification = importlib.util.spec_from_file_location("audit_ui_i18n", chemin)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)

    assert module.TEMPLATE_STRING.flags & module.re.DOTALL
    assert module.candidates() == []


def test_modeles_dynamiques_sont_appeles_explicitement_dans_les_rendus():
    index = (PROJECT_ROOT / "static/index.html").read_text(encoding="utf-8")
    creation = (PROJECT_ROOT / "static/js/views/create.js").read_text(encoding="utf-8")
    metadata = (PROJECT_ROOT / "static/js/components/metadata-preview.js").read_text(encoding="utf-8")
    console = (PROJECT_ROOT / "static/js/views/console.js").read_text(encoding="utf-8")

    for key in (
        "analyse.third_party_counts", "materialize.copy_target",
        "health.current_state.one", "maintenance.cleanup_refused",
        "third_party.runtime_required", "detail.component_source",
    ):
        assert key in index
    for key in (
        "metadata.languages_label", "metadata.executable_label",
        "create.platform_data_applied",
    ):
        assert key in creation
    assert "metadata.provider_confidence" in metadata
    assert "metadata.preview_named" in metadata
    assert "console.audit_named" in console
