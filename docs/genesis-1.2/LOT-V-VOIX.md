# Lot V — Voix de Pandore : émotions, intonations et rapidité

16 décembre 2026 · branche `genesis/1.2-pandore` · plateforme : conteneur cloud Linux x86_64, 4 vCPU · **aucune voix synthétisée, aucun enregistrement manipulé, la tour n'a pas été utilisée**

**Statut : ORANGE.** Le code de l'étape 1 et la préparation de l'étape 2 sont écrits et testés avec des moteurs factices. Le chemin du texte jusqu'au premier son a été mesuré avec le vrai 0,6B, mais avec une synthèse **simulée**. Restent non faits :

- l'écoute ;
- le choix des extraits ;
- la mesure avec Pocket TTS et le 1,7B ;
- l'affinage.

La voix reste celle que le propriétaire a créée : rien ne la remplace.

## 1. Règles de confidentialité appliquées dans le code

Les règles 4 et 5 de la mission sont vérifiées par le code et par des tests :

- La palette (`$R/state/voice/palette.json`) et le jeu de données d'affinage sont **refusés dans un dépôt Git** (`inside_git`). Fichiers en 0600, dossiers en 0700.
- Une entrée de palette ou un jeu de données exige la déclaration de droits (`--authorized`). Sans elle, refus.
- La palette ne contient que des identifiants de profils et des empreintes d'extraits : aucun chemin, aucun audio.
- Les résultats renvoyés (CLI, bancs, preuves) ne contiennent que des comptes et des durées, jamais de texte transcrit ni d'audio.
- Le client de synthèse ne parle qu'à `127.0.0.1`, avec le jeton privé du prototype (fichier 0600). Il ne passe jamais par un proxy.
- `.gitignore` exclut déjà `*.wav`.

## 2. Étape 1, sans entraînement : le code livré

Tous les fichiers sont dans `tooling/linux_preview/voice/`.

| Fichier | Rôle |
| --- | --- |
| `speech_text.py` | Prépare le texte à dire : montants (« 12,50 € » → « douze euros cinquante »), heures, dates, pourcentages, décimales, abréviations (M., TTC, n°…). Retire le markdown, les liens et les émojis. Les nombres sont écrits en lettres selon l'orthographe de 1990. |
| `palette.py` | Palette privée de la même voix, avec un profil Pocket par émotion (`calme`, `joie`, `tendresse`, `serieux`, `ironie`, `inquietude`). Repli sur `calme`, puis sur la voix de base. Variante de modèle `french` ou `french_24l`. CLI : `show`, `set`, `variant`. |
| `speaker.py` | Lecture en flux, phrase par phrase. Une file de synthèse et une file de lecture tournent en parallèle : la phrase n+1 est synthétisée pendant que la phrase n est jouée, et le modèle écrit la suite pendant ce temps. Une phrase qui échoue n'arrête pas le tour. Il note les instants `first_audio_ready_ms`, `first_sound_ms` et `done_ms`. CLI : `ask` et `bench` (5 questions, cible 1 500 ms). |
| `dataset.py` | Préparation privée du jeu d'affinage (§3). |
| `measure_stream.py` | Mesure du chemin voix avec un vrai modèle et une synthèse simulée. |

Pour chaque phrase, le chemin est le suivant :

1. `pandore.answer(channel="voice")` émet chaque phrase dès qu'elle est terminée, avec son émotion (lot P). L'aiguillage garde la voix sur le 1,7B.
2. `speech_text.for_speech` prépare le texte.
3. `palette.profile_for` choisit le profil Pocket de la même voix pour cette émotion.
4. Le serveur du prototype JARVIS-VOICE (`POST /v1/speech`) synthétise.
5. Le son est joué localement (`aplay`, `pw-play`).

Côté Android, le style `pandore-v1` d'`expressionRuntime` ajuste les pauses par émotion (`pandoreFor` : +150 ms pour tendresse, sérieux et inquiétude, +250 ms pour l'ironie, aucune pause en cas d'urgence).

**`french_24l` :** le prototype JARVIS-VOICE impose `language="french"` (`engine.py`, `MODEL_LANGUAGE`) et vérifie la langue enregistrée dans chaque profil. La variante est donc prévue dans la palette, mais l'essayer demande un petit correctif du prototype, avec des profils refaits pour cette variante. Ce correctif n'est pas écrit : il touche un dépôt source.

**Limite connue :** le prototype renvoie un WAV complet par requête. Le flux se fait donc à la phrase, pas au morceau de phrase. Pour une première phrase courte, c'est suffisant ; sinon, il faudra un flux dans le serveur.

## 3. Étape 2, affinage : ce qui est préparé

- **Jeu de données :** `dataset.py SOURCE SORTIE --authorized --whisper-cli … --whisper-model … --whisper-sha256 …`.
  - Il vérifie l'empreinte du modèle Whisper, puis transcrit localement en mode rapide (`-bs 1 -bo 1 -nt`, détection d'activité vocale `--vad` prévue dans la fonction mais pas encore exposée en ligne de commande). Il écrit `train.jsonl`, `eval.jsonl` (un extrait sur 10) et `dataset.json`, en 0600, hors Git.
  - Il refuse une sortie déjà remplie et ne renvoie que des comptes.
  - Il reste à ajouter le découpage en phrases et l'étiquette d'émotion, une fois les extraits de la palette choisis à l'oreille.
- **Candidats :** Qwen3-TTS 1.7B Base (Apache 2.0) et Chatterbox Multilingual V3 (MIT). **Licences et cartes de modèle non relues ici.** À faire avant tout téléchargement.
- **GPU loué :** **aucune location et aucune dépense.** La location n'aura lieu qu'après l'accord écrit du propriétaire, montant compris (règle 6), sur le modèle de la préparation GPU de STUDIO PERSONA : transfert chiffré et effacement prouvé.
- **Écoute à l'aveugle :** quatre versions sont à comparer. L'enregistrement original, Pocket actuel, la palette d'émotions et le modèle affiné, dans un ordre tiré au hasard. Le propriétaire choisit, et le préféré devient la voix de Pandore.
- **Reconnaissance vocale plus rapide :** les options Whisper rapides sont en place dans `dataset.py` et dans le skill `dictee-compte-rendu`. La détection de fin de parole et la transcription en continu côté téléphone ne sont **pas faites**.

## 4. Mesure du chemin voix, synthèse simulée

Preuve : `preuves/voix-flux-conteneur.json`. Conditions : vrai Qwen3 0,6B résident (profil tower, 4 threads) derrière `jarvis-llm`, avec la consigne courte de Pandore et 5 questions. La synthèse est **remplacée par un délai fixe de 300 ms par phrase**, et la lecture par 50 ms.

| Question | Premier mot | Premier son | Phrases |
| --- | --- | --- | --- |
| 1 (cache froid) | 940 ms | 2 004 ms | 1 |
| 2 | 109 ms | 642 ms | 1 |
| 3 | 118 ms | 889 ms | 2 |
| 4 | 112 ms | 1 099 ms | 1 |
| 5 | 101 ms | 732 ms | 1 |

La médiane du premier son est de **889 ms**, sous la cible de 1 500 ms. Elle **ne vaut pas validation** :

- le modèle est le 0,6B, pas le 1,7B ;
- la synthèse est simulée ;
- ce n'est pas la tour.

La mesure montre seulement que le découpage en phrases et le parallélisme n'ajoutent presque rien au premier mot. Le temps restant est celui d'écrire la première phrase, plus la synthèse.

## 5. Tests

| Suite | Résultat |
| --- | --- |
| `tooling/linux_preview/voice/test_voice.py` (texte à dire, palette et refus dans Git, choix des profils, flux avec moteur et lecteur factices, chevauchement synthèse/lecture, phrase en échec, `ask` en flux, client local uniquement, jeu de données avec un faux Whisper et ses refus) | **13 OK** |
| `modules/voice` `:expressionRuntime:test` et `:voiceSdk:test` (`pandore-v1`, `athena-v1` lu, pauses par émotion) | 50 tests, 0 échec |

## 6. Étapes du propriétaire

1. Déposer les enregistrements dans un dossier privé, hors de tout dépôt, et indiquer leur durée totale.
2. Choisir à l'oreille 5 ou 6 extraits de 10 à 20 s, un par émotion. Les profils seront créés avec `jarvis-pocket` (prototype), puis `palette.py set … --authorized`.
3. Sur la tour : `speaker.py bench` avec le 1,7B et Pocket TTS réel.
4. Décider de l'affinage, en donnant un montant de location GPU écrit, ou rester à l'étape 1.

## 7. Suite : voix originale (19 décembre 2026)

Une voix originale (synthétique, locale, sans enregistrement ni imitation) est préparée à l'écoute, avec quatre façons de parler pilotées par le contrat `CoreVoiceRequestV1` : voir [VOIX-ORIGINALE.md](VOIX-ORIGINALE.md). Elle n'est pas branchée par défaut.
