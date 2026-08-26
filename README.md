# Détenir - 1.0.0

Detenir is a local game-preservation application. Its central object is the **Durable Personal Exemplar**: a self-contained, documented, verifiable and restorable BagIt folder, with no account or cloud service.

> Status: stable `1.0.0`. Détenir V1 is released with an officially qualified macOS arm64 build. The application is designed to support Windows and Linux, and can be run from source on those platforms, but they are not yet officially qualified and no official binaries are provided for them in this release.

## Quick start

- [macOS, Windows and Linux installation](docs/INSTALLATION.md)
- [Understanding my Exemplar](docs/UNDERSTANDING_YOUR_EXEMPLAR.md)
- [V1 manual validation checklist](docs/VALIDATION_RC.md)
- [Building and validating V1 artifacts](docs/BUILD_RC.md)
- [Developer documentation](docs/DEVELOPPEMENT.md)
- [Changelog](CHANGELOG.md)

V1 can create, document, verify, version, restore and materialize Exemplars. It does not back up game saves, automatically repair every file, or provide any Arrrr tool.

## Platform qualification status

The macOS build was technically validated on 26 August 2026 with macOS 15.7.3 on Apple Silicon (arm64). The packaged `Détenir.app` starts from Terminal and Finder, serves its interface without an HTTP error, defaults to English, persists FR/EN and theme settings, and completes the core creation, audit, version, materialization, restart and single-instance workflows. The normal bundle contains neither user data nor Arrrr tools.

This validation does not make the current artifact ready for unrestricted public download: it is not signed with an Apple Developer ID and is not notarized. A Developer ID Application signature, hardened runtime, notarization and Gatekeeper validation remain necessary for normal public distribution. An unsigned build can still be used for private testing with the expected macOS warning.

Windows and Linux are **not technically qualified for this release**. Their source code and Windows packaging script remain available, but no Windows executable or Linux package is claimed as validated. Contributors with suitable machines may follow the platform checklist before a future release changes this status.

## What Detenir does today

### Create an Exemplar

- Select an installation or installer, then add folders, installers, documents or other files.
- Combine them in one `CompositionPlan`, preserving each `source_id` and component provenance.
- Classify files as core, official, documentation, media, community and player-memory components.
- Search files, open or close groups, include or exclude files individually or in bulk, and mark them required or optional.
- Create a [BagIt](https://datatracker.ietf.org/doc/html/rfc8493) Exemplar with hashes and integrity validation.
- Generate `PASSEPORT.md`, `JOURNAL.md` and, when sources are found, `SOURCES.json`.
- Record the initial state in `metadata/states.json` and the `EXEMPLAR_CREATED` event in `metadata/journal.json`.
- Publish transactionally, index the Exemplar in the Library, audit it, and create an initial restore point.
- Offer to create an immediate verified copy elsewhere without moving the original managed by Detenir.

A failed creation before indexing is rolled back: staging is removed and a replaced Exemplar is restored. If the initial restore point fails after a healthy audit, the Exemplar remains available with an explicit warning.

The creation flow is progressive: content selection, analysis, recognized result, then configuration. Single-item creation stays simple; multi-item controls appear only when more content is added. The interface distinguishes content used, provenance, type and local location. Technical identifiers and evidence (`product_id`, `confidence`, `detected_by`, `evidence`, `source_id`) remain available in details.

### Analyze and identify

- Analyze a folder without necessarily creating an Exemplar.
- Detect local GOG, Steam and Epic manifests when available.
- Preserve local metadata and hashes in provenance.
- Detect some known Steam/Epic dependencies without claiming complete DRM or autonomy analysis.
- Optionally enrich results after analysis; normal scans make no network requests.

### Enrich information and covers

Detenir can resolve exact identities from known Steam or GOG identifiers, or search Steam and PCGamingWiki by title when no usable identifier exists. It shows all candidates and a preview before applying anything; ambiguous results are never selected automatically.

It offers title, developer, publisher, release date, summary, external IDs, genres and platforms when available. Local values win by default when they conflict with remote values, while accepted values retain provider, source, confidence, retrieval date and external ID.

Steam Store and a minimal PCGamingWiki provider share the `MetadataProvider` contract. Results and covers are cached under `data/cache/metadata/`, so already retrieved covers remain available offline. Covers are UI assets only: they are never added to the BagIt payload, Passport, Journal, `SOURCES.json` or Exemplar states.

PCGamingWiki is accessed only through public redirects and public MediaWiki search/read APIs. Cargo queries are not used and no secret is requested. During the real test on 24 August 2026, the public redirect returned HTTP 403; Detenir reports that provider as unavailable and continues with Steam or cache. The real POSTAL test (Steam AppID `232770`) resolved an official 600x900 portrait cover; horizontal capsule and header images remain `hero` assets and are not used as covers.

### Manage the Library

- Browse, search and filter existing Exemplars.
- Open an Exemplar folder, Passport or Journal.
- Preserve history when a folder disappears and cautiously reassociate it inside Detenir's managed area.
- Display cached Metadata V1 information and covers without requiring a network connection.

### Verify, document changes and restore

- Audit one Exemplar or the whole Library in read-only mode.
- Detect missing, added, modified and probably moved files, including BagIt document changes.
- Preserve audit history and export JSON and Markdown reports.
- Create complete or SHA-256 deduplicated restore points.
- Require explicit change classification before approving a new reference.
- Restore an earlier version transactionally and audit it again.

### Local data and maintenance

- Export the Library index and ZIP local indexes (Library, settings and audits) without copying large Exemplars.
- Open the user data root and export a redacted support diagnostic.
- Measure and clear only rebuildable Metadata, Sources and legacy Exemplar caches, excluding `third_party` and durable data.
- Write critical indexes atomically and serialize sensitive write operations.
- Detect abandoned staging and backups after a crash; ambiguous cases remain for review rather than deleting the only possible copy.

### Interface and navigation

The home screen prioritizes **Create** and **Analyze**, then the Library, audit-based health status and compact tools. A persistent compact navigation bar provides Home, Library, Create, Analyze and Settings. Audits and restores remain technically distinct but are grouped under **Verify & Restore**.

The V2 visual direction gives each screen its own density: editorial home, collection Library, object-like Exemplar sheet, technical Console and document reader. Four offline typography roles are centralized: Helvetica for the UI, Oswald for short accents, Source Serif 4 for documents and IBM Plex Mono for paths, identifiers and technical output. Sable, Light, Dark and Symmetry share visual roles while retaining their own palettes and component overrides.

The design system supports narrow windows, keyboard focus and `prefers-reduced-motion`. Branding, the raster logo with CSS fallback, SVG icons and future cover slots are centralized. The Library is ready for future covers, platforms, provenance, versions and badges without requiring an image service.

### Session Console

**Settings -> Console** opens an internal activity viewer without a shell or command input. Events are kept in a thread-safe in-memory buffer of 1,000 entries and disappear on restart. Each event has a timestamp, level (`DEBUG`, `INFO`, `WARNING`, `ERROR` or `SUCCESS`), category and human message. Passwords, tokens, API keys, cookies and usual authorization headers are redacted before entering the buffer. No log file is created in V1.

The viewer polls incrementally every 750 ms and supports filtering, searching, paused auto-scroll, technical details, clearing and copying visible activity. An external native Console window shares the same buffer and only one such window is created at a time. This session Console is distinct from `JOURNAL.md`, which permanently documents an Exemplar's history.

### Experimental Arrrr

Arrrr is an optional CLI integration, disabled by default and limited to Steamless and SteamAutoCrack. The normal V1 build includes neither tool. A Windows PyInstaller mode reserved for local tests can include copies under `third_party/`; it is not a redistributable artifact until exact licenses are audited. Real tools have not been validated; automated tests use controlled fake executables only. No tool, including a version query, runs at startup.

Explicit runs operate on a staging copy, reject links and special files, verify SHA-256 differences, use Detenir's write lock and require confirmation. See [the Arrrr documentation](docs/ARRRR_EXPERIMENTAL.md) and [third-party notices](docs/THIRD_PARTY_NOTICES.md).

### Markdown reader

The reusable `MarkdownViewer` renders `PASSEPORT.md` and `JOURNAL.md` with shared headings, paragraphs, lists, quotes, separators, code and safe web links. Raw HTML and dangerous schemes such as `javascript:` and `file:` are neutralized. The Python API keeps a closed list of allowed Exemplar documents.

### Materialize

**Materialize** creates a verified copy of an Exemplar in a selected folder: it audits the original, checks size and free space, copies to local staging, verifies the new BagIt folder, then publishes it. An interruption leaves no partial copy. The original remains under the managed `exemplaires/` directory.

## Not yet available

- Complete autonomy, dependency, DRM and reinstallability analysis.
- Document editing in the application.
- Complete automatic or assisted repair pipeline.
- Game-save backup.
- Moving a managed Exemplar outside `exemplaires/`, installer generation or disk formatting.
- Windows, macOS and Linux variants in one Exemplar.
- Metadata providers beyond Steam Store and PCGamingWiki, including IGDB and SteamGridDB.
- Real Windows validation of Arrrr adapters; current coverage uses local fixtures only.

`detenir_core/experimental/reinstall_builder` is a separate restoration and Ludusavi prototype. It is not loaded by the main application and is not a stable Detenir feature.

## Installation

Full OS procedures and diagnostics are in [the installation guide](docs/INSTALLATION.md).

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
python3 scripts/diagnostic_environment.py
```

On Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python scripts\diagnostic_environment.py
```

V1 is pinned to `pywebview==6.2.1`, `bottle==0.13.4` and `bagit==1.9.0`. Python 3.9.6 on macOS is the environment actually validated; Python 3.9 through 3.13 is the intended source-runtime range. Python 3.14 remains to be tested.

## Run Detenir

```bash
python3 main.py
```

On Windows:

```powershell
python main.py
```

Detenir opens a local pywebview window, not a remote web application.

## Build the macOS application

```bash
zsh scripts/build_macos.sh
```

The script uses PyInstaller, includes `static/` and `docs/`, and produces `dist/Détenir.app`. This arm64 application is technically validated on the development Mac. It remains unsigned and not notarized; an Apple Developer ID signature and notarization are required before normal public distribution.

A Windows candidate script is also prepared:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

It targets `dist\Détenir\Détenir.exe`, but it has not been executed or validated on Windows because no working Windows test machine is currently available. No validated Windows build or Linux package is provided. For a local Arrrr test bundle only:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -IncludeArrrrTools
```

Do not publish that bundle until exact versions and all redistribution dependencies have been audited.

## First use

1. Run Detenir with the same Python used for installation.
2. Create a first Exemplar from a test copy.
3. Examine its Passport, Journal and detected provenance.
4. Verify the Exemplar and its initial restore point.
5. Read [Understanding my Exemplar](docs/COMPRENDRE_MON_EXEMPLAIRE.md).

## Exemplar format

An Exemplar contains, among other files:

```text
My_Game/
├── bagit.txt
├── bag-info.txt
├── manifest-sha256.txt
├── tagmanifest-sha256.txt
├── data/
│   ├── Jeu/
│   ├── Documentation/
│   ├── Médias/
│   ├── Bonus/
│   └── Mods/
├── LIRE-MOI.md
├── PASSEPORT.md
├── JOURNAL.md
├── SOURCES.json
└── metadata/
    ├── states.json
    └── journal.json
```

The physical names `Jeu/`, `Documentation/`, `Médias/`, `LIRE-MOI.md`, `PASSEPORT.md` and `JOURNAL.md` are stable format names; they are not renamed when the interface language changes. `bag-info.txt` carries `Detenir-Structure-Version: 2`. Historical Exemplars remain supported.

## Local data

The persistent user root is `~/Library/Application Support/Detenir` on macOS, `%LOCALAPPDATA%\Detenir` on Windows, and `$XDG_DATA_HOME/detenir` (or `~/.local/share/detenir`) on Linux. `DETENIR_DATA_DIR` selects another root for controlled development. The old repository `data/collection.json` is user data and must never be committed as code by accident.

The root contains `collection.json`, `parametres.json`, `audits.json`, managed `exemplaires/`, restore `versions/`, rebuildable metadata and source caches, Arrrr staging under `cache/third_party/`, and user-requested reports, exports and backups. Before the first launch that may migrate an old `data/` folder, make a complete copy in a separate location. Detenir copies to staging, verifies SHA-256 hashes, updates only managed Exemplar paths and publishes the new root transactionally; the old folder remains intact. It refuses automatic merging when both roots already contain data. An unreadable `collection.json` opens protection mode rather than an empty Library, and no Exemplar is deleted.

## Code structure

```text
main.py                     pywebview API and transaction orchestration
static/index.html           shell, views and event wiring
static/js/ui-core.js        routes, navigation, state and shared components
static/js/api.js            browser fallback API
static/js/components/       themes, visuals, metadata and Markdown viewer
static/js/views/             Home, Create and Console views
detenir_core/               analysis, construction, validation, audit,
                            versions, restoration, collection and security
```

## Verify the project

```bash
python3 -m unittest discover -s tests -v
python3 -m pytest -q
node tests/test_create_ui.js
node tests/test_console_ui.js
node tests/test_markdown_viewer.js
node tests/test_metadata_ui.js
node tests/test_ui_architecture.js
node tests/test_design_system.js
node tests/test_i18n.js
```

The current suite contains **260 pytest tests**, of which **240 are also discovered by unittest**. The seven Node suites cover the critical UI flows, Console, Markdown viewer, metadata, navigation, design system and FR/EN internationalization. See [`docs/VALIDATION_RC.md`](docs/VALIDATION_RC.md) for the manual platform checklist.

## Careful use

Before processing a large collection, test on a copy. Then verify the Passport, Journal, healthy audit and initial restore point before removing any other copy.

## License

Detenir is distributed under the **GNU General Public License version 3 or any later version**, SPDX identifier `GPL-3.0-or-later`. The complete official text is in [`LICENSE`](LICENSE). The GPL for Detenir does not replace or relicense independent third-party components; see [`third_party_licenses/`](third_party_licenses/README.md) and [`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md).

## After V1

- Game saves and Ludusavi integration.
- Metadata V2 and IGDB or SteamGridDB providers.
- Real Arrrr execution and validation.
- `detenir_core/experimental/reinstall_builder`.
- Materialization V2 and media profiles.
- Advanced automatic repair.
- A new Symmetry redesign.
- Major `main.py` refactoring.

These items are not required for Detenir V1. The reinstall builder remains a separate development prototype.
