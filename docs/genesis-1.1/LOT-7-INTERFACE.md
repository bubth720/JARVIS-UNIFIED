# GENESIS 1.1 — Lot 7 : interface (maquettes uniquement)

## Statut

**ORANGE (maquette, non implémentée).** Cette phase ne contient aucun code d'interface, aucun serveur et aucune notification. Seule la maquette statique est livrée.

## Livrable

`docs/genesis-1.1/maquettes/tableau-de-bord.html` est une page autonome : pas de script, pas de ressource externe, boutons inactifs. Elle porte la mention « MAQUETTE ». Elle reprend la console sombre de l'interface Android (Command Center) :

| Rôle | Couleur |
|---|---|
| Fond (marine) | `#101C2C` |
| Panneaux | `#263B5A` |
| Accent | cyan `#83E9E1` |
| Texte | `#E4EEF8` |

## Principes retenus

1. **Accès local seulement.** Le tableau de bord écoute une socket Unix (comme `jarvis-llm`) ou `127.0.0.1`, jamais une interface publique. Le téléphone y accède par un tunnel **WireGuard** ou **SSH** avec clé. Le choix est au propriétaire et n'est pas encore fait.
2. **Pause et arrêt d'urgence toujours visibles.** Ils sont dans un en-tête fixe, sur toutes les vues.
3. **Aucune logique propre.** Chaque bouton appelle une commande existante : `fiche_queue.py`, qui expose `missions.py`, ainsi que `skills.py`, `loop.py` et `consented_memory.py`. Le moteur de permissions reste le seul juge. L'interface ne peut ni approuver à la place du propriétaire ni contourner un niveau.
4. **Six panneaux.**
   - Santé (`run/health.json`).
   - Missions (validation et refus).
   - Skills (approbation par empreinte, retour arrière).
   - Apprentissage (élève, modèle actif, rapport de 21 h, avis « à revoir », retour arrière).
   - Journal (codes seulement).
   - Autorisations (accorder ou révoquer, niveau 3 toujours par mission).
5. **Notifications.** Une seule par jour pour la demande d'accord de 21 h, plus les alertes de santé (`degraded`, garde déclenchée). Le canal est à décider : notification locale via le tunnel, ou SSH. Aucun service tiers et aucun contenu personnel dans la notification.

## Décisions attendues du propriétaire

- Canal d'accès distant : WireGuard ou SSH.
- Canal de notification.
- Socket Unix seule, avec un proxy local pour le navigateur, ou `127.0.0.1`.
