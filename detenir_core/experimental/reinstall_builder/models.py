"""Modèles du manifeste expérimental de restauration."""
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, List, Optional


class Confidence(str, Enum):
    CERTAIN = "certain"
    PROBABLE = "probable"
    POSSIBLE = "possible"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    UNREADABLE = "unreadable"
    MISSING = "missing"


@dataclass
class SourceGame:
    installed_path: str
    name: str
    platform: str = "unknown"
    main_executable: Optional[str] = None
    source: str = "unknown"
    platform_id: Optional[str] = None
    version: Optional[str] = None


@dataclass
class InventoriedFile:
    relative_path: str
    size: int
    sha256: Optional[str] = None
    role: Optional[str] = None
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED


@dataclass
class ProbableDependency:
    identifier: str
    name: str
    dependency_type: str
    detection_method: str
    confidence: Confidence = Confidence.UNKNOWN
    status: str = "unknown"
    redistributable_included: bool = False


@dataclass
class ExternalItem:
    item_type: str
    location: str
    required: bool = False
    proposed_restore_method: Optional[str] = None


@dataclass
class CompatibilityReport:
    restorability_level: int = 4
    warnings: List[str] = field(default_factory=list)
    unknown_items: List[str] = field(default_factory=list)
    blockers: List[str] = field(default_factory=list)
    overall_confidence: Confidence = Confidence.UNKNOWN


@dataclass
class Shortcut:
    name: str
    target: str
    location: str = "desktop"


@dataclass
class RestorePlan:
    files_to_copy: List[str] = field(default_factory=list)
    proposed_destination: str = ""
    main_executable: Optional[str] = None
    shortcuts: List[Shortcut] = field(default_factory=list)
    external_items: List[ExternalItem] = field(default_factory=list)
    dependencies_to_check: List[ProbableDependency] = field(default_factory=list)
    optional_steps: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def to_primitive(value: Any) -> Any:
    """Convertit récursivement les modèles et enums en valeurs JSON."""
    if isinstance(value, Enum):
        return value.value
    if hasattr(value, "__dataclass_fields__"):
        return to_primitive(asdict(value))
    if isinstance(value, dict):
        return {key: to_primitive(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_primitive(item) for item in value]
    return value
