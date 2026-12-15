# GENESIS 1.1 — Lot 3 : service et campagnes d'endurance (préparation)

## Statut

| Élément | Statut |
|---|---|
| Unités, scripts et gardes | **JAUNE (testé en conteneur)** |
| Campagnes sur la tour | **ROUGE (non exécutées)** |

Aucune campagne n'est déclarée réussie sans son fichier de preuve.

## Unités (`deploy/linux/`, non installées)

| Unité | Rôle | Bornes |
|---|---|---|
| `jarvis-llm.service` | Modèle résident ; socket Unix `$R/run/llm.sock` (0600) ; aucun port | `Restart=on-failure`, `PrivateNetwork=yes`, `RestrictAddressFamilies=AF_UNIX`, `MemoryMax=4G` |
| `jarvis-autonomy.service` + `.timer` | Missions et skills toutes les 15 min | Inchangé : `MemoryMax=512M`, `CPUQuota=50%` |
| `jarvis-learning.service` + `.timer` | Cycle court toutes les 2 h ; consolidation la nuit | `Persistent=false` (pas de rattrapage), `Nice=19`, `MemoryMax=12G` |
| `jarvis-update.service` + `.timer` | 21 h : évaluation, rapport, une demande d'accord | `Persistent=false` |
| `jarvis-health.service` + `.timer` | Toutes les 5 min : documents `health-status` et gardes | `MemoryMax=128M` |
| `jarvis-backup.service` + `.timer` | Chaque jour à 4 h 30 : sauvegarde vérifiée, rotation 7 jours + 4 semaines | `Persistent=true` (rattrapée) |

**Ordre et mode dégradé.**
- `jarvis-learning` et `jarvis-update` démarrent après `jarvis-llm`. L'arbitre (`autonomy/arbiter.py`) n'admet qu'une charge lourde à la fois (entraînement, export, campagne) ; une charge occupée est sautée, jamais mise en file.
- `jarvis-llm` essaie dans l'ordre : le modèle promu (`learning/active.json`), puis `models/answer.json` (modèle principal, puis le 1,7B de repli).
- S'il charge un repli, il crée `run/llm-degraded` et la santé passe à `degraded`.

**Gardes (`health.py`, testées).**
- Disque libre sous 5 Gio : les missions sont mises en pause (`paused_by=disk_full`). Elles reprennent seules au-dessus de 8 Gio, mais seulement si la pause venait de la garde : une pause du propriétaire ne se lève jamais seule.
- CPU à 85 °C ou plus : l'entraînement est suspendu (`learning_hold=thermal`). Il reprend sous 75 °C.

**Installation.**
1. `release.py install --approved-by-owner`.
2. Copier `deploy/linux/*` dans `~/.config/systemd/user/` et les scripts `jarvis-*-cycle` dans `$R/bin/`.
3. `systemctl --user daemon-reload` puis `systemctl --user enable --now jarvis-llm.service jarvis-autonomy.timer jarvis-learning.timer jarvis-update.timer jarvis-health.timer jarvis-backup.timer`.
4. `loginctl enable-linger $USER` (sudo autorisé par la mission).

## Campagnes (`deploy/linux/campaign/campaign.py`)

| Campagne | Commande | Preuve attendue | Conteneur |
|---|---|---|---|
| kill -9 | `campaign.py kill9 k.json` | `passed: true` : mission reprise et terminée, sans doublon, intégrité `ok` | **Exécutée réellement** (vrai `SIGKILL` d'un vrai worker), avec un bail accéléré noté `accelerated_lease: true` ; sur la tour, sans `--fast` (attente réelle de 60 s) |
| Coupure électrique | `campaign.py snapshot avant.json`, couper le courant, redémarrer, puis `campaign.py verify avant.json apres.json` | Redémarrage réel (`boot_id` différent), intégrité, rien de perdu, rien bloqué en cours, unités `active` | Vérifié seulement à l'envers : sans redémarrage, `verify` échoue (`rebooted: false`) |
| 24 h | `campaign.py endurance 24 e24.jsonl --probe` | Résumé `complete: true`, `not_available` à 0, RSS stable, température maximale sous 85 °C | Mécanisme seulement : 2 s, `complete: false` |
| 72 h | `campaign.py endurance 72 e72.jsonl --probe` | Idem | Non exécutée |
| 7 jours | `campaign.py endurance 168 e168.jsonl --probe` | Idem, en plus de 7 sauvegardes quotidiennes vérifiées (`backup_daily.py check`) | Non exécutée |

Une campagne raccourcie (`--seconds`) n'est **jamais** marquée complète.

## Liste de contrôle (tour, propriétaire)

- [ ] kill -9 sans `--fast` : `passed: true`.
- [ ] Coupure électrique réelle : `verify` donne `passed: true`.
- [ ] 24 h : `complete: true`, aucune indisponibilité.
- [ ] 72 h.
- [ ] 7 jours, et `backup_daily.py check` entièrement `ok`.
- [ ] Une restauration d'une sauvegarde quotidienne (`fiche_queue.py restore`) a été essayée.
