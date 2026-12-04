# JARVIS GENESIS 1.0 — Rapport des lots A à D (4 décembre 2026)

- **Branche** : `genesis/lot-ab-autonomy-20261204` (dépôt `bubth720/JARVIS-UNIFIED`).
- **Base** : tête de la pile existante `c06dff2` (#43 → #46 → #47 → #49 → #51 → #52 → #54). Rien n'a été repris de zéro.
- **Ce qui n'a pas été fait** : aucune fusion dans `main`, aucun déploiement, aucune installation ni signature sur téléphone, aucune dépense, aucun GPU, aucune modification du candidat Android #47.

**Verdict : NO-GO pour la mise en service.** Les lots A à D sont avancés sur Linux, mais le lot E exige la tour physique : démarrage au boot, coupure, 24 h, 72 h, 7 jours, et accès Android. Rien de cela n'a été exécuté.

Statuts utilisés :

- **VERT** : vérifié dans le périmètre annoncé.
- **JAUNE** : développé, qualification incomplète.
- **ORANGE** : partiel, expérimental ou simulé.
- **ROUGE** : absent ou bloqué.

Une quantité de tests n'est pas une maturité opérationnelle.

## 1. État général

| Domaine (§) | Statut | Preuve ou raison |
|---|---|---|
| Inférence réelle Linux, 1,7B (§3, §20) | **JAUNE** | 4/4 réponses correctes, environ 14 s, 1,9 Gio ; conteneur cloud et non la tour (`SMOKE-GENESIS-20261204.md`) |
| Inférence réelle Linux, 0,6B | **ORANGE** | Charge et répond après correction du lanceur, mais qualité insuffisante (« Je ne sais pas ») |
| Interchangeabilité du moteur (§3) | **JAUNE** | Un seul moteur A02, deux modèles sélectionnables ; empreinte, taille et classe vérifiées ; pas d'autre moteur |
| File de missions persistante, reprise sans doublon (§4) | **VERT** (Linux, tests réels) | 21 tests, dont une interruption SIGKILL réelle, la reprise et l'idempotence |
| Limite des 1 000 missions corrigée (§4, #53) | **VERT** (tests) | Le plafond porte sur les missions actives ; 1 000 terminées n'empêchent pas la 1001ᵉ ; déduplication maintenue |
| Rétention configurable avec aperçu, sans effacement par défaut | **VERT** (tests) | Aperçu, puis jeton de confirmation ; identifiants archivés pour la déduplication ; missions actives préservées |
| Objectifs : priorité, budget, échéance, réussite, arrêt, sous-objectifs | **JAUNE** | Tests réels ; pas encore de décomposition automatique par le modèle |
| Permissions 0 à 3 indépendantes du LLM (§14) | **JAUNE** | Code déterministe : refus par défaut, autorisation limitée à 90 jours et révocable, niveau 3 validé mission par mission, silence = expiration ; un seul type de mission enregistré |
| Pause et arrêt d'urgence (§4, §15) | **VERT** (tests) | Plus rien n'est réclamé ni créé ; seule l'action du propriétaire reprend |
| Déclencheurs récurrents bornés | **JAUNE** | Au moins 1 h, 20 au plus, quota de 50 par jour, idempotence par période, saut si la mémoire manque ; aucun déclencheur activé sur une vraie machine |
| Journal (§4) | **VERT** (tests) | Ajout seul ; codes sans contenu (vérifié par test) |
| Fonctionnement permanent (§16) | **ORANGE** | Unités systemd utilisateur hors réseau et bornées ; cycle prouvé depuis une version installée sans client ; **non installé**, démarrage au boot **non testé** |
| Mise à jour versionnée, retour arrière (§17) | **JAUNE** | Manifeste complet ; refus si tests en échec ou si rien ne change ; contrôle réel ; retour arrière automatique ; retour des données testé avec le code réel `c06dff2` → actuel ; signature d'authenticité absente |
| Sauvegarde et restauration (§16, §20) | **JAUNE** | Vérifiées en test (intégrité, base corrompue refusée, base remplacée conservée) ; pas sur support externe ni sur la tour |
| Migration de données versionnée (§17.5) | **VERT** (tests) | Schéma 0 → 2 avec sauvegarde préalable ; base d'une version plus récente refusée |
| Recherche locale sourcée, Kiwix (§10) | **JAUNE** | #51 et #54 sur des ZIM synthétiques ; pas sur Wikipédia complet |
| Diagnostic local (§6, §20) | **JAUNE** | FINAL-04A : cycle ON/OFF PASS sur API 29 et 35 en émulateur (run 46380621844) ; diagnostic Linux non raccordé |
| EVOLUTION : auto-correction et sandbox (§6.3) | **ORANGE** | Diagnostic et propositions uniquement (`mayExecute=false`) ; sandbox non qualifiée, conformément au §6.3 |
| Mémoire consentie sous Linux (§5) | **ROUGE** | Existe dans CORE (Android, qualifiée en émulateur), mais n'est pas raccordée au serveur |
| Conversation Android hors ligne | **JAUNE** | 11/11 + 26/26 sur API 29 et 35 en émulateur ; aucun appareil réel |
| Voix (§13) | **ORANGE** | Émulateur avec audio simulé seulement |
| Accès privé authentifié depuis Android (§15, §20) | **ROUGE** | Aucun service réseau livré ; choix d'architecture à valider (voir §19) |
| Finance, Administration, Business, Developer, Creative (§7–§12) | **ROUGE** | Lot F, après mise en service, comme le prévoit le §19 ; SERVICES (TableService, StructuredAnalyst, PDF) existe mais n'est pas raccordé au serveur |
| Profils ECO / STANDARD / ADVANCED / WORKSTATION (§18) | **ORANGE** | ÉCO et PERFORMANCE existent pour les modèles ; les seuils restent à mesurer sur la tour |

## 2. Architecture réelle obtenue

```mermaid
flowchart LR
  subgraph Android["Android V3 (candidat #47, hors ligne)"]
    UI[Command Center] --> CORE_A[CORE mémoire consentie]
    UI --> LLM_A[A02 0,6B ÉCO / 1,7B expérimental]
    UI --> NEXUS_A[NEXUS connaissances]
    UI --> DIAG[Diagnostic local FINAL-04A]
    UI --> PDF[SERVICES PDF #47]
  end
  subgraph Linux["Serveur Linux (pilote, non installé)"]
    TIMER[systemd timer 15 min] --> CYCLE[jarvis-autonomy-cycle]
    CYCLE --> ENGINE[missions.py : file, objectifs, permissions, journal, déclencheurs]
    ENGINE --> FICHE[fiche_queue.py : extractive_fiche_v1]
    FICHE --> KIWIX[kiwix_search.py : ZIM local, lecture seule]
    CLI[jarvis-linux ask/chat] --> A02[A02 natif : même moteur que Android]
    REL[release.py : versions, sauvegardes, retour arrière] --> ENGINE
  end
  Android -. "accès privé : ROUGE" .- Linux
```

L'**autorité centrale côté serveur** est `missions.py`. Toute action autonome passe par `add_mission` (permissions) puis par `claim` (pause, priorités). Aucun gestionnaire de mission ne peut modifier les autorisations : ce sont des commandes réservées au propriétaire. CORE (Kotlin) reste l'autorité côté Android. Leur unification relève de l'ADR F01-01 et demande ta décision.

## 3. Composants réutilisés

- File `fiche_queue.py` (#54) : même base, même CLI, mêmes identifiants. Ses 6 tests passent **sans modification**.
- `kiwix_search.py` (#51).
- Moteur A02 et catalogue `sources.json`.
- Lanceur `jarvis-linux` (#49, #52).
- Garde de ressources reprise de l'esprit de `evaluate.py` (MemAvailable).

## 4. Composants modifiés

- `fiche_queue.py` devient le gestionnaire du type `extractive_fiche_v1` au-dessus du moteur.
- `LinuxPreview.java` et `jarvis-linux` : déclaration de la classe du modèle (correctif).
- `test_linux_model_selection.py` : **une assertion ajoutée**, aucune retirée.

## 5. Nouvelles fonctionnalités

- `tooling/linux_preview/autonomy/missions.py`.
- `tooling/release/release.py`.
- `deploy/linux/` : unités, script de cycle, guide.
- `VERSION` (`1.0.0-rc.1`).

## 6. Fonctionnalités réellement exécutées

- Inférence 0,6B et 1,7B (conteneur Linux).
- Cycle autonome complet depuis une version installée : autorisation, déclencheur, tick, worker, fiche Kiwix, supervision.
- Migration réelle d'une base de schéma 0.
- Mise à jour du code `c06dff2` vers l'actuel, puis retour arrière avec restauration des données.
- Interruption réelle d'un worker (SIGKILL).
- FINAL-04A en émulateur API 29 et 35.

## 7. Fonctionnalités simulées

- Lanceur Java simulé dans `test_linux_model_selection.py`.
- Évaluateur avec un faux lanceur (`evaluate.py`).
- Audio des tests Android.
- Thermique et batterie dans la garde du diagnostic.
- Type de mission de niveau 3, injecté uniquement en test pour prouver la validation.

## 8. Fonctionnalités non testées

- Tour physique.
- Démarrage au boot (`systemctl --user`, `loginctl enable-linger`).
- Coupure électrique.
- 24 h, 72 h, 7 jours.
- Accès Android vers le serveur.
- Téléphone réel.
- ARM.
- Wikipédia complet.
- Disque plein et réseau coupé sur la tour.

## 9. Tests réussis (exécutés ici le 4 décembre 2026)

| Suite | Résultat |
|---|---|
| Recherche Kiwix | 5 |
| Sélection du modèle | 3 |
| Banc d'évaluation | 8 |
| File de fiches (inchangée) | 6 |
| Moteur de missions | 15 |
| Mises à jour | 3 |
| Déploiement | 2 |
| **Total** | **42/42** |

- `systemd-analyze verify` : OK.
- Android FINAL-04A : 11/11 + 26/26 + 2 suites EVOL sur API 29 et 35.

## 10. Tests échoués

- Aucun sur cette branche.
- Contrôles historiques « Validate / U00 / FUSION-02 » : toujours en **échec** sur #43 (5 liens en amont). #45 et #46 les traitent ; ils ne sont pas masqués ici.

## 11. Risques résiduels

- La base SQLite n'est **pas chiffrée** (§5) : elle repose sur le chiffrement du disque de la tour, à confirmer.
- Pas de signature d'authenticité des versions : intégrité SHA-256 seulement.
- Le 0,6B est de qualité insuffisante comme assistant.
- Doublon mémoire CORE / SERVICES `modules/memory` : rien n'a été supprimé ; l'arbitrage demande ta décision.
- L'unification de CORE Android et du moteur Linux n'est pas faite.

## 12. Limitations matérielles

- Seule mesure disponible : conteneur 4 vCPU / 15 Gio.
- 1,7B : pic de 1,9 Gio de RSS et environ 14 s par question à 1 thread.
- 0,6B : 555 Mio et environ 7,5 s.
- La capacité de la tour n'est **pas supposée** : voir le guide, étape 1.

## 13. Dépôts, branches, PR, commits

`bubth720/JARVIS-UNIFIED`, branche `genesis/lot-ab-autonomy-20261204` :

| Commit | Objet |
|---|---|
| `1dc1b80` | Moteur |
| `6f28428` | Mises à jour |
| `fdd34f1` | Déploiement |
| `02d045f` | Correctif 0,6B et preuves d'inférence |

- FINAL-04A : PR #43, rapport `d8ffb2a`.
- Pile reprise : #45, #46, #47, #49, #51, #52, #54.
- Issues de référence : #37, #48, #50, #53.

## 14. Preuves reproductibles

- Toutes les suites Python : `python3 -m pytest -q <fichier>` depuis le dossier du test. Elles utilisent de vraies archives ZIM synthétiques.
- Inférence : `tooling/linux_preview/README.md` et `SMOKE-GENESIS-20261204.md`.
- Android : run 46380621844.

## 15. à 17. Installation, mise à jour, restauration

Voir `deploy/linux/README.md` et `tooling/release/README.md`.

## 18. Étapes nécessitant une intervention physique

- Qualifier la tour (étape 1 du guide).
- Installer.
- Activer le démarrage au boot.
- Campagne de pannes.
- 24 h, 72 h, 7 jours.
- Sauvegarde sur support externe.
- Essais sur téléphone.

## 19. Autorisations nécessaires

1. Installer sur la tour et activer `loginctl enable-linger`.
2. **Choisir l'accès privé Android → serveur** : WireGuard, ou SSH par clé. Aucun accès public n'est envisagé.
3. Choisir une clé de signature des versions.
4. Fusionner, ou non, la pile de PR en brouillon.
5. Arbitrer le doublon mémoire (CORE contre SERVICES).
6. Ouvrir le lot F (finance, etc.) après mise en service.

## 20. Verdict

**NO-GO** pour la mise en service aujourd'hui. Il manque :

- la mesure sur la tour ;
- le démarrage au boot ;
- l'accès Android authentifié ;
- la mémoire consentie côté serveur ;
- les campagnes de 24 h et plus.

Les fondations Linux sont en place, testées et réversibles : moteur de missions, mises à jour, service et inférence réelle. Il reste à les qualifier sur la machine cible.
