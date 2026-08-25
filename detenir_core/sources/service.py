from .cache import CacheSources
from .steam_store import recuperer as recuperer_steam


def enrichir_source(plateforme, identifiant, cache=None, forcer=False):
    """Enrichit une source via son connecteur, avec repli sur le cache."""
    plateforme = str(plateforme or "").strip().lower()
    identifiant = str(identifiant or "").strip()
    cache = cache or CacheSources()

    if plateforme != "steam":
        raise ValueError(f"Aucun connecteur distant disponible pour {plateforme or 'cette plateforme'}")

    existant = cache.lire(plateforme, identifiant)
    if existant and not forcer:
        return {
            "succes": True,
            "depuis_cache": True,
            "enrichissement": existant.get("contenu"),
        }

    try:
        contenu = recuperer_steam(identifiant)
        cache.ecrire(plateforme, identifiant, contenu)
        return {"succes": True, "depuis_cache": False, "enrichissement": contenu}
    except Exception as erreur:
        if existant:
            return {
                "succes": True,
                "depuis_cache": True,
                "avertissement": str(erreur),
                "enrichissement": existant.get("contenu"),
            }
        return {"succes": False, "erreur": str(erreur)}
