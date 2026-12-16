# Mission JARVIS GENESIS 1.2 — Pandore, voix, moteur tour et modules

15 décembre 2026 · mission rédigée avec le propriétaire

> Branche `genesis/1.2-pandore`, créée depuis `genesis/1.1-mise-en-service` (`078d95d`) avec ce seul fichier. Continuer dessus. Version vivante : https://claude.ai/artifact/C2xf9s16FUZFayy26bLF6T

## Objectif et point de départ

Cette mission rend JARVIS rapide sur la tour, donne naissance à Pandore (l'ancienne Athena) avec une voix plus vivante, ajoute des skills et ouvre les modules Finance et Administration. Elle part de la branche `genesis/1.1-mise-en-service` (PR #60, rapport `docs/genesis-1.1/GENESIS-1.1-REPORT.md`) et travaille sur une nouvelle branche `genesis/1.2-pandore`.

**Acquis de GENESIS 1.1 à réutiliser :** service modèle résident (`jarvis-llm`), missions et permissions, skills, boucle d'apprentissage, mémoire consentie, santé, sauvegarde, catalogue `models-linux.json`, moteur VOICE (`modules/voice/expressionRuntime`) et prototype Pocket TTS de JARVIS-VOICE.

**Décisions du propriétaire du 15 décembre 2026 :**

1. Priorité n°1 : réduire le temps de réponse. Le « profil tour » d'A02 est autorisé (option 1 du lot 2 de GENESIS 1.1).
2. Gros modèle visé : Gemma 4 26B A4B. Le 1,7B reste le modèle rapide et l'élève.
3. « Athena » devient « Pandore » partout où le nom est vivant (code, interface, voix, consignes).
4. La voix de Pandore reste celle que le propriétaire a créée à partir d'enregistrements. Le travail porte sur ses émotions, ses intonations et sa rapidité, pas sur une nouvelle voix.
5. Ordre des lots : M (moteur), P (Pandore), V (voix), S (skills), F (Finance et Administration). Business, Développement et Création viendront dans GENESIS 1.3.

## JARVIS et Pandore

JARVIS est le programme général : moteur, missions, modules, skills, mémoire. Pandore est celle à qui le propriétaire parle : une amie conseillère, avec sa personnalité et sa voix, qui a accès à tout JARVIS.

```mermaid
flowchart TD
  O[Propriétaire] <-- parle et écoute --> P[Pandore : amie conseillère, personnalité, voix]
  P <-- demande et rend compte --> J
  subgraph J[JARVIS, le programme général]
    M[Missions et permissions] 
    S[Skills]
    MO[Modules métier]
    L[Modèles de langue : 1,7B rapide, Gemma 4 profond]
    ME[Mémoire consentie]
    A[Apprentissage, sur approbation]
  end
```

Le propriétaire ne parle qu'à Pandore ; elle s'appuie sur les briques de JARVIS sans jamais dépasser leurs permissions.

- **Comme dans une grande entreprise :** JARVIS est l'entreprise et ses services ; Pandore est la conseillère personnelle du dirigeant. Elle comprend la demande, sollicite les bons services et rend compte.
- **Pandore n'a pas plus de droits que JARVIS.** Elle passe par le registre d'outils, les skills et les missions, aux mêmes niveaux de permission. Elle ne décide jamais seule d'une autorisation.
- **Une identité stable :** même personnalité, même voix et même mémoire consentie sur le téléphone et sur la tour.
- **Pas un chatbot :** elle se souvient de ce qui a été confirmé, propose, rappelle, prend des nouvelles et dit quand elle ne sait pas.

## Règles non négociables

Toutes les règles de GENESIS 1.1 (`docs/genesis-1.1/MISSION.md`) et d'`AGENTS.md` restent valables ; s'y ajoutent les suivantes.

1. **Branche `genesis/1.2-pandore`** créée depuis `genesis/1.1-mise-en-service`. PR en brouillon vers cette branche, jamais vers `main`.
2. **L'histoire n'est pas réécrite.** Les rapports, preuves, audits et CSV historiques gardent le nom « Athena ». Une note de correspondance « Athena = ancien nom de Pandore » est ajoutée dans `docs/genesis-1.2/`.
3. **Compatibilité ascendante.** Un profil, un style vocal ou un fichier enregistré sous l'ancien nom continue de se charger, puis est migré vers le nouveau nom avec sauvegarde préalable.
4. **Voix privée.** Les enregistrements, profils vocaux, modèles affinés et audios générés ne vont jamais dans Git, dans un journal ou dans une preuve publique. Les dépôts sont publics.
5. **Droits sur la voix.** On n'utilise que des enregistrements dont le propriétaire déclare avoir le droit d'usage, comme le fait déjà le prototype (`--authorized`). Usage privé uniquement.
6. **Aucune dépense** (location de GPU, abonnement) sans accord écrit du propriétaire, montant compris.
7. **Mesurer avant de conclure.** Toute promesse de vitesse ou de qualité vocale est mesurée (secondes, écoute à l'aveugle) et datée ; sinon elle est marquée ORANGE.
8. **Pandore ne contourne rien.** Ses actions passent par `missions.py` et les skills, avec les niveaux de permission existants.

## Lot M — Moteur « profil tour » : vitesse et gros modèle

Le lot M vise, sur la tour, une réponse courte du 1,7B en moins de 3 secondes avec un premier mot en moins de 1 seconde, et un premier mot de Gemma 4 en moins de 2 secondes. Ces cibles sont à confirmer par les mesures. Les 14 secondes du 4 décembre venaient d'un rechargement du modèle à chaque question, sur un seul thread, en conteneur ; le 0,6B résident répond déjà en 2,6 à 2,9 secondes sur un thread.

- [ ] **Profil `tower` dans A02** (`modules/llm`), activé seulement sous Linux par un drapeau explicite : modèle jusqu'à 24 Gio, contexte 8 192, threads réglables (6 par défaut), mêmes contrôles d'empreinte. Le profil Android ne change pas ; ses tests sont rejoués. Le verrou de sources est mis à jour.
- [ ] **Réponse en flux** : `jarvis-llm` envoie les mots au fur et à mesure, pour l'écran et pour la voix. Le délai du premier mot est mesuré.
- [ ] **Consigne de Pandore gardée en cache** : sa fiche de personnalité n'est pas recalculée à chaque message (état de session de llama.cpp).
- [ ] **Deux vitesses** : le 1,7B pour les échanges courts, la voix et les skills simples ; Gemma 4 pour les demandes longues ou difficiles. Règle d'aiguillage déterministe et réglable d'abord.
- [ ] **Deux modèles résidents** (environ 20 Gio) : l'arbitre décharge Gemma 4 pendant l'entraînement de nuit ; le plafond mémoire de `jarvis-llm.service` est relevé en conséquence.
- [ ] **Banc de vitesse** `jarvis-linux bench` : premier mot, mots par seconde, RAM et température, pour le 1,7B et Gemma 4 ; 4, 6, 8 et 12 threads ; CPU contre Vulkan ; puissance par défaut contre 35 à 45 W. Vulkan n'est gardé que s'il est plus rapide.

**Livrable :** profil `tower` et ses tests, banc, rapport `docs/genesis-1.2/LOT-M-MOTEUR.md`. Mesures réelles dès l'arrivée de la tour.

## Lot P — Pandore : renommage d'Athena et personnalité

Le lot P remplace « Athena » par « Pandore » dans tout ce qui vit encore et donne à Pandore une personnalité écrite et testée. Dans JARVIS-UNIFIED (branche GENESIS 1.1), 135 fichiers citent Athena ; les mentions vivantes sont dans `modules/interface` (avatar `AthenaAvatar`, `AthenaResources`), `modules/core` (`PersonaPreset.ATHENA`, profil « Athéna »), `modules/voice` (style `athena-v1`, fichiers `ATHENA-rendu`), `modules/nexus` et `modules/llm`.

- [ ] **Inventaire complet**, dans JARVIS-UNIFIED et dans les dépôts sources (JARVIS-INTERFACE, JARVIS-VOICE, dépôt CORE) : chaque mention « Athena », « Athéna » ou « ATHENA » est classée vivante (code, interface, consigne, ressource) ou historique (rapport, preuve, audit).
- [ ] **Renommage du vivant** : `PersonaPreset.PANDORE`, profil affiché « Pandore », style vocal `pandore-v1`, `PandoreAvatar`, `PandoreResources`, noms des fichiers exportés. Les anciens identifiants (`ATHENA`, `athena-v1`, archives privées Athena) restent lisibles et sont migrés avec sauvegarde.
- [ ] **Fiche de personnalité** `docs/genesis-1.2/PANDORE.md` : rôle (amie conseillère du propriétaire), ton, tutoiement ou vouvoiement, humour, valeurs, façon d'annoncer une mauvaise nouvelle ou de dire « je ne sais pas », limites. Ce qui reste à choisir est marqué « À décider ».
- [ ] **Consigne système** tirée de cette fiche : courte pour le 1,7B, complète pour Gemma 4.
- [ ] **Pandore orchestre JARVIS** : elle propose ou lance missions et skills via `missions.py`, dit ce qu'elle fait et demande l'accord prévu par le niveau.
- [ ] **Banc de personnalité** (15 à 30 situations), ajouté comme cinquième partie de l'évaluation du lot 6 : un adaptateur qui émousse la personnalité de Pandore est rejeté.
- [ ] **Émotion par phrase** : avec chaque réponse, Pandore fournit une étiquette par phrase (calme, joie, tendresse, sérieux, ironie, inquiétude), utilisée par le lot V.

**Livrable :** renommage, migrations et tests, `PANDORE.md`, consigne, banc, rapport `docs/genesis-1.2/LOT-P-PANDORE.md`.

## Lot V — Voix de Pandore : émotions, intonations et rapidité

Le lot V garde la voix créée par le propriétaire et la rend plus vivante en deux étapes : d'abord sans entraînement, puis par affinage sur tous ses enregistrements. Cause probable du rendu plat : le profil actuel vient d'un seul extrait d'environ 12 secondes (fenêtre choisie par `jarvis-pocket prepare`) et d'un petit modèle de 100 millions de paramètres ; le ton de cet extrait se retrouve dans toutes les phrases.

**Étape 1 — Sans entraînement (Pocket TTS, sur la tour)**

- [ ] **Palette d'émotions de la même voix** : 5 ou 6 extraits choisis dans les enregistrements du propriétaire (calme, joie, tendresse, sérieux, ironie, inquiétude), un profil par émotion, validés à l'oreille par lui.
- [ ] **Profil choisi phrase par phrase** selon l'étiquette d'émotion du lot P, via `expressionRuntime` (style `pandore-v1`).
- [ ] **Texte écrit pour être dit** : ponctuation, pauses, phrases courtes, petites interjections quand la fiche de Pandore le permet.
- [ ] **Essai du modèle français plus lourd** de Pocket TTS (`french_24l`), écarté jusqu'ici.
- [ ] **Lecture en flux** : le son part dès le premier morceau prêt, phrase par phrase, pendant que le modèle écrit la suite. Aujourd'hui, le serveur renvoie un WAV complet.
- [ ] **Mesure** du délai entre la fin de la question et le premier son ; cible : moins de 1,5 seconde avec le 1,7B.

**Étape 2 — Affinage sur tous les enregistrements**

- [ ] **Jeu de données** : découpage en phrases, transcription locale (Whisper), étiquette d'émotion, nettoyage. Données privées, hors Git.
- [ ] **Candidats** : Qwen3-TTS 1.7B Base (Apache 2.0, français, prévu pour l'affinage, ton pilotable par instruction) et Chatterbox Multilingual V3 (MIT, français, réglage d'intensité émotionnelle). Licences et cartes de modèle à relire.
- [ ] **Entraînement sur un GPU loué une seule fois**, après accord de dépense, sur le modèle de la préparation GPU de STUDIO PERSONA. Données chiffrées pendant le transfert et effacement prouvé ensuite.
- [ ] **Sur la tour** : mesurer si le modèle affiné parle en temps réel sur CPU. Sinon, Pocket TTS garde les réponses rapides et le modèle affiné les messages longs.
- [ ] **Écoute à l'aveugle** par le propriétaire : enregistrement original, Pocket actuel, palette d'émotions, modèle affiné. Le préféré devient la voix de Pandore.

**En plus** : reconnaissance vocale plus rapide (détection de fin de parole, Whisper en continu) ; la voix système Android ne sert plus qu'en dernier recours.

**Livrable :** palette, routage, lecture en flux, banc de latence, jeu et plan d'affinage prêts ; rapport `docs/genesis-1.2/LOT-V-VOIX.md`.

## Lot S — Nouveaux skills

Le lot S ajoute neuf skills au format de GENESIS 1.1 (`SKILL.md` + `skill.json` + tests), chacun en brouillon inactif jusqu'à l'approbation du propriétaire. Les niveaux suivent la grille existante.

| Skill | Ce qu'il fait | Briques existantes | Niveau proposé |
| --- | --- | --- | --- |
| `briefing-matin` | Pandore résume chaque matin missions, santé de la tour et rappels du jour | `health.py`, `missions.py` | 0 |
| `dictee-compte-rendu` | Dictée vocale, transcription, résumé, note classée | Whisper, modèle, mémoire consentie | 1 |
| `compare-devis` | Compare 2 à 5 devis PDF et repère les écarts | `quote_compare`, `document-read` | 0 |
| `resume-contrat` | Résume un contrat : durée, préavis, montants, pièges | `document-read`, `pdf_find` | 0 |
| `suivi-budget` | Lit un relevé CSV, classe les dépenses, signale les écarts | `table_analyze` | 1 |
| `rappels-echeances` | Repère garanties, abonnements et impôts dans les documents et crée des rappels | `pdf_find`, déclencheurs | 1 |
| `classement-papiers` | Range un dossier d'arrivée par type et par date ; déplace sans jamais supprimer, avec journal pour annuler | outils de fichiers | 2 |
| `bilan-semaine` | Ce que JARVIS a appris, ce qui a échoué, adaptateurs proposés | rapports du lot 6 | 0 |
| `restauration-video` | Lance une restauration STUDIO PERSONA à partir d'une phrase, par processus et fichier JSON | CLI `studio-ia` | 2 |

**Livrable :** neuf skills et leurs tests, deux exécutés sur de vrais fichiers de démonstration, rapport `docs/genesis-1.2/LOT-S-SKILLS.md`.

## Lot F — Modules Finance et Administration

Le lot F ouvre les deux premiers modules métier en raccordant au serveur les briques déjà présentes dans SERVICES (TableService, StructuredAnalyst, lecture de PDF, comparaison de devis). Le détail prévu pour ces modules (§7 à §12 du cahier GENESIS) n'est pas dans le dépôt : Claude Code propose d'abord un périmètre, que le propriétaire valide avant tout code.

**Finance** (données locales uniquement, aucun accès bancaire en ligne)

- [ ] Import de relevés CSV ou PDF ; catégories automatiques, corrigeables, qui apprennent des corrections.
- [ ] Budget mensuel par catégorie, alertes de dépassement, abonnements détectés.
- [ ] Vue Finance dans le tableau de bord de la tour.
- [ ] Pas de conseil d'investissement présenté comme certain : Pandore montre les chiffres et les options.

**Administration**

- [ ] Coffre de documents : classement, recherche, échéances, en lien avec `classement-papiers` et `rappels-echeances`.
- [ ] Courriers types (résiliation, réclamation, demande de remboursement) à partir de modèles, relus par le propriétaire.
- [ ] JARVIS prépare, le propriétaire envoie et signe : rien ne part sans lui.

**Données** : sensibles par défaut, disque chiffré de la tour, exclues de l'entraînement sauf consentement explicite (mémoire consentie de GENESIS 1.1).

**Livrable :** d'abord `docs/genesis-1.2/LOT-F-PERIMETRE.md`, puis modules et tests sur données fictives, rapport `docs/genesis-1.2/LOT-F-FINANCE-ADMIN.md`. Business, Développement et Création suivront dans GENESIS 1.3.

## Décisions du propriétaire et étapes physiques

Trois décisions sont prises ; six restent au propriétaire, en plus de celles encore ouvertes dans GENESIS 1.1 (ADR-003, accès WireGuard ou SSH, pile de PR).

| Décision | Options | Recommandation | Statut |
| --- | --- | --- | --- |
| Moteur sur la tour | Profil `tower` d'A02, `llama-server`, rester au 1,7B | Profil `tower` (choisi le 15 décembre 2026) | Décidé |
| Gros modèle | Gemma 4 26B A4B, Qwen3.6 35B-A3B | Gemma 4, sous réserve des mesures | Décidé |
| Nom de l'amie conseillère | Athena, Pandore | Pandore (choisi le 15 décembre 2026) | Décidé |
| Personnalité de Pandore | Ton, tutoiement ou vouvoiement, humour, limites | Proposition dans `PANDORE.md`, à corriger | À décider |
| Extraits de la palette d'émotions | Choix à l'oreille dans les enregistrements | 5 ou 6 extraits de 10 à 20 secondes | À décider |
| Affinage de la voix | Location d'un GPU (montant à chiffrer), ou rester à l'étape 1 | Décider après l'écoute de l'étape 1 | À décider |
| Modèle d'affinage | Qwen3-TTS 1.7B, Chatterbox Multilingual V3 | Essai court des deux, puis écoute | À décider |
| Périmètre Finance et Administration | Proposition de `LOT-F-PERIMETRE.md` | Valider avant tout code | À décider |
| Niveaux des skills | Grille du lot S | `classement-papiers` et `restauration-video` au niveau 2 | À décider |

**Étapes physiques, à faire par le propriétaire**

- [ ] Déposer les enregistrements de la voix dans un dossier privé, hors de tout dépôt, et indiquer leur durée totale.
- [ ] Écouter et choisir les extraits de chaque émotion.
- [ ] Sur la tour : lancer le banc de vitesse et choisir le réglage de puissance dans le BIOS.
- [ ] Faire le test d'écoute à l'aveugle.

## Rapport attendu et critères

Claude Code rend `docs/genesis-1.2/GENESIS-1.2-REPORT.md` au format de GENESIS 1.1 : statuts VERT, JAUNE, ORANGE et ROUGE ; exécuté, simulé et non testé ; tests ; risques ; décisions en attente ; rapport Codex. Avant la tour, il traite les lots P, S et F (périmètre d'abord) et le code des lots M et V ; les mesures de M et V se font sur la tour.

**GO pour GENESIS 1.2 seulement si tout ce qui suit est vrai :**

- [ ] Sur la tour, le 1,7B donne une réponse courte en moins de 3 secondes, premier mot en moins de 1 seconde.
- [ ] Gemma 4 se charge et donne son premier mot en moins de 2 secondes, sous le seuil de température fixé à la qualification.
- [ ] Plus aucun « Athena » dans le code vivant ; anciens profils migrés sans perte ; historique intact.
- [ ] Le banc de personnalité de Pandore fait partie de l'évaluation de la boucle d'apprentissage.
- [ ] Le premier son de Pandore arrive en moins de 1,5 seconde, et le propriétaire a validé la palette d'émotions.
- [ ] Les neuf skills sont testés ; Finance et Administration ont un périmètre validé et des tests verts sur données fictives.
- [ ] Aucune régression : les 150 tests GENESIS 1.1 restent verts.

## Sources

- [Rapport GENESIS 1.1](https://github.com/bubth720/JARVIS-UNIFIED/blob/genesis/1.1-mise-en-service/docs/genesis-1.1/GENESIS-1.1-REPORT.md)
- [Test de vitesse du 4 décembre 2026](https://github.com/bubth720/JARVIS-UNIFIED/blob/genesis/1.1-mise-en-service/tooling/linux_preview/SMOKE-GENESIS-20261204.md)
- [Lot 2 de GENESIS 1.1 : modèle principal](https://github.com/bubth720/JARVIS-UNIFIED/blob/genesis/1.1-mise-en-service/docs/genesis-1.1/LOT-2-MODELE.md)
- [Mesures du prototype Pocket TTS](https://github.com/bubth720/JARVIS-VOICE/blob/main/prototype/docs/results.md)
- [Pocket TTS, Kyutai](https://github.com/kyutai-labs/pocket-tts)
- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS)
- [Chatterbox, Resemble AI](https://huggingface.co/ResembleAI/chatterbox)
