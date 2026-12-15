# Mission JARVIS GENESIS 1.1 — mise en service et auto-amélioration

14 décembre 2026 · mission rédigée avec le propriétaire

> Cette branche `genesis/1.1-mise-en-service` existe déjà : elle a été créée depuis `genesis/lot-ab-autonomy-20261204` (`dbd1e9f`) avec cette mission. Continuer dessus. Version vivante de la mission : https://claude.ai/artifact/VFcc7Yb7rFdgzLa4nB6S1E

## Objectif et état de départ

Cette mission met JARVIS en service sur la tour GMKtec et ajoute une boucle d'auto-amélioration qui réentraîne réellement un modèle. Elle part de la branche `genesis/lot-ab-autonomy-20261204` du dépôt `bubth720/JARVIS-UNIFIED` et de son rapport `docs/genesis/GENESIS-1.0-REPORT.md` (verdict NO-GO pour la mise en service, 4 décembre 2026).

**Acquis à réutiliser, sans rien réécrire :**

- `tooling/linux_preview/autonomy/missions.py` : file persistante, reprise sans doublon, objectifs, permissions 0 à 3 indépendantes du LLM, pause, arrêt d'urgence, déclencheurs bornés, journal en ajout seul.
- `tooling/release/release.py` : versions, contrôle, retour arrière automatique, sauvegarde, migration de schéma.
- `deploy/linux/` : unités systemd utilisateur et cycle `jarvis-autonomy-cycle`.
- Moteur A02 (llama.cpp natif), lanceur `jarvis-linux`, catalogue `sources.json`, `kiwix_search.py`, `fiche_queue.py`.
- Côté Android : candidat #47 (Command Center, mémoire consentie CORE, diagnostic FINAL-04A).

**Manques bloquants selon le rapport :** mesure sur la tour, démarrage au boot, accès Android authentifié, mémoire consentie côté serveur, campagnes de 24 h et plus.

**Ajouts de cette mission :** un modèle principal adapté à 32 Go, un service modèle dédié, une bibliothèque de skills, une boucle de réentraînement avec évaluation et retour arrière, une interface de supervision.

## Matériel cible

La cible est un GMKtec NucBox M6 Ultra, livré fin décembre 2026. Ses 32 Go de RAM et l'absence de GPU dédié fixent toutes les décisions de cette mission.

| Élément | Valeur | Conséquence pour JARVIS |
| --- | --- | --- |
| Processeur | AMD Ryzen 5 7640HS, Zen 4, 6 cœurs / 12 threads, TDP réglable 35 à 60 W | Profil CPU natif (AVX2, AVX-512), pas `portable` |
| Graphique | Radeon 760M intégrée, RDNA 3 (gfx1103), 8 unités, mémoire partagée | Vulkan pour l'inférence ; ROCm + PyTorch à qualifier pour l'entraînement |
| RAM | 32 Go DDR5-4800 double canal (2 × 16 Go), extensible à 128 Go | Modèle principal ≤ 18 Go ; inférence lourde et entraînement jamais simultanés |
| Stockage | SSD NVMe 512 Go ; second emplacement M.2 libre | Second SSD conseillé pour modèles, ZIM, jeux de données, sauvegardes |
| Réseau | 2 × Ethernet 2,5 Gb/s ; Wi-Fi MediaTek | Ethernet obligatoire pour le service permanent |
| Extension | USB4 ; carte graphique externe possible | Voie future pour réentraîner le modèle principal |
| Système livré | Windows 11 Pro | Remplacé par Ubuntu LTS (décision du propriétaire) |

Le débit mémoire théorique est d'environ 77 Go/s (2 canaux × 4 800 MT/s × 8 octets). C'est lui, et non le processeur, qui limite la vitesse d'écriture des modèles.

## Règles non négociables pour Claude Code

Claude Code travaille sur une branche `genesis/1.1-mise-en-service`, créée depuis `genesis/lot-ab-autonomy-20261204`, et ne fusionne jamais rien dans `main`.

1. **Réutiliser d'abord.** Étendre `missions.py`, `release.py`, `deploy/linux/` et le moteur A02 plutôt que les remplacer. Aucun test existant ne doit être retiré ni affaibli.
2. **Une action autonome = un type de mission.** Toute nouvelle capacité (skill, collecte, entraînement, promotion) est déclarée dans `KINDS` avec son niveau de permission. Le modèle de langue ne décide jamais d'une autorisation.
3. **Hors réseau par défaut.** Les services gardent `PrivateNetwork=yes`. Les téléchargements (modèles, dépendances, ZIM) restent des étapes séparées, explicites et épinglées par SHA-256.
4. **Rien de simulé présenté comme réel.** Utiliser les statuts VERT, JAUNE, ORANGE et ROUGE du rapport GENESIS 1.0. Une quantité de tests n'est pas une maturité opérationnelle.
5. **Étapes physiques = listes de contrôle.** Tout ce qui demande la tour, le BIOS ou une coupure de courant est documenté pour le propriétaire, jamais déclaré fait.
6. **Aucun achat, compte, secret ni clé dans le dépôt.** Aucune donnée personnelle dans les fixtures.
7. **Provenance des données d'entraînement.** Les réponses de Claude ou de ChatGPT sont exclues des jeux d'entraînement par défaut : leurs conditions d'utilisation encadrent l'entraînement d'autres modèles. Leur inclusion exige une décision écrite du propriétaire.
8. **Sur la tour**, travailler sous le compte utilisateur, sans `sudo`, sauf les commandes listées dans la section des décisions du propriétaire.
9. **Documentation en français**, rapports dans `docs/genesis-1.1/`.

**Ordre d'exécution.** Avant l'arrivée de la tour : lots 0, 5 et 6 (code et tests en conteneur), préparation du lot 2. À l'arrivée : lot 1, puis lots 2, 3, 4, exécution réelle du lot 6, et lot 7.

## Lot 0 — Consolidation des dépôts et de la pile de branches

Le lot 0 produit une base unique et à jour : aujourd'hui, 8 dépôts JARVIS et environ 250 branches coexistent, et `main` ne contient que la recherche Wikipédia et le diagnostic (#59).

- [ ] Créer `genesis/1.1-mise-en-service` depuis `genesis/lot-ab-autonomy-20261204` et y intégrer les avancées du 5 décembre : `main` (#59), `pilot/genesis-linux-pdf-services`, `integration/kiwix-offline`, `integration/kiwix-tower-preflight`. Conflits résolus et listés.
- [ ] Mettre à jour `audit/final-01/BRANCH-STATUS.csv` : pour chaque branche, fusionnée, à reprendre ou obsolète.
- [ ] Vérifier que le contenu utile des dépôts INTERFACE, INTERFACE-, LLM, VOICE, VOLUTION-, NEXUS et SERVICES est présent dans `modules/` de JARVIS-UNIFIED. Lister les écarts.
- [ ] Préparer, sans l'exécuter, le plan de fusion de la pile de PR en brouillon (#43 à #54), avec les 5 liens amont en échec et leur correctif.
- [ ] Proposer l'archivage en lecture seule des 7 autres dépôts. L'archivage lui-même reste une décision du propriétaire.

**Livrable :** `docs/genesis-1.1/LOT-0-CONSOLIDATION.md`, branche à jour, suites Python existantes toujours vertes (42/42 au minimum).

## Lot 1 — Qualification de la tour et profil matériel

Le lot 1 remplace toute supposition par des mesures faites sur la tour, et ces mesures fixent les seuils des lots 2 et 6. Il démarre une fois Ubuntu installé par le propriétaire.

- [ ] Étendre `tower_check.py` (`jarvis-knowledge doctor`) : drapeaux AVX2 et AVX-512, GPU intégré vu par Vulkan (`vulkaninfo --summary`) et par ROCm (`rocminfo` s'il est installé), RAM, disque libre, capteurs thermiques. Aucun verdict sans mesure.
- [ ] Profil CPU : vérifier que le profil `standard` de `jarvis-linux` exploite AVX-512. Sinon, ajouter un profil `native`, à côté de `standard` et `portable`.
- [ ] Option Vulkan pour A02 : variable `JARVIS_LINUX_GPU=vulkan` qui compile llama.cpp avec `-DGGML_VULKAN=ON`. Le profil CPU seul reste le défaut.
- [ ] Bancs d'inférence, CPU puis Vulkan : 1,7B actuel (référence conteneur : environ 14 s par question, 1,9 Gio) et candidats du lot 2. Relever premier token, tokens/s, pic de RAM, température.
- [ ] Banc d'entraînement : 50 pas LoRA sur Qwen3 1,7B (séquences de 1 024 tokens) avec PyTorch + PEFT, sur CPU puis sur ROCm. Depuis ROCm 10.2 (novembre 2026), AMD annonce une [prise en charge validée de gfx1103](https://phoronix.com/news/AMD-ROCm-10.2) pour HIP et PyTorch : à confirmer ici. En déduire combien d'exemples une nuit permet d'entraîner.
- [ ] Endurance thermique : 30 minutes de charge continue, relever la fréquence et la température, détecter un éventuel bridage.

**Livrable :** `docs/genesis-1.1/QUALIFICATION-TOUR.md` avec les valeurs mesurées et les seuils proposés (latence, RAM, fenêtre d'entraînement).

## Lot 2 — Modèle principal MoE et service dédié

Le lot 2 installe un modèle principal de type MoE (mélange d'experts), chargé en permanence dans son propre service. Le 1,7B actuel devient le modèle élève du lot 6 et le modèle de secours.

| Rôle | Modèle | Taille en 4 bits | Licence annoncée | Raison |
| --- | --- | --- | --- | --- |
| Principal, candidat 1 | [Gemma 4 26B A4B](https://pickzeal.com/blog/best-llm-32gb-ram/), 3,8 milliards de paramètres actifs | environ 16 Go | Apache 2.0 | Rapide sur CPU, laisse de la marge pour la voix |
| Principal, candidat 2 | [Qwen3.6 35B-A3B](https://pickzeal.com/blog/best-llm-32gb-ram/), 3 milliards actifs | environ 23 Go | Apache 2.0 | Plus capable, marge mémoire faible |
| Élève et secours | Qwen3 1,7B (déjà au catalogue) | 1,9 Gio mesurés en mémoire | à vérifier | Réentraîné chaque nuit (lot 6) ; interchangeable avec un 4B ou le 0,6B |

- [ ] Ajouter les candidats au catalogue `modules/interface/labs/v3/sources.json` (ou à un catalogue serveur dédié) : URL, SHA-256, taille, licence vérifiée, classe mémoire, dont Qwen3 4B comme élève possible. Étendre `JARVIS_LINUX_MODEL` au-delà de `0.6b` et `1.7b`.
- [ ] Vérifier que la révision de llama.cpp épinglée par `modules/llm/tools/prepare-native.sh` reconnaît chaque architecture. Sinon, monter la révision et rejouer toutes les suites.
- [ ] Créer `deploy/linux/jarvis-llm.service` : modèle chargé en permanence, `Restart=on-failure`, `PrivateNetwork=yes`, accès par socket Unix dans `$R/run`, aucun port TCP, `MemoryMax` fixé d'après le lot 1.
- [ ] Réutiliser le mode conversation qui garde le modèle chargé (`pilot/linux-private-runtime`) plutôt qu'un nouveau serveur.
- [ ] Garder `jarvis-autonomy.service` à 512 Mo : le cycle appelle le service modèle et ne charge plus de modèle lui-même.
- [ ] Arbitre de ressources : une seule charge lourde à la fois (gros modèle ou entraînement), garde `MemAvailable` étendue au service modèle.
- [ ] Banc de qualité en français (faits, consignes, refus, appels d'outils), identique pour chaque candidat. Le choix se fait sur mesures.

**Livrable :** `docs/genesis-1.1/LOT-2-MODELE.md` avec une recommandation chiffrée. Le choix final revient au propriétaire.

## Lot 3 — Démarrage automatique et résilience

Le lot 3 fait redémarrer JARVIS seul après une coupure de courant, sans intervention et sans mission en double.

Chaîne de démarrage visée : « Auto Power ON » dans le BIOS (propriétaire) → Linux → `loginctl enable-linger` → `jarvis-llm.service` → `jarvis-autonomy.timer` (déjà `OnBootSec=2min` et `Persistent=true`).

- [ ] Ordonner les unités : le cycle autonome attend que le service modèle soit prêt, et passe en mode dégradé (modèle 1,7B) s'il ne l'est pas.
- [ ] Contrôle de santé `jarvis-health`, conforme à `contracts/v1/health-status.schema.json` : service modèle, file, disque, mémoire, température, dernière sauvegarde.
- [ ] Gardes : disque presque plein → pause des missions ; surchauffe → pause de l'entraînement ; mémoire insuffisante → saut (déjà en place).
- [ ] Sauvegarde quotidienne automatique vers le second SSD ou un support externe, avec rotation et `verify_backup`.
- [ ] Scripts de campagne dans `deploy/linux/campaign/` : coupure électrique, `kill -9` pendant une mission, 24 h, 72 h, 7 jours. Chaque script écrit un rapport horodaté ; le propriétaire déclenche lui-même les coupures.
- [ ] Compléter `deploy/linux/README.md` avec l'ordre d'installation complet sur la tour.

**Livrable :** unités et `test_deploy.py` étendus, `docs/genesis-1.1/CAMPAGNE-ENDURANCE.md` prêt à remplir.

## Lot 4 — Mémoire consentie côté serveur

Le lot 4 fait passer la mémoire serveur de ROUGE à JAUNE, en reprenant les règles déjà qualifiées dans CORE sur Android.

- [ ] Rédiger l'ADR qui tranche le doublon CORE (`MemoryApprovalWorkflow`, `ConfirmedMemoryStore`) contre `modules/services/.../memory`. Ne rien supprimer avant la décision du propriétaire.
- [ ] Implémenter côté Linux les invariants de `audit/final-01/EVOLUTION-LEARNING-PLAN.md` : texte exact confirmé par l'utilisateur, silence = refus, mémoire révoquée ou expirée jamais rappelée, données sensibles exclues par défaut, aucune fuite entre sessions.
- [ ] Ajouter un consentement distinct, « utilisable pour l'apprentissage ». Un souvenir peut être rappelé sans pour autant entrer dans un jeu d'entraînement du lot 6.
- [ ] Raccorder la mémoire au service modèle par recherche locale (rappel dans le contexte), avec citations comme pour Kiwix.
- [ ] Chiffrement : la base SQLite n'est pas chiffrée. Documenter le chiffrement du disque à l'installation (LUKS), décision du propriétaire.

**Livrable :** ADR, module mémoire Linux et ses tests, rapport `docs/genesis-1.1/LOT-4-MEMOIRE.md`.

## Lot 5 — Bibliothèque de skills enregistrables et rejouables

Le lot 5 donne à JARVIS des skills : des procédures enregistrées, versionnées et rejouables, exécutées par le moteur de missions sous les mêmes permissions que le reste.

**Format d'un skill**, un dossier par version dans `$R/state/skills/<nom>/<version>/` :

- `SKILL.md` : nom, quand l'utiliser, étapes en langage clair, sur le même principe que les skills de Claude.
- `skill.json` : identifiant, version, niveau de permission, entrées attendues, outils autorisés (liste fermée), déclencheur éventuel, critère de réussite, SHA-256.
- `tests/` : au moins une entrée et le résultat attendu.

**Tâches**

- [ ] Registre d'outils fermé : recherche Kiwix, fiche, PDF de SERVICES, mémoire, fichiers d'un dossier autorisé. Chaque outil déclare son niveau ; un skill n'appelle que des outils de niveau inférieur ou égal au sien.
- [ ] Type de mission `skill_run_v1` : exécution étape par étape via le service modèle et le registre d'outils, journal par étape, reprise après interruption.
- [ ] Création : JARVIS propose un skill après une mission réussie, ou sur demande (« retiens comment faire ça »). Le brouillon reste inactif jusqu'à l'approbation du propriétaire.
- [ ] Rejeu automatique : un skill approuvé peut être attaché à un déclencheur récurrent (`add_trigger`, plafonds existants).
- [ ] Versionnage : toute modification crée une nouvelle version ; l'ancienne reste disponible pour le retour arrière.
- [ ] Les exécutions réussies et validées alimentent le jeu de données du lot 6, sous le consentement du lot 4.
- [ ] Évaluer, sans l'imposer, l'exposition des outils au format MCP (Model Context Protocol), pour qu'un même outil serve aussi à Claude ou à un autre assistant compatible.

**Livrable :** `tooling/linux_preview/skills/` et ses tests, deux skills d'exemple (fiche Wikipédia quotidienne sur un thème ; résumé d'un PDF déposé dans un dossier), rapport `docs/genesis-1.1/LOT-5-SKILLS.md`.

## Lot 6 — Auto-amélioration avec réentraînement

Le lot 6 fait réellement évoluer les poids : chaque nuit, JARVIS réentraîne un adaptateur LoRA sur ce qu'il a appris, l'évalue, et ne le met en service que s'il fait mieux. Il crée le « protocole PC » que `EVOLUTION-LEARNING-PLAN.md` laissait à écrire ; l'entraînement reste interdit sur Android.

**Ce qui est réentraîné sur cette machine**

- **Modèle élève : 1,7B au départ, puis 4B ou 0,6B au choix** : un adaptateur LoRA chaque nuit, sur CPU ou GPU intégré. Changer d'élève garde les jeux de données ; seul l'adaptateur est réentraîné pour le nouveau modèle.
- **Modèle principal (MoE)** : pas d'entraînement nocturne, ses poids en 16 bits dépassent la RAM. Piste exploratoire : un QLoRA hebdomadaire si le lot 1 montre qu'il tient dans une nuit, service principal arrêté pendant ce temps. Sinon, carte graphique externe (décision du propriétaire).
- **Routage** : l'élève prend en charge les types de tâches où son score dépasse celui du modèle principal sur le banc. JARVIS se spécialise ainsi sur tes usages.

**La boucle, en six étapes**

```mermaid
flowchart LR
  C[Collecte] --> Cu[Curation] --> T[Entraînement LoRA] --> E[Évaluation]
  E --> G{Bat la version en service ?}
  G -- oui --> P[Promotion sur approbation] --> S[En service, surveillé 48 h]
  G -- non --> R[Rejet et rapport]
  S -- nouveaux échanges --> C
  S -- plus de réponses à revoir --> B[Retour arrière]
```

Un adaptateur rejeté ne change rien au service ; une dérive constatée après promotion ramène la version précédente.

1. **Collecte** : échanges marqués « utilisable pour l'apprentissage » (lot 4), notes et corrections du propriétaire (bonne réponse, à revoir, réponse corrigée), exécutions de skills réussies. La provenance de chaque exemple est enregistrée.
2. **Curation** : déduplication, exclusion des données sensibles, notation par le modèle principal (juge local), mélange avec un échantillon fixe de données générales pour éviter l'oubli. Le jeu est figé et épinglé par SHA-256.
3. **Entraînement** : sessions courtes toutes les 2 heures quand la tour est inactive, session longue la nuit (durées réglées au lot 1), gros modèle déchargé si besoin, arrêt propre sur surchauffe, pause ou arrêt d'urgence. Outil de référence : PyTorch + PEFT (CPU ou ROCm, choisi au lot 1). L'entraînement natif de llama.cpp reste [décrit comme expérimental](https://sources.debian.org/src/llama.cpp/8064%2Bdfsg-1/examples/training/README.md) ; il est évalué, pas imposé.
4. **Évaluation** : banc figé, jamais vu à l'entraînement, en quatre parties : tâches du propriétaire, connaissances générales, sécurité et refus, format des appels d'outils. Comparaison avec la version en service.
5. **Promotion** par `release.py` : gain au-dessus du seuil sur les tâches du propriétaire, aucune régression au-delà du seuil en connaissances générales, 100 % en sécurité et en format d'outils, latence inchangée. Si tout passe, JARVIS demande l'approbation du propriétaire ; sans réponse, rien ne change. Sinon : rejet et rapport.
6. **Surveillance en service** : si la part de réponses « à revoir » dépasse celle de la version précédente sur 48 h, retour arrière automatique et notification.

**Rythme d'apprentissage, demandé par le propriétaire**

- **Toutes les 2 heures, cycle court.** Collecte et curation des nouveaux échanges ; mémoire et skills mis à jour aussitôt, donc ce qui vient d'être appris sert tout de suite. Si la tour est inactive depuis 30 minutes (réglable) et que la mémoire le permet, une courte session reprend l'entraînement de l'adaptateur candidat. Rien n'est mis en service. Si JARVIS est occupé, le cycle est sauté, sans rattrapage.
- **Chaque soir à 21 h (réglable), grande mise à jour.** Évaluation complète du candidat de la journée contre la version en service, rapport, puis une seule demande d'approbation sur le téléphone si les portes passent. Dès l'accord : installation par `release.py` (sauvegarde, contrôle, retour arrière automatique), application des skills approuvés, réindexation de la mémoire.
- **Chaque nuit, consolidation.** Entraînement long sur l'ensemble des données retenues, mêlées aux données générales ; il sert de point de départ au candidat du lendemain.
- **Pas de mise en service toutes les 2 heures.** Deux heures d'échanges donnent trop peu d'exemples pour un gain mesurable, l'entraînement ralentit JARVIS sur cette machine, et la validation au niveau 3 ferait jusqu'à 12 demandes par jour.

**Permissions des nouveaux types de mission**

| Type de mission | Niveau proposé | Raison |
| --- | --- | --- |
| `dataset_curate_v1` | 1 | Lit les données consenties, écrit en local |
| `train_adapter_v1` | 2 | Charge lourde, sans effet sur le service |
| `promote_adapter_v1` | 3 (approbation à chaque fois) | Change le comportement de JARVIS : le propriétaire valide chaque version (décidé le 14 décembre 2026) |

**Rôle de Claude et de ChatGPT.** En développement, Claude Code et Codex continuent sur des branches ; une tâche planifiée peut auditer chaque semaine les rapports de la boucle et proposer des correctifs en PR. En fonctionnement, aucun appel par défaut. Une escalade vers une API pour les questions trop difficiles est une exception réseau à décider ; ces réponses restent hors des jeux d'entraînement (règle 7).

**Tâches**

- [ ] Module `tooling/linux_preview/learning/` : collecte, curation, entraînement, évaluation, promotion, chacun derrière son type de mission.
- [ ] Chargement d'un adaptateur LoRA par A02 (llama.cpp le permet), ou fusion de l'adaptateur puis requantification. Choisir et justifier.
- [ ] Unité `deploy/linux/jarvis-learning.timer` pour le cycle de 2 heures et la nuit, plus une unité jarvis-update.timer pour la grande mise à jour du soir.
- [ ] Boucle complète prouvée en conteneur avant la tour, sur le 0,6B et un jeu synthétique : une promotion, un rejet et un retour arrière, chacun par un test.
- [ ] `docs/genesis-1.1/PROTOCOLE-ENTRAINEMENT.md` et mise à jour du tableau de `EVOLUTION-LEARNING-PLAN.md`.

**Livrable :** module, tests, unités, protocole, puis rapport du premier cycle réel sur la tour.

## Lot 7 — Interface, accès depuis le téléphone et notifications

Le lot 7 donne à JARVIS une interface de supervision soignée, joignable depuis le téléphone par un tunnel privé, avec des notifications.

- [ ] Tableau de bord web local, servi uniquement sur socket Unix ou `127.0.0.1` : santé, missions et objectifs, skills (brouillons à approuver), apprentissage (score de chaque version d'adaptateur, promotions, retours arrière), journal, autorisations (accorder, révoquer). Boutons pause et arrêt d'urgence toujours visibles.
- [ ] Direction visuelle : sombre et sobre, façon console de pilotage, reprenant la charte du Command Center Android (#47) pour que les deux interfaces se répondent. Maquettes validées par le propriétaire avant tout code.
- [ ] Accès téléphone par WireGuard (recommandé) ou SSH par clé, selon la décision du propriétaire. Aucun accès public. L'application Android #47 gagne un écran « Tour » qui lit le même état.
- [ ] Notifications vers le téléphone par le tunnel, sans service tiers : mission terminée, approbation demandée, adaptateur promu ou rejeté, alerte de santé.
- [ ] Toute action de l'interface passe par les commandes existantes de `missions.py`, sans chemin parallèle.

**Livrable :** tableau de bord et ses tests, captures d'écran, rapport `docs/genesis-1.1/LOT-7-INTERFACE.md`.

## Décisions du propriétaire et étapes physiques

Douze décisions reviennent au propriétaire ; Claude Code prépare chacune avec des mesures mais n'en tranche aucune.

| Décision | Options | Recommandation | Statut |
| --- | --- | --- | --- |
| Système de la tour | Linux seul, ou double démarrage avec Windows | Linux seul | À décider |
| Chiffrement du disque | LUKS à l'installation, ou aucun | LUKS | À décider |
| Modèle principal | Candidat 1 ou 2 du lot 2 | Selon le banc du lot 2 | À décider |
| Promotion des adaptateurs | Niveau 2 avec portes automatiques, ou niveau 3 | Niveau 3 : le propriétaire valide chaque version | Décidé |
| Entraînement du modèle principal | QLoRA hebdomadaire, carte graphique externe, ou aucun | Trancher après le lot 1 | À décider |
| Escalade vers Claude ou ChatGPT | Exception réseau autorisée, ou JARVIS entièrement local | Entièrement local au départ | À décider |
| Réponses externes dans l'entraînement | Exclues, ou incluses après vérification des conditions | Exclues | À décider |
| Accès depuis le téléphone | WireGuard, ou SSH par clé | WireGuard | À décider |
| Signature des versions | Clé hors ligne, ou SHA-256 seul | Clé hors ligne | À décider |
| Pile de PR #43 à #54 | Fusionner, ou garder en brouillon | Décider sur le plan du lot 0 | À décider |
| Doublon mémoire | CORE ou SERVICES comme référence | Selon l'ADR du lot 4 | À décider |
| Sept autres dépôts | Archiver en lecture seule, ou garder | Archiver après la vérification du lot 0 | À décider |

**Étapes physiques, à faire par le propriétaire**

- [ ] Installer Ubuntu LTS sur le SSD, avec chiffrement si décidé.
- [ ] Dans le BIOS, activer « Auto Power ON » : la tour démarre dès le retour du courant.
- [ ] Brancher la tour en Ethernet.
- [ ] Ajouter un second SSD NVMe (conseillé).
- [ ] Lancer la qualification du lot 1 et transmettre le rapport.
- [ ] Exécuter les seules commandes `sudo` autorisées : `loginctl enable-linger $USER` et l'installation des paquets listés par Claude Code (Vulkan, ROCm, outils de compilation).
- [ ] Provoquer les coupures de courant et suivre les campagnes de 24 h, 72 h et 7 jours.

## Rapport attendu et critères de mise en service

Claude Code rend `docs/genesis-1.1/GENESIS-1.1-REPORT.md`, au format du rapport GENESIS 1.0 : état par lot (VERT, JAUNE, ORANGE, ROUGE), fonctionnalités exécutées, simulées et non testées, tests réussis et échoués, risques résiduels, branches et commits, décisions en attente.

**GO pour la mise en service seulement si tout ce qui suit est vrai :**

- [ ] La tour redémarre seule après une coupure de courant, sans mission en double (lot 3).
- [ ] 72 heures sans incident ; 7 jours avant de déclarer la version stable.
- [ ] Le modèle principal respecte les seuils de latence et de mémoire fixés au lot 1 et validés par le propriétaire.
- [ ] La mémoire consentie côté serveur est au moins JAUNE (lot 4).
- [ ] Au moins un skill approuvé est rejoué automatiquement par un déclencheur (lot 5).
- [ ] Un cycle d'apprentissage complet a tourné sur la tour, avec une promotion ou un rejet motivé, et un retour arrière démontré (lot 6).
- [ ] Le téléphone accède à JARVIS par le tunnel choisi, sans aucun port public (lot 7).

Sinon : NO-GO, avec la liste exacte de ce qui manque.

## Sources

- [Rapport GENESIS 1.0](https://github.com/bubth720/JARVIS-UNIFIED/blob/genesis/lot-ab-autonomy-20261204/docs/genesis/GENESIS-1.0-REPORT.md), dépôt JARVIS-UNIFIED
- [Caractéristiques du GMKtec NucBox M6 Ultra](https://www.notebookcheck.net/GMK-NucBox-M6-Ultra-goes-global-as-new-affordable-mini-PC-with-eGPU-support.1091990.0.html), Notebookcheck
- [ROCm 10.2 et prise en charge de gfx1103](https://phoronix.com/news/AMD-ROCm-10.2), Phoronix, 18 novembre 2026
- [Modèles locaux pour 32 Go de RAM](https://pickzeal.com/blog/best-llm-32gb-ram/), Pickzeal
- [Entraînement dans llama.cpp](https://sources.debian.org/src/llama.cpp/8064%2Bdfsg-1/examples/training/README.md), README du projet
