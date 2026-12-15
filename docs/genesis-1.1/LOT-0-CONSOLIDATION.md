# Lot 0 — Consolidation des dépôts et de la pile de branches

14 décembre 2026 · branche `genesis/1.1-mise-en-service` · plateforme : conteneur Linux x86_64, Python 3.13.18

## 1. Intégrations réalisées sur `genesis/1.1-mise-en-service`

| Source | Tête | Mode | Conflits et résolution |
|---|---|---|---|
| `pilot/genesis-linux-pdf-services` | `71dfc4b` | fusion `--no-ff` | aucun |
| `main` (#57, #59) | `3c29d65` | fusion `--no-ff` | 5 fichiers *add/add* (détail ci-dessous) |
| `integration/kiwix-offline` | `2dd4d0d` | fusion | arbre **identique** à `a6d210a`, déjà dans `main` : aucun contenu nouveau |
| `integration/kiwix-tower-preflight` | `2a686dd` | fusion `-s ours` | arbre **identique** à `3c29d65` (`main`) : aucun contenu nouveau |
| `feat/final-04a-local-diagnostic-consent-20261130` (#43) | `d8ffb2a` | fusion | aucun ; ajoute le rapport FINAL-04A, absent de la pile |
| `feat/final-03b-android-candidate-20261129` (#41) | `49e525d` | fusion | aucun ; ajoute l'étude des profils 1,7B et 2 lignes de workflow d'étude |
| `origin/genesis/1.1-mise-en-service` | `33b91ba` | fusion | aucun ; mise à jour de la mission (rythme d'apprentissage) |

Contrôle : `git rev-list --count HEAD..origin/<branche>` vaut 0 pour les six sources.

### Conflits *add/add* avec `main`

Les deux côtés avaient créé les mêmes fichiers de recherche Wikipédia : la version autonome de #57 et la version pilote de `a45a665`/`71dfc4b`.

- **`knowledge_ask.py`** : je garde la version pilote, qui est un sur-ensemble (sélection facultative d'un passage par le modèle, qui choisit sans jamais écrire). Je reprends de `main` la formulation « Extrait trouvé : » pour la sortie texte.
- **`test_knowledge_ask.py`** et **`test_kiwix_search.py`** : je garde les tests du pilote, et chaque appel passe désormais par **les deux lanceurs**, `jarvis-linux` et `jarvis-knowledge` (`main`). Le test exige des sorties identiques. Rien n'est retiré : la couverture de `main` est conservée et renforcée.
- **`KIWIX.md`** : version pilote, plus une section sur le lanceur autonome `jarvis-knowledge`.
- **`README.md`** : version pilote, plus le lien de `main`.

## 2. Suites de tests : avant et après la consolidation

Même commande sur la base d'origine (`2acdc35`) et sur la branche consolidée, chacune exportée par `git archive`. Les suites Linux tournent depuis leur dossier, les autres depuis la racine.

| Suite | Base `2acdc35` | Consolidée |
|---|---|---|
| `validate_unified.py` | OK (5 contrats, 9 dépôts) | OK (5 contrats, 9 dépôts) |
| `tests/`, `registry/tests/` | 64 réussis | 64 réussis |
| `backup_prototype/tests` (cryptography 50.0.1) | 30 réussis | 30 réussis |
| Suites Linux GENESIS 1.0 (42 tests) | 42/42 | 42/42 |
| Nouvelles suites Linux reprises (`knowledge_ask`, `tower_check`, `module_profiles`) | — | 13 réussis |
| Suites PDF, devis et tableaux SERVICES (`test_pdf_find`, `test_quote_compare`, `test_table_analyze`, `test_document_pilot`) | — | **20 sautés** : la compilation pilote SERVICES est requise (`JARVIS_PDF_TEST_BUILD_DIR`) ; **non exécutés** |
| Autres suites `tooling/*` (arch01, campaign, final01, gpu_forge, integration, legacy_context, monorepo, nexus, reuse, v1) | identiques | identiques |
| `tooling/research_b0` (lanceur `offline_runner`) | — | 62/63 : 1 erreur |
| `tooling/monorepo/tests/test_import_manifest.py` | 1 échec dans l'export | **2/2** dans le dépôt réel |

Lecture des écarts :

- **`research_b0`** : le test de préservation signale que `.github/workflows/fusion-02.yml` a changé. C'est l'effet connu et antérieur des commits FINAL-03A et FINAL-04B (`d8cf774`, `e0c9912`), pas de ce lot. Je ne l'ai pas modifié.
- **`test_import_manifest`** : il a besoin de l'historique Git complet, que l'export n'a pas.
- **`validate_unified.py` dans le dépôt de travail** : il échoue si `modules/llm/.deps/llama.cpp` (non suivi, produit par la compilation native) est présent, car ce dossier contient des JSON avec commentaires. **Toujours valider sur un export propre**, comme ici.

## 3. État des branches (`docs/genesis-1.1/BRANCH-STATUS.csv`)

Fichier régénéré par `tooling/consolidation/branch_status.py`, en lecture seule. Méthode :

- **UNIFIED** : graphe Git local, contre la branche consolidée et `main`.
- **Autres dépôts** : comparaison GitHub entre chaque branche et le SHA importé dans `modules/`.

| Dépôt | Intégrées | À reprendre | Obsolètes (proposition) | Inconnues |
|---|---|---|---|---|
| JARVIS-UNIFIED | 66 | 5 | 7 | 0 |
| JARVIS-INTERFACE | 28 | 12 | 6 | 0 |
| JARVIS-LLM | 33 | 4 | 3 | 0 |
| JARVIS-VOICE | 20 | 5 | 4 | 0 |
| JARVIS-NEXUS | 10 | 3 | 11 | 0 |
| JARVIS-SERVICES | 8 | 1 | 10 | 0 |
| JARVIS-VOLUTION- | 7 | 2 | 2 | 0 |
| JARVIS-INTERFACE- | 0 | 0 | 1 | 0 |
| JAVIS-Local-v2 (CORE) | — | — | — | **40** (hors périmètre GitHub de cette session) |

Règles de classement :

- **Obsolète** : commits non intégrés, sans PR ouverte et sans activité depuis 30 jours. **Ce n'est qu'une proposition** : aucune branche n'a été supprimée.
- **Inconnue** : jamais comptée comme intégrée.

## 4. Contenu des autres dépôts dans `modules/`

| Dépôt | Branche par défaut | SHA importé | Commits de la branche par défaut hors import | Verdict |
|---|---|---|---|---|
| JARVIS-INTERFACE | `development/mission-002` | `e6489bf` → `modules/interface` | 0 | présent |
| JARVIS-LLM | `main` | `2e01177` → `modules/llm` | 0 | présent |
| JARVIS-VOICE | `feat/pocket-tts-cpu-prototype` | `92d0745` → `modules/voice` | **2** (prototype Python Pocket TTS, 20 fichiers, PR VOICE #2) | **écart** |
| JARVIS-NEXUS | `main` | `06ccf98` → `modules/nexus` | 0 | présent |
| JARVIS-SERVICES | `main` | `d16dd84` → `modules/services` | 0 | présent |
| JARVIS-VOLUTION- | `main` | `009961a` → `modules/evolution` | 0 | présent |
| JARVIS-INTERFACE- | `main` | aucun | 1 fichier au total | rien à importer |
| JAVIS-Local-v2 (CORE) | ? | `5da9838` → `modules/core` | **non vérifié** (hors périmètre) | à vérifier par le propriétaire ou par une session qui a accès |

Écarts hors branches par défaut, travaux à reprendre avec PR ouverte :

- **INTERFACE** : #9, #15, #17, #19, #22, #23, #26.
- **LLM** : #18, #19.
- **NEXUS** : #15, #16.
- **SERVICES** : #12.
- **VOICE** : #2, #19, #28, #29.
- **VOLUTION-** : #4, #6.

Les PR **INTERFACE #26, LLM #19 et VOICE #29** portent les correctifs des liens amont (voir §5). Le détail branche par branche est dans le CSV.

## 5. Plan de fusion de la pile (#39 à #55), préparé sans être exécuté

La pile est linéaire :

`fix/next01-pr35-history-checkout-20261129` ← #40 ← #43 ← #46 (qui inclut #45) ← #47 ← #49 ← #51 ← #52 ← #54 ← #55 ← `genesis/1.1-mise-en-service`.

#39 et #41 sont des branches sœurs. #39 est déjà contenu dans la pile, et #41 l'est maintenant (§1).

**Les 5 liens amont en échec** (contrôles « Validate / U00 / FUSION-02 ») :

| Fichier dans `modules/` | Correctif amont | Intégration dans UNIFIED |
|---|---|---|
| CORE `docs/fusion-01/reference/UNIFIED-REPORT.md` (lignes 96 et 111) | CORE #28 | superposition vérifiée de #45 |
| LLM `reference-contract-only/COMPATIBILITE-CORE-004B.md:3`, `CONTRAT-P2.md:3`, `RAPPORT.md:15` (→ `SOURCES.json`) | LLM #19 | superposition vérifiée de #45 |

À cela s'ajoutent les 3 liens exclus par conception : VOICE ×2 (VOICE #29) et INTERFACE `v3-cockpit.yml` (INTERFACE #26).

La CI observée le 14 décembre 2026 est verte sur #45 (contexte historique, validation indépendante, sauvegarde), et sur #46 et #47 (y compris Android API 29 et 35).

**Ordre proposé, à valider par le propriétaire :**

1. Fusionner dans leurs dépôts les 4 correctifs amont (CORE #28, LLM #19, VOICE #29, INTERFACE #26), puis remplacer la superposition de #45 par une mise à jour des SHA de `sources.lock.json`.
2. Fusionner la pile de bas en haut dans `fix/next01-pr35-history-checkout-20261129`, puis cette branche dans `main`. Chaque étape suppose une CI verte sur la tête.
3. Rejouer `validate_unified.py`, `tests/`, `registry/tests/`, les suites Linux et NEXT-01 Android sur `main`.

**Risque** : `main` contient déjà #57 et #59 sous forme écrasée (squash). Les fichiers Wikipédia de la pile entreront en conflit comme ici, et se résolvent de la même façon (§1).

## 6. Proposition d'archivage des 7 autres dépôts (décision du propriétaire)

| Dépôt | Proposition | Condition préalable |
|---|---|---|
| JARVIS-LLM, JARVIS-NEXUS, JARVIS-SERVICES, JARVIS-VOLUTION- | archiver en lecture seule | trancher leurs PR ouvertes (§4) : reprendre dans UNIFIED ou fermer |
| JARVIS-INTERFACE | archiver après fusion d'INTERFACE #26 | 12 branches à reprendre, dont des diagnostics S04 |
| JARVIS-VOICE | archiver après import du prototype Pocket TTS ou décision de l'abandonner | écart de 2 commits sur la branche par défaut |
| JARVIS-INTERFACE- | archiver | dépôt quasi vide (1 fichier) |
| JAVIS-Local-v2 (CORE) | ne pas archiver tant que ce n'est pas vérifié | hors du périmètre de cette session |

**Aucun archivage, aucune suppression de branche et aucune fusion dans `main` n'a été fait.**
