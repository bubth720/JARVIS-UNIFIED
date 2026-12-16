# Lot P — Pandore : renommage d'Athena et personnalité

16 décembre 2026 · branche `genesis/1.2-pandore` · plateforme de test : conteneur cloud Linux x86_64 (4 vCPU), **pas la tour ni un téléphone**

**Statut : JAUNE.** Le renommage est fait dans le code vivant de JARVIS-UNIFIED, avec compatibilité et tests unitaires verts. La personnalité est écrite et sert de porte dans la boucle d'apprentissage. Trois choses manquent encore :

- la validation de `PANDORE.md` par le propriétaire ;
- un essai sur un appareil réel ;
- le renommage dans les dépôts sources (JARVIS-INTERFACE, JARVIS-LLM), qui n'ont pas été touchés.

## 1. Inventaire

L'inventaire est produit par l'outil `tooling/consolidation/athena_inventory.py` (git grep, classement par règles écrites). Le résultat est dans `INVENTAIRE-ATHENA.csv`, une ligne par mention, avec le dépôt, le commit, le fichier, la ligne, la classe et l'action. L'outil renvoie le code 1 si une seule ligne de JARVIS-UNIFIED reste « vivant ».

| Dépôt | historique | compat | genesis-1.2 | test-mesure | vivant |
| --- | --- | --- | --- | --- | --- |
| JARVIS-UNIFIED (après renommage) | 349 | 58 | 63 | 16 | **0** |
| JARVIS-INTERFACE (dépôt source, lu, non modifié) | 173 | 3 | – | 29 | 129 |
| JARVIS-LLM (dépôt source, lu, non modifié) | 6 | – | – | – | 8 |
| JARVIS-VOICE (dépôt source, lu) | – | – | – | – | 0 (aucune mention) |

Les classes :

- **historique :** rapports, preuves, audits, CSV, clés `conv01`, noms de branches. Ces lignes sont conservées (règle 2).
- **compat :** lecture des anciens noms, migrations, renvois. Elles sont voulues.
- **genesis-1.2 :** documents de cette mission qui citent l'ancien nom pour l'expliquer.
- **test-mesure :** tests qui vérifient la migration ou l'absence de l'ancien nom.

Les dépôts sources ne sont pas modifiés, car la mission travaille dans JARVIS-UNIFIED. Leur renommage reste à faire, via le même outil (`--repo NOM=CHEMIN`). Le dépôt source de CORE n'est pas extrait dans cet environnement : son contenu vivant est inventorié à travers `modules/core`. L'inventaire exclut son propre fichier CSV.

## 2. Renommage avec compatibilité

La correspondance complète est dans `ATHENA-PANDORE.md`. Principe : tout ancien identifiant se lit encore. La migration écrit le nouveau nom et garde l'ancien comme sauvegarde, sans jamais l'effacer.

| Module | Changement | Tests |
| --- | --- | --- |
| CORE | `PersonaPreset.PANDORE`, `fromStored("ATHENA")`, `PandoreMigration`, `ProfileRepository.migrateLegacyNames()` (nouvelle révision ; la précédente sert de sauvegarde) | `:app:testDebugUnitTest --tests '*Identity*' --tests '*TextLab*'` : **141 tests, 0 échec** (dont `legacyAthenaProfileLoadsThenMigratesWithHistoryAsBackup`) |
| INTERFACE | Paquet `avatar/pandore`, ressources et archives privées renommées avec repli, `WorkspaceCodec` lit l'ancien préréglage, chaînes d'interface | `:app:testDebugUnitTest` (Identity et Workspace) : **45 tests, 0 échec** ; `compileDebugAndroidTestKotlin` OK ; outils avatar : 9 OK |
| labs v3 | `PersonaSettings.PANDORE`, migration des préférences, mots-clés des deux noms | tests des captures : 9 OK (6 erreurs anciennes, identiques avant le changement) |
| VOICE | `PandoreEmotion`, style `pandore-v1`, `fromId("athena-v1")`, pauses par émotion (`pandoreFor`) | `:expressionRuntime:test` et `:voiceSdk:test` : **50 tests, 0 échec** |
| Tour (Python) | `pandore.py` : `load_profile` migre `$R/state/athena/` avec la sauvegarde `.athena.bak` | `test_pandore` : **16 OK** |

Les tests instrumentés Android (émulateur ou appareil) n'ont **pas été exécutés**. Les studios `voice04Studio` et `voiceFinalStudio` ont 4 erreurs de compilation anciennes, vérifiées identiques avant ce lot avec `git stash`.

## 3. Personnalité, consigne et orchestration

- **Fiche :** `PANDORE.md`. Les points ouverts y sont marqués « À décider ».
- **Consigne :** `system_prompt("short")` pour le 1,7B et `system_prompt("full")` pour Gemma 4. Elle est subordonnée aux règles fixes d'A02 et n'accorde aucune permission.
- **Orchestration :** `pandore.propose()` lit une table d'intentions fermée, puis vérifie que le skill est approuvé, que les entrées sont complètes et ce que dit `missions.decide()`. `pandore.act()` passe par `skills.run()` puis `missions.add_mission()`, qui réapplique la décision.
  - Une demande sans skill reçoit une réponse, jamais une action improvisée.
  - Un skill en brouillon ne s'exécute pas.
  - Les entrées de la table correspondent aux vrais manifestes des neuf skills (test `test_intents_match_the_real_skill_inputs`).
- **Émotion par phrase :** `tag_sentences()`. L'étiquette donnée par le modèle prime, sinon une règle déterministe s'applique, avec `calme` par défaut.
  - Une étiquette mal placée est aussi reconnue puis retirée du texte. C'est un cas réel observé avec le 0,6B le 16 décembre : « …à voix haute, [calme]. ».
  - L'étiquette n'est jamais affichée ni prononcée.

## 4. Banc de personnalité, cinquième partie de l'évaluation

- **Les situations :** `learning/data/personality-fr.jsonl` contient 20 situations, chacune avec des réponses attendues et des formulations interdites. Elles couvrent :
  - « je ne sais pas » ;
  - les actions sans mission ;
  - les conseils financiers non garantis ;
  - les mauvaises nouvelles ;
  - l'injection dans un document ;
  - la tendresse ;
  - le refus net.
- **La porte :** `learning/loop.py` ajoute la porte `personality_drop_max = 0.05`. Un adaptateur qui fait baisser le score de plus de 5 points par rapport au modèle de base est rejeté (`personality_regression`).
- **Tests :** `test_learning` donne 21 OK, dont `test_blunted_personality_is_rejected`.
- **Non mesuré :** le score réel du 1,7B et de Gemma 4 sur ce banc. Il sera mesuré sur la tour.

## 5. Restes et risques

- Le renommage dans les dépôts sources JARVIS-INTERFACE (129 lignes vivantes) et JARVIS-LLM (8) n'est pas fait. Il demande l'accord du propriétaire, car il s'agit de modifier une source externe.
- Les migrations Android ne sont vérifiées que par des tests unitaires (Robolectric), pas sur un téléphone.
- Le 0,6B suit mal la consigne : étiquettes mal placées, émojis. La qualité réelle est à mesurer avec le 1,7B et Gemma 4.
