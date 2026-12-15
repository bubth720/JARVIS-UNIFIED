# GENESIS 1.1 — Lot 1 : qualification de la tour (préparation)

## Statut

**ROUGE (non exécuté).** La préparation est faite et testée en conteneur, mais aucune mesure n'a été prise sur la GMKtec NucBox M6 Ultra (Ryzen 5 7640HS, Radeon 760M gfx1103, 32 Go DDR5, NVMe 512 Go). Chaque case ci-dessous est cochée **par le propriétaire, sur la tour**. Rien n'est déclaré fait par avance.

## Outils préparés

| Outil | Ce qu'il fait | Preuve en conteneur |
|---|---|---|
| `jarvis-linux doctor` (`tower_check.py`) | Système, modèle de CPU, AVX2 et AVX-512, profil CPU conseillé, Vulkan (`vulkaninfo --summary`), ROCm (`rocminfo`), RAM, disque, température. Toujours `qualified: false`. | `test_tower_check.py` (4 tests) ; sortie réelle du conteneur : Xeon AVX-512 → profil `native`, Vulkan et ROCm absents, capteur thermique absent |
| `JARVIS_LINUX_CPU_PROFILE=native` | A02 force `GGML_NATIVE=OFF`, donc `standard` s'arrête à AVX2. `native` active `AVX512`, `VBMI`, `VNNI` et `BF16`, tous présents sur Zen 4. | Compilation A02 réelle en `native` dans le conteneur (voir `SMOKE-LLM-SERVE-20261215.md`) |
| `JARVIS_LINUX_GPU=vulkan` | Ajoute `-DGGML_VULKAN=ON` (Radeon 760M par Vulkan). Demande les en-têtes Vulkan et `glslc`. | Non compilé : pas de Vulkan dans le conteneur |
| `campaign.py endurance` | Relevés de santé, mémoire résidente, température et latence pendant 24 h, 72 h ou 7 jours | `test_deploy.py` (version raccourcie, jamais marquée complète) |
| Boucle réelle (`test_learning_real.py`) | Banc d'entraînement LoRA mesuré : secondes, perte, portes | Mesuré sur 0,6B en conteneur (`SMOKE-LEARNING-20261215.md`) |

## Liste de qualification (sur la tour)

Commandes en compte utilisateur. Seules exceptions de la mission en `sudo` : `loginctl enable-linger $USER` et l'installation de paquets.

1. [ ] Installer Ubuntu LTS avec chiffrement LUKS (voir `LOT-4-MEMOIRE.md`).
2. [ ] `sudo apt install openjdk-21-jdk cmake g++ git python3-venv vulkan-tools mesa-vulkan-drivers libvulkan-dev glslc`
3. [ ] `bash tooling/linux_preview/jarvis-linux doctor > doctor.json` et vérifier :
   - `cpu.avx512` contient `avx512f` ;
   - `recommended_cpu_profile` vaut `native` ;
   - `vulkan_devices` contient la Radeon 760M ;
   - la RAM est d'environ 30 000 Mio ;
   - le capteur thermique est `found` (k10temp).
4. [ ] `rocminfo` : facultatif. ROCm ne prend pas officiellement en charge gfx1103 ; noter le résultat sans contourner.
5. [ ] Compiler les trois variantes et noter les durées :
   - `standard` ;
   - `JARVIS_LINUX_CPU_PROFILE=native` ;
   - `JARVIS_LINUX_GPU=vulkan`.
6. [ ] Banc d'inférence : 1,7B, mêmes 4 questions qu'en `SMOKE-GENESIS-20261204.md`, trois passages par variante. Relever le temps par question et la RSS maximale. A02 tourne avec un seul thread et un contexte de 768 : c'est une limite du moteur, pas du matériel (voir `LOT-2-MODELE.md`).
7. [ ] Banc d'entraînement :
   - élève 1,7B, `test_learning_real.py` en mode `short` et en mode `night` ;
   - relever les secondes, la RAM maximale et la température maximale.
   - Le 4B n'est lancé qu'avec un accord écrit, car il demande environ 20 Gio.
8. [ ] Endurance thermique : pendant 1 h d'entraînement, `campaign.py endurance 24 mesures.jsonl --interval 60` interrompu après 1 h. La température maximale doit rester sous 85 °C, sinon la garde suspend l'entraînement.
9. [ ] `systemctl --user` : installer les unités et `loginctl enable-linger $USER`, puis redémarrer et vérifier que tout est `active` (voir `CAMPAGNE-ENDURANCE.md`).
10. [ ] Écrire `~/.local/share/jarvis/state/tower-qualified.json`, avec la date et les résultats, **seulement si** tous les points ci-dessus sont cochés. `jarvis-health` passe alors `qualified_hardware` à `true`.
