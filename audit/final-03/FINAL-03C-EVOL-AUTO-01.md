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
| Campagne V3 API 29/35 (non-régression, télémétrie OFF) | émulateur | run `46315357610`, voir ci-dessous |
| Télémétrie **ON** sur émulateur ou téléphone | émulateur / appareil | **NOT_RUN** : aucune interface d'activation dans cette phase |

## Consommation

- **Télémétrie OFF (défaut)** : un `File.isFile` par tour terminé ; aucune écriture, aucun thread permanent.
- **Télémétrie ON** : une ligne JSON d'environ 100 octets par tour, plus un `Debug.getPss()`. Aucune mesure sur appareil.
- Diagnostic : calcul pur à la demande. La fréquence est limitée par `DiagnosticGate`.

## Prochaines étapes (pour décision)

1. Choisir comment l'activer : un réglage explicite « Diagnostic local » dans Command Center, avec suppression en un geste. C'est un changement d'interface, soumis à ton accord.
2. Écrire un test instrumenté avec la télémétrie ON (enregistrement, quotas, suppression) en API 29 et 35.
3. EVOL-AUTO-02 : lecture des rapports par EVOLUTION, avec JSON Schema des propositions et tests négatifs. Bloqué tant que la réception sur appareil (P1) et la migration CORE (P2) ne sont pas faites.
