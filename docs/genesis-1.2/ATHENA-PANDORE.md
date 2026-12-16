# Athena = ancien nom de Pandore

16 décembre 2026 · GENESIS 1.2, lot P, règle 2

**Athena (ou Athéna, ATHENA) est l'ancien nom de Pandore.** Le propriétaire l'a renommée le 15 décembre 2026. Les deux noms désignent la même amie conseillère, avec la même voix et la même mémoire consentie.

## Ce qui garde l'ancien nom

L'histoire n'est pas réécrite. Les rapports, preuves, audits, CSV, journaux de capture et instantanés antérieurs au 15 décembre 2026 gardent « Athena ». C'est le cas notamment de :

- `audit/final-01/` ;
- `README.md` ;
- les rapports GENESIS 1.0 et 1.1 ;
- les clés JSON de `conv01` ;
- les noms de branches `feat/ava-03-athena-premium`.

## Ce qui porte le nouveau nom

Le code vivant, l'interface, la consigne, le style vocal et les noms de fichiers exportés portent « Pandore ». La correspondance entre les anciens et les nouveaux identifiants :

| Ancien | Nouveau | Lecture de l'ancien |
| --- | --- | --- |
| `PersonaPreset.ATHENA` (CORE, INTERFACE) | `PersonaPreset.PANDORE` | `PersonaPreset.fromStored("ATHENA")` → PANDORE ; profil migré par une nouvelle révision, l'ancienne reste comme sauvegarde |
| Nom affiché « Athéna » | « Pandore » | `LEGACY_PANDORE_NAMES` ; migration `PandoreMigration` |
| Style vocal `athena-v1` (VOICE) | `pandore-v1` | `ExpressionStyleProfile.fromId("athena-v1")` → `pandore()` ; `athena()` déprécié |
| `AthenaAvatar`, `AthenaResources`, `AthenaGalleryScreen` | `PandoreAvatar`, `PandoreResources`, `PandoreGalleryScreen` | — |
| Archive privée `athena-private/athena-review.zip` | `pandore-private/pandore-review.zip` | Repli de lecture sur l'ancienne archive |
| Pack actif `athena/active-v2.zip` | `pandore/active-v2.zip` | Copié vers le nouveau nom, l'ancien fichier est conservé |
| `ATHENA-rendu`, `ATHENA-compteurs` (studios VOICE) | `PANDORE-rendu`, `PANDORE-compteurs` | — |
| `make_athena_pack.py`, `check_athena_pack.py`, `check_athena_distribution.py` | `*_pandore_*` | Les anciens scripts restent, comme simples renvois |
| Préférence `profile=ATHENA` (labs v3) | `PANDORE` | `PersonaStore` migre ; l'ancienne valeur reste dans `profile_legacy` |
| Réglages de la tour `$R/state/athena/profile.json` | `$R/state/pandore/profile.json` | `pandore.py migrate` copie d'abord l'ancien fichier en `profile.json.athena.bak`, puis écrit le nouveau |

Le détail ligne par ligne se trouve dans `INVENTAIRE-ATHENA.csv`.
