from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import hashlib
import json
import os
import re
from datetime import datetime, timezone

from .fichiers_systeme import est_fichier_systeme_non_significatif


@dataclass
class ComparisonDifference:
    """Différence minimale observée entre l’état enregistré et l’exemplaire réel."""
    path: str
    expected_state: str = "UNKNOWN"
    observed_state: str = "UNKNOWN"
    type: str = "UNCHANGED"
    expected_hash: Optional[str] = None
    observed_hash: Optional[str] = None
    expected_size: Optional[int] = None
    observed_size: Optional[int] = None
    certainty: str = "observed"
    details: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "expected_state": self.expected_state,
            "observed_state": self.observed_state,
            "type": self.type,
            "expected_hash": self.expected_hash,
            "observed_hash": self.observed_hash,
            "expected_size": self.expected_size,
            "observed_size": self.observed_size,
            "certainty": self.certainty,
            "details": self.details,
        }


@dataclass
class ComparisonResult:
    """Résultat structuré d’une comparaison d’état."""
    reference_state_id: Optional[str] = None
    checked_files: int = 0
    identical_count: int = 0
    modified_count: int = 0
    missing_count: int = 0
    new_count: int = 0
    unreadable_count: int = 0
    differences: List[ComparisonDifference] = field(default_factory=list)

    @property
    def global_status(self) -> str:
        if self.missing_count or self.modified_count or self.new_count or self.unreadable_count:
            return "CHANGED"
        return "UNCHANGED"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reference_state_id": self.reference_state_id,
            "checked_files": self.checked_files,
            "identical_count": self.identical_count,
            "modified_count": self.modified_count,
            "missing_count": self.missing_count,
            "new_count": self.new_count,
            "unreadable_count": self.unreadable_count,
            "differences": [item.to_dict() for item in self.differences],
            "global_status": self.global_status,
        }

    def summary(self) -> str:
        return (
            f"État de référence : {self.reference_state_id or 'inconnu'}\n\n"
            f"{self.checked_files} fichiers vérifiés\n"
            f"{self.identical_count} identiques\n"
            f"{self.modified_count} modifié(s)\n"
            f"{self.missing_count} absent(s)\n"
            f"{self.new_count} nouveau(x)\n\n"
            f"Statut global : {self.global_status}"
        )


@dataclass
class Provenance:
    """Métadonnées minimales sur la provenance d'un élément."""
    method: Optional[str] = None
    confidence: Optional[str] = None
    source_id: Optional[str] = None
    raw: Optional[Dict[str, Any]] = None

    @classmethod
    def from_legacy(cls, value: Any) -> "Provenance":
        if isinstance(value, cls):
            return value
        if not isinstance(value, dict):
            return cls()
        return cls(
            method=value.get("method") or value.get("methode"),
            confidence=value.get("confidence") or value.get("confiance"),
            source_id=value.get("source_id") or value.get("sourceId"),
            raw=value,
        )

    def to_legacy(self) -> Dict[str, Any]:
        payload = {}
        if self.method:
            payload["method"] = self.method
        if self.confidence:
            payload["confidence"] = self.confidence
        if self.source_id:
            payload["source_id"] = self.source_id
        if self.raw:
            payload.update(self.raw)
        return payload


def _identifiant_stable(prefixe: str, *valeurs: Any) -> str:
    """Produit un identifiant déterministe quand une ancienne donnée n'en a pas.

    Les identifiants explicites ne sont jamais réécrits. Cette solution évite
    le faux identifiant partagé ``source_unknown`` pour plusieurs sources
    legacy distinctes et reste stable après une conversion aller-retour.
    """
    texte = "|".join(str(valeur or "").strip() for valeur in valeurs)
    normalise = re.sub(r"[^a-z0-9]+", "-", texte.lower()).strip("-")[:48]
    empreinte = hashlib.sha256(texte.encode("utf-8")).hexdigest()[:12]
    return f"{prefixe}-{normalise or 'inconnu'}-{empreinte}"


@dataclass
class Source:
    """Une source hétérogène pouvant alimenter un exemplaire."""
    id: str
    name: str
    type: str = "unknown"
    platform: Optional[str] = None
    path: Optional[str] = None
    detected_by: Optional[str] = None
    confidence: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    provenance: Optional[Provenance] = None

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "Source":
        valeur_legacy = dict(value)
        metadata = valeur_legacy.pop("metadata", {})
        source = cls.from_legacy(valeur_legacy)
        if source is None:
            raise ValueError("Source invalide")
        if isinstance(metadata, dict):
            source.metadata.update(metadata)
        return source

    @classmethod
    def from_legacy(cls, value: Any) -> Optional["Source"]:
        if value is None:
            return None
        if isinstance(value, cls):
            return value
        if not isinstance(value, dict):
            return None
        platform = str(value.get("platform") or value.get("plateforme") or "").strip()
        identifiant = str(value.get("identifiant") or value.get("id") or value.get("source_id") or "").strip()
        if not identifiant and "plateforme" in value and "identifiant" in value:
            identifiant = str(value.get("identifiant")).strip()
        if not identifiant and platform:
            identifiant = str(value.get("source_id") or value.get("id") or "source_unknown").strip()
        source_id = str(value.get("id") or value.get("source_id") or "").strip()
        if not source_id:
            source_id = (
                f"{platform}_{identifiant}"
                if platform and identifiant
                else _identifiant_stable(
                    "source", platform, identifiant, value.get("path"),
                    value.get("chemin"), value.get("dossier"), value.get("name"),
                    value.get("nom"), value.get("preuve"),
                )
            )
        return cls(
            id=source_id,
            name=value.get("name") or value.get("nom") or platform or source_id,
            type=value.get("type") or value.get("source_type") or "unknown",
            platform=platform or value.get("plateforme"),
            path=value.get("path") or value.get("chemin") or value.get("dossier") or value.get("preuve"),
            detected_by=value.get("detected_by") or value.get("methode") or value.get("source"),
            confidence=value.get("confidence") or value.get("confiance"),
            metadata={k: v for k, v in value.items() if k not in {"id", "source_id", "identifiant", "name", "nom", "type", "source_type", "platform", "plateforme", "path", "chemin", "dossier", "preuve", "detected_by", "methode", "source", "confidence", "confiance", "provenance"}},
            provenance=Provenance.from_legacy(value.get("provenance", {})),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "platform": self.platform,
            "path": self.path,
            "detected_by": self.detected_by,
            "confidence": self.confidence,
            "metadata": dict(self.metadata),
            "provenance": (
                self.provenance.to_legacy()
                if isinstance(self.provenance, Provenance)
                else dict(self.provenance) if isinstance(self.provenance, dict) else None
            ),
        }

    def to_legacy(self) -> Dict[str, Any]:
        payload = {
            "id": self.id,
            "name": self.name,
            "type": self.type,
        }
        if self.platform:
            payload["plateforme"] = self.platform
            payload["platform"] = self.platform
        if self.detected_by:
            payload["methode"] = self.detected_by
            payload["detected_by"] = self.detected_by
        if self.confidence:
            payload["confiance"] = self.confidence
            payload["confidence"] = self.confidence
        if self.path:
            payload["path"] = self.path
            payload["chemin"] = self.path
            payload["preuve"] = self.path
        if self.provenance:
            payload["provenance"] = (
                self.provenance.to_legacy()
                if isinstance(self.provenance, Provenance)
                else dict(self.provenance) if isinstance(self.provenance, dict) else self.provenance
            )
        if self.metadata:
            payload.update(self.metadata)
        if self.id:
            # Les installateurs peuvent avoir un ``source_id`` technique tout
            # en conservant un product_id GOG distinct. Le legacy doit garder
            # l'identifiant produit, jamais le suffixe d'un identifiant interne.
            product_id = self.metadata.get("product_id")
            payload["identifiant"] = str(product_id) if product_id else (
                str(self.id).split("_", 1)[-1] if "_" in self.id else str(self.id)
            )
            payload["source_id"] = self.id
        return payload


@dataclass
class Component:
    """Un composant d'un exemplaire, relié de façon explicite à une source."""
    id: str
    name: str
    path: str
    type: str
    source_id: Optional[str] = None
    source_name: Optional[str] = None
    provenance: Optional[Dict[str, Any]] = None
    obligatoire: bool = False
    checked: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "Component":
        valeur_legacy = dict(value)
        metadata = valeur_legacy.pop("metadata", {})
        component = cls.from_legacy(valeur_legacy)
        if component is None:
            raise ValueError("Composant invalide")
        if isinstance(metadata, dict):
            component.metadata.update(metadata)
        return component

    @classmethod
    def from_legacy(cls, value: Any) -> Optional["Component"]:
        if value is None:
            return None
        if isinstance(value, cls):
            return value
        if not isinstance(value, dict):
            return None

        source_id = value.get("source_id") or value.get("sourceId")
        provenance = value.get("provenance")
        if isinstance(provenance, dict):
            provenance = dict(provenance)
        elif provenance is not None:
            provenance = {"value": str(provenance)}
        if source_id is None and isinstance(provenance, dict):
            source_id = provenance.get("source_id")

        component_id = str(value.get("id") or value.get("component_id") or "").strip()
        if not component_id:
            component_id = _identifiant_stable(
                "component", source_id, value.get("chemin") or value.get("path"),
                value.get("nom") or value.get("name"), value.get("type"),
            )
        component = cls(
            id=component_id,
            name=value.get("nom") or value.get("name") or value.get("chemin") or value.get("path") or "",
            path=value.get("chemin") or value.get("path") or value.get("nom") or "",
            type=value.get("type") or "inconnu",
            source_id=source_id,
            source_name=value.get("source_name") or value.get("source"),
            provenance=provenance,
            obligatoire=bool(value.get("obligatoire", False)),
            checked=bool(value.get("checked", True)),
            metadata={k: v for k, v in value.items() if k not in {"id", "component_id", "nom", "name", "chemin", "path", "type", "source_id", "sourceId", "source_name", "source", "provenance", "obligatoire", "checked"}},
        )
        if not component.source_id and isinstance(value.get("provenance"), dict):
            component.source_id = value["provenance"].get("source_id")
        return component

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "path": self.path,
            "type": self.type,
            "source_id": self.source_id,
            "source_name": self.source_name,
            "provenance": dict(self.provenance) if isinstance(self.provenance, dict) else self.provenance,
            "obligatoire": self.obligatoire,
            "checked": self.checked,
            "metadata": dict(self.metadata),
        }

    def to_legacy(self) -> Dict[str, Any]:
        payload = {
            "id": self.id,
            "nom": self.name,
            "chemin": self.path,
            "type": self.type,
            "obligatoire": self.obligatoire,
            "checked": self.checked,
        }
        if self.source_id:
            payload["source_id"] = self.source_id
        if self.source_name:
            payload["source_name"] = self.source_name
        if self.provenance:
            if isinstance(self.provenance, dict):
                payload["provenance"] = dict(self.provenance)
            else:
                payload["provenance"] = self.provenance
        if self.metadata:
            payload.update(self.metadata)
        return payload


@dataclass
class ExemplarState:
    """État observable d'un exemplaire à un instant donné."""
    id: str = "STATE-0001"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    exemplar_id: Optional[str] = None
    game_version: Optional[str] = None
    components: List[Dict[str, Any]] = field(default_factory=list)
    tracked_files: List[Dict[str, Any]] = field(default_factory=list)
    size_bytes: int = 0
    available_hashes: Dict[str, Dict[str, str]] = field(default_factory=dict)
    platform_variants: List[Dict[str, Any]] = field(default_factory=list)
    dependencies: List[Dict[str, Any]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def _next_state_id(dossier: Optional[str]) -> str:
        if not dossier or not os.path.isdir(dossier):
            return "STATE-0001"
        states_path = os.path.join(dossier, "metadata", "states.json")
        if not os.path.exists(states_path):
            return "STATE-0001"
        try:
            with open(states_path, "r", encoding="utf-8") as fichier:
                donnees = json.load(fichier)
            states = donnees.get("states", []) if isinstance(donnees, dict) else []
            if not states:
                return "STATE-0001"
            last_id = str(states[-1].get("id") or "STATE-0000")
            try:
                numero = int(last_id.split("-")[-1]) + 1
            except ValueError:
                numero = 1
            return f"STATE-{numero:04d}"
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return "STATE-0001"

    @staticmethod
    def _hash_file(chemin: str) -> str:
        digest = hashlib.sha256()
        with open(chemin, "rb") as fichier:
            for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
                digest.update(bloc)
        return digest.hexdigest()

    @classmethod
    def from_exemplar(
        cls,
        exemplar_id: Optional[str],
        dossier: str,
        game_version: Optional[str] = None,
        components: Optional[List[Dict[str, Any]]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        state_id: Optional[str] = None,
    ) -> "ExemplarState":
        base = os.path.abspath(dossier)
        file_entries = []
        available_hashes = {"sha256": {}}
        total_size = 0
        if os.path.isdir(base):
            for racine, _, fichiers in os.walk(base):
                if os.path.basename(racine) == "metadata":
                    continue
                for nom_fichier in sorted(fichiers):
                    if est_fichier_systeme_non_significatif(nom_fichier):
                        continue
                    chemin = os.path.join(racine, nom_fichier)
                    relatif = os.path.relpath(chemin, base).replace(os.sep, "/")
                    # L'état décrit le contenu conservé (payload), pas les
                    # manifests BagIt ni les documents qui sont finalisés à
                    # côté. Cela évite une référence incohérente créée avant
                    # le dernier calcul des tag manifests.
                    if not relatif.startswith("data/"):
                        continue
                    try:
                        taille = os.path.getsize(chemin)
                        total_size += taille
                    except OSError:
                        continue
                    file_entries.append({"path": relatif, "size": taille, "sha256": cls._hash_file(chemin)})
                    available_hashes["sha256"][relatif] = cls._hash_file(chemin)
        state = cls(
            id=state_id or cls._next_state_id(base),
            created_at=datetime.now(timezone.utc).isoformat(),
            exemplar_id=exemplar_id,
            game_version=game_version,
            components=list(components or []),
            tracked_files=file_entries,
            size_bytes=total_size,
            available_hashes=available_hashes,
            platform_variants=(metadata or {}).get("platform_variants", []),
            dependencies=(metadata or {}).get("dependencies", []),
            metadata={k: v for k, v in (metadata or {}).items() if k not in {"platform_variants", "dependencies"}},
        )
        if state.game_version is None and state.metadata.get("version"):
            state.game_version = str(state.metadata.get("version"))
        return state

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "ExemplarState":
        if not isinstance(value, dict):
            raise ValueError("ExemplarState.from_dict attend un dictionnaire")
        return cls(
            id=str(value.get("id") or "STATE-0001"),
            created_at=str(value.get("created_at") or datetime.now(timezone.utc).isoformat()),
            exemplar_id=value.get("exemplar_id"),
            game_version=value.get("game_version"),
            components=list(value.get("components") or []),
            tracked_files=list(value.get("tracked_files") or []),
            size_bytes=int(value.get("size_bytes") or 0),
            available_hashes=value.get("available_hashes") or {"sha256": {}},
            platform_variants=list(value.get("platform_variants") or []),
            dependencies=list(value.get("dependencies") or []),
            metadata=dict(value.get("metadata") or {}),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "created_at": self.created_at,
            "exemplar_id": self.exemplar_id,
            "game_version": self.game_version,
            "components": list(self.components),
            "tracked_files": list(self.tracked_files),
            "size_bytes": int(self.size_bytes),
            "available_hashes": dict(self.available_hashes),
            "platform_variants": list(self.platform_variants),
            "dependencies": list(self.dependencies),
            "metadata": dict(self.metadata),
        }


@dataclass
class JournalEvent:
    """Événement discret enregistré dans l'histoire d'un exemplaire."""
    id: Optional[str] = None
    type: str = "GENERIC_EVENT"
    date: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    message: str = ""
    before_state_id: Optional[str] = None
    after_state_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    origin: str = "system"

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "JournalEvent":
        if not isinstance(value, dict):
            raise ValueError("JournalEvent.from_dict attend un dictionnaire")
        return cls(
            id=value.get("id"),
            type=str(value.get("type") or "GENERIC_EVENT"),
            date=str(value.get("date") or datetime.now(timezone.utc).isoformat()),
            message=str(value.get("message") or ""),
            before_state_id=value.get("before_state_id"),
            after_state_id=value.get("after_state_id"),
            metadata=dict(value.get("metadata") or {}),
            origin=str(value.get("origin") or "system"),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "date": self.date,
            "message": self.message,
            "before_state_id": self.before_state_id,
            "after_state_id": self.after_state_id,
            "metadata": dict(self.metadata),
            "origin": self.origin,
        }

    def to_markdown(self) -> str:
        lines = [
            "## JournalEvent",
            f"- type: {self.type}",
            f"- date: {self.date}",
            f"- message: {self.message}",
        ]
        if self.before_state_id:
            lines.append(f"- before_state_id: {self.before_state_id}")
        if self.after_state_id:
            lines.append(f"- after_state_id: {self.after_state_id}")
        if self.origin:
            lines.append(f"- origin: {self.origin}")
        if self.metadata:
            lines.append("- metadata:")
            for cle, valeur in sorted(self.metadata.items()):
                lines.append(f"  - {cle}: {valeur}")
        return "\n".join(lines)


@dataclass
class PlatformVariant:
    """Variantes de plateforme liées à une même source ou à un jeu."""
    id: str
    platform: str
    identifier: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_legacy(cls, value: Any) -> Optional["PlatformVariant"]:
        if value is None:
            return None
        if isinstance(value, cls):
            return value
        if not isinstance(value, dict):
            return None
        return cls(
            id=str(value.get("id") or value.get("platform_id") or value.get("identifier") or "variant"),
            platform=str(value.get("platform") or value.get("plateforme") or "inconnu"),
            identifier=value.get("identifier") or value.get("identifiant"),
            metadata={k: v for k, v in value.items() if k not in {"id", "platform_id", "platform", "plateforme", "identifier", "identifiant"}},
        )

    def to_legacy(self) -> Dict[str, Any]:
        payload = {"id": self.id, "platform": self.platform}
        if self.identifier:
            payload["identifier"] = self.identifier
        if self.metadata:
            payload.update(self.metadata)
        return payload


@dataclass
class Dependency:
    """Dépendance détectée sans appliquer de logique de contournement."""
    name: str
    kind: str = "unknown"
    evidence: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_legacy(cls, value: Any) -> Optional["Dependency"]:
        if value is None:
            return None
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls(name=value)
        if not isinstance(value, dict):
            return None
        return cls(
            name=str(value.get("name") or value.get("nom") or "inconnu"),
            kind=str(value.get("kind") or value.get("type") or "unknown"),
            evidence=value.get("evidence") or value.get("preuve"),
            metadata={k: v for k, v in value.items() if k not in {"name", "nom", "kind", "type", "evidence", "preuve"}},
        )

    def to_legacy(self) -> Dict[str, Any]:
        payload = {"name": self.name, "kind": self.kind}
        if self.evidence:
            payload["evidence"] = self.evidence
        if self.metadata:
            payload.update(self.metadata)
        return payload


@dataclass
class CompositionPlan:
    """Représente ce que l'utilisateur souhaite créer avant toute modification du disque."""
    dossier_source: Optional[str] = None
    oeuvre_titre: Optional[str] = None
    jeu: Optional[Dict[str, Any]] = None
    sources: List[Source] = field(default_factory=list)
    components: List[Component] = field(default_factory=list)
    variants: List[PlatformVariant] = field(default_factory=list)
    dependances_detectees: List[Dependency] = field(default_factory=list)
    source: Optional[str] = None
    statut: Optional[str] = None
    inconnus: List[str] = field(default_factory=list)
    ambiguites: List[str] = field(default_factory=list)
    selections_utilisateur: Dict[str, Any] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "CompositionPlan":
        """Désérialise la représentation canonique du contrat interne."""
        if not isinstance(value, dict):
            raise ValueError("CompositionPlan.from_dict attend un dictionnaire")
        dependances = []
        for item in value.get("dependances_detectees", []) or []:
            if isinstance(item, dict):
                dependance = Dependency.from_legacy(item)
            elif isinstance(item, str):
                dependance = Dependency(name=item, kind="unknown")
            else:
                dependance = None
            if dependance is not None:
                dependances.append(dependance)
        plan = cls(
            dossier_source=value.get("dossier_source"),
            oeuvre_titre=value.get("oeuvre_titre"),
            jeu=dict(value.get("jeu") or {}),
            sources=[Source.from_dict(item) for item in value.get("sources", []) if isinstance(item, dict)],
            components=[Component.from_dict(item) for item in value.get("components", []) if isinstance(item, dict)],
            variants=[PlatformVariant.from_legacy(item) for item in value.get("variants", []) if isinstance(item, dict)],
            dependances_detectees=dependances,
            source=value.get("source"),
            statut=value.get("statut"),
            inconnus=list(value.get("inconnus") or []),
            ambiguites=list(value.get("ambiguites") or []),
            selections_utilisateur=dict(value.get("selections_utilisateur") or {}),
            raw=dict(value.get("raw") or {}),
        )
        return plan

    @classmethod
    def from_legacy(cls, value: Any) -> "CompositionPlan":
        if isinstance(value, cls):
            return value
        if not isinstance(value, dict):
            return cls()

        sources = []
        for item in value.get("sources") or []:
            source = Source.from_legacy(item)
            if source is not None:
                sources.append(source)
        # ``to_legacy`` écrit volontairement les deux clés pour les anciens
        # consommateurs. Dans ce cas elles sont deux vues de la même liste,
        # pas deux sources à dupliquer. Un legacy ne fournissant que
        # ``sources_donnees`` conserve en revanche toutes ses entrées, y
        # compris les doublons que validate() doit signaler.
        if not sources:
            for item in value.get("sources_donnees") or []:
                source = Source.from_legacy(item)
                if source is not None:
                    sources.append(source)

        component_list = []
        for item in value.get("composants") or []:
            component = Component.from_legacy(item)
            if component is not None:
                component_list.append(component)

        variants = []
        for item in value.get("platform_variants") or []:
            variant = PlatformVariant.from_legacy(item)
            if variant is not None:
                variants.append(variant)

        dependencies = []
        for item in value.get("dependances_detectees") or []:
            dep = Dependency.from_legacy(item)
            if dep is not None:
                dependencies.append(dep)

        plan = cls(
            dossier_source=value.get("dossier_source"),
            oeuvre_titre=(value.get("oeuvre") or {}).get("titre") or value.get("titre"),
            jeu=value.get("oeuvre") or {},
            sources=sources,
            components=component_list,
            variants=variants,
            dependances_detectees=dependencies,
            source=value.get("source"),
            statut=value.get("statut"),
            inconnus=list(value.get("inconnus") or []),
            ambiguites=list(value.get("ambiguites") or []),
            selections_utilisateur=value.get("selections_utilisateur") or {},
            raw=dict(value),
        )

        for component in plan.components:
            if component.source_id is None and component.source_name:
                candidats = [
                    source.id for source in plan.sources
                    if source.name.lower() == component.source_name.lower()
                ]
                if len(candidats) == 1:
                    component.source_id = candidats[0]
            if component.source_id is None and len(plan.sources) == 1:
                component.source_id = plan.sources[0].id
        return plan

    def to_dict(self) -> Dict[str, Any]:
        """Sérialise le modèle interne sans repasser par les noms legacy."""
        return {
            "dossier_source": self.dossier_source,
            "oeuvre_titre": self.oeuvre_titre,
            "jeu": dict(self.jeu or {}),
            "sources": [source.to_dict() for source in self.sources],
            "components": [component.to_dict() for component in self.components],
            "variants": [variant.to_legacy() for variant in self.variants],
            "dependances_detectees": [
                dependance.to_legacy() if isinstance(dependance, Dependency) else dependance
                for dependance in self.dependances_detectees
            ],
            "source": self.source,
            "statut": self.statut,
            "inconnus": list(self.inconnus),
            "ambiguites": list(self.ambiguites),
            "selections_utilisateur": dict(self.selections_utilisateur),
            "raw": dict(self.raw),
        }

    def to_legacy(self) -> Dict[str, Any]:
        legacy = dict(self.raw)
        if self.dossier_source is not None:
            legacy["dossier_source"] = self.dossier_source
        if self.oeuvre_titre is not None:
            legacy.setdefault("oeuvre", {})
            legacy["oeuvre"]["titre"] = self.oeuvre_titre
            legacy["titre"] = self.oeuvre_titre
        if self.source is not None:
            legacy["source"] = self.source
        if self.statut is not None:
            legacy["statut"] = self.statut
        legacy["sources"] = [source.to_legacy() for source in self.sources]
        legacy["sources_donnees"] = [source.to_legacy() for source in self.sources]
        legacy["composants"] = [component.to_legacy() for component in self.components]
        if self.variants:
            legacy["platform_variants"] = [variant.to_legacy() for variant in self.variants]
        if self.dependances_detectees:
            dep_legacy = []
            for dep in self.dependances_detectees:
                if isinstance(dep, Dependency):
                    dep_legacy.append(dep.to_legacy())
                elif isinstance(dep, str):
                    dep_legacy.append({"name": dep, "kind": "unknown"})
                else:
                    dep_legacy.append(dep)
            legacy["dependances_detectees"] = dep_legacy
        if self.inconnus:
            legacy["inconnus"] = list(self.inconnus)
        if self.ambiguites:
            legacy["ambiguites"] = list(self.ambiguites)
        if self.selections_utilisateur:
            legacy["selections_utilisateur"] = dict(self.selections_utilisateur)
        return legacy

    def validate(self) -> Dict[str, Any]:
        """Valide le plan de composition de façon explicite sans corriger automatiquement."""
        errors = []
        warnings = []

        seen_ids = set()
        for source in self.sources:
            if not isinstance(source.id, str) or not source.id.strip():
                errors.append({"code": "SOURCE_ID_MANQUANT", "detail": "Une source doit avoir un identifiant."})
            if not isinstance(source.name, str) or not source.name.strip():
                errors.append({"code": "SOURCE_NOM_MANQUANT", "detail": f"Nom manquant pour la source {source.id or 'inconnue'}."})
            if not isinstance(source.type, str) or not source.type.strip():
                errors.append({"code": "SOURCE_TYPE_MANQUANT", "detail": f"Type manquant pour la source {source.id or 'inconnue'}."})
            if source.id in seen_ids:
                errors.append({"code": "SOURCE_DUPLICATE", "detail": f"Source dupliquée : {source.id}"})
            seen_ids.add(source.id)

        source_lookup = {source.id: source for source in self.sources}
        seen_components = set()
        for component in self.components:
            if not isinstance(component.id, str) or not component.id.strip():
                errors.append({"code": "COMPONENT_ID_MANQUANT", "detail": "Un composant doit avoir un identifiant."})
            if not isinstance(component.name, str) or not component.name.strip():
                errors.append({"code": "COMPONENT_NOM_MANQUANT", "detail": f"Nom manquant pour le composant {component.id or 'inconnu'}."})
            if not isinstance(component.path, str) or not component.path.strip():
                errors.append({"code": "COMPONENT_CHEMIN_MANQUANT", "detail": f"Chemin manquant pour le composant {component.id or component.name or 'inconnu'}."})
            if not isinstance(component.type, str) or not component.type.strip():
                errors.append({"code": "COMPONENT_TYPE_MANQUANT", "detail": f"Type manquant pour le composant {component.id or component.name or 'inconnu'}."})
            if component.id in seen_components:
                errors.append({"code": "COMPONENT_DUPLICATE", "detail": f"Composant dupliqué : {component.id}"})
            seen_components.add(component.id)

            if component.source_id and component.source_id not in source_lookup:
                errors.append({"code": "SOURCE_INCONNUE", "detail": f"Composant {component.name} référence une source inconnue : {component.source_id}"})
            elif not component.source_id:
                errors.append({"code": "SOURCE_MANQUANTE", "detail": f"Composant sans source valide : {component.name}"})

            source = source_lookup.get(component.source_id)
            if source and component.source_name and component.source_name != source.name:
                errors.append({"code": "SOURCE_ASSOCIATION_INCOHERENTE", "detail": f"Le composant {component.name} référence {component.source_name}, mais source_id désigne {source.name}."})
            if source and isinstance(component.provenance, dict):
                provenance_source = component.provenance.get("source_id")
                if provenance_source and provenance_source != component.source_id:
                    errors.append({"code": "SOURCE_ASSOCIATION_INCOHERENTE", "detail": f"La provenance de {component.name} contredit son source_id."})

        if not self.components:
            warnings.append("Le plan ne contient aucun composant.")

        return {"ok": not errors, "errors": errors, "warnings": warnings}


def _coerce_source_list(value: Any) -> List[Source]:
    if not value:
        return []
    if isinstance(value, list):
        sources = []
        for item in value:
            source = Source.from_legacy(item)
            if source:
                sources.append(source)
        return sources
    return []


def creer_plan_composition(legacy: Any) -> CompositionPlan:
    """Crée un CompositionPlan à partir du dict legacy sans modifier le contrat actuel."""
    if isinstance(legacy, CompositionPlan):
        return legacy
    if not isinstance(legacy, dict):
        raise ValueError("Le plan de composition doit être un dict ou un CompositionPlan")

    plan = CompositionPlan.from_legacy(legacy)
    if not plan.sources and legacy.get("source"):
        plan.sources.append(Source(
            id="source_default_001",
            name=str(legacy.get("source")),
            type="legacy",
            platform="unknown",
            detected_by="legacy",
            confidence="unknown",
        ))
    if plan.sources:
        for component in plan.components:
            # L'ancien parcours mono-source n'avait pas d'association
            # explicite : elle est complétée sans ambiguïté. En multi-source,
            # une absence de source reste une ambiguïté à traiter, jamais un
            # rattachement arbitraire à la première entrée.
            if component.source_id is None and len(plan.sources) == 1:
                component.source_id = plan.sources[0].id

    return plan
