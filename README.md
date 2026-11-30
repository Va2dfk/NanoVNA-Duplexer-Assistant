# NanoVNA Duplexer Assistant

Application Python 3.12 pour aider au reglage d'une cavite notch de duplexer.

Elle supporte deux modes :

- **Simulation** : sweep S21 virtuel avec notch mobile.
- **NanoVNA reel** : sweep S21 depuis un NanoVNA connecte en USB serie.

L'integration NanoVNA utilise `pyserial`. Le projet n'utilise pas `pynanovna`.

## Fonctions MVP

- Saisie de la fréquence cible en MHz.
- Saisie du span en kHz.
- Start / Stop de la simulation ou du NanoVNA reel.
- Sweep S21 simulé avec notch mobile.
- Sweep S21 reel via commandes serie NanoVNA.
- Détection automatique du notch le plus profond.
- Affichage live de la fréquence du notch, profondeur, écart et statut ROUGE / JAUNE / VERT.
- Messages de réglage : notch trop bas, notch trop haut, OK cavité accordée.
- Graphique live S21 avec pyqtgraph.
- Menu `Mode` : Simulation ou NanoVNA reel.
- Panneau connexion : firmware, port COM, etat connexion, sweep courant.
- Gestion erreurs : NanoVNA introuvable/debranche, timeout USB, sweep invalide.

## Validation RF

L'onglet `Validation RF` ajoute une validation de readiness repeater :

- isolation TX -> RX et RX -> TX avec statuts ROUGE / JAUNE / VERT ;
- insertion loss TX/RX ;
- analyse du notch : profondeur, largeur, symetrie, Q estime, faux notch et resonances parasites ;
- memoire de cavites et alerte d'interaction si une cavite validee derive de plus de 2 kHz ;
- mode stabilite avec drift total et drift par minute ;
- resume final `DUPLEXER READY`, `A REVALIDER` ou `NON CONFORME` ;
- auto-center / zoom autour du notch ;
- overlay avant/apres tuning ;
- export rapport JSON, CSV, PNG et PDF texte simple.

En simulation, le champ `Scenario simulation` permet de tester : duplexer parfait, notch trop bas/haut, isolation faible, insertion loss trop elevee, drift thermique, interaction cavites, faux notch et notch trop etroit.

## Software Reference Calibration

L'onglet `Software Reference Calibration` contient deux modes.

### Software Reference Calibration

Mode par defaut et recommande.

Workflow :

- connecter CH0 directement a CH1 avec les cables/adaptateurs de mesure ;
- cliquer `Capture Reference` ;
- le logiciel mesure la perte cable, la reponse adaptateurs et l'offset systeme ;
- la courbe S21 reference est sauvegardee en memoire ;
- les mesures suivantes sont corrigees avec `S21_corrected = S21_measured - S21_reference`.

Fonctions :

- indicateur reference active ;
- sauvegarde/chargement dans `calibrations/latest-reference.json` ;
- recalibration rapide avec `Capture Reference` ;
- avertissement si la plage sweep ou le nombre de points changent ;
- compatibilite simulation et NanoVNA USB direct, sans NanoVNA Saver.

### Native NanoVNA Calibration

Mode experimental. Le logiciel tente de piloter la calibration interne du NanoVNA via USB serie.

- bouton `Tester support natif` ;
- commandes natives tentees seulement si le firmware semble les supporter ;
- en cas d'echec, l'application ne bloque pas et affiche :
  `Calibration native non supportee par ce NanoVNA/firmware. Utiliser Reference logicielle S21.`

La reference logicielle S21 reste toujours disponible.

## Assistant IA local

L'onglet `Assistant IA` analyse localement les sweeps sans API externe :

- diagnostic principal ;
- score qualite global, par cavite et duplexer ;
- tendance sur les 5 derniers sweeps ;
- recommandation courante en langage simple ;
- alertes `INFO`, `CONSEIL`, `ATTENTION`, `CRITIQUE` ;
- historique des conseils ;
- feedback technicien sauvegarde dans `data/tuning_feedback.json`.

Les scenarios simulation incluent aussi : bon tuning progressif, utilisateur mauvais sens, notch profond mais decentre et courbe bruitee.

## Coupling Advisor

L'onglet `Validation RF` inclut une carte `Couplage` :

- etat : faible, equilibre, fort ou suspect ;
- `coupling_balance_score` de 0 a 100 ;
- recommandation actuelle ;
- explication simple du compromis couplage / perte / notch / isolation.

## RF Readiness Status

Le statut final RF est base sur un score pondere intelligent, pas sur une seule valeur :

- `Production Grade` : excellent, pret service permanent ;
- `Field Acceptable` : utilisable, performances acceptables, optimisation recommandee ;
- `Emergency / Temporary` : fonctionnel minimalement, acceptable pour evenement temporaire ou urgence ;
- `Rework Required` : performances insuffisantes, revalidation necessaire.

Le score tient compte de l'isolation, insertion loss, profondeur notch, stabilite, interaction cavites et calibration/reference active.

Le demarrage du tuning exige maintenant :

- confirmation du modele duplexer ;
- checklist CH0/CH1 ;
- charge 50 ohms sur le port inutilise.

L'interface ajoute aussi :

- mode span automatique `Wide`, `Medium`, `Fine` ;
- validation VSWR / return loss ;
- avertissement si la mesure approche le plancher de bruit NanoVNA sous -70 dB ;
- rapport avant/apres dans les exports JSON, CSV et PNG.

## Duplexer Profile Advisor

Avant le tuning, l'application demande de confirmer le profil duplexer selectionne et affiche les seuils actifs. Si aucun profil clair n'est connu, elle avertit que le profil generique peut etre imprecis.

La confirmation affiche une liste des profils disponibles afin de choisir le modele avant de demarrer.

Pendant les mesures, elle compare isolation, insertion loss, largeur notch, nombre de cavites et separation TX/RX au profil choisi. En cas d'incoherence, elle avertit sans bloquer le tuning et suggere un type probable : compact/mobile, pass-notch, Sinclair-like, commercial-grade ou amateur-grade.

## Installation

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Lancement

```powershell
python main.py
```

## Build Windows EXE

Pour creer une version distribuable sans demander Python a l'utilisateur final :

```powershell
pip install -r requirements.txt
pip install -r requirements-build.txt
.\scripts\build_exe.ps1
```

L'application compilee sera creee dans :

```text
dist\NanoVNA Duplexer Assistant\NanoVNADuplexerAssistant.exe
```

Pour creer l'installateur Windows, installer Inno Setup 6 puis lancer :

```powershell
.\scripts\build_setup.ps1
```

Le fichier final sera :

```text
installer-output\NanoVNA-Duplexer-Assistant-Setup.exe
```

L'installateur cree le raccourci du menu Demarrer, propose une icone bureau, et inclut le desinstalleur Windows.

## Tests

Sans dependance de test externe :

```powershell
python -c "import tests.test_rf_validation as t; [getattr(t, name)() for name in dir(t) if name.startswith('test_')]; print('Unit tests OK')"
```

## Notes d'architecture

- `nanovna/device.py` contient l'interface abstraite `VNADevice`.
- `nanovna/simulated.py` génère les sweeps S21 simulés.
- `nanovna/nanovna_device.py` detecte un NanoVNA USB serie et lit les donnees S21.
- `rf/notch_detector.py` détecte le notch le plus profond.
- `rf/duplexer_rules.py` convertit l'écart de fréquence en statut et message utilisateur.

## NanoVNA reel

Branchez le NanoVNA en USB, lancez l'application, puis choisissez `Mode > NanoVNA reel`.
Au demarrage, l'application tente de detecter automatiquement le port serie compatible, lit `info`, lit `frequencies`, puis lit `data 1` pour S21.

Par defaut, l'application **ne reconfigure pas le sweep du NanoVNA** afin de preserver la calibration courante de l'appareil. La frequence cible sert alors au calcul d'ecart et les frequences affichees viennent du NanoVNA.

La case `Configurer sweep NanoVNA` force l'envoi de la commande `sweep start stop points` avec la frequence cible et le span de l'application. Cela peut invalider la calibration du NanoVNA si la calibration courante ne correspond pas exactement a cette plage.
