# Lot M — Moteur « profil tour » : vitesse et gros modèle

16 décembre 2026 · branche `genesis/1.2-pandore` · plateforme : conteneur cloud Linux x86_64, 4 vCPU, sans GPU · **la tour n'a pas été utilisée**

**Statut : ORANGE.** Le code est fait et testé, avec un vrai modèle (Qwen3 0,6B). Mais aucune des cibles de la mission n'a été mesurée sur la tour : 1,7B en moins de 3 s, premier mot en moins de 1 s, Gemma 4 avec premier mot en moins de 2 s. Gemma 4 n'a jamais été chargé. Vulkan n'a pas été compilé.

## 1. Ce qui a été construit

### Profil `tower` d'A02, séparé du profil téléphone

Le profil téléphone n'a pas bougé. Les fichiers natifs épinglés par le verrou V1 (`modules/interface/labs/v1/sources.json`) restent identiques à l'octet près : `CMakeLists.txt`, `a02_bridge.cpp`, `a02_output_policy.h`, `a02_sha256.h` et `a02_snapshot.h`. Le moteur protégé de `modules/llm/app` n'est pas touché non plus. Le profil tour vit dans des fichiers à part :

| Fichier | Rôle |
| --- | --- |
| `modules/llm/a02/native/tower/CMakeLists.txt` | Projet CMake séparé. Il s'arrête en erreur hors Linux et compile `a02_tower_bridge.cpp` avec `JARVIS_A02_TOWER=1` |
| `a02_tower_bridge.cpp` | Inclut `a02_bridge.cpp` inchangé, puis ajoute les points d'entrée JNI `loadSealedFdTower`, `beginTower`, `cachedTokens`, `generateStreamTurnsTower`, `unloadTower` et `destroyTower` |
| `a02_tower_snapshot.h` | Copie scellée avec le plafond tour (24 Gio) : mêmes contrôles de taille, de SHA-256 et de métadonnées GGUF |
| `a02_tower.h` | Contexte jusqu'à 8 192 (multiple de 256), 1 à 16 threads (6 par défaut), flux par morceaux, cache du préfixe |

Les bornes refusées sont testées :

- une échéance de moins de 1 s ou de plus de 15 min ;
- un contexte de plus de 8 192 ;
- 0 ou plus de 16 threads ;
- un modèle de plus de 24 Gio ;
- une mauvaise empreinte ;
- un GGUF malformé ;
- une demande de cache sans chargement tour.

Un handle téléphone qui passe par une entrée tour est refusé (`A02_NOT_A_TOWER_ENGINE`), et l'entrée téléphone garde son plafond de 2 Gio.

Le correctif pour le dépôt source JARVIS-LLM est fourni sous forme de fichier, `patch-jarvis-llm-profil-tour.diff` (9 fichiers, uniquement des ajouts). Il **n'est pas poussé** : c'est une source externe, et il faut l'accord du propriétaire.

### Le reste du lot

- **Flux :** `LinuxConversation` (mode `serve`) accepte une requête JSON par ligne, contenant `prompt`, `system`, `stream` et `max_tokens`. Il renvoie des lignes `{"delta"}`, puis une ligne finale avec `first_token_ms`, `chunks`, `prompt_tokens` et `cached_tokens`. `jarvis-llm` relaie ces deltas sur sa socket privée. Les requêtes GENESIS 1.1, en texte brut, gardent exactement le même comportement.
- **Cache de la consigne :** l'état A02 garde les jetons du dernier échange. Le préfixe commun (règles fixes et consigne de Pandore) n'est pas recalculé.
- **Deux vitesses :** `router.py` applique une règle déterministe et réglable (`$R/state/routing.json`, bornes vérifiées).
  - Une demande longue (≥ 280 caractères) ou contenant un mot de profondeur (« analyse », « compare », « étape par étape »…) va vers Gemma 4.
  - La voix reste toujours sur le 1,7B.
  - Sans modèle profond chargé, tout repasse sur le 1,7B.
- **Deux modèles résidents :** `llm_server.Residents`. Le modèle profond est déchargé tant qu'un travail `train*` tient l'arbitre, puis rechargé en arrière-plan ensuite (marqueur `run/llm-deep-unloaded`). `jarvis-llm.service` passe à `MemoryHigh=24G` et `MemoryMax=26G`.
- **Banc :** `jarvis-linux bench` (`bench.py`) mesure le chargement, le premier mot à froid et à chaud, les morceaux par seconde, la RAM maximale et la température. Il croise plusieurs modèles, threads (4, 6, 8, 12), CPU ou Vulkan et puissance déclarée. Le champ `where` indique « machine non qualifiée » hors de la tour qualifiée.

## 2. Mesures, faites en conteneur et pas sur la tour

Le modèle est Qwen3-0.6B-Q4_K_M (sha256 `ac2d9771…`). Le 1,7B et Gemma 4 ne sont pas mesurés ici. Preuves : `preuves/bench-conteneur-0.6b-tower.json` et `preuves/a02-tower-suite-conteneur.txt`.

| Threads | Chargement | Premier mot, à froid | Premier mot, à chaud (médiane) | Réponse complète, à chaud | Morceaux/s | RAM max |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 3,54 s | 1,58 s | 0,31 s | 1,44 s | 15,6 | 911 Mio |
| 2 | 3,57 s | 0,88 s | 0,17 s | 0,88 s | 24,3 | 911 Mio |
| 4 | 3,58 s | 0,49 s | **0,09 s** | 0,51 s | 43,8 | 913 Mio |

Le cache de la consigne fonctionne. Dans la suite JNI réelle, le premier mot passe de 666 ms (cache vide) à 111 ms (consigne en cache). Pour comparaison, le 0,6B en profil téléphone, sans cache, met 7,4 s avant le premier mot avec la consigne de Pandore (254 jetons), dans le même conteneur le 16 décembre.

Ce qu'on peut en déduire, sans pouvoir le conclure : le chemin flux + cache ramène le premier mot sous la seconde pour un petit modèle sur CPU. Le 1,7B est environ trois fois plus lourd ; il reste à mesurer sur les 8 cœurs de la tour.

## 3. Tests

| Suite | Résultat |
| --- | --- |
| `test-a02-tower.sh` (ctest `a02_snapshot` + `a02_tower_snapshot`, 17 contrôles JNI dont 5 avec le vrai 0,6B) | 2/2 + 17 PASS, rc=0 |
| `test-a02-native.sh` (profil téléphone, inchangé) | ctest + 12 PASS, rc=0 (`preuves/a02-phone-suite-conteneur.txt`) |
| `prepare_monorepo_sources.py` (verrou V1, 23 fichiers épinglés) | PASS |
| `tooling/monorepo/tests/test_genesis_overlay.py` (dont `test_frozen_phone_inputs_still_verify`) | 4 OK |
| `test_llm_server` (flux, aiguillage, déchargement pendant l'entraînement, socket privée) | 5 OK, 1 ignoré (`RealServe`, sur demande) |
| `deploy/linux` (unité `jarvis-llm` relevée) | 14 OK |

## 4. Reste à faire sur la tour

1. Copier Gemma 4 26B A4B (16,9 Go, sha256 `f2c28b3d…` du catalogue) et le 1,7B, en vérifiant les empreintes.
2. Lancer `jarvis-linux bench --model 1.7b=… --model gemma4-26b=… --threads 4,6,8,12 --gpu cpu,vulkan`, d'abord avec la puissance par défaut, puis à 35 et 45 W (réglage du BIOS par le propriétaire).
3. Compiler Vulkan (Radeon 760M) et ne le garder que s'il est plus rapide.
4. Vérifier la RAM réelle avec les deux modèles résidents, sous le plafond de 26 Gio, et le déchargement pendant une nuit d'entraînement.
5. Relire la licence de Gemma 4 : elle est déclarée Apache 2.0 sur la fiche, mais « à relire » dans le catalogue.
