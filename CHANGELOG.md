# Changelog

Les changements notables de Détenir sont documentés dans ce fichier.

## 1.0.0

Première version stable de Détenir.

### Fonctions principales

- création transactionnelle d’Exemplaires Personnels Durables au format BagIt ;
- Bibliothèque locale, Fiche Exemplaire, Passeport, Journal et documentation intégrée ;
- Metadata, sélection explicite, covers et cache hors ligne ;
- contrôles d’intégrité, audits, rapports et diagnostic expurgé ;
- versions complètes ou dédupliquées et restauration transactionnelle ;
- matérialisation vers une copie vérifiée ;
- Maintenance, exports, sauvegarde des index et récupération après interruption ;
- interface française et anglaise avec anglais par défaut ;
- thèmes Sable, Clair, Sombre et Symmetry ;
- stockage utilisateur natif, migration vérifiée et verrou mono-instance.

### Qualification et limites connues

- macOS arm64 est le seul build officiellement qualifié pour cette version ;
- Windows et Linux sont disponibles depuis les sources mais ne sont pas qualifiés,
  et aucun binaire officiel n’est fourni pour ces plateformes ;
- le build macOS est actuellement non signé et non notarisé, avec avertissement
  Gatekeeper attendu ;
- Arrrr reste expérimental, désactivé par défaut et absent du build normal ;
- Metadata V2 et les sauvegardes de parties sont reportées après la V1.

## 1.0.0-rc.1

Première Release Candidate de la V1 fonctionnellement gelée.

### Fonctions principales

- création transactionnelle d’Exemplaires BagIt à partir d’une ou plusieurs
  sources ;
- lecture du format historique et nouvelle structure d’Exemplaire V2 ;
- Bibliothèque, Fiche Exemplaire et documentation intégrée ;
- Metadata automatique, choix manuel, covers et cache hors ligne ;
- contrôles d’intégrité, audits et rapports ;
- versions complètes ou dédupliquées et restauration transactionnelle ;
- matérialisation vers une copie vérifiée ;
- maintenance des caches, diagnostic local et export de support expurgé ;
- récupération guidée après interruption ;
- thèmes Sable, Clair, Sombre et Symmetry ;
- stockage utilisateur natif macOS, Windows et Linux, migration vérifiée de
  l’ancienne racine et verrou mono-instance ;
- intégration Arrrr expérimentale, désactivée par défaut et jamais exécutée
  automatiquement.

### Limites connues de cette RC

- aucune sauvegarde de parties ;
- Linux non qualifié : support expérimental et lancement depuis les sources ;
- outils Arrrr réels non validés ;
- application macOS encore à signer et notariser ;
- build et comportement Windows encore à valider sur Windows.
