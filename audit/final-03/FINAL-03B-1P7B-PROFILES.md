# FINAL-03B — Profils du Qwen3 1,7B : 3 exécutions comparées, et APK candidate

- **Branche** : `feat/final-03b-android-candidate-20261129`. Commit de mesure : `5d168e8`.
- **Code applicatif** : inchangé ; seul le workflow d'étude a été modifié.
- **Plateforme** : émulateur Android 35 x86_64, 4 cœurs, 6 Gio, sur runner GitHub. **Ce n'est pas un téléphone.**
- **Banc identique** pour toutes les configurations :
  - 44 scénarios français (59 tours) ;
  - instruction réelle de l'application (ATHENA compacte) ;
  - plafond de sortie de 96 jetons ;
  - délai protégé de 90 s inchangé ;
  - un seul LLM par job.

## Exécutions

| Exécution | Run | Commit |
|---|---|---|
| E1 | [45900016272](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/45900016272) | `6e3dca8` |
| E2 | [46314781735](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46314781735) tentative 1 | `5d168e8` |
| E3 | [46314781735](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46314781735) tentative 2 | `5d168e8`, même code et même commit |

## Résultats bruts

Chaque cellule donne les valeurs pour E1 / E2 / E3 ; « — » signifie non exécuté.

| Config | Score /44 | 1er jeton p50 (ms) | 1er jeton p95 (ms) | Total p50 (ms) | Total p95 (ms) | Jetons/s méd. | RSS chargé (Mio) | Chargement (ms) | Stop → retour | Tours interrompus (délai 90 s) |
|---|---|---|---|---|---|---|---|---|---|---|
| **0.6B 768/1** (référence ÉCO) | 28 / 28 / 28 | 17150 / 21116 / 16309 | 26139 / 32069 / 25285 | 21378 / 26253 / 20252 | 29479 / 36064 / 28178 | 6.2 / 5.0 / 6.8 | 680 | 6079 / 9373 / 12191 | 1–2 ms | 0 / 0 / 0 |
| 1.7B 768/1 (ÉQUILIBRÉ) | 32 / 34 / 32 | 46596 / 39447 / 47321 | 68449 / 60179 / 69401 | 59250 / 49454 / 59816 | 85468 / 71997 / 85672 | 2.4 / 3.1 / 2.4 | 1357 | 10702 / 9734 / 10212 | 1–2 ms | **4 / 2 / 4** |
| **1.7B 1536/2 (PERFORMANCE)** | 35 / 35 / 35 | 30470 / 23918 / 23764 | 50122 / 39945 / 39023 | 38162 / 30283 / 29865 | 58294 / 47052 / 45828 | 3.8 / 4.5 / 4.6 | 1441 | 12147 / 10261 / 11039 | 1–2 ms | **0 / 0 / 0** |
| 1.7B 1536/4 | — / 35 / 35 | — / 23593 / 23776 | — / 38698 / 38829 | — / 29436 / 29476 | — / 44084 / 44503 | — / 4.9 / 4.8 | 1441 | — / 11293 / 10968 | 1–2 ms | — / 0 / 0 |
| 1.7B 1024/4 | — / 35 / 35 | — / 21058 / 25575 | — / 35053 / 41791 | — / 26237 / 31686 | — / 39980 / 47383 | — / 5.6 / 4.8 | 1385 | — / **34700 / 30431** | 1–7 ms | — / 0 / 0 |

- PSS chargé : environ 556 Mio pour le 0.6B, 1233 Mio pour le 1.7B en 768/1, 1260 Mio en 1024/4 et 1318 Mio en 1536/x.
- Après déchargement, le PSS revient à 82–92 Mio dans **tous** les cas (déchargement `CONFIRMED`).
- Thermique : état 0 partout ; l'émulateur ne simule pas la chauffe.

## Rapport au 0.6B de la même exécution

D'une machine CI à l'autre, le 0.6B varie de −23 % à +29 %. Je compare donc chaque configuration au 0.6B de **la même** exécution, avec le délai du 1er jeton en p50.

| Config | E1 | E2 | E3 |
|---|---|---|---|
| 1.7B 1536/2 | 1.78 | 1.13 | 1.46 |
| 1.7B 1536/4 | — | 1.12 | 1.46 |
| 1.7B 1024/4 | — | 1.00 | 1.57 |
| 1.7B 768/1 | 2.72 | 1.87 | 2.90 |

## Conclusions, sans s'appuyer sur une seule exécution

1. **PERFORMANCE 1536/2 est confirmé** comme profil du 1.7B.
   - Score : 35/44 sur 3 exécutions sur 3.
   - **Aucun tour interrompu** sur 3 × 59 tours.
   - L'annulation est immédiate.
   - La mémoire est stable et libérée au déchargement.
2. **4 threads au lieu de 2 : pas de gain démontré.**
   - Dans la même exécution, l'écart sur le 1er jeton p50 est de −1,4 % (E2) et de +0,05 % (E3) ; le débit progresse de 4 à 9 %.
   - C'est dans le bruit, pour deux fois plus de cœurs sollicités : plus de chaleur et de batterie probables sur téléphone.
   - **Je ne change pas le profil.**
3. **1024/4 : rejeté.**
   - Les résultats sont incohérents : meilleur en E2, pire en E3.
   - Le chargement est environ 3 fois plus lent (30 à 35 s contre environ 11 s), et ce de façon reproductible.
4. **768/1 (ÉQUILIBRÉ) n'est pas adapté au 1.7B** : des tours sont interrompus par le délai protégé dans **chacune des 3 exécutions** (4, 2 et 4 tours sur 59).
   - Proposition, non appliquée : retirer le 1.7B du profil ÉQUILIBRÉ, ou faire correspondre ÉQUILIBRÉ à 1536/2.
   - Ce changement de catalogue est soumis à ton accord. Le 1.7B reste de toute façon **désactivé par défaut**.
5. **Le 0.6B (ÉCO) reste le modèle par défaut et le modèle de secours.** Aucun défaut n'est modifié, et aucune limite de sécurité n'est relevée.

## APK candidate pour les essais sur téléphone

| Candidate | Commit | Contenu | SHA-256 `app-release-unsigned.apk` | Preuve |
|---|---|---|---|---|
| **Recommandée** | `5db8f6b` (PR #35) | V3 qualifiée, ÉCO par défaut, 1.7B désactivé | `da766bec0d74c928fe7b6557cb6c173c89637c2f97573a2064224958aa3ef79f` | run [45908509940](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/45908509940) : 11/11 + 27/27 en API 29 et 35 ; identique dans 4 jobs. Artefact `next01-apk-candidate-5db8f6b…` jusqu'au 10/12/2026. |
| Alternative | `fc7e515` (PR #40) | idem + télémétrie EVOL-AUTO-01, désactivée | `e96d7d51d8d722ff4ca99b255c0c0def5bf981b6a488467e16303f598930e866` | run [46315357610](https://github.com/bubth720/JARVIS-UNIFIED/actions/runs/46315357610) : 11/11 + 27/27 en API 29 et 35 |

Les deux APK sont **non signées et non installées**. La signature et l'installation sont faites par toi, en suivant `audit/final-02/DEVICE-RECEPTION-PROTOCOL.md`.
