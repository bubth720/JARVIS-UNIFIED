# F00 — Séparation : mémoire, savoir documentaire, diagnostic, sandbox, entraînement

Ce document est un plan, pas une implémentation. Il fixe les frontières à respecter par F06, F08 et F09.

| Couche | Ce qu'elle contient | Écrit par | Condition d'écriture | État au 21/11 |
|---|---|---|---|---|
| **Mémoire personnelle durable** | Faits et préférences de l'utilisateur | CORE (`MemoryApprovalWorkflow`, `ConfirmedMemoryStore`) | Texte exact présenté et **confirmé** par l'utilisateur ; l'absence de réponse vaut refus | Embarqué (mem-02 ⊂ CORE `5da9838`) ; tests émulateur h, b3, a5, g6 verts |
| **Savoir documentaire** | Documents importés, index FTS5, citations | NEXUS | Import explicite ; les documents restent des **sources**, jamais des consignes | Embarqué (pin `06ccf98`) ; F4, L, Q, R verts |
| **Diagnostic technique** | Mesures expurgées, incidents, comparaisons avant/après | EVOLUTION (lecture seule) | Sources de mesure autorisées par CORE ; aucune conversation | Code et 51 tests ; adaptateur CORE absent |
| **Proposition d'amélioration** | Diff, justification, preuves, risques, rollback | EVOLUTION | Dossier de revue uniquement ; aucune PR ni édition automatique | Format présent ; signature ED25519 synthétique |
| **Essai en sandbox** | Exécution d'un candidat sur une fixture éphémère | EVOLUTION, sur laboratoire qualifié | Sandbox **qualifiée** et autorisation spécifique avant le premier essai | **BLOCKED** : `SANDBOX_NOT_QUALIFIED` |
| **Déploiement** | Modification d'un module installé | Propriétaire | Porte d'approbation distincte de l'essai, jamais automatique | Hors périmètre |
| **Entraînement des poids** | Ajustement du LLM | Boucle Linux `tooling/linux_preview/learning/` (GENESIS 1.1, lot 6) | **Interdit sur Android**. Sur la tour : données consenties seulement (souvenirs « utilisables pour l'apprentissage », skills marqués, exemples du propriétaire ; IA externes exclues sans décision écrite) ; entraînement niveau 2 ; promotion **niveau 3, validée mission par mission** ; portes fixes ; retour arrière automatique sous 48 h | Au 15/12 : codé, 20 tests (promotion, rejet, retour arrière via moteur `fixture`) ; 4 essais PEFT réels sur 0,6B en conteneur, **tous rejetés par les portes** ; aucune promotion réelle ; tour non qualifiée (`docs/genesis-1.1/PROTOCOLE-ENTRAINEMENT.md`) |
| **Mémoire personnelle (serveur)** | Faits et préférences confirmés, côté Linux | `tooling/linux_preview/memory/` (GENESIS 1.1, lot 4) | Mêmes règles que CORE (texte exact, silence = refus, SENSITIVE jamais rappelée ni apprise) ; ADR-003 proposée | Au 15/12 : 24 tests en conteneur ; non synchronisée avec Android |
| **Skills** | Procédures versionnées approuvées | `tooling/linux_preview/skills/` (GENESIS 1.1, lot 5) | Brouillon inactif jusqu'à l'approbation de l'empreinte ; registre d'outils fermé ; niveau appliqué par le moteur | Au 15/12 : 18 tests (dont le pilote PDF réel) ; non installé sur la tour |

Invariants à tester en F09 :

- Aucun candidat rejeté n'est persisté.
- Une hypothèse n'est jamais promue en fait.
- Une mémoire révoquée ou expirée n'est plus rappelée.
- Le rappel fonctionne après redémarrage, sans fuite entre sessions.
- Les données sensibles sont exclues par défaut.
