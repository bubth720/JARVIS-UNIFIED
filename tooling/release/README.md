# JARVIS : système de mise à jour (GENESIS §17)

`release.py` produit, vérifie, installe et annule des versions du moteur Linux
(`tooling/linux_preview`). Version de référence en préparation : voir `VERSION`
(`1.0.0-rc.1`). Elle ne devient `1.0.0` qu'après les critères d'acceptation du §20
sur la machine cible.

## Disposition d'une installation

```
ROOT/releases/<version>/   code seul, immuable
ROOT/current, ROOT/previous    liens atomiques (la dernière version stable reste conservée)
ROOT/state/                missions.sqlite3 (0700), jamais dans une version
ROOT/backups/              copie vérifiée de la base avant chaque installation
ROOT/updates.log           installations et retours arrière
```

## Cycle

1. Tests : la CI ou l'opérateur produit un rapport `{"passed": N, "failed": 0, "errors": 0}`.
2. `build --source tooling/linux_preview --version X.Y.Z --previous DOSSIER_PRECEDENT …`
   Le manifeste contient : version, provenance (commit), empreinte de l'archive et de chaque
   fichier, modifications, tests, dépendances, schéma de données, risques connus et
   instructions de retour arrière. La construction est **refusée** si un test échoue,
   si rien n'a changé (aucune mise à jour à vide) ou si la version n'augmente pas.
3. `verify DOSSIER` : contrôle de l'empreinte de l'archive et de son contenu.
4. `install DOSSIER --root ROOT --approved-by-owner` :
   - sauvegarde vérifiée de la base ;
   - bascule atomique ;
   - **contrôle réel** (le nouveau code ouvre la base et répond à `overview`) ;
   - en cas d'échec, retour arrière automatique.
5. `rollback --root ROOT` : retour à la version précédente. Si les données ont été migrées
   vers un schéma que l'ancien code ne lit pas, la sauvegarde prise avant l'installation est
   restaurée. La base plus récente est **mise de côté**, pas supprimée.

Aucune version produite par EVOLUTION ne peut contourner `--approved-by-owner` ni les tests
du manifeste. **Intégrité** : empreintes SHA-256. **Authenticité** : la signature par une
clé du propriétaire n'est pas encore en place ; décision à prendre.

Correctifs de sécurité urgents : même chaîne, avec une version `X.Y.(Z+1)` et un rapport de
tests limité aux suites concernées, mais **jamais sans** sauvegarde ni retour arrière.

Regroupement : un lot au maximum par semaine (#48).

Tests : `python3 -m pytest -q tooling/release/test_release.py` (code réel `c06dff2` → actuel).
