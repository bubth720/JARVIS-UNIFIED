# Choisir les modules du pilote Linux

Pour une tour non qualifiée, démarrer avec `light`. Le profil n'est pas
déduit automatiquement de la RAM : le contrôle `doctor` donne des mesures,
pas une garantie de fonctionnement. Les profils ne lancent rien en arrière-plan.

```bash
export JARVIS_MODULE_PROFILE=light
bash tooling/linux_preview/jarvis-linux modules
bash tooling/linux_preview/jarvis-linux doctor --zim /chemin/wikipedia.zim
```

| Profil | Commandes autorisées si les dépendances sont prêtes |
| --- | --- |
| `light` | Diagnostic, recherche Wikipédia et extraits sans modèle ni JVM |
| `standard` | Idem, plus aperçus de documents, PDF, devis et tableaux locaux |
| `full` | Idem, plus compilation/inférence du modèle local et sélection 1,7B facultative dans Wikipédia |

`full` conserve le comportement du pilote existant lorsque la variable n'est
pas définie. Une commande bloquée par le profil renvoie le code 3 ; un profil
inconnu échoue au lieu d'activer des commandes. Un module autorisé n'est pas
nécessairement compilé ou qualifié. Ce mécanisme porte sur le lanceur, pas sur
l'installation systemd, les outils exécutés directement ou la sécurité du système.

## Ce qui est raccordé et ce qui ne l'est pas

- **Linux :** Wikipédia (index local), moteur LLM A02, et SERVICES
  (documents, extraits PDF, totaux TTC, CSV/JSON). Les commandes utilisent
  des fichiers choisis explicitement ; le modèle ne choisit pas les opérations.
- **Missions GENESIS :** file SQLite et cycle Linux distincts, à qualifier
  sur la tour. Pas de démarrage automatique, d'installation ou de changement
  des autorisations lié à ces profils.
- **NEXUS / EVOLUTION :** outils JVM distincts, pas raccordés à ce lanceur.
  Une recherche Kiwix ne valide pas NEXUS ; le journal de missions ne valide
  pas les diagnostics ou la correction de code par EVOLUTION.
- **CORE / VOICE / INTERFACE :** mémoire Android, voix et interface ne sont
  pas des services Linux disponibles. Pas de mémoire persistante consentie
  côté serveur, de contrôle Android privé, ni de commandes financières ou
  administratives exposées.

Voir [le guide SERVICES](PDF-PILOT.md) pour les commandes, les limites et la préparation.
