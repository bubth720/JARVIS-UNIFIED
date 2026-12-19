# Voix originale de Pandore : essai local

19 décembre 2026 · branche `claude/confident-johnson-p655f0` (sur `genesis/1.2-pandore`) · conteneur cloud Linux x86_64, 4 vCPU · **la tour n'a pas été utilisée**

**Statut : à écouter.** Trois timbres originaux et quatre façons de parler sont générés et mesurés. Rien n'est branché par défaut. Pandore garde sa voix actuelle (palette Pocket) tant que le propriétaire n'a pas écouté et choisi.

## 1. Ce qui est livré

| Fichier (`tooling/linux_preview/voice/`) | Rôle |
| --- | --- |
| `voice_contract.py` | Reproduction Python stricte du contrat `CoreVoiceRequestV1` (mêmes champs, limites et refus que `ExpressionContract.kt`). Il définit les quatre façons de parler comme des valeurs de ce contrat et associe chaque émotion de Pandore à l'une d'elles. |
| `voice_original.py` | Timbres interchangeables (`timbres/*.json`), moteur Kokoro local et adaptateur Pocket. Il applique le contrat : découpage en phrases, texte à dire, pauses, vitesse, mélodie et intention. |
| `voice_audition.py` | Commandes `modeles` (téléchargement épinglé par SHA-256) et `ecoute` (planche d'écoute à l'aveugle, dans un dossier neuf hors Git). |
| `voice_checks.py` | Mesures facultatives : hauteur, intelligibilité (Whisper local) et originalité (empreinte vocale WeSpeaker). |
| `timbres/ambre.json`, `opale.json`, `iris.json` | Les trois timbres candidats. |
| `speaker.py` | Nouvelle option `--voix-originale TIMBRE`, valable pour une seule commande. Sans elle, rien ne change. |
| `speech_text.py` | Correctif : « 22 h n'est » devenait « vingt-deux heuresn'est ». L'espace qui suit une heure sans minutes est maintenant conservé. Ce correctif sert aussi la voix actuelle. |

Tests : `test_voice_original.py` (19 tests, moteurs factices) et `test_voice.py` (14 tests). Avec les bibliothèques audio, les 33 passent. Avec Python seul, 29 passent et 4 sont ignorés faute de numpy ou de pyworld.

## 2. Les quatre façons de parler, dans le contrat existant

Aucun champ n'est ajouté au contrat. Chaque style est un jeu de valeurs `expressionIntent`, `intensity`, `speedRequested` et `pauseMs`, avec `allowSentencePauses` activé. Les pauses reprennent celles de `pandore-v1` : 500 ms au quotidien, 250 ms au travail, 0 ms en urgence.

| Style | Intention | Vitesse | Pause | Mélodie (intensité) | Émotions de Pandore |
| --- | --- | --- | --- | --- | --- |
| Neutre | NEUTRAL | 1,00 | 250 ms | 100 % (0,50) | calme, ironie, inconnue |
| Chaleureuse | CONVERSATION | 0,93 | 500 ms | 92 % (0,40) | joie, tendresse |
| Explicative | INFORMATIVE | 0,90 | 650 ms | 110 % (0,62) | sérieux |
| Alerte | URGENT | 1,10 | 0 ms | 124 % (0,80) | inquiétude, et tout contexte urgent |

Les champs du contrat agissent ainsi sur un timbre Kokoro :

- **Vitesse :** débit propre de Kokoro.
- **Intensité :** amplitude de la mélodie. La courbe de F0 est mise à l'échelle autour de sa médiane par le vocodeur WORLD, d'un facteur 0,6 + 0,8 × intensité.
- **Intention :** légère couleur fixe, sous forme de décalage de hauteur et de pente spectrale (`INTENT_COLOUR`). Par exemple : chaleureuse −0,5 demi-ton et −2,5 dB d'aigus, alerte +0,8 demi-ton et +2 dB d'aigus.

Le texte n'est jamais réécrit. Le rapport indique pour chaque champ s'il est appliqué ou non, comme `ExpressionPolicy`.

## 3. Voix interchangeable

Un timbre est un fichier JSON qui porte sa propre identité (`identity_id`, l'`identityId` du contrat). Une demande dont l'identité ne correspond pas au timbre est refusée.

- `engine: "kokoro"` : mélange pondéré de styles de locuteurs, plus une hauteur et des formants fixes.
- `engine: "pocket"` : profil Pocket créé avec le prototype JARVIS-VOICE à partir d'un **enregistrement autorisé**. `authorized: true` est obligatoire. Ce moteur garde la voix enregistrée intacte : il n'applique que les pauses (politique 005I, aucune émotion acoustique inventée).

Ajouter plus tard un enregistrement autorisé revient à écrire un fichier `timbres/<nom>.json` avec `engine: "pocket"` et le `profile_id`. Le contrat, les styles, la planche d'écoute et `speaker.py` restent inchangés.

## 4. Essai sur la tour

```sh
cd tooling/linux_preview/voice
python3 -m venv ~/.local/share/jarvis/venv-voix && . ~/.local/share/jarvis/venv-voix/bin/activate
pip install -r requirements-voix-originale.txt
python3 voice_audition.py modeles                         # ~354 Mo, empreintes vérifiées, hors Git
python3 voice_audition.py ecoute --out ~/pandore-ecoute   # environ 2 min par timbre sur 4 vCPU
xdg-open ~/pandore-ecoute/ecoute.html
```

En option, `--whisper small` mesure l'intelligibilité (le modèle est téléchargé depuis Hugging Face). `--originalite FICHIER.onnx` mesure l'originalité (WeSpeaker ResNet34, URL et empreinte dans `voice_checks.WESPEAKER`).

Pour essayer une voix en conversation sans rien changer d'autre :

```sh
python3 speaker.py ask "Comment vas-tu ce matin ?" --voix-originale ambre
```

La commande `ecoute` refuse d'écrire dans un dépôt Git, dans l'état vocal (`$R/state/voice`) ou dans un dossier non vide. Elle ne lit ni n'écrit `palette.json` et ne contacte pas le serveur Pocket.

## 5. Mesures dans le conteneur

Mesures sur les mêmes deux phrases × 4 styles, 24 fichiers au total.

| Timbre | Mélange | F0 médiane, style neutre | Similarité max. avec une voix source | Mots reconnus |
| --- | --- | --- | --- | --- |
| Ambre | siwis 0,40, alloy 0,25, dora (pt) 0,20, kore 0,15 ; −1 dt ; formants −5 % | 164 Hz | 0,46 (ff_siwis) | 97 % |
| Opale | siwis 0,50, nicole 0,25, emma 0,25 ; −1,5 dt ; formants −5 % | 166 Hz | 0,55 (ff_siwis) | 97 % |
| Iris | siwis 0,40, sky 0,20, dora (es) 0,20, isabella 0,20 ; −1,5 dt ; formants −5 % | 172 Hz | 0,54 (ff_siwis) | 96 % |

Repères pour lire ces chiffres :

- **Hauteur :** la voix française de départ (ff_siwis seule) est à 191 Hz.
- **Originalité :** une même locutrice sur deux phrases différentes donne 0,93. Deux locutrices Kokoro différentes donnent de 0,13 à 0,27. Seuil retenu : 0,60.
- **Abandon des mélanges à 60 % :** ils restaient à 0,86 de ff_siwis, ce qui pouvait encore ressembler à cette voix.

Durée moyenne d'une phrase par style : neutre 9,0 s, chaleureuse 9,9 s, explicative 10,4 s, alerte 7,9 s. L'étendue mélodique va de la plus lisse (chaleureuse) à la plus ample (alerte), pour les trois timbres.

## 6. Limites connues

- **Personne n'a encore écouté.** Les mesures ne disent rien du naturel ni d'éventuels artefacts du vocodeur WORLD, qui ajoute parfois un léger grain métallique sur les voix.
- **« Veux-tu » :** Whisper entend « Veut-il » dans toutes les voix. La phonétisation est pourtant correcte (/vøty/) : la faiblesse vient du /ø/ de Kokoro dans une question.
- **Originalité :** la similarité est mesurée par un modèle de vérification du locuteur. C'est un indicateur, pas une preuve juridique.
- **Licences, à relire avant tout usage au-delà d'un essai privé :**
  - Kokoro-82M est annoncé sous Apache 2.0 ;
  - le style ff_siwis provient du corpus SIWIS ;
  - espeak-ng (phonétisation) est sous GPL-3, chargé comme bibliothèque séparée ;
  - le modèle WeSpeaker a sa propre licence.
- **Flux :** comme Pocket, le rendu se fait phrase par phrase, sans flux à l'intérieur d'une phrase. La latence n'a pas été mesurée sur la tour.

## 7. Après l'écoute

Le propriétaire indique un timbre, éventuellement à retoucher (hauteur, formants, mélange), et les réglages de style à corriger. Le branchement par défaut se fera alors dans `speaker.py`, et seulement à ce moment-là.
