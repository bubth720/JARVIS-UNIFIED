# FINAL-03A — CI historique à deux contextes (issue #38)

- **Branche** : `fix/final-03a-two-context-ci-20261129`.
- **Base** : PR #36 @ `4e6620e`.
- **PR** : #39 (brouillon).
- **Aucun fichier `modules/**`, test, seuil ou verrou n'a été modifié.**

## Cause exacte des trois échecs

`Validate UNIFIED coordination`, `UNI-08 U00` et `FUSION-02` échouent tous sur **un seul contrôle** : `scripts/validate_unified.py`.

- Ce validateur parcourt tous les fichiers du dépôt, y compris les sources importées sous `modules/**`. Il s'arrête au premier lien local cassé.
- `tooling.integration.ci` (U00 et FUSION-02) donne **167/167 tests** et **11 contrôles sur 12** au vert. Seul `unified_validator` est rouge.
- L'outil `tooling/legacy_context` rejoue en lecture seule les **mêmes contrôles** sur l'arbre commité, sans s'arrêter au premier échec. Il trouve **exactement 8 constats**, tous des liens sous `modules/**` :
  - 0 identifiant secret ;
  - 0 JSON invalide ;
  - 0 bloc de code Markdown non fermé.
- Un test de parité le prouve : supprimer ces 8 fichiers **dans une copie temporaire** suffit pour que `validate_unified.py` passe.

| Classe | Constat | Cible résolue dans le dépôt amont au SHA épinglé |
|---|---|---|
| EXCLUDED_BY_DESIGN | `modules/voice/docs/mission005g/RESULTATS.md` | `deliveries/mission005g/005g-experimental-apk.zip` : présente, retirée par le filtre d'import (`deliveries/`) |
| EXCLUDED_BY_DESIGN | `modules/voice/docs/mission005j/RESULTATS.md` | `deliveries/mission005j/delivery.json` : présente, retirée (`deliveries/`) |
| EXCLUDED_BY_DESIGN | `modules/interface/labs/v3/RELEASE-S04.md` | `.github/workflows/v3-cockpit.yml` : présente, retirée (`.github`) |
| **UPSTREAM_BROKEN** | `modules/core/docs/fusion-01/reference/UNIFIED-REPORT.md` → `README.md` | absente de CORE `5da9838` |
| **UPSTREAM_BROKEN** | idem → `PR_DRAFT.md` | absente de CORE `5da9838` |
| **UPSTREAM_BROKEN** | `modules/llm/docs/mission-003d/reference-contract-only/{COMPATIBILITE-CORE-004B,CONTRAT-P2,RAPPORT}.md` → `SOURCES.json` | absente de LLM `2e01177` sous ce chemin. Le fichier existe un niveau plus haut, `docs/mission-003d/SOURCES.json` : les documents ont été copiés sans que leurs liens soient corrigés. |

## Correctif (orchestration uniquement)

- **Les jobs d'origine sont inchangés**, octet pour octet. Ils tournent toujours sur le candidat et restent rouges : c'est le NO-GO honnête.
- **Contexte A (`*-reference` / `historical-reference`)** :
  - les mêmes commandes tournent sans modification sur `301224d` = parent du commit d'import M1 `a40db85`. Le workflow vérifie que c'est bien ce commit ;
  - l'arbre de référence contient toutes ses ressources d'origine.
- **Contexte B (`legacy-context`)** :
  - les 7 sources amont sont récupérées aux SHA de `sources.lock.json`, et ces SHA sont vérifiés ;
  - les 10 tests de l'outil tournent (parité, classification, garde) ;
  - la **garde d'historique** exige que tout fichier de la référence hors `modules/` soit identique dans le candidat. Seules exceptions : `.gitignore` en ajout pur, et les 4 workflows nommés ;
  - chaque constat de `validate_unified.py` est classé ; le verdict est GO seulement si tous les constats sont EXCLUDED_BY_DESIGN.
- U00 et FUSION-02 affichent maintenant le résultat de chaque contrôle de `tooling.integration.ci`.

## Résultats — commit `d8cf774`

| Workflow | Run | Contexte A | Candidat (jobs d'origine) | legacy-context |
|---|---|---|---|---|
| Validate UNIFIED coordination | [46314720106](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46314720106) | ✅ `offline-reference` (9/9 étapes) et `backup-regression-reference` | ❌ `offline` : le validateur échoue, les 8 étapes suivantes ne tournent pas (NOT_RUN ; couvertes par U00 et FUSION-02) ; ✅ `backup-regression` | tests ✅, garde ✅, classification **NO-GO** (3 EXCLUDED, 5 UPSTREAM_BROKEN) |
| UNI-08 U00 | [46314720096](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46314720096) | ✅ | ❌ : `tooling.integration.ci` 167/167 tests, 11/12 contrôles (seul `unified_validator` en échec) | **NO-GO** (identique) |
| FUSION-02 | [46314720135](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46314720135) | ✅ | ❌ (identique) | **NO-GO** (identique) |
| UNI-08 U01 / U02 | 46314720155 / 46314720122 | — | ✅ | — |

## Verdict

**Contexte A : GO. Contexte B : NO-GO explicite et traçable**, conformément à #38 : il n'y a pas d'équivalence justifiable pour les 5 liens cassés en amont.

Prochaine action (décision du propriétaire) :

1. Corriger les liens dans les dépôts d'origine. CORE est en lecture seule pour l'agent ; LLM pourrait être corrigé sur une branche de développement.
   - LLM : `reference-contract-only/*.md` → `../SOURCES.json`.
   - CORE : retirer ou corriger `README.md` et `PR_DRAFT.md`.
2. Ré-épingler l'import M1 sur les nouveaux SHA, ce qui produit un nouveau commit d'import et un nouveau manifeste.
3. Relancer. Les trois workflows d'origine passeraient alors au vert, sans modification de test.
