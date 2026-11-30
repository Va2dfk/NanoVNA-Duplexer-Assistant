# AGENTS.md

## Projet

NanoVNA Duplexer Assistant est une application Python 3.12 avec PySide6 et pyqtgraph.

## Contraintes actuelles

- Garder le mode simulation fonctionnel.
- L'integration NanoVNA reel passe par USB serie avec `pyserial`.
- Ne pas utiliser `pynanovna` pour l'instant.
- Toute evolution materielle doit rester derriere `VNADevice`.

## Commandes utiles

```powershell
pip install -r requirements.txt
python main.py
python -m compileall .
```

## Style

- Garder les modules RF découplés de l'interface Qt.
- Toute source VNA doit passer par l'interface `VNADevice`.
- Les seuils de réglage duplexer doivent rester dans `rf/duplexer_rules.py`.
