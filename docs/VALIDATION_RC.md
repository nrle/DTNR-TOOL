# Checklist manuelle — Détenir 1.0.0

Utiliser une copie de test et une racine dédiée avec `DETENIR_DATA_DIR`. Ne pas
utiliser les données personnelles réelles pour simuler une corruption.

## Démarrage

- [ ] Installer dans un `.venv` vierge avec `python -m pip`.
- [ ] Exécuter `scripts/diagnostic_environment.py`.
- [ ] Lancer Détenir, fermer la fenêtre, puis relancer.
- [ ] Vérifier qu’une deuxième instance visant la même racine est refusée.

## Collection

- [ ] Ouvrir une collection vide.
- [ ] Fermer puis rouvrir une collection existante.
- [ ] Sur une copie de la racine de test, rendre `collection.json` invalide et
      vérifier que l’application refuse de la remplacer silencieusement.

## Exemplaire

- [ ] Créer un Exemplaire depuis un dossier de test.
- [ ] Vérifier la Fiche, le Passeport, le Journal et les sources.
- [ ] Auditer l’Exemplaire sain.
- [ ] Modifier un fichier de test et constater le changement.
- [ ] Créer puis restaurer un point de restauration.
- [ ] Matérialiser vers un dossier externe de test et vérifier la copie.
- [ ] Supprimer l’Exemplaire et contrôler le nettoyage associé.

## Persistance et récupération

- [ ] Fermer/réouvrir après chaque opération importante.
- [ ] Simuler une interruption uniquement dans une racine de test et vérifier
      la récupération guidée sans suppression automatique ambiguë.
- [ ] Réassocier un Exemplaire uniquement à son BagIt valide correspondant.

## Metadata

- [ ] Effectuer une recherche et examiner plusieurs candidats si disponibles.
- [ ] Prévisualiser les conflits avant application.
- [ ] Appliquer une sélection et vérifier la cover dans Bibliothèque et Fiche.
- [ ] Redémarrer hors ligne et vérifier le cache.

## Maintenance

- [ ] Lancer le diagnostic intégré.
- [ ] Exporter l’index de collection.
- [ ] Sauvegarder les données locales et vérifier que l’archive contient les
      index, pas les Exemplaires ni des parties de jeux.
- [ ] Examiner les récupérations sans action destructive imprévue.

## macOS — validation fonctionnelle effectuée

- [ ] Installer les dépendances dans un environnement vierge, puis exécuter
      `zsh scripts/build_macos.sh`.
- [ ] Contrôler la présence de `dist/Détenir.app`, son icône et ses ressources
      `static/`, `docs/` et branding.
- [ ] Lancer `Détenir.app` depuis Finder, sans terminal ni Python configuré par
      l’utilisateur.
- [ ] Vérifier la première initialisation et la racine
      `~/Library/Application Support/Detenir`.
- [ ] Sur une **copie** de l’ancien `data/`, valider la migration et conserver
      la sauvegarde originale intacte.
- [ ] Créer un Exemplaire de test puis contrôler sa Fiche et ses documents.
- [ ] Rechercher et appliquer des Metadata, puis vérifier le fonctionnement du
      cache hors ligne.
- [ ] Auditer l’Exemplaire, créer une version, la restaurer et la ré-auditer.
- [ ] Matérialiser une copie vérifiée vers un autre volume ou dossier de test.
- [ ] Vérifier la taille du cache, le vider et confirmer que les données
      persistantes restent présentes.
- [ ] Pendant une opération longue de test, tenter de fermer, annuler, puis
      recommencer et choisir de fermer quand même.
- [ ] Fermer normalement, effectuer un second lancement depuis Finder et
      confirmer la persistance de la bibliothèque.

## Windows — validation réelle non effectuée

- [ ] Depuis Windows 64 bits, exécuter `scripts\build_windows.ps1` et contrôler
      le dossier `dist\Détenir\` obtenu sans prétendre valider un build croisé.
- [ ] Lancer `Détenir.exe` sans Python configuré dans le `PATH` utilisateur.
- [ ] Vérifier le rendu avec Microsoft Edge WebView2 Runtime installé, puis le
      message exploitable obtenu si WebView2 manque ou doit être réparé.
- [ ] Vérifier la racine `%LOCALAPPDATA%\Detenir` et l’absence d’écriture dans
      le dossier de l’application.
- [ ] Ouvrir une seconde instance et confirmer que le verrou de racine la
      refuse proprement.
- [ ] Créer un Exemplaire de test, fermer Détenir puis vérifier la bibliothèque
      après réouverture.
- [ ] Matérialiser vers un autre dossier ou volume de test.
- [ ] Refaire création, audit et matérialisation avec des noms et chemins
      Unicode, espaces et caractères accentués.
- [ ] Vérifier l’icône du fichier, de la fenêtre et du raccourci éventuel.
- [ ] Vérifier la confirmation de fermeture pendant une opération longue.

## Linux — support expérimental

- [ ] Sur une distribution cible, installer et tester un seul backend pywebview
      documenté : GTK/WebKit en priorité, ou Qt si GTK n’est pas viable.
- [ ] Lancer depuis les sources et vérifier la racine `$XDG_DATA_HOME/detenir`
      ou le fallback `~/.local/share/detenir`.
- [ ] Tester « Ouvrir l’emplacement des données » et l’ouverture d’un
      Exemplaire avec le gestionnaire de fichiers (`xdg-open`).
- [ ] Exécuter le diagnostic, le smoke test et les scénarios essentiels :
      création, audit, version/restauration, matérialisation et cache.
- [ ] Fermer, relancer et confirmer persistance et libération du verrou.
- [ ] Documenter précisément distribution, version de WebKit/Qt et limitations
      observées ; aucun build Linux n’est exigé pour la première V1.

Arrrr et ses outils réels ne font pas partie de la validation générale V1.
