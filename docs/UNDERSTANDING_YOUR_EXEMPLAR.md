# Understanding your Exemplar

A **Durable Personal Exemplar** is an organized copy of a game and the items
you chose to preserve. It keeps the content, documented provenance, and the
information needed to check later that nothing has changed.

## What an Exemplar contains

Depending on your selection, an Exemplar can contain game files, installers,
manuals, media, or other additions; source and provenance records; integrity
checksums; a human-readable Passport; a durable Journal; and structured state
used by Détenir.

Versions and deduplicated blocks are managed separately in Détenir’s data
location. They are not necessarily stored inside the Exemplar folder.

## BagIt: the verifiable envelope

Détenir organizes each Exemplar as a **BagIt** archive. `bagit.txt` identifies
the format. `bag-info.txt` describes the bag. `manifest-sha256.txt` lists the
preserved payload and its SHA-256 checksums, while `tagmanifest-sha256.txt`
protects descriptive files around the payload.

The Exemplar’s own `data/` folder contains the preserved files. It is distinct
from the application data location used by Détenir for settings, the collection
index, Exemplars, and versions.

New structure-version 2 Exemplars use stable physical folder names that never
change with the interface language:

- `Jeu/` for game and official files;
- `Documentation/` for manuals and documents;
- `Médias/` for artwork and other media;
- `Bonus/` and `Mods/` when matching content exists.

Older Exemplars can retain historical category names. Détenir reads, audits,
versions, restores, and materializes them without renaming or migration.

## Permanent documents

`LIRE-MOI.md` is a short bilingual FR/EN introduction. `PASSEPORT.md` describes
the Exemplar, its components, and its sources. `JOURNAL.md` records durable
operations. These names and existing historical text remain unchanged when the
interface language changes.

## Sources, provenance, and Metadata

- **Source** means concrete content supplied to Détenir, such as an installed
  folder, installer, or additional document.
- **Provenance** means the known or inferred origin of that content, such as
  GOG, Steam, Epic, manual addition, or unknown.
- **Metadata** means descriptive game information such as title, cover,
  developer, publisher, or summary.

Metadata is never automatically translated. A cover or description from a
provider does not prove the provenance of local files.

## Durable, Partial, or Not durable

This is a documented assessment stored with the Exemplar. **Durable** means the
selected material appears sufficient for the intended durable Exemplar.
**Partial** means useful material is preserved but important parts remain
missing or uncertain. **Not durable** means the supplied material cannot be
described as a complete durable Exemplar.

This status is neither a legal guarantee nor a promise that a game will run on
a future system.

## Check, approve, restore, and materialize

**Check** compares current files with recorded checksums without modifying the
Exemplar. **Approve a new state** documents reviewed changes and makes them a
new reference. **Restore a version** transactionally replaces the current state
with a verified restore point and audits it again.

**Materialize** creates a verified copy in another location. The managed
original remains in Détenir so audits, versions, and restorations continue to
work. The planned media note is informational only in V1.

## Scope of local backup

“Back up local data” creates a lightweight archive of available indexes and
settings. It does not copy large Exemplars, versions, or saved games. Saved-game
backup remains outside V1.

## Arrrr

Arrrr is experimental, disabled by default, and not required for normal
operation. Its third-party tools are not distributed and real executables are
not validated for V1.
