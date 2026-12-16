# JARVIS GENESIS 1.2 — Rapport de la phase « avant la tour » (16 décembre 2026)

**Verdict GENESIS 1.2 : NO-GO.** Rien n'a été exécuté sur la tour, et les critères physiques restent ROUGES (§9). Cette phase couvre ce que la mission demandait avant la tour :

- les lots P et S ;
- le lot F, limité au périmètre ;
- le code des lots M et V.

La phase s'est faite sans dépense, sans voix et sans aucun enregistrement dans Git.

**Décisions appliquées (15 décembre 2026) :**

- profil `tower` d'A02 autorisé ;
- Gemma 4 26B A4B comme gros modèle, et le 1,7B comme modèle rapide et élève ;
- Athena renommée Pandore dans tout ce qui vit encore ;
- la voix du propriétaire est conservée ;
- ordre des lots : M, P, V, S, F.

Les statuts suivent l'échelle de GENESIS 1.1 :

| Statut | Sens |
|---|---|
| VERT | Prouvé par des tests réels sur la cible |
| JAUNE | Prouvé en conteneur ou en test |
| ORANGE | Partiel ou simulé |
| ROUGE | Absent, non exécuté ou bloqué |

**Plateforme.** Conteneur cloud Linux x86_64, 4 vCPU, sans GPU, Python 3.13, OpenJDK 21, Gradle 8.14.3, SDK Android local (Robolectric). Ce n'est **ni la tour ni un téléphone**.

**Incidents de session :**

- Maven Central a refusé (429) deux gros JAR de Robolectric. Ils ont été pris sur le miroir officiel de Google (`maven-central.storage-download.googleapis.com`), avec un SHA-1 identique vérifié.
- Les classes Java d'un ancien répertoire de compilation dataient d'avant le lot M. J'ai recompilé avant de mesurer.

## 1. État général

| Domaine | Statut | Preuve ou raison |
|---|---|---|
| **M** — profil `tower` d'A02 (24 Gio, contexte 8 192, 1 à 16 threads) | **JAUNE** | Suite JNI tour : 17 PASS avec le vrai 0,6B ; profil téléphone inchangé (12 PASS, verrou V1 PASS) |
| **M** — flux et cache de la consigne | **JAUNE** | Premier mot de 666 ms → 111 ms avec la consigne en cache (0,6B, conteneur) |
| **M** — deux vitesses, deux modèles résidents, déchargement pendant l'entraînement | **JAUNE** (code et tests) / **ROUGE** (Gemma 4 jamais chargé) | `test_llm_server` ; `jarvis-llm.service` relevé à 24/26 Gio |
| **M** — cibles de vitesse (1,7B < 3 s, premier mot < 1 s ; Gemma 4 < 2 s) | **ROUGE** | Non mesurées sur la tour ; banc prêt (`jarvis-linux bench`) |
| **M** — Vulkan | **ROUGE** | Option présente, non compilée |
| **P** — renommage Athena → Pandore avec compatibilité | **JAUNE** | 0 ligne « vivante » dans JARVIS-UNIFIED ; CORE 141, INTERFACE 45, VOICE 50 tests ; migrations avec sauvegarde |
| **P** — dépôts sources (JARVIS-INTERFACE, JARVIS-LLM) | **ROUGE** | Inventoriés (129 et 8 lignes vivantes), non modifiés : source externe, accord requis |
| **P** — fiche, consigne, orchestration par missions, émotion par phrase | **JAUNE** | `PANDORE.md` (points « À décider ») ; `test_pandore` 16 OK |
| **P** — banc de personnalité, 5e partie de l'évaluation | **JAUNE** | 20 situations ; porte `personality_regression` ; score réel non mesuré |
| **V** — texte à dire, palette privée, choix du profil par émotion, flux phrase par phrase | **JAUNE** | `test_voice` 13 OK (moteurs factices) |
| **V** — premier son < 1,5 s | **ORANGE** | Médiane 889 ms avec le vrai 0,6B mais une synthèse **simulée** ; ni Pocket TTS, ni 1,7B, ni tour |
| **V** — palette validée à l'oreille, `french_24l`, affinage, écoute à l'aveugle | **ROUGE** | Étapes du propriétaire ; aucun audio manipulé ; aucune dépense |
| **S** — neuf skills | **JAUNE** | 14 tests dédiés, dont le pilote SERVICES réel ; `compare-devis` et `classement-papiers` exécutés sur des fichiers de démonstration |
| **S** — `dictee-compte-rendu` (Whisper) et `restauration-video` (`studio-ia`) | **ORANGE** | Refus testés ; jamais exécutés avec leurs outils réels ; contrat de `studio-ia` supposé |
| **F** — périmètre Finance et Administration | **JAUNE** (proposé) | `LOT-F-PERIMETRE.md` ; **aucun code**, en attente de validation |
| Régression GENESIS 1.1 | **JAUNE** | Les 150 tests de GENESIS 1.1 restent verts, dans 169 tests des mêmes suites (§5) |

## 2. Lots — synthèse

Le détail de chaque lot est dans son propre rapport :

| Lot | Rapport | Ce qui est livré |
|---|---|---|
| M | `LOT-M-MOTEUR.md` | Profil tour en fichiers séparés (`a02/native/tower/`), flux JSON, cache de préfixe, `router.py`, `Residents`, banc, correctif pour JARVIS-LLM (`patch-jarvis-llm-profil-tour.diff`, non poussé) |
| P | `LOT-P-PANDORE.md`, `PANDORE.md`, `ATHENA-PANDORE.md`, `INVENTAIRE-ATHENA.csv` | Renommage et migrations, consigne courte et complète, `propose`/`act` via missions, étiquettes d'émotion (y compris mal placées), banc de personnalité |
| V | `LOT-V-VOIX.md` | `speech_text`, `palette`, `speaker`, `dataset`, `measure_stream` ; pauses `pandore-v1` par émotion côté Android |
| S | `LOT-S-SKILLS.md` | 12 outils fermés de plus, 9 skills scellés en brouillon, journal d'annulation des déplacements |
| F | `LOT-F-PERIMETRE.md` | Périmètre F1–F6 et A1–A5, hors-périmètre, tests prévus, points à décider |

## 3. Exécuté, simulé, non testé

**Exécuté pour de vrai, en conteneur :**

- A02 tour avec Qwen3 0,6B : chargement, flux, cache, refus.
- `jarvis-llm` avec le 0,6B, en mode téléphone puis en mode tour.
- Le chemin voix jusqu'au premier son (avec une synthèse simulée).
- Le pilote SERVICES (PDFBox, Gson) sur des devis fictifs.
- Le classement de 5 papiers fictifs, puis son annulation.
- Robolectric CORE et INTERFACE, les tests JVM de VOICE, CMake/ctest.

**Simulé :**

- La synthèse vocale : délai fixe de 300 ms par phrase.
- Le moteur et le lecteur audio dans les tests.
- Whisper dans les tests du jeu de données (un faux exécutable vérifie les options).
- `studio-ia` dans les tests.

**Non testé :**

- La tour : banc, Gemma 4, 1,7B, Vulkan, puissance du BIOS, RAM avec deux modèles.
- Pocket TTS réel, `french_24l`, la palette réelle, l'affinage, l'écoute à l'aveugle.
- Les tests instrumentés Android, sur émulateur ou appareil.
- Whisper et `studio-ia` réels.
- Le score du banc de personnalité sur un vrai modèle.
- Les modules Finance et Administration : pas de code, par décision.

## 4. Confidentialité, dépenses et droits

- **Aucune dépense** : aucun GPU loué, aucun abonnement.
- **Aucun audio, profil vocal, enregistrement ou modèle affiné** dans Git, un journal ou une preuve. `.gitignore` exclut `*.wav`. La palette et le jeu de données sont refusés dans un dépôt Git (testé).
- **Preuves publiées** : durées, comptes et empreintes uniquement.
  - Les journaux de suites ont été nettoyés des options Java et du proxy du conteneur, et le chemin local remplacé par `<dépôt>`.
  - Les fichiers de démonstration des skills sont fictifs.
- **Aucun téléchargement de modèle** dans cette phase : le 0,6B est celui de GENESIS 1.1, sha256 `ac2d9771…`. Aucune licence de TTS candidate n'a été acceptée.

## 5. Tests (exécutés le 16 décembre 2026)

| Suite | Résultat |
|---|---|
| `validate_unified.py` (export `git archive` propre) | OK : 5 contrats, 9 dépôts |
| `tests/` + `registry/tests/` | 41 + 23 = **64 OK** |
| `backup_prototype/tests` (cryptography) | **30 OK** |
| `tooling/linux_preview` (Kiwix, knowledge, choix du modèle, profils, tour, PDF réel, document, devis, tableaux, serveur LLM) | **46 OK**, 1 sauté (`RealServe`, à la demande) |
| `autonomy` | 21 OK |
| `memory` | 24 OK |
| `skills` (GENESIS 1.1 et 1.2, pilote SERVICES réel) | 32 OK |
| `learning` (avec la porte de personnalité) | 21 OK, 1 sauté (entraînement réel, à la demande) |
| `release` | 3 OK |
| `deploy/linux` | 14 OK |
| `evaluation` | 8 OK |
| **Suites GENESIS 1.1** | **169 réussis, 0 échec**, 2 sautés (150 en GENESIS 1.1, tous inclus) |
| `pandore` (nouveau) | 16 OK |
| `voice` (nouveau) | 13 OK |
| A02 tour : `test-a02-tower.sh` | ctest 2/2 + 17 JNI PASS (modèle réel) |
| A02 téléphone : `test-a02-native.sh` | ctest + 12 JNI PASS |
| `tooling/monorepo/tests` (dont le verrou V1 et la surcouche GENESIS 1.2) | 14 OK |
| `tooling/legacy_context/tests` et `history --reference a40db854^` | 10 OK ; HISTORY : GO |
| `tooling/final01/tests` | 17 OK |
| Autres suites `tooling/` (arch01, campaign, gpu_forge, integration, nexus_n01_a2, reuse_r1plus, v1) | 25 (1 sauté), 32, 11, 21, 54, 9, 51 : OK |
| CORE `:app:testDebugUnitTest --tests '*Identity*' --tests '*TextLab*'` | 141 tests, 0 échec |
| INTERFACE `:app:testDebugUnitTest` (Identity, Workspace) + `compileDebugAndroidTestKotlin` | 45 tests, 0 échec ; compilation OK |
| VOICE `:expressionRuntime:test` + `:voiceSdk:test` | 50 tests, 0 échec |
| Outils avatar (`test_pandore_pack`) | 9 OK |

**Échecs connus, tous antérieurs à cette mission :**

- `research_b0` (avec `offline_runner`) : 62/63. Il reste 1 erreur, `test_all_525_old_files_and_contracts_unchanged`, identique à GENESIS 1.1.
- labs v3, tests des outils : 6 erreurs, identiques avant le lot P (elles demandent l'historique des dépôts sources).
- `voice04Studio` et `voiceFinalStudio` : 4 erreurs de compilation, identiques avant le lot P (vérifié avec `git stash`).

**Aucun test supprimé, désactivé ou affaibli.** Aucun seuil de sécurité n'a été modifié. Un test GENESIS 1.1 a été changé : `ConversationLayerTest` vérifiait que « Athéna » était absent de la consigne ; il vérifie maintenant que les deux noms en sont absents. Un exemple du banc de personnalité a été corrigé : le mot interdit « garanti » figurait dans la réponse attendue.

## 6. Risques résiduels

- **Vitesse réelle inconnue.** Les cibles de M et V ne sont démontrées que pour le 0,6B, en conteneur. Le 1,7B et surtout Gemma 4 (16,9 Go, MoE) restent à mesurer.
- **Petit modèle et consigne.** Le 0,6B place mal les étiquettes et ajoute des émojis. Les deux sont corrigés par le code, mais la tenue de la personnalité dépendra du 1,7B.
- **Deux modèles résidents.** L'estimation est d'environ 20 Gio sur 32 Go. Le plafond de 26 Gio n'a pas été éprouvé, et le déchargement de nuit est testé uniquement avec des processus factices.
- **Renommage incomplet hors JARVIS-UNIFIED.** JARVIS-INTERFACE compte 129 lignes vivantes ; JARVIS-LLM a le correctif tour, non appliqué.
- **Voix.** Le prototype renvoie un WAV complet par phrase ; une longue première phrase retarde le premier son. `french_24l` demande un correctif du prototype.
- **Contrat `studio-ia` supposé.** À confirmer avant d'approuver `restauration-video`.

## 7. Décisions en attente du propriétaire

1. Corriger et valider `PANDORE.md` : tutoiement, humour, ironie, prises de nouvelles, formule d'appel.
2. Valider ou corriger `LOT-F-PERIMETRE.md`, qui est la condition avant tout code Finance et Administration.
3. Fixer les niveaux des skills (`classement-papiers` et `restauration-video` au niveau 2 ; dictée, budget et rappels au niveau 1), puis approuver ceux à activer.
4. Autoriser ou non le renommage dans JARVIS-INTERFACE et l'application du correctif tour dans JARVIS-LLM.
5. Choisir les extraits de la palette d'émotions (étape physique).
6. Décider de l'affinage, avec un montant de location GPU écrit, ou rester à l'étape 1.
7. Choisir le modèle d'affinage (Qwen3-TTS 1.7B ou Chatterbox V3), après relecture des licences.
8. Restent ouvertes depuis GENESIS 1.1 : ADR-003, l'accès WireGuard ou SSH, la pile de PR #43–#54.

## 8. Étapes physiques, à faire par le propriétaire

- [ ] Copier Gemma 4 et le 1,7B sur la tour, en vérifiant leurs empreintes.
- [ ] Lancer `jarvis-linux bench` (threads 4, 6, 8 et 12 ; CPU et Vulkan), puis choisir la puissance dans le BIOS.
- [ ] Déposer les enregistrements dans un dossier privé, hors de tout dépôt, et indiquer leur durée.
- [ ] Choisir à l'oreille les extraits de chaque émotion, puis lancer `speaker.py bench` sur la tour.
- [ ] Faire le test d'écoute à l'aveugle.

## 9. Critères GO de la mission

| Critère | État |
|---|---|
| 1,7B : réponse courte < 3 s, premier mot < 1 s, sur la tour | ROUGE (non mesuré) |
| Gemma 4 chargé, premier mot < 2 s, sous le seuil de température | ROUGE (non chargé) |
| Plus aucun « Athena » vivant ; anciens profils migrés ; historique intact | JAUNE (JARVIS-UNIFIED : 0 ligne vivante ; dépôts sources non traités) |
| Banc de personnalité dans l'évaluation de la boucle | JAUNE (porte testée ; score réel non mesuré) |
| Premier son < 1,5 s et palette validée par le propriétaire | ORANGE / ROUGE (synthèse simulée ; palette non choisie) |
| Neuf skills testés ; Finance et Administration avec périmètre validé et tests verts | JAUNE / ROUGE (skills testés ; périmètre non validé, pas de code F) |
| Aucune régression des 150 tests GENESIS 1.1 | JAUNE (169/169 en conteneur) |

## 10. Dépôts, branches et commits

| Élément | Valeur |
|---|---|
| Dépôt | `bubth720/JARVIS-UNIFIED` |
| Branche | `genesis/1.2-pandore`, depuis `genesis/1.1-mise-en-service` (`078d95d`) |
| Commits | `db77130` (M), `0d0fa62` (P, consigne), `2655fb4` (P, renommage), `51f7c4f` (M, fichiers séparés), `3f42478` (S), `06f5d11` (V), `f488469` (documents), `b6a713a` (inventaire), puis ce rapport |
| Dépôts sources | Lus : JARVIS-INTERFACE, JARVIS-LLM, JARVIS-VOICE. **Non modifiés** |
| `main` | `3c29d65`, non modifié |

## 11. Rapport Codex

| Champ | Valeur |
|---|---|
| Module | UNIFIED (moteur tour A02, Pandore, voix, skills) ; CORE, INTERFACE, VOICE (renommage dans `modules/`) |
| Mission | GENESIS 1.2, phase « avant la tour » |
| Dépôt | `bubth720/JARVIS-UNIFIED` |
| Branche | `genesis/1.2-pandore` |
| SHA | Dernier commit de la branche (§10) |
| PR | Brouillon vers `genesis/1.1-mise-en-service` : #61, https://github.com/bubth720/JARVIS-UNIFIED/pull/61 (ouverte le 2026-12-16) |
| Preuves GitHub datées | Commits poussés le 15 et le 16 décembre 2026 ; preuves dans `docs/genesis-1.2/preuves/` |
| Intégrations confirmées | GENESIS 1.1 (PR #60) comme base ; pilote PDF SERVICES ; verrou V1 et surcouche monorepo |
| État de `main` | `3c29d65`, non modifié |
| Prochaine mission | Phase « sur la tour » de GENESIS 1.2 : banc M (1,7B, Gemma 4), palette et mesure V, Whisper et `studio-ia` réels ; puis le code du lot F après validation du périmètre ; GENESIS 1.3 (Business, Développement, Création) |
