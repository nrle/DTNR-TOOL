"""Génération du manifeste brouillon, distinct des exemplaires officiels."""
import json

from .models import to_primitive


def build_experimental_manifest(game, files, compatibility, restore_plan,
                                external_items=None, dependencies=None, source=None):
    return {
        "format_version": 1,
        "experimental": True,
        "source": source or {
            "analyzed_path": game.installed_path,
        },
        "game": to_primitive(game),
        "files": to_primitive(files),
        "external_items": to_primitive(external_items or []),
        "dependencies": to_primitive(dependencies or []),
        "compatibility": to_primitive(compatibility),
        "restore_plan": to_primitive(restore_plan),
    }


def manifest_to_json(manifest) -> str:
    """Produit un JSON déterministe et lisible."""
    return json.dumps(to_primitive(manifest), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
