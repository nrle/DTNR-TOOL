#!/usr/bin/env python3
"""Smoke test V1 isolé : aucun accès aux données utilisateur réelles."""

import os
from pathlib import Path
import sys
import tempfile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from detenir_core.chemins import DATA_DIR_ENV
from detenir_core.diagnostic_demarrage import verifier_dependances_obligatoires


def main():
    verifier_dependances_obligatoires()
    with tempfile.TemporaryDirectory(prefix="detenir-smoke-") as temporaire:
        racine = Path(temporaire) / "donnees"
        precedent = os.environ.get(DATA_DIR_ENV)
        os.environ[DATA_DIR_ENV] = str(racine)
        try:
            from main import Api

            api = Api(migrate_legacy=False)
            try:
                if not api.collection_mgr.sauvegarder_collection([{
                    "id": "smoke-test",
                    "titre": "Exemplaire temporaire",
                    "dossier_exemplaire": "",
                }]):
                    raise RuntimeError("Écriture de la collection temporaire impossible.")
                if len(api.collection_mgr.charger_collection()) != 1:
                    raise RuntimeError("Lecture immédiate de la collection temporaire impossible.")
            finally:
                api.close()

            api = Api(migrate_legacy=False)
            try:
                collection = api.collection_mgr.charger_collection()
                if len(collection) != 1 or collection[0].get("id") != "smoke-test":
                    raise RuntimeError("La collection temporaire ne persiste pas après réouverture.")
                diagnostic = api.get_diagnostic()
                if not diagnostic["racine"]["ecriture"]:
                    raise RuntimeError("La racine temporaire n'est pas accessible en écriture.")
            finally:
                api.close()
        finally:
            if precedent is None:
                os.environ.pop(DATA_DIR_ENV, None)
            else:
                os.environ[DATA_DIR_ENV] = precedent
    print("Smoke test Détenir : imports, écriture, fermeture et persistance vérifiés.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
