# GENESIS 1.1 — Lot 5 : skills

## Statut

**JAUNE (testé en conteneur).** Le code et les tests passent en conteneur, sur le vrai moteur de missions, une vraie archive ZIM synthétique et le vrai pilote PDF SERVICES. Rien n'est installé sur la tour.

## Livrables

| Élément | Emplacement |
|---|---|
| Module | `tooling/linux_preview/skills/skills.py` (bibliothèque + CLI propriétaire) |
| Tests | `tooling/linux_preview/skills/test_skills.py` (18 tests, dont 1 sur le pilote PDF réel) |
| Exemples | `skills/examples/fiche-quotidienne/1.0.0/`, `skills/examples/resume-pdf/1.0.0/` |
| Moteur | `missions.py` : `skill_run_v1` dans `KINDS`, niveau effectif lu dans la table `skills`, `renew()` du bail |
| Exécuteur | `fiche_queue.py` : table `HANDLERS` ; le cycle `jarvis-autonomy-cycle` exécute les skills sans changement d'unité |

## Format d'un skill

Un skill est rangé dans `$R/state/skills/<nom>/<version>/` :

- `SKILL.md` : description lisible par le propriétaire ;
- `skill.json` : identifiant, version, niveau, entrées, liste fermée d'outils, étapes, déclencheur, critère de réussite et `sha256` ;
- `tests/*.json` : chaque cas donne des entrées et indique s'il est valide. La validation vérifie que les entrées sont conformes et que toutes les étapes se résolvent.

Un skill est une donnée, pas du code. Les étapes appellent des outils du registre et se réfèrent à `${input.x}`, `${run.date}` ou `${steps.N.champ}`. Ces valeurs sont passées comme données : jamais de shell, jamais d'`eval`, jamais d'outil hors registre.

## Registre fermé des outils

| Outil | Niveau | Rôle |
|---|---|---|
| `kiwix.fiche` | 0 | Recherche dans une archive `.zim` locale et fiche citée validée, comme `extractive_fiche_v1` |
| `files.latest` | 0 | Fichier le plus récent d'un dossier autorisé, avec son empreinte |
| `document.read` | 0 | Pilote SERVICES `document-read` (PDFBox, lecture seule) |
| `summary.extractive` | 0 | Phrases extraites telles quelles, chacune citée par sa page, sans modèle |
| `memory.recall` | 0 | Bloc de mémoire consentie cité (lot 4), seulement pour une session ouverte |
| `outbox.write` | 0 | Note Markdown dans `$R/state/outbox/<skill>/` ; ne remplace jamais une note existante |
| `folder.write` | 2 | Création d'une note dans un dossier autorisé (délégué, réversible) ; ne remplace jamais |

Les dossiers sont autorisés un par un par le propriétaire (`allow-folder`). Sont refusés : la remontée de chemin, les liens symboliques, les fichiers cachés et les fichiers de plus de 2 Mio.

**Résumé par modèle : ROUGE.** Il attend `jarvis-llm.service` (lot 2) ; aucun outil `llm.*` n'est inscrit au registre.

## Règles prouvées

| Règle | Test |
|---|---|
| Exemples valides et scellés ; une modification rompt le sceau | `test_examples_are_valid_and_sealed`, `test_tampering_breaks_the_seal` |
| Outil hors registre, outil au-dessus du niveau, entrée non déclarée : refusés | `test_closed_registry_and_levels` |
| Une étape ne peut citer que des étapes antérieures | `test_forward_reference_refused` |
| Un brouillon ne s'exécute jamais et ne se rattache à aucun déclencheur | `test_draft_never_runs` |
| L'approbation exige l'empreinte affichée ; un brouillon refusé reste inactif | `test_approval_needs_displayed_digest`, `test_refused_draft_stays_inactive` |
| Une modification crée une nouvelle version ; retour arrière, l'ancienne étant conservée | `test_change_is_new_version_and_rollback_keeps_old` |
| Le moteur applique le niveau du skill aux déclencheurs | `test_level_is_enforced_by_the_engine` |
| Un skill de niveau 3 exige une validation par mission | `test_level_3_skill_needs_per_mission_approval` |
| Fiche quotidienne sur un vrai ZIM, journal par étape | `test_daily_fiche_real_zim` |
| Un déclencheur lance la version active | `test_trigger_runs_active_version` |
| Reprise après interruption sans refaire les étapes finies | `test_resume_after_interruption_skips_done_steps` |
| Un magasin modifié sur disque n'est pas exécuté | `test_tampered_store_is_not_run` |
| Un dossier non autorisé est refusé ; un dossier vide aboutit sans écrire de note | `test_folder_must_be_authorized`, `test_empty_folder_is_a_quiet_success` |
| L'alimentation du lot 6 exige le consentement | `test_learning_feed_needs_consent` |
| Résumé PDF réel par SERVICES, original intact, dédoublonnage | `test_pdf_summary_real_services_pilot` (PDFBox 2.0.33 et Gson 2.11.0 vérifiés par SHA-256) |

## Cycle de vie (CLI)

```
S=tooling/linux_preview/skills/skills.py ; DB=$R/state/missions.sqlite3
python3 $S --db $DB draft DOSSIER_DU_SKILL          # brouillon inactif ; affiche l'empreinte
python3 $S --db $DB approve NOM VERSION EMPREINTE   # le propriétaire recopie l'empreinte affichée
python3 $S --db $DB refuse NOM VERSION | rollback NOM | list
python3 $S --db $DB allow-folder /chemin/dossier
python3 $S --db $DB run NOM '{"theme": "Lune", "zim": "/chemin/wikipedia_fr.zim"}'
python3 $S --db $DB attach NOM '{"dossier": "/chemin"}' [--interval 3600]
python3 $S --db $DB learnable NOM VERSION EMPREINTE [--withdraw]
```

Une exécution lancée par un déclencheur suit les règles habituelles du moteur :

- autorisation pour `skill_run_v1` d'un niveau au moins égal à celui du skill ;
- quota quotidien ;
- respect de la pause et de l'arrêt d'urgence ;
- vérification des ressources.

## Alimentation du lot 6

`skills.learning_records()` ne renvoie que les exécutions réussies d'une version dont le propriétaire a donné le consentement d'apprentissage (`learnable`, empreinte exacte). Les exécutions sans objet (dossier vide) sont exclues.

## Évaluation MCP

**Recommandation : ne pas exposer les skills par MCP dans cette phase.** Le statut est ORANGE (évalué, non implémenté), pour quatre raisons.

1. Un client MCP est un modèle. Lui permettre de lancer ou de modifier des skills reviendrait à laisser un modèle décider d'une autorisation, ce que la règle 2 interdit.
2. Le serveur reste hors réseau (`PrivateNetwork=yes`). Un transport MCP exigerait au minimum une socket Unix, puis un accès distant par WireGuard ou SSH, qui n'est pas encore décidé.
3. Si l'exposition est voulue plus tard, il faut :
   - un serveur MCP **en lecture seule** sur une socket Unix dans `$R/run` ;
   - des outils `skills.list`, `skills.describe`, `missions.overview` ;
   - une seule écriture, « demander une exécution », qui crée une mission `origin=trigger` soumise au moteur de permissions, sans aucun droit d'approbation.
4. Pour l'interface (lot 7), un appel direct des commandes `missions.py` et `skills.py` suffit ; MCP n'apporte rien de plus.

## Reste à faire

- Installer et utiliser sur la tour.
- Ajouter des outils `llm.*` une fois le lot 2 fait.
- Décider l'exposition MCP.
