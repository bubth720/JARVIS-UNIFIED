# FINAL-03A — Les 5 liens historiques bloquants (documentation, aucune source modifiée)

Ces 5 liens sont la **seule** cause du NO-GO du contexte B, prouvée par le test de parité de `tooling/legacy_context`.

- Ils sont présents à l'identique dans les dépôts d'origine, aux SHA épinglés par `tooling/monorepo/sources.lock.json`.
- **Aucune source épinglée n'a été modifiée.**
- Les correctifs ci-dessous sont des **propositions** ; leur application dépend de ton autorisation.

| # | Fichier importé (UNIFIED) | Ligne | Lien | Dépôt d'origine @ SHA épinglé | Cible | Constat |
|---|---|---|---|---|---|---|
| 1 | `modules/core/docs/fusion-01/reference/UNIFIED-REPORT.md` | 96 | `audits → README.md` | CORE `bubth720/JAVIS-Local-v2` @ `5da98383ed12cb5a54e896fbe57560bacc432fb5` | `docs/fusion-01/reference/README.md` | absente ; aucun `README.md` dans `docs/fusion-01/` |
| 2 | idem | 111 | `PR_DRAFT.md → PR_DRAFT.md` | idem | `docs/fusion-01/reference/PR_DRAFT.md` | absente partout dans `docs/fusion-01/` |
| 3 | `modules/llm/docs/mission-003d/reference-contract-only/COMPATIBILITE-CORE-004B.md` | 3 | `SOURCES.json → SOURCES.json` | LLM `bubth720/JARVIS-LLM` @ `2e011776d9e0f675bcae49b739f12a3a6dbf4de4` | `…/reference-contract-only/SOURCES.json` | absente ; `docs/mission-003d/SOURCES.json` existe un niveau plus haut |
| 4 | `modules/llm/docs/mission-003d/reference-contract-only/CONTRAT-P2.md` | 3 | `D4-02 épinglé → SOURCES.json` | idem | idem | idem |
| 5 | `modules/llm/docs/mission-003d/reference-contract-only/RAPPORT.md` | 15 | `sources UNIFIED lues → SOURCES.json` | idem | idem | idem |

**Origine probable.** Les documents ont été copiés en amont dans un sous-dossier (`reference/` et `reference-contract-only/`) sans que leurs liens relatifs soient adaptés. Ces copies existaient avant l'import M1. Le filtre d'import n'y est pour rien : la classification les donne `UPSTREAM_BROKEN`, et non `IMPORT_REGRESSION`.

## Correctifs proposés (NON appliqués)

1. **LLM (n° 3 à 5)** : remplacer la destination `SOURCES.json` par `../SOURCES.json` dans les 3 fichiers du dossier `reference-contract-only/`.
   - C'est un changement purement documentaire, et la cible existe.
   - Il est à faire sur une branche du dépôt JARVIS-LLM issue de `2e01177`, et non de la tête de branche, pour ne pas embarquer de code non qualifié.
   - Il faut aussi vérifier que `../SOURCES.json` décrit bien les sources visées (D4-02 / CORE 004B). Si ce n'est pas le cas, retirer le lien et garder le texte.
2. **CORE (n° 1 et 2)** : CORE est **en lecture seule** pour l'agent. Le propriétaire doit choisir l'une des options :
   - (a) pointer « audits » vers `../REPORT.md`, et retirer la mention de `PR_DRAFT.md` ou la rendre non cliquable ;
   - (b) ajouter les fichiers manquants, s'ils existent ailleurs.
3. **Ré-épinglage**, une fois les correctifs fusionnés en amont :
   - nouveaux SHA dans `tooling/monorepo/sources.lock.json` ;
   - re-staging par `tooling/monorepo/stage_local_sources.py` ;
   - nouveau commit d'import et `IMPORT-MANIFEST.json` régénéré (`import_manifest.py --write`) ;
   - les garde-fous (manifeste, verrous V1/V3, campagne API 29/35) doivent repasser.

   Après ces étapes, les trois workflows d'origine passent au vert **sans aucune modification de test**. La classification passe à GO : il ne reste que 3 constats EXCLUDED_BY_DESIGN, que le validateur d'origine continuera de signaler. Une décision sur ce point restera donc nécessaire, car `validate_unified.py` n'accepte pas d'exclusion.

**Point d'attention honnête.** Même avec les 5 correctifs, `validate_unified.py` exécuté tel quel sur le candidat restera rouge à cause des 3 liens EXCLUDED_BY_DESIGN, dont la cible a été retirée volontairement : APK et livraisons VOICE, workflow INTERFACE. Pour obtenir un vert complet, il faut l'une des options suivantes :
- réintroduire ces ressources : refusé, car il s'agit d'archives et d'APK historiques ;
- adapter les liens en amont : VOICE et INTERFACE, puis ré-épinglage ;
- décider explicitement que le contexte B s'appuie sur la classification signée par `legacy_context` plutôt que sur le validateur brut.

Ces décisions te reviennent.
