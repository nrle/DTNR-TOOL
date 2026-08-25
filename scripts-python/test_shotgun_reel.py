import sys, os
sys.path.insert(0, os.getcwd())
from detenir_core import connecteur, analyseur

dossier = "installation_extraite"

# 1. Scanner et analyser
fichiers = connecteur.scanner_dossier(dossier)
print(f"{len(fichiers)} fichiers détectés.")

plan = analyseur.analyser(dossier)

# 2. Titre
print("Titre détecté :", plan["oeuvre"]["titre"])

# 3. Statut et dépendances
print("Statut :", plan.get("statut", "non renseigné"))
dependances = plan.get("dependances_detectees", [])
if dependances:
    print("Dépendances détectées :")
    for d in dependances:
        print(f"  - {d}")
else:
    print("Dépendances détectées : aucune")

# 4. Composants
print()
for c in plan["composants"]:
    print(f"  {c['nom']} -> {c['type']} (obligatoire: {c['obligatoire']})")

# 5. Présence d'un fichier goggame-*.info
fichiers_dossier = os.listdir(dossier)
info_file = next((f for f in fichiers_dossier if f.startswith("goggame-") and f.endswith(".info")), None)
print()
if info_file:
    print(f"goggame-*.info trouvé : {info_file}")
else:
    print("goggame-*.info : aucun fichier trouvé.")
