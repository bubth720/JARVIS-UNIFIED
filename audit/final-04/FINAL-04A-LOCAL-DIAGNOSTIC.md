# FINAL-04A — Réglage « Diagnostic local » (issue #42)

- **Dépôt** : `bubth720/JARVIS-UNIFIED`.
- **Branche** : `feat/final-04a-local-diagnostic-consent-20261130`, créée depuis `a1ef518` (PR #40).
- **Commit testé** : `36dfa3f`. Ce rapport est ajouté ensuite, sans toucher au code.
- **PR** : #43, en brouillon.
- **Ce qui n'a pas été fait** : aucune fusion dans `main`, aucune signature, aucune installation sur téléphone. Le 1.7B n'est pas activé par défaut et `mayExecute` reste `false`.

## Ce qui a été développé

| Élément | Fichier | Rôle |
|---|---|---|
| `LocalDiagnostic` | `app/src/main/java/fr/jarvis/v3/evolution/LocalDiagnostic.kt` | Activation possible seulement avec `ownerConfirmed=true`. Le consentement persiste après redémarrage. `disableAndErase()` supprime les fichiers puis vérifie qu'il n'en reste aucun (`Ok` seulement si 0). Toute erreur de stockage renvoie `Failed`, sans exception, et le réglage reste OFF. |
| `DiagnosticGate.blockReason` | `Diagnostics.kt` | Donne la raison explicite d'un refus : moins de 6 h depuis la dernière analyse, état thermique inconnu ou ≥ 2, batterie inconnue ou < 30 % hors charge. `mayRun` délègue à cette fonction et ses seuils sont **inchangés**. |
| Section « Diagnostic local » | `CommandCenter.kt` (onglet ÉVOLUTION) | Affiche l'état (DÉSACTIVÉ par défaut), le périmètre (« Rien n'est envoyé sur Internet »), les quotas (2000 événements · 256 Kio · 14 jours) et les données (`NO_DATA` quand il n'y en a pas). Activer ou effacer demande une confirmation explicite. L'analyse respecte la garde et le rapport ne propose rien d'exécutable. |
| Câblage | `ConvApp.kt` | Un seul `TelemetryStore`, porté par `LocalDiagnostic`. Il n'y a donc pas de second magasin. |

## Preuves

### Tests unitaires (JVM, Gradle local)

- **91/91** tests unitaires de l'application.
- Dont `LocalDiagnosticTest`, 6 tests :
  - OFF par défaut, sans activation implicite ;
  - le consentement persiste après redémarrage et l'effacement est vérifié ;
  - l'analyse est bloquée par la garde et jamais exécutable ;
  - les lignes corrompues ou étrangères sont rejetées ;
  - un stockage impossible ne lève pas d'exception et le réglage reste OFF ;
  - chaque refus de la garde donne sa raison.

### Émulateur, APK installée — run [46380621844](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46380621844) (`36dfa3f`)

| Contrôle | API 29 | API 35 |
|---|---|---|
| Garde-fous historiques INTERFACE @ `e6489bf` | ✅ (job commun) | ✅ |
| Garde-fous `run_emulator.sh` (19 scénarios) | ✅ | ✅ |
| Qualification V3, mode avion | **11/11** | **11/11** |
| Audits | **26/26** | **26/26** |
| `TelemetryDefaultTest` (OFF par défaut, sans réseau, borné) | PASS | PASS |
| `LocalDiagnosticConsentTest` (cycle ON/OFF complet par l'interface) | **PASS (4/4)** | **PASS (4/4)** |

Mesures de `diag-consent.json` :

| Mesure | API 29 | API 35 |
|---|---|---|
| Avant le consentement : activé, fichiers | false, 0 | false, 0 |
| Événements après un tour réel | 1 (114 octets) | 1 (114 octets) |
| Fichiers pendant l'activation | `consent`, `telemetry.jsonl` | idem |
| Données personnelles dans le journal (« Camille », « 4321 », « secret », texte du tour) | aucune : chaque ligne passe l'analyse stricte | aucune |
| Après effacement : activé, fichiers | false, **0** | false, **0** |
| Quota : 3000 écritures → conservés, octets | 1999, 147 926 (≤ 2000 et ≤ 256 Kio) | 1999, 147 926 |
| Coût moyen par événement | 990 µs | 1486 µs |
| Variation du PSS sur 3000 écritures | +22,8 Mio | −27,9 Mio |
| Refus de la garde | « appareil chaud (état thermique 3) » ; « batterie à 12 % (30 % minimum hors charge) » | idem |
| État final de l'application | OFF, 0 fichier | OFF, 0 fichier |

Notes de lecture :

- Le coût d'environ 1 ms par événement est négligeable : la télémétrie n'enregistre qu'**un événement par tour**, et un tour dure environ 30 s (1er jeton à 30,6 s sur API 29 et 30,8 s sur API 35, modèle 0.6B, émulateur).
- La variation du PSS change de signe d'un niveau d'API à l'autre (+23 / −28 Mio). C'est le bruit du ramasse-miettes de l'émulateur. **Je n'en conclus ni coût ni gain** sur une seule exécution.

### APK

- `app-release-unsigned.apk` : SHA-256 `897ba485b9470bee51a03cffa62c908aa46f494005addc9b1f402ab5eada0882`. L'empreinte est identique sur les deux jobs, la build est donc reproductible.
- Elle n'est **ni signée ni installée** sur téléphone.

## Corrections et incidents

- **Premier run** ([46370124062](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46370124062), `b0995d0`) : 2/4 en échec. Cause : Command Center restait ouvert après la relance de l'activité, car `V3Runtime.ui` est commun à tout le processus. L'élément `dest-command` n'était donc pas affiché.
- **Correction** (`36dfa3f`) :
  - le test remet le panneau à `NONE` avant de naviguer ;
  - un bloc `finally` désactive et efface le diagnostic si une assertion échoue.
- Le verdict reste **strict** (`OK (4 tests)` exigé) et aucun seuil n'a été modifié.
- **Correction documentaire** : il y a **26 audits**, pas 27. Les rapports `audit/final-02/*` de cette branche ont été corrigés : 27/27 devient 26/26 et 26/27 devient 25/26. Les branches #39, #40 et #41 portent encore l'ancien compte.

## NO-GO historiques, non masqués

- Sur cette PR, « Validate UNIFIED coordination », « UNI-08 U00 » et « FUSION-02 » restent **en échec**.
- La cause n'a pas changé : 8 liens cassés dans `modules/**`.
  - 3 sont exclus par conception.
  - 5 sont cassés en amont, dans les sources épinglées de CORE et de LLM (voir `audit/final-03/FINAL-03A-BLOCKING-LINKS.md`, PR #39).
- La branche ne contient pas les jobs à deux contextes de #39, et rien n'a été modifié pour faire passer ces contrôles.

## Non exécuté (rien n'est compté comme réussi)

- Le cycle ON/OFF n'a pas été joué sur un **téléphone réel**.
- La mesure de la consommation sur batterie réelle et du thermique réel n'a pas été faite : sur émulateur, la garde est testée avec des valeurs simulées.

## Risques résiduels

- Quand le diagnostic est activé, `telemetry.jsonl` contient des durées et des codes d'erreur, sans texte. Il est stocké dans `noBackupFilesDir` et exclu des sauvegardes.
- Le coût mesuré l'a été sur émulateur. Il reste à vérifier sur ARM.

## Prochaine action

- Valider la PR #43, avec ton accord.
- FINAL-04B (corriger les liens amont, sous validation) et FINAL-04C (étude 768/1) restent séparés.
