# Notices des composants tiers

Ce document recense les outils externes reconnus par Détenir. La licence du
projet Détenir ne remplace pas celle de ces composants.

## Détenir

- Version préparée : `1.0.0-rc.1`
- Licence : GNU GPL version 3 ou ultérieure
- Identifiant SPDX : `GPL-3.0-or-later`
- Texte complet : `LICENSE`

## Dépendances distribuées avec un build

- `pywebview==6.2.1` : dépendance runtime, licence BSD 3-Clause indiquée par les
  métadonnées du paquet ; ses dépendances transitives varient selon l’OS.
- `bagit==1.9.0` : dépendance runtime, classée Public Domain dans les métadonnées
  du paquet.
- PyInstaller : outil de build, non utilisé comme fonctionnalité runtime. Les
  notices du bootloader et des dépendances réellement embarquées devront être
  générées et vérifiées sur chaque artefact macOS ou Windows candidat.

Les fichiers propres à Détenir (`main.py`, `detenir_core/`, `static/`, `docs/`
et les éléments de branding) sont inclus dans les builds sous
`GPL-3.0-or-later`. Ce relevé technique ne remplace pas un avis juridique.

## Outils optionnels non distribués par défaut

Wine, dotnet et `innoextract` ne sont pas embarqués par les scripts PyInstaller.
Steamless et SteamAutoCrack ne sont pas inclus dans le build RC normal. Le mode
Windows `-IncludeArrrrTools` peut embarquer les copies locales uniquement pour
les futurs tests réels ; un tel bundle ne doit pas être publié avant audit des
versions exactes et de toutes leurs dépendances.

## Steamless

- Auteur / mainteneur indiqué par SFF : atom0s
- Emplacement facultatif : `third_party/steamless/`
- Licence conservée : `third_party_licenses/steamless.LICENSE`
- Texte de référence local : CC BY-NC-ND 4.0 ; ses restrictions non commerciales
  et sans modification interdisent de considérer le bundle de test comme un
  artefact RC publiable sans vérification juridique de la version exacte.
- Fourni par le build RC normal : non
- Inclusion possible : build Windows local `-IncludeArrrrTools`
- Modifié par Détenir : non
- État : intégration expérimentale, outil réel non validé

## SteamAutoCrack CLI

- Auteur / mainteneur indiqué par SFF : oureveryday
- Emplacement facultatif : `third_party/steamautocrack/`
- Licence conservée : `third_party_licenses/steamautocrack.LICENSE`
- Texte de référence local : licence MIT. Le dossier local contient également
  des composants Goldberg et des ressources annexes dont les licences doivent
  être inventoriées séparément avant toute redistribution.
- Fourni par le build RC normal : non
- Inclusion possible : build Windows local `-IncludeArrrrTools`
- Modifié par Détenir : non
- État : intégration expérimentale, outil réel non validé

## Provenance des textes

Les deux fichiers de licence ont été repris à l’identique depuis le répertoire
`third_party_licenses/` de la copie locale SFF 6.5.5 examinée pendant ce
chantier. Ils sont conservés comme notices de référence : avant d’intégrer ou
de redistribuer une version réelle d’un outil, il faudra les comparer à la
licence publiée avec cette version exacte et compléter au besoin les notices
de ses dépendances.
