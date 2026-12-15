# GENESIS 1.1 — Lot 4 : mémoire consentie côté serveur

## Statut

**JAUNE (testé en conteneur).** Le module est écrit et ses tests passent en conteneur. La mémoire n'est pas branchée au modèle résident (lot 2), ne tourne pas sur la tour et ne se synchronise pas avec Android.

## Livrables

| Élément | Emplacement |
|---|---|
| ADR du doublon | `docs/DECISIONS/ADR-003-MEMOIRE-DOUBLON-CORE-SERVICES.md` (PROPOSÉ ; rien supprimé) |
| Module | `tooling/linux_preview/memory/consented_memory.py` (bibliothèque + CLI propriétaire) |
| Tests | `tooling/linux_preview/memory/test_consented_memory.py` (24 tests) |
| Schéma | `autonomy/missions.py` → `SCHEMA_VERSION = 3`, tables `memories`, `memory_pending`, `memory_sessions` |

Les tables sont dans **la base des missions**. Les sauvegardes, vérifications, restaurations, mises à jour et retours arrière de `release.py` couvrent donc aussi la mémoire, sans second mécanisme.

## Invariants et preuves

| Invariant | Test |
|---|---|
| Seul le texte exact affiché est enregistré | `test_exact_text_only` |
| Le silence vaut refus (90 s) | `test_silence_is_refusal`, `test_expired_pending_purged_by_next_proposal` |
| Un refus n'est jamais persisté, même dans le fichier | `test_reject_never_persisted` |
| Une autre session ne peut pas valider ; candidat à usage unique | `test_other_session_cannot_approve`, `test_candidate_is_single_use` |
| Validation des entrées et quotas (32 en attente) | `test_input_validation`, `test_pending_quota` |
| Remplacement explicite ; révision périmée refusée | `test_preference_replacement_needs_replace`, `test_stale_revision_refused` |
| Rappel fermé par défaut, aucune fuite entre sessions | `test_closed_by_default_and_no_cross_session_leak`, `test_exclusion_is_per_session` |
| SENSITIVE jamais rappelé | `test_sensitive_never_recalled` |
| Suspendu, échu ou oublié : jamais rappelé | `test_suspended_expired_forgotten_never_recalled` |
| L'oubli efface aussi sur disque (`secure_delete`) | `test_forget_overwrites_on_disk` |
| Égalité lexicale → choix du propriétaire | `test_tie_needs_confirmation_then_selection` |
| Contexte cité `[M1]`, données non fiables, jamais tronqué | `test_context_block_cites_and_never_truncates` |
| Consentement « apprentissage » distinct | `test_learning_consent_is_distinct` |
| SENSITIVE jamais utilisable pour l'apprentissage | `test_sensitive_never_learnable` |
| Modifier le texte retire le consentement d'apprentissage | `test_edit_drops_learning_consent` |
| Suspendu ou échu : non exporté vers le lot 6 | `test_suspended_or_expired_not_exported` |
| Le journal ne contient jamais le texte | `test_journal_never_holds_memory_text` |
| Migration 2 → 3 : missions conservées, sauvegarde vérifiée | `test_schema_2_to_3_keeps_missions_and_backs_up` |
| CLI propriétaire | `test_cli_roundtrip` |

Le parcours réel de mise à jour `c06dff2` (schéma 0) → actuel (schéma 3) → retour arrière passe aussi (`tooling/release/test_release.py`).

**Changement de valeur attendue.** `test_release.py` comparait le schéma au littéral `2`. Il lit désormais `SCHEMA_VERSION` dans la source livrée (`CURRENT_SCHEMA`). L'assertion est aussi stricte qu'avant ; seule la valeur suit le passage au schéma 3.

**Correction d'un défaut latent.** L'ancienne migration renommait toujours `jobs` en `jobs_v1` et recopiait seulement les colonnes v1. Un simple passage à 3 aurait donc fait perdre les colonnes v2 (priorité, objectif, origine…). La migration procède maintenant par étapes (`version < 2`, puis `version < 3`), ce que prouve le test de migration.

## Rappel cité (comme Kiwix)

`context_block()` produit un bloc `{"kind": "confirmed_memory_data", "untrusted_data": true, "entries": [...]}`. Chaque entrée porte une citation `M1`, `M2`… et l'empreinte SHA-256 de son texte.

`build_prompt()` place la question, puis les souvenirs `[M1]`, puis les passages documentaires `[1]`. Les données y sont présentées comme des citations, jamais comme des consignes.

Le branchement dans `knowledge_ask.py` attend le modèle résident du lot 2. Il n'est pas fait dans cette phase.

## CLI propriétaire

```
python3 tooling/linux_preview/memory/consented_memory.py --db $R/state/missions.sqlite3 <commande>
  propose SESSION "texte" [--scope GENERAL|PREFERENCE|SENSITIVE] [--preference-key k]
  decide CANDIDAT SESSION "texte affiché" ACCEPT|REJECT|REPLACE
  learnable MEMOIRE "texte affiché" [--withdraw]
  open-session | close-session SESSION ; exclude SESSION MEMOIRE
  suspend | resume | forget MEMOIRE ; list ; recall SESSION "question" [--select ID ...]
```

## Chiffrement au repos (LUKS) — à faire sur la tour, non fait

La base contient du texte personnel en clair. Sa protection au repos repose sur le chiffrement du disque, que seul le propriétaire peut mettre en place.

1. **Installation neuve (recommandé).** Dans l'installateur Ubuntu LTS : « Fonctionnalités avancées » → « LVM et chiffrement ». Choisir une phrase de passe longue et la conserver hors de la tour.
2. **Installation existante.** Créer un volume chiffré dédié à `~/.local/share/jarvis` :
   ```
   sudo cryptsetup luksFormat /dev/<partition-dédiée>
   sudo cryptsetup open /dev/<partition-dédiée> jarvis
   sudo mkfs.ext4 /dev/mapper/jarvis
   ```
   Monter ensuite ce volume sur `~/.local/share/jarvis` et déclarer l'ouverture dans `/etc/crypttab`. Ces commandes demandent `sudo` et sortent de la liste autorisée par la mission : le propriétaire les exécute lui-même.
3. **Vérifications.**
   - `lsblk -f` affiche `crypto_LUKS` sous le volume.
   - `sudo cryptsetup status jarvis` indique `active`.
   - Les droits restent 0700 sur le dossier et 0600 sur les fichiers ; `missions.connect` les vérifie déjà.
4. **Sauvegardes.** Les copies produites par `release.py` héritent de leur support. Une sauvegarde copiée hors du volume chiffré doit l'être sur un support lui aussi chiffré.

État : **ROUGE (non exécuté)**, car c'est une étape physique sur la tour.

## Reste à faire

- Brancher le rappel dans `knowledge_ask` et le service `jarvis-llm` (lot 2).
- Synchroniser Android ↔ serveur, sur un canal privé à décider.
- Recevoir la décision du propriétaire sur l'ADR-003.
- Mettre en place LUKS sur la tour.
