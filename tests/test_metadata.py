import json
import os
import socket
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from detenir_core.metadata.artwork import ArtworkManager
from detenir_core.metadata.cache import MetadataCache
from detenir_core.metadata.models import (
    ArtworkCandidate,
    GameIdentity,
    MetadataCandidate,
    ProviderGame,
)
from detenir_core.metadata.network import HttpClient, InvalidResponseError, NetworkError
from detenir_core.metadata.providers.base import MetadataProvider
from detenir_core.metadata.providers.pcgamingwiki import PCGamingWikiProvider
from detenir_core.metadata.providers.steam_store import SteamStoreProvider
from detenir_core.metadata.resolver import MetadataResolver
from detenir_core.metadata.service import MetadataService, identity_from_payload
from detenir_core.passeport import generer as generer_passeport
from detenir_core.sources.steam_store import normaliser as normaliser_steam_legacy


STEAM_RESPONSE = {
    "620": {
        "success": True,
        "data": {
            "name": "Portal 2",
            "type": "game",
            "developers": ["Valve"],
            "publishers": ["Valve"],
            "release_date": {"date": "19 Apr, 2011"},
            "short_description": "Thinking with portals.",
            "platforms": {"windows": True, "mac": True, "linux": True},
            "genres": [{"description": "Puzzle"}],
            "capsule_image": "https://cdn.example/portal2-cover.jpg",
            "header_image": "https://cdn.example/portal2-header.jpg",
        },
    }
}


class FakeClient:
    def __init__(self, json_values=None, final_url=None, image=None, error=None):
        self.json_values = list(json_values or [])
        self.final_url = final_url
        self.image = image or (b"fake-image", "image/jpeg", "https://cdn.example/final.jpg")
        self.error = error
        self.urls = []

    def get_json(self, url, timeout=None):
        self.urls.append(url)
        if self.error:
            raise self.error
        if not self.json_values:
            raise AssertionError("Aucune réponse JSON préparée")
        return self.json_values.pop(0), url

    def resolve_url(self, url, timeout=None):
        self.urls.append(url)
        if self.error:
            raise self.error
        return self.final_url or url

    def get_image(self, url, timeout=None, max_bytes=None):
        self.urls.append(url)
        if self.error:
            raise self.error
        return self.image


def candidate(field, value, provider="test", external_id="game-1", confidence="medium"):
    return MetadataCandidate(
        field=field,
        value=value,
        provider=provider,
        source_url=f"https://example.test/{provider}/{external_id}",
        confidence=confidence,
        retrieved_at="2026-08-24T10:00:00+00:00",
        external_id=external_id,
    )


def provider_game(provider="test", external_id="game-1", title="POSTAL", external_ids=None, artwork=None):
    return ProviderGame(
        provider=provider,
        external_id=external_id,
        title=title,
        source_url=f"https://example.test/{provider}/{external_id}",
        confidence="high",
        retrieved_at="2026-08-24T10:00:00+00:00",
        external_ids=external_ids or {"steam": "232770"},
        metadata=[
            candidate("title", title, provider, external_id, "high"),
            candidate("developer", "Running With Scissors", provider, external_id),
            candidate("publisher", "Ripcord Games", provider, external_id),
            candidate("release_date", "1997-11-14", provider, external_id),
            candidate("external_ids", external_ids or {"steam": "232770"}, provider, external_id),
        ],
        artwork=list(artwork or []),
        complete=True,
    )


class FakeProvider(MetadataProvider):
    def __init__(self, provider_id, games=None, error=None):
        self.id = provider_id
        self.label = provider_id
        self.games = list(games or [])
        self.error = error
        self.searches = []
        self.details = []

    def search(self, identity):
        self.searches.append(identity)
        if self.error:
            raise self.error
        return list(self.games)

    def get_game(self, external_id):
        self.details.append(external_id)
        if self.error:
            raise self.error
        for game in self.games:
            if game.external_id == external_id:
                return game
        raise ValueError("jeu non trouvé")

    def get_artwork(self, external_id):
        return self.get_game(external_id).artwork


class ProviderTests(unittest.TestCase):
    def test_steam_valid_response_is_normalized_and_keeps_legacy_contract(self):
        provider = SteamStoreProvider(client=FakeClient([STEAM_RESPONSE]))
        result = provider.search(GameIdentity(title="Portal 2", external_ids={"steam": "620"}))
        self.assertEqual(len(result), 1)
        game = result[0]
        self.assertEqual(game.title, "Portal 2")
        self.assertEqual(next(game.values("developer")).value, "Valve")
        self.assertEqual(next(game.values("external_ids")).value, {"steam": "620"})
        self.assertEqual({item.type for item in game.artwork}, {"cover", "hero"})
        cover = next(item for item in game.artwork if item.type == "cover")
        self.assertEqual((cover.width, cover.height, cover.aspect_ratio), (600, 900, 0.666667))
        self.assertIn("library_600x900_2x.jpg", cover.url)
        self.assertEqual(normaliser_steam_legacy("620", STEAM_RESPONSE)["titre"], "Portal 2")

    def test_steam_classifies_horizontal_assets_and_screenshots_without_using_them_as_cover(self):
        raw = json.loads(json.dumps(STEAM_RESPONSE))
        data = raw["620"]["data"]
        data["capsule_image"] = "https://shared.example/apps/620/capsule_231x87.jpg"
        data["header_image"] = "https://shared.example/apps/620/header.jpg"
        data["screenshots"] = [{
            "path_full": "https://shared.example/apps/620/shot.1920x1080.jpg",
        }]
        provider = SteamStoreProvider(client=FakeClient([raw]))
        game = provider.get_game("620")
        cover = next(item for item in game.artwork if item.type == "cover")
        capsule = next(item for item in game.artwork if "capsule_" in item.url)
        header = next(item for item in game.artwork if item.url.endswith("header.jpg"))
        screenshot = next(item for item in game.artwork if item.type == "screenshot")
        self.assertEqual((cover.width, cover.height, cover.aspect_ratio), (600, 900, 0.666667))
        self.assertEqual((capsule.type, capsule.width, capsule.height), ("hero", 231, 87))
        self.assertEqual((header.type, header.width, header.height), ("hero", 460, 215))
        self.assertEqual((screenshot.width, screenshot.height), (1920, 1080))
        self.assertEqual([item.type for item in game.artwork].count("cover"), 1)

    def test_steam_keeps_placeholder_when_official_portrait_cover_is_unavailable(self):
        client = FakeClient([STEAM_RESPONSE])
        client.resolve_url = lambda _url, timeout=None: (_ for _ in ()).throw(NetworkError("HTTP 404"))
        game = SteamStoreProvider(client=client).get_game("620")
        self.assertFalse(any(item.type == "cover" for item in game.artwork))
        self.assertTrue(any(item.type == "hero" for item in game.artwork))

    def test_steam_not_found_and_invalid_response_are_explicit(self):
        provider = SteamStoreProvider(client=FakeClient([{"620": {"success": False}}]))
        with self.assertRaisesRegex(ValueError, "fiche publique"):
            provider.get_game("620")
        provider = SteamStoreProvider(client=FakeClient([["unexpected"]]))
        with self.assertRaisesRegex(ValueError, "fiche publique"):
            provider.get_game("620")

    def test_steam_http_failure_is_propagated_cleanly(self):
        provider = SteamStoreProvider(client=FakeClient(error=NetworkError("HTTP 503")))
        with self.assertRaisesRegex(NetworkError, "503"):
            provider.get_game("620")

    def test_steam_title_search_simplifies_store_edition_and_keeps_choice_explicit(self):
        fragment = """
        <a href="https://store.steampowered.com/app/232770/POSTAL/" data-ds-appid="232770">
          <span class="title">POSTAL</span>
        </a>
        <a href="https://store.steampowered.com/app/223470/POSTAL_2/" data-ds-appid="223470">
          <span class="title">POSTAL 2</span>
        </a>
        <a href="https://store.steampowered.com/app/3987400/Coastal_Postal/" data-ds-appid="3987400">
          <span class="title">Coastal Postal</span>
        </a>
        """
        client = FakeClient([
            {"success": 1, "results_html": "", "total_count": 0},
            {"success": 1, "results_html": fragment, "total_count": 3},
        ])
        provider = SteamStoreProvider(client=client)
        matches = provider.search(GameIdentity(title="POSTAL Classic And Uncut"))
        self.assertEqual([item.title for item in matches], ["POSTAL", "POSTAL 2", "Coastal Postal"])
        self.assertEqual(matches[0].external_ids, {"steam": "232770"})
        self.assertTrue(all(not item.complete for item in matches))
        self.assertIn("term=POSTAL+Classic+And+Uncut", client.urls[0])
        self.assertIn("term=POSTAL", client.urls[1])

    def test_steam_title_search_rejects_an_invalid_payload(self):
        provider = SteamStoreProvider(client=FakeClient([{"unexpected": True}]))
        with self.assertRaisesRegex(InvalidResponseError, "recherche Steam"):
            provider.search(GameIdentity(title="POSTAL"))

    def test_pcgamingwiki_exact_steam_id_and_public_detail(self):
        detail = {
            "query": {"pages": {"42": {
                "pageid": 42,
                "title": "POSTAL",
                "fullurl": "https://www.pcgamingwiki.com/wiki/POSTAL",
                "extract": "PC gaming fixes and information.",
                "original": {"source": "https://www.pcgamingwiki.com/images/postal.jpg", "width": 600, "height": 800},
            }}},
        }
        client = FakeClient([detail], final_url="https://www.pcgamingwiki.com/wiki/POSTAL")
        provider = PCGamingWikiProvider(client=client, minimum_interval=0)
        matches = provider.search(GameIdentity(title="POSTAL", external_ids={"steam": "232770"}))
        self.assertEqual(len(matches), 1)
        self.assertFalse(matches[0].complete)
        self.assertEqual(matches[0].external_ids["steam"], "232770")
        game = provider.get_game(matches[0].external_id)
        self.assertEqual(game.title, "POSTAL")
        self.assertEqual(next(game.values("summary")).provider, "pcgamingwiki")
        self.assertEqual(game.artwork[0].type, "cover")
        self.assertTrue(all("cargoquery" not in url and "login" not in url for url in client.urls))

    def test_pcgamingwiki_text_search_is_ambiguous_and_bounded(self):
        raw = ["POSTAL", ["POSTAL", "Postal 2", "Postal Redux"], ["", "", ""], [
            "https://www.pcgamingwiki.com/wiki/POSTAL",
            "https://www.pcgamingwiki.com/wiki/Postal_2",
            "https://www.pcgamingwiki.com/wiki/Postal_Redux",
        ]]
        provider = PCGamingWikiProvider(client=FakeClient([raw]), minimum_interval=0)
        matches = provider.search(GameIdentity(title="POSTAL"))
        self.assertEqual([item.title for item in matches], ["POSTAL", "Postal 2", "Postal Redux"])
        self.assertTrue(all(not item.complete for item in matches))

    def test_pcgamingwiki_falls_back_to_title_when_exact_redirect_is_blocked(self):
        raw = ["POSTAL", ["POSTAL"], [""], ["https://www.pcgamingwiki.com/wiki/POSTAL"]]
        client = FakeClient([raw])

        def blocked_redirect(_url, timeout=None):
            raise NetworkError("HTTP 403")

        client.resolve_url = blocked_redirect
        provider = PCGamingWikiProvider(client=client, minimum_interval=0)
        matches = provider.search(GameIdentity(title="POSTAL", external_ids={"steam": "232770"}))
        self.assertEqual([item.title for item in matches], ["POSTAL"])
        self.assertTrue(any("opensearch" in url for url in client.urls))

        empty_client = FakeClient([["POSTAL", [], [], []]])
        empty_client.resolve_url = blocked_redirect
        empty_provider = PCGamingWikiProvider(client=empty_client, minimum_interval=0)
        with self.assertRaisesRegex(NetworkError, "403"):
            empty_provider.search(GameIdentity(title="POSTAL", external_ids={"steam": "232770"}))

    def test_pcgamingwiki_invalid_and_missing_responses(self):
        provider = PCGamingWikiProvider(client=FakeClient([{"unexpected": True}]), minimum_interval=0)
        with self.assertRaisesRegex(InvalidResponseError, "recherche"):
            provider.search(GameIdentity(title="POSTAL"))
        missing = {"query": {"pages": {"-1": {"title": "Absent", "missing": ""}}}}
        provider = PCGamingWikiProvider(client=FakeClient([missing]), minimum_interval=0)
        with self.assertRaisesRegex(ValueError, "fiche"):
            provider.get_game("Absent")


class NetworkTests(unittest.TestCase):
    class Response:
        def __init__(self, body=b"{}", content_type="application/json", url="https://example.test/final"):
            self.body = body
            self.status = 200
            self.headers = {"Content-Type": content_type}
            self.url = url

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _limit):
            return self.body

        def geturl(self):
            return self.url

        def getcode(self):
            return self.status

        def close(self):
            pass

    def test_http_client_valid_invalid_timeout_and_http_error(self):
        client = HttpClient(timeout=1)
        with patch("urllib.request.urlopen", return_value=self.Response(b'{"ok": true}')):
            self.assertEqual(client.get_json("https://example.test/data")[0], {"ok": True})
        with patch("urllib.request.urlopen", return_value=self.Response(b"not-json")):
            with self.assertRaises(InvalidResponseError):
                client.get_json("https://example.test/data")
        with patch("urllib.request.urlopen", side_effect=socket.timeout("timeout")):
            with self.assertRaisesRegex(NetworkError, "inaccessible"):
                client.get_json("https://example.test/data")
        with patch("urllib.request.urlopen", side_effect=urllib.error.HTTPError(
            "https://example.test/data", 500, "error", {}, None,
        )):
            with self.assertRaisesRegex(NetworkError, "500"):
                client.get_json("https://example.test/data")

    def test_http_client_rejects_an_https_downgrade(self):
        client = HttpClient(timeout=1)
        with patch("urllib.request.urlopen", return_value=self.Response(url="http://example.test/data")):
            with self.assertRaisesRegex(NetworkError, "non sécurisée"):
                client.get_json("https://example.test/data")


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.cache = MetadataCache(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_exact_id_search_ambiguity_and_title_search(self):
        steam = FakeProvider("steam", [provider_game("steam", "232770")])
        pcgw = FakeProvider("pcgamingwiki", [provider_game("pcgamingwiki", "POSTAL")])
        resolver = MetadataResolver([steam, pcgw], cache=self.cache)
        exact = resolver.search(GameIdentity(title="POSTAL", external_ids={"steam": "232770"}))
        self.assertTrue(exact["ambiguous"])
        self.assertEqual(len(exact["matches"]), 2)
        self.assertEqual(steam.searches[0].external_ids["steam"], "232770")

        title_provider = FakeProvider("pcgamingwiki", [
            provider_game("pcgamingwiki", "POSTAL", "POSTAL", {"pcgamingwiki": "POSTAL"}),
            provider_game("pcgamingwiki", "Postal 2", "Postal 2", {"pcgamingwiki": "Postal 2"}),
        ])
        other_cache = MetadataCache(os.path.join(self.temporary.name, "title"))
        result = MetadataResolver([title_provider], cache=other_cache).search(GameIdentity(title="POSTAL"))
        self.assertEqual(len(result["matches"]), 2)

    def test_local_priority_conflict_merge_and_provenance(self):
        steam_game = provider_game("steam", "232770", "POSTAL", {"steam": "232770"})
        pcgw_game = ProviderGame(
            provider="pcgamingwiki", external_id="POSTAL", title="POSTAL",
            source_url="https://www.pcgamingwiki.com/wiki/POSTAL", confidence="high",
            external_ids={"steam": "232770", "pcgamingwiki": "POSTAL"},
            metadata=[candidate("summary", "Résumé PCGW", "pcgamingwiki", "POSTAL")],
            complete=True,
        )
        resolver = MetadataResolver([
            FakeProvider("steam", [steam_game]), FakeProvider("pcgamingwiki", [pcgw_game]),
        ], cache=self.cache)
        identity = GameIdentity(
            title="POSTAL Classic And Uncut",
            external_ids={"steam": "232770"},
            local_fields={"title": "POSTAL Classic And Uncut", "developer": "Running With Scissors"},
        )
        search = resolver.search(identity)
        preview = resolver.preview(identity, search["matches"][0]["id"])
        title_row = next(item for item in preview["fields"] if item["field"] == "title")
        developer_row = next(item for item in preview["fields"] if item["field"] == "developer")
        summary_row = next(item for item in preview["fields"] if item["field"] == "summary")
        self.assertTrue(title_row["local_priority"])
        self.assertTrue(title_row["conflict"])
        self.assertIsNone(title_row["default_candidate_id"])
        self.assertFalse(developer_row["conflict"])
        self.assertEqual(summary_row["candidates"][0]["provider"], "pcgamingwiki")
        self.assertEqual(set(preview["providers"]), {"steam", "pcgamingwiki"})

    def test_portrait_artwork_wins_and_horizontal_cover_is_reclassified(self):
        horizontal = ArtworkCandidate(
            type="cover", url="https://cdn.example/banner.jpg", provider="steam",
            source_url="https://store.steampowered.com/app/232770/", external_id="232770",
            width=460, height=215,
        )
        portrait = ArtworkCandidate(
            type="cover", url="https://cdn.example/library_600x900.jpg", provider="steam",
            source_url="https://store.steampowered.com/app/232770/", external_id="232770",
            width=600, height=900,
        )
        game = provider_game("steam", "232770", artwork=[horizontal, portrait])
        resolver = MetadataResolver([FakeProvider("steam", [game])], cache=self.cache)
        identity = GameIdentity(title="POSTAL", external_ids={"steam": "232770"})
        search = resolver.search(identity)
        preview = resolver.preview(identity, search["matches"][0]["id"])
        self.assertEqual(preview["artwork"][0]["url"], portrait.url)
        self.assertEqual(preview["artwork"][0]["type"], "cover")
        self.assertEqual(preview["artwork"][0]["aspect_ratio"], 0.666667)
        self.assertEqual(next(item for item in preview["artwork"] if item["url"] == horizontal.url)["type"], "hero")

    def test_old_metadata_search_schema_is_refreshed(self):
        identity = GameIdentity(title="POSTAL")
        self.cache.save_search(identity.cache_key(), identity.to_dict(), {
            "schema_version": 1,
            "matches": [],
        })
        provider = FakeProvider("steam", [provider_game("steam", "232770")])
        result = MetadataResolver([provider], cache=self.cache).search(identity)
        self.assertEqual(result["schema_version"], 2)
        self.assertEqual(len(result["matches"]), 1)
        self.assertEqual(len(provider.searches), 1)

    def test_cached_search_survives_offline_and_can_be_invalidated(self):
        provider = FakeProvider("steam", [provider_game("steam", "232770")])
        resolver = MetadataResolver([provider], cache=self.cache)
        identity = GameIdentity(title="POSTAL", external_ids={"steam": "232770"})
        self.assertFalse(resolver.search(identity).get("from_cache", False))
        provider.error = NetworkError("hors ligne")
        cached = resolver.search(identity)
        self.assertTrue(cached["from_cache"])
        forced = resolver.search(identity, force=True)
        self.assertTrue(forced["from_cache"])
        self.assertTrue(forced["offline_warning"])
        self.assertTrue(self.cache.invalidate(identity.cache_key()))

    def test_initial_network_failure_is_not_cached_as_an_empty_result(self):
        provider = FakeProvider("steam", error=NetworkError("hors ligne"))
        resolver = MetadataResolver([provider], cache=self.cache)
        identity = GameIdentity(title="POSTAL", external_ids={"steam": "232770"})
        first = resolver.search(identity)
        self.assertEqual(first["matches"], [])
        self.assertIsNone(self.cache.read(identity.cache_key()))

        provider.error = None
        provider.games = [provider_game("steam", "232770")]
        second = resolver.search(identity)
        self.assertEqual(len(second["matches"]), 1)
        self.assertEqual(len(provider.searches), 2)

    def test_explicit_empty_provider_list_stays_offline(self):
        resolver = MetadataResolver([], cache=self.cache)
        self.assertEqual(resolver.providers, [])
        result = resolver.search(GameIdentity(title="POSTAL"))
        self.assertEqual(result["matches"], [])


class CacheAndServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.cache = MetadataCache(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_cache_write_read_corruption_and_invalidation(self):
        identity = GameIdentity(title="POSTAL", external_ids={"gog": "1207658691"})
        self.cache.save_search(identity.cache_key(), identity.to_dict(), {"matches": []})
        self.assertEqual(self.cache.read(identity.cache_key())["identity"]["title"], "POSTAL")
        with open(self.cache.metadata_path(identity.cache_key()), "w", encoding="utf-8") as stream:
            stream.write("{corrompu")
        self.assertIsNone(self.cache.read(identity.cache_key()))
        self.assertFalse(self.cache.invalidate(identity.cache_key()))

    def test_cover_is_cached_and_available_as_data_url_offline(self):
        identity = GameIdentity(title="POSTAL", external_ids={"steam": "232770"})
        artwork = ArtworkCandidate(
            type="cover", url="https://cdn.example/postal.jpg", provider="steam",
            source_url="https://store.steampowered.com/app/232770/", external_id="232770",
        )
        manager = ArtworkManager(cache=self.cache, client=FakeClient(image=(b"jpeg-bytes", "image/jpeg", artwork.url)))
        cached = manager.cache_candidate(identity.cache_key(), artwork)
        self.assertTrue(os.path.isfile(self.cache.asset_path(identity.cache_key(), cached.cache_file)))
        self.assertTrue(cached.data_url.startswith("data:image/jpeg;base64,"))
        offline = ArtworkManager(cache=self.cache, client=FakeClient(error=NetworkError("hors ligne")))
        self.assertTrue(offline._with_data_url(identity.cache_key(), cached).data_url)

    def test_downloaded_horizontal_image_is_never_kept_as_cover(self):
        identity = GameIdentity(title="POSTAL", external_ids={"steam": "232770"})
        artwork = ArtworkCandidate(
            type="cover", url="https://cdn.example/banner.png", provider="steam",
            source_url="https://store.steampowered.com/app/232770/", external_id="232770",
        )
        png_header = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 8) + (460).to_bytes(4, "big") + (215).to_bytes(4, "big")
        manager = ArtworkManager(
            cache=self.cache,
            client=FakeClient(image=(png_header, "image/png", artwork.url)),
        )
        cached = manager.cache_candidate(identity.cache_key(), artwork)
        self.assertEqual(cached.type, "hero")
        self.assertEqual((cached.width, cached.height), (460, 215))
        self.assertGreater(cached.aspect_ratio, 1)

    def test_legacy_cached_banner_is_not_presented_as_a_cover(self):
        identity = GameIdentity(title="POSTAL", external_ids={"steam": "232770"})
        artwork = ArtworkCandidate(
            type="cover", url="https://cdn.example/banner.png", provider="steam",
            source_url="https://store.steampowered.com/app/232770/", external_id="232770",
        )
        png_header = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 8) + (460).to_bytes(4, "big") + (215).to_bytes(4, "big")
        filename = f"{artwork.id}.png"
        os.makedirs(self.cache.directory(identity.cache_key()), exist_ok=True)
        with open(self.cache.asset_path(identity.cache_key(), filename), "wb") as stream:
            stream.write(png_header)
        legacy_artwork = artwork.to_dict(include_data=False)
        legacy_artwork["cache_file"] = filename
        self.cache.save_applied(identity.cache_key(), {
            "fields": {}, "provenance": {}, "artwork": legacy_artwork,
        })
        service = MetadataService(
            cache=self.cache,
            resolver=MetadataResolver([], cache=self.cache),
            artwork=ArtworkManager(cache=self.cache),
        )
        presentation = service.presentation(identity)
        self.assertEqual(presentation["artwork"]["type"], "hero")
        self.assertNotIn("cover_data_url", presentation)

    def test_application_is_explicit_persistent_and_does_not_touch_exemplar(self):
        artwork = ArtworkCandidate(
            type="cover", url="https://cdn.example/postal.jpg", provider="steam",
            source_url="https://store.steampowered.com/app/232770/", external_id="232770",
        )
        game = provider_game("steam", "232770", "POSTAL", {"steam": "232770"}, [artwork])
        resolver = MetadataResolver([FakeProvider("steam", [game])], cache=self.cache)
        manager = ArtworkManager(cache=self.cache, client=FakeClient(image=(b"jpeg-bytes", "image/jpeg", artwork.url)))
        service = MetadataService(cache=self.cache, resolver=resolver, artwork=manager)
        payload = {
            "titre": "POSTAL Classic And Uncut",
            "editeur": "Running With Scissors",
            "sources_donnees": [{"plateforme": "steam", "identifiant": "232770"}],
            "dossier_exemplaire": "/un/exemplaire/qui/ne/doit/pas/etre/modifie",
        }
        search = service.search(payload)
        preview = service.preview(payload, search["matches"][0]["id"])
        title_row = next(item for item in preview["fields"] if item["field"] == "title")
        publisher_row = next(item for item in preview["fields"] if item["field"] == "publisher")
        selection = {
            "fields": {
                "title": title_row["candidates"][0]["id"],
                "publisher": publisher_row["candidates"][0]["id"],
            },
            "artwork": preview["artwork"][0]["id"],
        }
        presentation = service.apply(payload, preview["match_id"], selection)
        self.assertEqual(presentation["fields"]["title"], "POSTAL")
        self.assertEqual(presentation["provenance"]["publisher"]["provider"], "steam")
        self.assertTrue(presentation["cover_data_url"].startswith("data:image/jpeg;base64,"))
        self.assertFalse(os.path.exists(payload["dossier_exemplaire"]))

        restarted = MetadataService(
            cache=self.cache,
            resolver=MetadataResolver([], cache=self.cache),
            artwork=ArtworkManager(cache=self.cache, client=FakeClient(error=NetworkError("hors ligne"))),
        )
        restored = restarted.presentation(payload)
        self.assertEqual(restored["fields"]["title"], "POSTAL")
        self.assertTrue(restored["cover_data_url"])

    def test_automatic_prefill_keeps_local_identity_and_adds_safe_fields_cover_and_provenance(self):
        artwork = ArtworkCandidate(
            type="cover", url="https://cdn.example/postal.jpg", provider="steam",
            source_url="https://store.steampowered.com/app/232770/", external_id="232770",
            width=600, height=900,
        )
        game = provider_game("steam", "232770", "POSTAL", {"steam": "232770"}, [artwork])
        provider = FakeProvider("steam", [game])
        service = MetadataService(
            cache=self.cache,
            resolver=MetadataResolver([provider], cache=self.cache),
            artwork=ArtworkManager(
                cache=self.cache,
                client=FakeClient(image=(b"jpeg-bytes", "image/jpeg", artwork.url)),
            ),
        )
        payload = {
            "oeuvre": {"titre": "POSTAL local", "developpeur": ""},
            "sources_donnees": [{"plateforme": "steam", "identifiant": "232770"}],
        }
        result = service.automatic_prefill(payload)
        self.assertEqual(result["status"], "ready")
        self.assertNotIn("title", result["presentation"]["fields"])
        self.assertEqual(result["presentation"]["fields"]["developer"], "Running With Scissors")
        self.assertEqual(result["presentation"]["provenance"]["developer"]["provider"], "steam")
        self.assertTrue(result["presentation"]["cover_data_url"].startswith("data:image/jpeg;base64,"))

        cached = service.automatic_prefill(payload)
        self.assertTrue(cached["from_cache"])
        self.assertEqual(len(provider.searches), 1)

    def test_automatic_prefill_never_selects_ambiguous_candidates(self):
        games = [
            provider_game("steam", "1", "POSTAL"),
            provider_game("steam", "2", "POSTAL 2"),
        ]
        service = MetadataService(
            cache=self.cache,
            resolver=MetadataResolver([FakeProvider("steam", games)], cache=self.cache),
            artwork=ArtworkManager(cache=self.cache),
        )
        result = service.automatic_prefill({"titre": "Postal"})
        self.assertEqual(result["status"], "ambiguous")
        self.assertTrue(result["ambiguous"])
        self.assertIsNone(result["presentation"])
        self.assertEqual(len(result["matches"]), 2)

    def test_automatic_prefill_applied_cache_cannot_override_a_local_manual_value(self):
        identity = GameIdentity(
            title="Titre manuel", external_ids={"steam": "232770"},
            local_fields={"title": "Titre manuel"},
        )
        self.cache.save_applied(identity.cache_key(), {
            "fields": {"title": "Titre distant", "developer": "Studio cache"},
            "provenance": {
                "title": {"provider": "steam"},
                "developer": {"provider": "steam"},
            },
        })
        service = MetadataService(
            cache=self.cache,
            resolver=MetadataResolver([], cache=self.cache),
            artwork=ArtworkManager(cache=self.cache),
        )
        result = service.automatic_prefill(identity)
        self.assertEqual(result["source"], "applied_cache")
        self.assertNotIn("title", result["presentation"]["fields"])
        self.assertEqual(result["presentation"]["fields"]["developer"], "Studio cache")
        self.assertNotIn("title", result["presentation"]["provenance"])

    def test_automatic_prefill_is_non_blocking_when_provider_is_offline(self):
        service = MetadataService(
            cache=self.cache,
            resolver=MetadataResolver(
                [FakeProvider("steam", error=NetworkError("hors ligne"))], cache=self.cache,
            ),
            artwork=ArtworkManager(cache=self.cache),
        )
        result = service.automatic_prefill({"titre": "POSTAL local"})
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["presentation"])
        self.assertEqual(result["errors"][0]["provider"], "steam")

    def test_identity_prefers_exact_store_ids_and_ignores_collection_creation_date(self):
        identity = identity_from_payload({
            "titre": "POSTAL",
            "date": "24/08/2026",
            "sources_donnees": [
                {"plateforme": "gog", "product_id": "1207658691"},
                {"plateforme": "steam", "identifiant": "232770"},
            ],
        })
        self.assertEqual(identity.cache_key(), "steam-232770")
        self.assertEqual(identity.external_ids, {"gog": "1207658691", "steam": "232770"})
        self.assertNotIn("release_date", identity.local_fields)

    def test_identity_does_not_treat_local_source_ids_as_gog_product_ids(self):
        identity = identity_from_payload({
            "titre": "POSTAL Classic And Uncut",
            "sources_donnees": [{
                "plateforme": "gog",
                "identifiant": "folder_6630d49cd6330127",
                "source_id": "source_folder_6630d49cd6330127",
                "detections": [{
                    "plateforme": "gog",
                    "identifiant": "44f952229c9d68b4",
                    "product_id": None,
                }],
            }],
        })
        self.assertEqual(identity.platform, "gog")
        self.assertEqual(identity.external_ids, {})
        self.assertTrue(identity.cache_key().startswith("title-postal-classic-and-uncut-"))

    def test_identity_keeps_publisher_separate_from_developer(self):
        identity = identity_from_payload({
            "titre": "POSTAL",
            "editeur": "Running With Scissors",
        })
        self.assertEqual(identity.local_fields["publisher"], "Running With Scissors")
        self.assertNotIn("developer", identity.local_fields)

    def test_title_cache_key_distinguishes_platforms(self):
        steam = GameIdentity(title="Même jeu", platform="steam").cache_key()
        gog = GameIdentity(title="Même jeu", platform="gog").cache_key()
        self.assertNotEqual(steam, gog)


class PassportMetadataTests(unittest.TestCase):
    def test_passport_documents_selected_fields_and_provenance_without_cover_cache(self):
        passport = generer_passeport({
            "oeuvre": {"titre": "POSTAL Classic And Uncut"},
            "source": "Steam local",
            "metadata_ui": {
                "fields": {
                    "title": "POSTAL",
                    "publisher": "Running With Scissors",
                    "summary": "<b>Résumé</b>\nvalidé",
                    "external_ids": {"steam": "232770"},
                },
                "provenance": {
                    "title": {
                        "provider": "steam",
                        "confidence": "high",
                        "external_id": "232770",
                        "source_url": "https://store.steampowered.com/app/232770/",
                        "retrieved_at": "2026-08-24T12:00:00+00:00",
                    },
                },
                "artwork": {"provider": "steam", "cache_file": "cover.jpg"},
                "cover_data_url": "data:image/jpeg;base64,secret-cover-data",
            },
        }, [])
        self.assertIn("# Passeport — POSTAL Classic And Uncut", passport)
        self.assertIn("## Métadonnées descriptives choisies", passport)
        self.assertIn("### Titre\nValeur : POSTAL", passport)
        self.assertIn("Provider : Steam Store", passport)
        self.assertIn("Confiance : élevée", passport)
        self.assertIn("Identifiant externe : 232770", passport)
        self.assertIn("Source : https://store.steampowered.com/app/232770/", passport)
        self.assertIn("Valeur : Résumé validé", passport)
        self.assertIn("Valeur : steam: 232770", passport)
        self.assertNotIn("cover.jpg", passport)
        self.assertNotIn("data:image", passport)


if __name__ == "__main__":
    unittest.main()
