# FINAL-03C — EVOLUTION AUTO-01 : télémétrie locale passive et diagnostic (issue #37)

- **Branche** : `feat/final-03c-evol-auto-01-20261129`. Commit de code : `fc7e515`.
- **PR** : #40 (brouillon).
- **Base** : PR #36 @ `4e6620e`.
- **Périmètre** : EVOL-AUTO-01 uniquement. AUTO-02 à AUTO-04 restent bloqués, conformément à l'issue.

## Ce qui est développé

| Élément | Fichier | Garanties |
|---|---|---|
| Événement de télémétrie | `evolution/Telemetry.kt` (`TelemetryEvent`) | **Aucun champ `String`**, vérifié par un test : seulement des enums fermés et des nombres bornés. Les erreurs deviennent un `ErrorCode`, le message est jeté. Analyseur de lignes strict : clés inconnues, doublons, injections et valeurs hors plage sont rejetés. |
| Stockage local | `TelemetryStore` | `noBackupFilesDir`. **OFF par défaut** : pas de fichier, pas d'écriture. `enable()` uniquement sur action explicite ; `disable()` arrête et supprime, avec vérification sur disque. Quotas 2 000 événements / 256 Kio, rétention 14 jours. Une erreur d'écriture ne perturbe jamais la conversation. |
| Diagnostic | `evolution/Diagnostics.kt` | p50/p95 (rang le plus proche), taux d'erreur et d'annulation, tendance PSS, thermique, stockage, batterie. `NO_DATA` est explicite : une donnée absente n'est jamais lue comme saine. |
| Anomalies → propositions | `Diagnostics.detect` / `propose` | Chaque proposition comporte symptôme, preuve, hypothèse, changement proposé, test, retour arrière, risque et confiance. **`mayExecute` est une constante `false`** : ni stockée, ni paramètre du constructeur, ce qu'un test vérifie. État : `PROPOSED_FOR_HUMAN_REVIEW`. Aucune proposition n'allonge le délai protégé de 90 s ni ne relâche une protection. |
| Rapport | `Diagnostics.report` | En français, uniquement des nombres et des codes, avec la mention « Aucune action n'est appliquée automatiquement ». |
| Fréquence minimale | `DiagnosticGate` | Au plus toutes les 6 h ; thermique < MODÉRÉ ; en charge ou batterie ≥ 30 %. État inconnu ⇒ pas d'exécution. |
| Interfaces futures | `IsolatedTestRunner`, `NotQualifiedSandbox`, `RollbackPlan` | Seule implémentation : `SANDBOX_NOT_QUALIFIED`. Le retour arrière est **décrit** (SHA-256 de la dernière APK qualifiée), jamais exécuté. |
| Branchement | `ConvSession` (`telemetry`), `ConvApp` (`telemetry`) | Seules les **mesures** de chaque échange terminé sont transmises : 1er texte, durée, interruption, code d'erreur, modèle, PSS, thermique. Le transfert se fait hors du thread principal. Sans effet quand la télémétrie est OFF (un seul test d'existence de fichier). Ni permission, ni réseau, ni service, ni second moteur, ni seuil modifié, ni interface utilisateur pour l'activer. |

## Tests

| Test | Niveau | Résultat |
|---|---|---|
| `EvolutionAuto01Test` : OFF par défaut, consentement et suppression, absence de texte libre, analyseur strict, lignes corrompues, quotas et rétention, anomalies sur des données de type FINAL-02, NO_DATA, centiles, fréquence, sandbox et retour arrière, propositions non exécutables, conversion d'un tour | JVM | **13/13 PASS** |
| Tests unitaires de l'application (Gradle `testDebugUnitTest`) | JVM | **85/85 PASS** (72 existants + 13) |
| Compilation des tests instrumentés | build | PASS |
| Campagne V3 API 29/35, run [46315357610](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46315357610) (`fc7e515`) | émulateur | **API 29 : 11/11 + 27/27 ; API 35 : 11/11 + 27/27** |
| Campagne V3 + `TelemetryDefaultTest` sur l'APK installée, run [46322335274](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46322335274) (`0b1f071`) | émulateur | **API 29 et API 35 : 11/11 + `telemetryDefaultOffNoNetworkBounded` PASS + 27/27.** La télémétrie de l'application est restée OFF : aucun fichier ni consentement écrit pendant toute la campagne. Aucune permission réseau. Le cycle ON/OFF sur un dossier isolé reste borné et supprime tout. |
| Télémétrie **ON** dans l'application réelle, sur un téléphone | appareil | **NOT_RUN** : aucune interface d'activation (décision du propriétaire) |

## Impact sur les performances (télémétrie OFF)

Mesure de l'audit m : 24 tours de conversation, médiane des 8 premiers / des 8 derniers tours, en ms.

| Commit | API 29 | API 35 |
|---|---|---|
| `5db8f6b` (avant AUTO-01) | 28268 / 28250 | 32678 / 32619 |
| `fc7e515` (AUTO-01) | 28389 / 28448 | 27797 / 27880 |
| `0b1f071` (AUTO-01 + test) | 32263 / 33723 | 33850 / 33211 |

- Les écarts, de −15 % à +14 %, vont dans les deux sens pour un **code applicatif identique** entre `fc7e515` et `0b1f071` : c'est la variabilité des machines CI.
- **Aucun impact mesurable n'est attribuable à la télémétrie OFF**, qui se limite à un test d'existence de fichier par tour.
- Croissance du PSS sur 24 tours : 1 à 20 Mio, du même ordre que la référence. Audit h4 : PASS dans tous les runs.
- L'APK release `e96d7d51…` est identique dans les 4 jobs de `fc7e515` et `0b1f071`, puisque seul le test change.

## Consommation

- **Télémétrie OFF (défaut)** : un `File.isFile` par tour terminé ; aucune écriture, aucun thread permanent.
- **Télémétrie ON** : une ligne JSON d'environ 100 octets par tour, plus un `Debug.getPss()`. Aucune mesure sur appareil.
- Diagnostic : calcul pur à la demande. La fréquence est limitée par `DiagnosticGate`.

## Prochaines étapes (pour décision)

1. Choisir comment l'activer : un réglage explicite « Diagnostic local » dans Command Center, avec suppression en un geste. C'est un changement d'interface, soumis à ton accord.
2. Écrire un test instrumenté avec la télémétrie ON (enregistrement, quotas, suppression) en API 29 et 35.
3. EVOL-AUTO-02 : lecture des rapports par EVOLUTION, avec JSON Schema des propositions et tests négatifs. Bloqué tant que la réception sur appareil (P1) et la migration CORE (P2) ne sont pas faites.
