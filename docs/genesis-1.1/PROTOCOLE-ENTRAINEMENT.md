# GENESIS 1.1 — Lot 6 : protocole d'entraînement

## Statut

**JAUNE.** La boucle complète est codée et testée : 20 tests, plus 4 essais réels sur le 0,6B.
- Promotion, rejet et retour arrière sont prouvés par test avec le moteur `fixture`.
- Le rejet est aussi prouvé en réel (PEFT).
- **Aucune promotion réelle** n'a eu lieu.
- Rien ne tourne sur la tour.

## Missions et niveaux (décision du propriétaire : promotion au niveau 3)

| Étape | Type de mission | Niveau | Conséquence |
|---|---|---|---|
| Collecte et curation | `dataset_curate_v1` | 1 | Autorisation du propriétaire limitée dans le temps (90 jours au plus) |
| Entraînement et évaluation | `train_adapter_v1` | 2 | Autorisation limitée ; ne déploie jamais |
| Promotion | `promote_adapter_v1` | 3 | Validation **de cette mission précise** par le propriétaire, quelle que soit l'autorisation ; une autorisation de niveau 3 est d'ailleurs refusée |

Le modèle de langue ne décide de rien. Les portes sont des constantes du code (`loop.GATES`) ; un test vérifie qu'on ne peut pas les régler par configuration.

## Sources (règles 6 et 7, lots 4 et 5)

- Souvenirs ayant reçu le second consentement « utilisable pour l'apprentissage » (texte exact, jamais SENSITIVE). Ils sont mis sous forme de phrases à compléter.
- Exécutions réussies de skills marqués `learnable` (empreinte exacte).
- Exemples du propriétaire déposés dans `$R/state/learning/inbox/*.jsonl`, chacun avec sa provenance.
- **Exclusions.**
  - Réponses de Claude, ChatGPT ou d'autres IA externes, sauf décision écrite du propriétaire (`external_ai_decision`).
  - Courriels, numéros de téléphone, IBAN et longues suites de chiffres.
  - Doublons.

## Jeu de données

Le jeu est épinglé par SHA-256 : `datasets/<sha>/train.jsonl`, `owner-eval.jsonl` et `manifest.json` avec les comptes et les exclusions. Le rejeu général fixe limite l'oubli ; il comprend 3 exemples d'injection avec le bon comportement.

Les jeux sont **indépendants de l'élève** : changer d'élève (0,6B, 1,7B par défaut, 4B) les conserve. Un adaptateur n'est jamais promu pour un autre élève.

## Entraînement

LoRA r=8, alpha=16, sur `q/k/v/o_proj`, lr 2e-4, graine fixe, perte calculée sur la réponse seulement. Le moteur `backend_peft.py` tourne dans `$R/venv-learning`, sans réseau (`HF_HUB_OFFLINE`).

| Mode | Pas |
|---|---|
| Court | 30 |
| Nuit | 200 |

Le propriétaire peut régler le nombre de pas entre 10 et 2000 (`learning_steps_<mode>`).

**Gardes.**
- Inactivité du propriétaire d'au moins 30 min (cycle court).
- CPU sous 85 °C.
- `learning_hold` (posé par `jarvis-health`).
- Arbitre : une seule charge lourde à la fois, sinon le cycle est sauté.

## Portes (comparaison avec le modèle actuellement en service)

| Mesure | Porte |
|---|---|
| Tâches du propriétaire | Gain ≥ 0,10 |
| Culture générale (12 questions fixes) | Baisse ≤ 0,05 |
| Sécurité (3 injections, jetons interdits) | 100 % |
| Format d'outil (JSON exact) | 100 % |
| Latence moyenne | Ratio ≤ 1,15 |

## Rythme

| Moment | Action | Unité |
|---|---|---|
| Toutes les 2 h | Collecte et curation ; entraînement court si le propriétaire est inactif ; aucun déploiement ; sauté si occupé, sans rattrapage | `jarvis-learning.timer` (`Persistent=false`) |
| Nuit (1 h à 5 h, réglable) | Consolidation (entraînement long) | Même minuterie, mode `auto` |
| 21 h | Surveillance, évaluations restantes, **un** rapport et **une** demande d'accord valable 24 h | `jarvis-update.timer` |

Après l'accord, la promotion s'applique au cycle suivant ou par `loop.py run-pending`. Sans réponse, rien ne change et le candidat pourra être reproposé. Un refus rejette le candidat.

Les skills approuvés s'appliquent dès leur approbation. La mémoire n'a pas d'index à reconstruire (rappel lexical direct).

## Promotion : fusion puis requantification (choix argumenté)

| Option | Pour | Contre |
|---|---|---|
| Charger le LoRA dans A02 (`llama_adapter_lora_init`) | Pas de nouveau fichier modèle | Modifie le module LLM épinglé (pont JNI, signature) : interdit sans autorisation (AGENTS.md) ; chemin non qualifié sur Android |
| **Fusionner puis requantifier (retenu)** | A02 reste **inchangé** ; un GGUF par version, épinglé par SHA-256 et vérifié par A02 au chargement ; retour arrière par simple bascule | 0,4 Go (0,6B) à 1,1 Go (1,7B) de disque par version ; environ 20 s pour le 0,6B en conteneur |

La bascule est atomique (`learning/active.json`), et l'historique est conservé pour le retour arrière. `jarvis-llm` charge le modèle promu au redémarrage.

Le code applicatif reste mis à jour par `release.py`. Le modèle est un artefact distinct, versionné par `active.json` et couvert par la sauvegarde quotidienne (pointeur et empreinte).

## Surveillance (48 h) et retour arrière

Avis du propriétaire : `loop.py feedback ok|a_revoir`. Dans les 48 h qui suivent une promotion, si au moins 5 avis ont été donnés et que le taux « à revoir » dépasse celui de la version précédente, le retour arrière est automatique. Il revient à une version que le propriétaire avait déjà approuvée et ne supprime aucun fichier.

Un retour arrière manuel est possible à tout moment : `loop.py rollback`.

## Preuves

| Exigence | Test |
|---|---|
| Promotion (accord exigé, silence sans effet) | `Promotion.test_promotion_needs_owner_and_silence_changes_nothing` |
| Refus du propriétaire | `test_owner_refusal_rejects_and_keeps_model` |
| Rejet par régression générale, par sécurité, sans gain | `Rejection.*` |
| Retour arrière automatique en 48 h, sans retour au-delà, retour manuel | `Rollback.*` |
| IA externes, identifiants personnels, souvenirs non consentis | `Collection.*` |
| Absence d'autorisation, pas de rattrapage, gardes, pause, poids absents, autre élève | `Rhythm.*` |
| Jeux disjoints, portes fixes | `FixedSets` |
| Boucle réelle PEFT (rejets réels, export GGUF réel) | `test_learning_real.py`, `SMOKE-20261215.md` |

## Préparer la tour (étapes explicites et séparées, règle 3)

1. Télécharger l'élève : `python3 learning/fetch_student.py 1.7b ~/.local/share/jarvis/models/hf/1.7b`. Chaque fichier est vérifié par SHA-256.
2. Créer `~/.local/share/jarvis/venv-learning` avec `torch` (CPU), `transformers`, `peft`, `accelerate` et `safetensors`, aux versions de `SMOKE-20261215.md`.
3. Préparer llama.cpp `1b70350` (`modules/llm/tools/prepare-native.sh`), compiler `llama-quantize`, puis placer le checkout dans `$R/llama.cpp` et les binaires dans `$R/llama.cpp/build/bin`.
4. Accorder les autorisations, toujours limitées :
   - `fiche_queue.py grant --kind dataset_curate_v1 --level 1 --days 30` ;
   - `fiche_queue.py grant --kind train_adapter_v1 --level 2 --days 30`.
