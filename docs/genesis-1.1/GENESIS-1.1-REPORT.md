# JARVIS GENESIS 1.1 — Rapport de la phase « avant la tour » (15 décembre 2026)

**Verdict de mise en service : NO-GO.** Rien n'a été exécuté sur la tour, et les critères physiques restent ROUGES (§18). Cette phase couvre ce qui était demandé :
- lot 0 ;
- lots 4, 5 et 6 : code et tests en conteneur ;
- préparation des lots 1, 2 et 3 ;
- maquettes du lot 7.

Décisions appliquées :
- **promotion des adaptateurs au niveau 3** ;
- **élève 1,7B par défaut, 0,6B, 1,7B et 4B sélectionnables**.

Échelle des statuts :

| Statut | Sens |
|---|---|
| VERT | Prouvé par des tests réels sur la cible |
| JAUNE | Prouvé en conteneur ou en test |
| ORANGE | Partiel ou simulé |
| ROUGE | Absent, non exécuté ou bloqué |

**Plateforme.** Conteneur cloud Ubuntu 24.04.5 LTS, Xeon 4 cœurs (AVX-512), 15 Gio, sans GPU, Python 3.13.18, OpenJDK 21. Ce n'est **pas** la GMKtec NucBox M6 Ultra.

**Incident de session.** Le conteneur a été remplacé pendant le lot 4. Le travail non poussé (schéma 3, module mémoire) a été recréé, en partie à partir de la transcription de session, puis poussé avant de continuer.

## 1. État général

| Domaine | Statut | Preuve ou raison |
|---|---|---|
| Lot 0 : consolidation (#59, pilote PDF, Kiwix, `docs/genesis-1.1/BRANCH-STATUS.csv`, plan de fusion #43–#54, archivage) | **JAUNE** | `LOT-0-CONSOLIDATION.md` ; aucune fusion vers `main` ni archivage effectués (décision du propriétaire) |
| Lot 4 : mémoire consentie serveur | **JAUNE** | 24 tests : texte exact, silence = refus, refus jamais persisté, rappel fermé par défaut, SENSITIVE jamais rappelée ni apprise, consentement d'apprentissage distinct, contexte cité `[M1]`, effacement sécurisé ; migration 2 → 3 |
| Lot 4 : ADR du doublon CORE / SERVICES | **ORANGE** (proposée) | `docs/DECISIONS/ADR-003-…` : CORE comme référence, SERVICES conservé ; rien n'est supprimé ; décision du propriétaire attendue |
| Lot 4 : chiffrement LUKS | **ROUGE** | Documenté (`LOT-4-MEMOIRE.md`), étape physique |
| Lot 4 : synchronisation Android ↔ serveur | **ROUGE** | Pas de canal privé choisi |
| Lot 5 : skills | **JAUNE** | 18 tests : registre fermé, niveau appliqué par le moteur, brouillon inactif, approbation par empreinte, versions et retour arrière, journal par étape et reprise, déclencheurs ; 2 exemples réels (fiche Kiwix, résumé PDF via SERVICES réel) |
| Lot 5 : exposition MCP | **ORANGE** | Évaluée ; non recommandée dans cette phase (`LOT-5-SKILLS.md`) |
| Lot 6 : boucle d'apprentissage | **JAUNE** | 20 tests (promotion, rejet, retour arrière, refus, silence, IA externes exclues, données personnelles exclues, gardes, pas de rattrapage) avec le moteur `fixture` |
| Lot 6 : entraînement réel | **JAUNE** (rejets réels) / **ROUGE** (promotion réelle) | 4 essais PEFT LoRA réels sur Qwen3 0,6B en conteneur. L'élève apprend les faits du propriétaire (jusqu'à 1,00), mais les portes rejettent chaque essai (régression générale et/ou sécurité < 100 %). **Aucune promotion réelle.** Chaîne fusion → GGUF Q4_K_M → chargement prouvée à part |
| Lot 6 : choix LoRA | **JAUNE** | Fusion puis requantification : A02 reste inchangé (`PROTOCOLE-ENTRAINEMENT.md`) |
| Lot 1 : qualification de la tour | **ROUGE** (préparée) | `doctor` étendu (AVX-512, Vulkan, ROCm, disque, thermique), profil `native` compilé et exécuté en conteneur, option Vulkan non compilée ; `QUALIFICATION-TOUR.md` |
| Lot 2 : service résident (1,7B et 0,6B) | **JAUNE** | `jarvis-llm` réel en conteneur : 0,6B chargé une fois, deux requêtes par socket Unix, mode dégradé réel signalé par la santé |
| Lot 2 : modèles MoE et 4B | **ROUGE** | Catalogués et épinglés, architectures reconnues par llama.cpp `1b70350`, mais **refusés par A02** (2 Gio maximum, 1 thread, contexte 768) ; décision requise (§19) |
| Lot 2 : banc de qualité français | **ORANGE** | Jeux fixes et mesure prêts ; mesures 1,7B et MoE sur la tour non faites |
| Lot 3 : unités, santé, gardes, sauvegarde | **JAUNE** | 13 tests de déploiement : unités hors réseau et bornées, aucun port, contrat `health-status` respecté, gardes disque et thermique, sauvegarde vérifiée avec rotation |
| Lot 3 : kill -9 | **JAUNE** | Vrai `SIGKILL` d'un vrai worker ; reprise sans perte ni doublon ; bail accéléré, noté dans la preuve |
| Lot 3 : coupure électrique, 24 h, 72 h, 7 jours | **ROUGE** | Scripts prêts ; une campagne raccourcie ou sans redémarrage n'est jamais déclarée réussie |
| Lot 7 : interface | **ORANGE** (maquette) | `maquettes/tableau-de-bord.html`, `LOT-7-INTERFACE.md` |
| Accès privé Android → tour | **ROUGE** | WireGuard ou SSH : non choisi |

## 2. Architecture obtenue (Linux)

```
systemd --user (rien n'est installé)
├─ jarvis-llm.service       llm_server.py → jarvis-linux serve → A02 (JNI, llama.cpp 1b70350)
│                           socket $R/run/llm.sock (0600), aucun port, mode dégradé
├─ jarvis-autonomy.timer    toutes les 15 min → fiche_queue.py → missions.py
│                           extractive_fiche_v1, skill_run_v1 (skills.py)
├─ jarvis-learning.timer    toutes les 2 h, nuit → learning/loop.py
│                           dataset_curate_v1 (niv. 1), train_adapter_v1 (niv. 2)
├─ jarvis-update.timer      21 h → évaluation, rapport, promote_adapter_v1 (niv. 3, accord par mission)
├─ jarvis-health.timer      toutes les 5 min → health.py (contrat health-status, gardes)
└─ jarvis-backup.timer      4 h 30 → backup_daily.py (vérification, rotation 7 jours + 4 semaines)
Une base SQLite, schéma 3 : missions, mémoire consentie, skills, adaptateurs, avis.
Arbitre : une seule charge lourde à la fois.
```

## 3. Composants réutilisés

- `missions.py` : niveaux, autorisations, déclencheurs, journal, sauvegarde et restauration.
- `release.py` : schéma lu depuis la source.
- `deploy/linux/` (GENESIS 1.0).
- A02 et `LinuxConversation`.
- `kiwix_search.py` et `validate_sources`.
- Pilote PDF SERVICES (`document-read`).
- Règles mémoire de CORE, portées telles quelles.
- llama.cpp épinglé (conversion et quantification).
- Catalogue des modèles existant.

## 4. Composants modifiés

| Fichier | Modification |
|---|---|
| `missions.py` | Schéma 3, migration par étapes (corrige une perte latente des colonnes v2), `secure_delete`, `skill_run_v1` et types d'apprentissage dans `KINDS`, niveau effectif du skill dans `decide()`, `claim(kinds=…, lease=…)`, `renew()` |
| `fiche_queue.py` | Table `HANDLERS` ; ne réclame que ses propres types |
| `LinuxConversation.java` | Mode `serve` optionnel ; `chat` inchangé |
| `jarvis-linux` | Commande `serve`, profil `native`, `JARVIS_LINUX_GPU=vulkan`, alias catalogués mais bloqués, empreinte et taille explicites pour un modèle promu |
| `tower_check.py` | Faits étendus, `qualified: false` |
| `test_release.py` | Le littéral `2` est remplacé par `CURRENT_SCHEMA`, lu depuis la source. C'est un **changement de valeur attendue**, pas un affaiblissement |

## 5. Nouvelles fonctionnalités

- `memory/consented_memory.py`
- `skills/skills.py` et ses 2 exemples
- `learning/` : `loop.py`, `backend_peft.py`, `fetch_student.py`, `students.json`, jeux fixes
- `llm_server.py`, `health.py`, `backup_daily.py`, `autonomy/arbiter.py`
- `models-linux.json`
- 6 services et 5 minuteries
- `campaign/campaign.py`
- ADR-003 et la maquette du lot 7

## 6. Fonctionnalités réellement exécutées (conteneur)

| Fonctionnalité | Résultat |
|---|---|
| LoRA PEFT sur Qwen3 0,6B | 4 essais, de 16 à 114 s d'entraînement |
| Évaluation réelle | Portes appliquées |
| Fusion et GGUF Q4_K_M | 20 s ; chargé par `llama-simple` |
| A02 `native` | Compilé avec AVX-512 en 84 s |
| `jarvis-llm` | Réel, modèle 0,6B, mode dégradé réel |
| Pilote PDF SERVICES | Compilé, 20/20 |
| Skill `resume-pdf` | Exécuté sur un vrai PDF |
| Skill `fiche-quotidienne` | Exécuté sur un vrai ZIM synthétique |
| kill -9 | Exécuté réellement |
| Migration | Schéma 0 (`c06dff2`) → 3, puis retour arrière |

Détails : `SMOKE-20261215.md`, `preuves/`.

## 7. Fonctionnalités simulées

- Moteur `fixture` de la boucle d'apprentissage. C'est un modèle qui mémorise, réservé aux tests, et marqué « fixture » dans tous ses résultats.
- Moteur factice du test de protocole de `jarvis-llm`.
- Bail accéléré de la campagne kill -9 en conteneur (`accelerated_lease: true`).

## 8. Fonctionnalités non testées

- Tour physique, démarrage au boot, `loginctl enable-linger`, coupure électrique, campagnes de 24 h, 72 h et 7 jours.
- Vulkan et ROCm.
- Élève 1,7B et 4B en entraînement.
- MoE.
- Promotion réelle.
- LUKS.
- Accès Android et notifications.
- Synchronisation de la mémoire.
- Exposition MCP.

## 9. Tests réussis (exécutés le 15 décembre 2026)

| Suite | Résultat |
|---|---|
| `validate_unified.py` (export propre) | OK : 5 contrats, 9 dépôts |
| `tests/` + `registry/tests/` | 64 |
| `backup_prototype/tests` (cryptography) | 30 |
| `tooling/linux_preview` (Kiwix, knowledge, modèle, profils, tour, PDF réel, document, devis, tableaux, serveur LLM) | 43, plus 1 sauté (réel, exécuté à part : 2/2) |
| `autonomy` (missions et file) | 21 |
| `memory` | 24 |
| `skills` | 18 (dont le PDF réel) |
| `learning` | 20, plus 1 sauté (réel, exécuté 4 fois) |
| `release` | 3 |
| `deploy/linux` | 13 |
| `evaluation` | 8 |
| **Suites GENESIS** | **150 réussis, 0 échec** (GENESIS 1.0 : 42/42, tous inclus) |
| Autres suites `tooling/` (arch01, campaign, final01, gpu_forge, integration ×6, legacy_context, monorepo, nexus, reuse, v1) | Inchangées par rapport au lot 0 |

## 10. Tests échoués ou non exécutés

- `research_b0` : 62/63, 1 erreur **préexistante**. Le test de préservation porte sur `.github/workflows/fusion-02.yml`, modifié avant cette mission (`d8cf774`). L'erreur est identique au lot 0.
- `test_import_manifest` : échoue seulement dans un export sans historique git, comme avant.
- Aucun test supprimé, désactivé ou affaibli. Le diff contre la base est fait d'ajouts, plus les 2 remplacements expliqués au §4 et au lot 0.

## 11. Risques résiduels

- **Petit élève et sécurité.** Le 0,6B affiné devient perméable aux injections et oublie une partie de la culture générale. Les portes le bloquent, mais la promotion réelle reste à démontrer sur le 1,7B.
- **Portage mémoire en double.** Le portage Python peut diverger de CORE ; les tests en miroir réduisent ce risque.
- **Contraintes systemd non éprouvées.** `RestrictAddressFamilies=AF_UNIX` et `PrivateNetwork` n'ont pas été testés avec la JVM sur la tour.
- **Mémoire de la 4B.** L'entraînement du 4B (≈ 20 Gio) n'est pas compatible avec `MemoryMax=12G` ; il n'est jamais lancé sans accord.
- **Exports volumineux.** Chaque promotion ajoute un GGUF de 0,4 à 1,1 Go. Les exports ne sont pas inclus dans la sauvegarde quotidienne ; seuls le pointeur et l'empreinte le sont.

## 12. Limitations matérielles

- **A02** : 2 Gio, 1 thread, contexte 768. Ces bornes, faites pour Android, bloquent les MoE et le 4B.
- **ROCm** ne prend pas officiellement en charge gfx1103 ; Vulkan est la voie GPU prévue.
- **Mémoire de la tour** : 32 Go. Qwen3.6 35B-A3B (≈ 24 Gio) laisse peu de marge pour l'entraînement simultané ; l'arbitre l'interdit.

## 13. Dépôts, branches, PR, commits

- **Dépôt** `bubth720/JARVIS-UNIFIED`, branche `genesis/1.1-mise-en-service`.
- **PR** brouillon vers `genesis/lot-ab-autonomy-20261204` (voir §20). Rien n'est fusionné vers `main`.
- **État de `main`** : `3c29d65` (#59), inchangé par cette mission.

| Commit | Objet |
|---|---|
| `2acdc35` … `27ee8eb` | Lot 0 : intégrations (#59, pilote PDF, Kiwix, #43, #41, rythme) |
| `e877847`, `11a254e` | Lot 0 : classification des branches, rapport de consolidation |
| `4dbe66f` | Lot 4 : mémoire consentie, ADR-003 |
| `d342fa2` | Lot 5 : skills |
| `2ff966a` | Lots 2, 3 et 6 : apprentissage, `jarvis-llm`, santé, sauvegarde, campagnes |
| `29eb082` | Documents et preuves réelles |

## 14. Preuves reproductibles

| Preuve | Où la trouver |
|---|---|
| Suites | Commandes du §9, depuis chaque dossier |
| Apprentissage réel | `test_learning_real.py` avec les variables décrites dans son en-tête |
| Serveur réel | `test_llm_server.py` (`JARVIS_LLM_TEST_MODEL`, `JARVIS_LINUX_BUILD_DIR`) |
| PDF réel | `JARVIS_PDF_TEST_BUILD_DIR` |
| Mesures brutes | `docs/genesis-1.1/preuves/*.json` |

### Garde « legacy-context » (CI de la PR #60)

La première CI de la PR #60 a échoué sur le garde d'historique : `audit/final-01/BRANCH-STATUS.csv`, `audit/final-01/EVOLUTION-LEARNING-PLAN.md` et `README.md` avaient été modifiés. Le garde n'a pas été touché. Ces fichiers sont revenus à leur version de référence et les mises à jour vivent désormais dans `docs/genesis-1.1/BRANCH-STATUS.csv` et `docs/genesis-1.1/EVOLUTION-LEARNING-PLAN-GENESIS.md`.

Le lien Kiwix ajouté au `README.md` par #57 (venu de `main`) n'est donc pas porté par cette branche ; il reste présent sur `main`.

## 15. à 17. Installation, mise à jour, restauration

| Sujet | Où |
|---|---|
| Installation | `CAMPAGNE-ENDURANCE.md` (unités), `PROTOCOLE-ENTRAINEMENT.md` (élève, environnement d'apprentissage, llama.cpp), `LOT-2-MODELE.md` (`models/answer.json`) |
| Mise à jour du code | `release.py` (inchangé) |
| Mise à jour du modèle | Promotion niveau 3 |
| Restauration | `fiche_queue.py restore` à partir de `backups/daily/` |

## 18. Étapes nécessitant une intervention physique (propriétaire)

1. Installer Ubuntu avec LUKS.
2. Dérouler la liste de `QUALIFICATION-TOUR.md`.
3. Installer les unités et `loginctl enable-linger`.
4. Campagnes : kill -9 sans accélération, coupure électrique réelle, 24 h, 72 h, 7 jours.
5. Bancs 1,7B : inférence et entraînement.
6. Restauration d'une sauvegarde quotidienne.

## 19. Autorisations et décisions nécessaires

1. **Modèle principal** :
   - profil « tour » dans A02 (modification du dépôt LLM) ;
   - ou `llama-server` sur socket Unix ;
   - ou rester sur le 1,7B.
2. **ADR-003** : accepter ou modifier.
3. **Accès distant et notifications** : WireGuard ou SSH.
4. **Autorisations limitées** de la boucle : `dataset_curate_v1` niveau 1, `train_adapter_v1` niveau 2.
5. **Réponses d'IA externes** : éventuelle décision écrite (exclues par défaut).
6. **Exposition MCP** : oui ou non (recommandation : non pour l'instant).
7. **Fusions** : plan de fusion de la pile #43–#54 et propositions d'archivage (`LOT-0-CONSOLIDATION.md`).

## 20. Rapport Codex

| Champ | Valeur |
|---|---|
| Module | UNIFIED (Linux : missions, mémoire, skills, apprentissage, service, déploiement) |
| Mission | GENESIS 1.1, phase « avant la tour » |
| Dépôt | `bubth720/JARVIS-UNIFIED` |
| Branche | `genesis/1.1-mise-en-service` |
| SHA | Dernier commit de la branche (§13) |
| PR | Brouillon vers `genesis/lot-ab-autonomy-20261204` : #60, https://github.com/bubth720/JARVIS-UNIFIED/pull/60 (ouverte le 2026-12-15) |
| Intégrations confirmées | `main` (#59), pilote PDF SERVICES, `integration/kiwix-offline`, `integration/kiwix-tower-preflight`, #43, #41 |
| État de `main` | `3c29d65`, non modifié |
| Prochaine mission | Phase « sur la tour » : lot 1 (qualification), puis lots 2 et 3 selon les décisions du §19 ; promotion réelle sur le 1,7B ; lot 7 après le choix de l'accès distant |
