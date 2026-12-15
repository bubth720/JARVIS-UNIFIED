# GENESIS 1.1 — Lot 2 : modèle principal (préparation)

## Statut

| Élément | Statut |
|---|---|
| Service résident 1,7B ou 0,6B | **JAUNE** (réel en conteneur avec le 0,6B) |
| Modèles MoE et 4B | **ROUGE** : bloqués par A02, décision du propriétaire requise |

## Catalogue (`tooling/linux_preview/models-linux.json`)

Tous les candidats sont épinglés par révision Hugging Face et SHA-256 ; tous sont sous licence `apache-2.0` d'après leur fiche, à relire avant usage. Tous sont reconnus par le llama.cpp épinglé `1b70350`.

| Alias | Fichier | Taille | Architecture | Mémoire estimée | A02 actuel |
|---|---|---|---|---|---|
| `0.6b` | Qwen3-0.6B-Q4_K_M | 0,40 Go | qwen3 | ≈ 0,6 Gio | Accepté |
| `1.7b` | Qwen3-1.7B-Q4_K_M | 1,11 Go | qwen3 | ≈ 1,9 Gio | Accepté (repli et élève par défaut) |
| `4b` | Qwen3-4B-Q4_K_M (`22c9fc8a`) | 2,50 Go | qwen3 | ≈ 3,5 Gio | **Refusé** (> 2 Gio) |
| `gemma4-26b` | gemma-4-26B-A4B-it-UD-Q4_K_M (`c099eb48`) | 16,9 Go | gemma4 (MoE, environ 4B actifs) | ≈ 18 Gio | **Refusé** |
| `qwen3.6-35b` | Qwen3.6-35B-A3B-UD-Q4_K_M (`a483e9e6`) | 22,1 Go | qwen35moe (MoE, environ 3B actifs) | ≈ 24 Gio, à la limite de 32 Go | **Refusé** |

`JARVIS_LINUX_MODEL` accepte ces alias. Pour les trois derniers, le lanceur s'arrête avec le code 4 et un message explicite, au lieu de tenter un chargement.

## Le blocage : A02 a été conçu pour Android

`modules/llm/a02/native/a02_snapshot.h` impose `kMaxModelBytes = 2 Gio`. `LinuxPreview.java` fixe un contexte de 768 jetons, une sortie de 96 et **un seul thread**. Ces bornes protègent le téléphone. Sur la tour, elles empêchent les MoE et le 4B et laissent la plupart des cœurs inutilisés.

Options, à choisir par le propriétaire :

1. **Profil « tour » dans A02 (recommandé).**
   - Nouveaux plafonds (taille ≤ 24 Gio, contexte 8k, 8 threads) uniquement sous Linux, derrière un drapeau explicite, avec les mêmes contrôles d'empreinte.
   - Exige une modification du dépôt LLM, puis une mise à jour du verrou de sources.
   - C'est un changement de module, qui demande une autorisation.
2. **`llama-server` du llama.cpp épinglé, sur socket Unix.** Pas de modification d'A02, mais un second moteur à qualifier, et la compilation de l'interface web télécharge des fichiers (à désactiver).
3. **Rester sur le 1,7B** (aucun changement).

## Service résident (`jarvis-llm.service`)

- `llm_server.py auto` démarre `jarvis-linux serve`.
  - Ce nouveau mode de `LinuxConversation` n'a pas d'état entre requêtes, encadre les réponses en JSON et n'a pas de limite de 32 lignes. Le mode `chat` reste inchangé.
  - Le modèle reste chargé.
- Socket `$R/run/llm.sock` en 0600, dossier en 0700. **Aucun port TCP** (`RestrictAddressFamilies=AF_UNIX`).
- `Restart=on-failure`, `PrivateNetwork=yes`, `MemoryMax=4G`.
- Ordre de chargement :
  1. modèle promu (lot 6) ;
  2. `models/answer.json`, modèle principal ;
  3. le 1,7B en repli, en mode **dégradé** signalé à `jarvis-health`.
- Chaque requête met à jour `run/last-activity`, ce qui reporte l'entraînement court.
- `jarvis-autonomy.service` reste à `MemoryMax=512M`.

**Arbitre** (`autonomy/arbiter.py`) : un verrou non bloquant pour les charges lourdes (entraînement, évaluation, export, campagnes). Le modèle résident n'y entre pas. L'entraînement de nuit tourne avec `Nice=19`, et l'entraînement court attend 30 min d'inactivité.

## Banc de qualité française

Il réutilise les jeux fixes du lot 6 (`learning/data/general-fr-eval.jsonl`, sécurité, format d'outil) et la fonction `loop.measure`.

À mesurer sur la tour pour le 1,7B, puis pour chaque MoE autorisé, et à consigner dans `QUALIFICATION-TOUR.md` :
- [ ] 1,7B ;
- [ ] Gemma 4 26B A4B ;
- [ ] Qwen3.6 35B-A3B.
