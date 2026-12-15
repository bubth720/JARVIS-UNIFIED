# ADR-003 — Doublon mémoire : CORE (Android) et SERVICES (`Memory.java`)

- **Statut :** PROPOSÉ. Rien n'est supprimé ni désactivé. La décision appartient au propriétaire.
- **Date :** 2026-12-15 (GENESIS 1.1, lot 4).
- **Portée :** sémantique de la mémoire personnelle sur Android et sur le serveur Linux.

## Contexte

Le dépôt contient deux mémoires qui se recouvrent en partie.

| Point | CORE `memory/` (Android) | SERVICES `modules/memory/Memory.java` |
|---|---|---|
| Fichiers | `MemoryApprovalWorkflow`, `ConfirmedMemoryStore`, `MemoryRecallIndex`, `MemoryContextAssembler`, `MemoryExportService` | `shared-runtime/.../memory/Memory.java` |
| Consentement | texte exact affiché, fenêtre de 90 s, refus jamais persisté, même session | jeton Guard consommé ; pas de reçu sur le texte exact |
| Portées | GENERAL, PREFERENCE, SENSITIVE (jamais rappelée) | project, task, decision, preference ; pas de portée sensible |
| Échéance | optionnelle, et pas de rappel une fois échue | obligatoire |
| Rappel | fermé par défaut, exclusions par session, égalité → confirmation | recherche de sous-chaîne |
| Contexte modèle | bloc JSON `untrusted_data`, entrées omises entières, jamais tronquées | non prévu |
| Niveau de preuve | tests unitaires CORE ; interface #47 | tests unitaires SERVICES |

Les deux répondent à des besoins différents. CORE porte la **mémoire personnelle consentie**. SERVICES porte une **mémoire de travail** des modules (projets, tâches, décisions).

## Décision proposée

1. La sémantique de **CORE est la référence** pour toute mémoire personnelle, sur Android comme sur Linux. Le serveur Linux la reprend telle quelle dans `tooling/linux_preview/memory/consented_memory.py` (schéma 3 de la base des missions).
2. `Memory.java` (SERVICES) **reste en place**, cantonné à la mémoire de travail des modules. Il ne doit pas recevoir de données personnelles tant qu'il n'a ni reçu de consentement sur le texte exact ni portée sensible.
3. Un pont éventuel, si le propriétaire le veut, ira **de CORE vers SERVICES**, en lecture seule et entrée par entrée confirmée. Aucun export n'ira de SERVICES vers la mémoire personnelle.
4. L'apprentissage (lot 6) ne lit **que** les souvenirs CORE ou Linux qui ont reçu le second consentement « utilisable pour l'apprentissage ».

## Conséquences

- Le service n'est pas supprimé, l'API ne change pas et aucun test n'est retiré.
- Le portage Linux duplique la logique de CORE en Python. Le risque est une divergence entre les deux. Mesure : les tests Linux reprennent un par un les invariants de CORE (voir `LOT-4-MEMOIRE.md`), et toute évolution de CORE doit être reportée.
- La synchronisation Android ↔ serveur reste ROUGE : pas de canal privé (WireGuard ou SSH) et aucune décision prise.

## Options écartées

- **Fusionner SERVICES dans CORE.** Écarté car cela supprimerait une fonction existante ; cela exige l'accord du propriétaire.
- **Prendre SERVICES comme référence.** Écarté car SERVICES n'a ni reçu sur le texte exact ni portée sensible, ce qui est contraire aux invariants de la mission.

## Décision du propriétaire

- [ ] J'accepte la proposition.
- [ ] Je la refuse ou la modifie : ………
