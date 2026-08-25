#!/usr/bin/env python3
"""Affiche un diagnostic non destructif de l'environnement Détenir."""

import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from detenir_core.diagnostic_demarrage import diagnostiquer_environnement


def main():
    diagnostic = diagnostiquer_environnement()
    print(json.dumps(diagnostic, indent=2, ensure_ascii=False))
    return 0 if diagnostic["ok"] and diagnostic["donnees"]["ecriture"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
