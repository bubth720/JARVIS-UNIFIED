# Lot S — Nouveaux skills

16 décembre 2026 · branche `genesis/1.2-pandore` · plateforme : conteneur cloud Linux x86_64 · fichiers de démonstration fictifs

**Statut : JAUNE.** Les neuf skills sont écrits, scellés et testés : 14 tests, dont 3 sur le vrai pilote SERVICES. Deux ont tourné sur de vrais fichiers de démonstration. Tous restent **en brouillon inactif** jusqu'à l'approbation du propriétaire. Deux points restent ouverts, sans faute dans le code :

- `dictee-compte-rendu` et `restauration-video` n'ont jamais tourné avec leurs vrais outils externes, Whisper et `studio-ia` ;
- le contrat de la CLI `studio-ia` est à confirmer.

## 1. Les neuf skills

Chaque skill a le format de GENESIS 1.1 (`SKILL.md` + `skill.json` scellé par `sk.seal`) et se trouve dans `tooling/linux_preview/skills/examples/<nom>/1.0.0/`. Un skill en brouillon ne s'exécute jamais. Une fois approuvé, il passe par `missions.add_mission()`, qui applique la grille de permissions. Son niveau est celui de son outil le plus élevé, et le registre d'outils est fermé.

| Skill | Niveau | Étapes (outils) | Empreinte (début) |
| --- | --- | --- | --- |
| `briefing-matin` | 0 | `status.digest` → `outbox.write` | `3f72bf1ac36a` |
| `dictee-compte-rendu` | 1 | `audio.transcribe` → `summary.extractive` → `outbox.write` | `918905480758` |
| `compare-devis` | 0 | `quote.compare` → `outbox.write` | `e85724675613` |
| `resume-contrat` | 0 | `document.read` → `contract.clauses` → `outbox.write` | `e957ef3fb708` |
| `suivi-budget` | 1 | `table.analyze` → `budget.check` → `outbox.write` | `55dbc25a7552` |
| `rappels-echeances` | 1 | `deadlines.scan` → `reminders.add` → `outbox.write` | `fd92c4a60c7e` |
| `classement-papiers` | 2 | `files.plan` → `files.move` → `outbox.write` | `ba2b967fce0e` |
| `bilan-semaine` | 0 | `learning.report` → `outbox.write` | `51206689ae52` |
| `restauration-video` | 2 | `studio.restore` → `outbox.write` | `a711dbfe0fc4` |

Le niveau 1 est celui d'une écriture locale d'état ou d'un traitement d'une donnée personnelle : la note de rappels, la transcription d'une voix. Le niveau 2 est une action déléguée et réversible. **Les niveaux sont à décider par le propriétaire.**

## 2. Nouveaux outils, dans le registre fermé de `skills.py`

| Outil | Ce qu'il fait | Garde-fous |
| --- | --- | --- |
| `status.digest` | Santé (`health.check`), missions du jour, rappels dus | Lecture seule |
| `quote.compare` | 2 à 5 devis PDF, comparés deux à deux avec le premier par le pilote SERVICES | Dossiers autorisés uniquement |
| `contract.clauses` | Durée, préavis, reconduction, montants, résiliation, pénalités | Extraits du texte, sans interprétation juridique |
| `table.analyze` | Statistiques et sommes par groupe d'un CSV (pilote SERVICES) | — |
| `budget.check` | Compare les sommes aux limites et signale les dépassements | — |
| `deadlines.scan` | Dates d'échéance, garanties, abonnements et impôts dans les documents | — |
| `reminders.add` | Ajoute des rappels à `$R/state/reminders.jsonl` | Niveau 1 |
| `files.plan` | Plan de classement par type et par année, sans rien déplacer | — |
| `files.move` | Renomme sur le même disque. Ne supprime jamais, n'écrase jamais, et écrit un journal d'annulation `$R/state/undo/<skill>/<horodatage>.json` | `undo_moves()` remet tout en place |
| `learning.report` | Rapports de la boucle d'apprentissage de la semaine | Lecture seule |
| `audio.transcribe` | whisper.cpp local, réglé pour la vitesse | Réglages du propriétaire `whisper_cli`, `whisper_model`, `whisper_model_sha256` ; empreinte vérifiée |
| `studio.restore` | Restauration STUDIO PERSONA par processus et fichier `jarvis.studio-job/1` | Réglage `studio_ia_cli` ; préréglages tirés d'une table fermée ; source jamais modifiée (empreinte avant et après) ; sortie sous un nouveau nom, jamais d'écrasement |

## 3. Exécutions réelles sur des fichiers de démonstration

Preuves : `preuves/skills-demo/`. Fichiers fictifs, créés pour la démonstration, dans le conteneur et pas sur la tour.

- **`compare-devis`** : 3 devis PDF fictifs, passés au vrai pilote SERVICES (PDFBox 2.0.33 et Gson 2.11.0, empreintes vérifiées). Le moins cher est `plombier-martin`, à 2 315,40 €. Durée : 1,21 s, état `done`.
- **`classement-papiers`** : 5 papiers fictifs classés dans `banque/`, `devis/`, `divers/`, `factures/` et `salaires/` par année. L'annulation a ensuite remis les 5 fichiers dans le dossier d'arrivée (`restored: 5`, `not_restored: []`).

## 4. Tests

| Suite | Résultat |
| --- | --- |
| `skills/test_genesis_skills.py`, qui couvre : chaque skill scellé et inactif en brouillon, les niveaux, les refus (dossier non autorisé, Whisper non configuré ou de mauvaise empreinte, `studio-ia` absent, écrasement), l'annulation, les rappels, et 3 tests `RealPilot` avec le pilote SERVICES | **14 OK** |
| `skills/test_skills.py` (GENESIS 1.1, non modifié) | OK, 1 ignoré (Kiwix réel, sur demande) |
| `pandore/test_pandore.py::test_intents_match_the_real_skill_inputs` | OK |
| Pilote SERVICES : devis, tableaux, PDF, documents | 20 OK |

## 5. Restes

- **`dictee-compte-rendu` :** Whisper n'est pas installé dans le conteneur. Seuls les refus sont testés : non configuré, mauvaise empreinte, mauvais chemin. Il faut l'exécuter sur la tour avec un modèle Whisper épinglé.
- **`restauration-video` :** le contrat de la CLI `studio-ia` (`--job FICHIER`, schéma `jarvis.studio-job/1`) est **supposé**. Il doit être confirmé avec STUDIO PERSONA : **ORANGE**.
- **Accès :** les dossiers d'entrée et de destination doivent être déclarés comme dossiers autorisés par le propriétaire, ce qui est le mécanisme existant.
