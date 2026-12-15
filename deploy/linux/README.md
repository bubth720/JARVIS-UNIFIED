# JARVIS sur une tour Linux dédiée : installation, mise à jour, restauration

**Rien n'est installé par le dépôt.** Les étapes ci-dessous sont à exécuter par le
propriétaire, sur sa machine, sous un compte **sans privilège**. Aucun port n'est ouvert.

## 1. Qualifier la tour (ne rien supposer de sa capacité)

```sh
nproc; lscpu | grep -E 'Model name|Flags' | cut -c1-200
free -m; df -h ~; cat /proc/loadavg
grep -o -w -E 'avx2|avx|sse4_2|fma' /proc/cpuinfo | sort -u   # sans avx2 : profil portable
python3 --version; java -version; cmake --version
```

Reporter les valeurs dans le rapport de qualification. Mesures réelles du moteur :

```sh
bash modules/llm/tools/prepare-native.sh            # étape connectée, séparée
bash tooling/linux_preview/jarvis-linux build       # ou JARVIS_LINUX_CPU_PROFILE=portable
/usr/bin/time -v bash tooling/linux_preview/jarvis-linux ask MODELE.gguf <<< 'Quelle est la capitale de la France ? Réponds en un mot.'
```

Relever : durée, `Maximum resident set size`, swap. Faire l'essai en 0,6B (`JARVIS_LINUX_MODEL=0.6b`) puis en 1,7B.

## 2. Installer une version

```sh
R=$HOME/.local/share/jarvis
python3 tooling/release/release.py verify DOSSIER_VERSION
python3 tooling/release/release.py install DOSSIER_VERSION --root "$R" --approved-by-owner
mkdir -p "$R/bin" ~/.config/systemd/user
install -m 755 deploy/linux/jarvis-autonomy-cycle "$R/bin/"
install -m 644 deploy/linux/jarvis-autonomy.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now jarvis-autonomy.timer
sudo loginctl enable-linger "$USER"     # démarrage au boot sans session ouverte : décision du propriétaire
```

Le service est **hors réseau** (`PrivateNetwork=yes`) et s'arrête après 330 s au plus. Il est
plafonné à 512 Mio et 50 % d'un cœur, et n'écrit que dans `$R/state`.

## 3. Autoriser puis superviser

```sh
Q="python3 $R/current/autonomy/fiche_queue.py --db $R/state/missions.sqlite3"
$Q grant --days 30                                     # sinon, aucun déclencheur ne crée de mission
printf 'Tour Eiffel\n' | $Q schedule --zim /chemin/wikipedia.zim --every-hours 24
$Q overview                                            # tableau de bord
$Q pause | $Q stop | $Q resume                         # suspension, arrêt d'urgence, reprise
journalctl --user -u jarvis-autonomy.service -n 50
```

## 4. Mise à jour, retour arrière, sauvegarde, restauration

```sh
python3 tooling/release/release.py install NOUVELLE_VERSION --root "$R" --approved-by-owner   # sauvegarde + contrôle + retour auto
python3 tooling/release/release.py rollback --root "$R"
$Q backup --to /support/externe/jarvis-$(date +%F).sqlite3
systemctl --user stop jarvis-autonomy.timer
$Q restore --from /support/externe/jarvis-AAAA-MM-JJ.sqlite3
systemctl --user start jarvis-autonomy.timer
```

## 5. Campagne d'acceptation (§20), à faire sur la tour

Toutes ces étapes demandent une intervention physique :

1. Démarrage au boot.
2. Coupure électrique, puis reprise sans doublon.
3. Arrêt du processus (`kill -9`) pendant une mission.
4. Disque presque plein.
5. Réseau coupé.
6. Autorisation expirée.
7. Archive ZIM modifiée.
8. Mise à jour, puis retour arrière.
9. Restauration depuis un support externe.

Campagne initiale de 24 h, puis 72 h, puis pilote de 7 jours.

**Non couvert à ce jour** :

- **Accès privé authentifié depuis Android** : aucun service réseau n'est livré. Il faut d'abord choisir l'option : réseau privé de type WireGuard, ou SSH avec clé matérielle.
- **Voix sur le serveur.**

## GENESIS 1.1 : service complet (non installé)

En plus du cycle d'autonomie, `deploy/linux/` fournit :
- `jarvis-llm.service`, le modèle résident sur socket Unix ;
- `jarvis-learning` et `jarvis-update`, la boucle d'apprentissage ;
- `jarvis-health`, la santé et les gardes ;
- `jarvis-backup`, la sauvegarde quotidienne vérifiée ;
- `campaign/campaign.py` : kill -9, coupure électrique et endurance de 24 h, 72 h ou 7 jours.

Toutes les unités sont hors réseau (`PrivateNetwork=yes`) et bornées en mémoire. Aucune n'ouvre de port. Ordre, gardes, installation et listes de contrôle : `docs/genesis-1.1/CAMPAGNE-ENDURANCE.md`. Préparation de la tour : `docs/genesis-1.1/QUALIFICATION-TOUR.md`.
