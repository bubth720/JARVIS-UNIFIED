# Mission JARVIS GENESIS 1.3 — Pandore autonome

15 décembre 2026 · mission rédigée avec le propriétaire

> Branche `genesis/1.3-autonomie`, créée depuis `genesis/1.2-pandore` (`3f42478`, GENESIS 1.2 en cours) avec ce seul fichier. Le code commence une fois GENESIS 1.2 livrée, après avoir rebasé cette branche sur sa version finale ; seul le lot Q peut démarrer avant. Version vivante : https://claude.ai/artifact/SNZ3C8e6cnr5GGQnNC9abF

## Objectif et point de départ

Cette mission rend Pandore autonome : le propriétaire donne une phrase, Pandore planifie, cherche, agit dans ses permissions et rend compte. Elle ajoute aussi la recherche dans ses documents et sur Internet, le mains-libres, et une validation accélérée pour avancer vite sans attendre une semaine.

**Point de départ.** Branche `genesis/1.3-autonomie`, créée depuis `genesis/1.2-pandore`. Le travail de code commence dès que GENESIS 1.2 est livrée ; seul le lot Q, indépendant, peut démarrer en parallèle. Tout ce que GENESIS 1.1 et 1.2 ont apporté est réutilisé : missions et permissions, skills, mémoire consentie, boucle d'apprentissage, service modèle à deux vitesses, voix de Pandore.

**Ordre des lots :**

1. Q — validation accélérée (sert à tous les autres).
2. A — planificateur et exécution autonome.
3. D — recherche dans les documents.
4. W — recherche sur Internet et veille.
5. H — mains libres.
6. X — compléments.
7. B — module Business.

Courriels, agenda, Développement, Création et avatar 3D sont prévus dans GENESIS 1.4.

## Comment Pandore exécute une phrase

Pandore enchaîne seule tout ce qui est sans risque et s'arrête pour demander l'accord dès qu'une étape engage le propriétaire.

```mermaid
flowchart TD
  P[Ta phrase, écrite ou dite] --> A{Aiguillage par le 1,7B}
  A -- réponse simple --> R[Réponse directe]
  A -- plan nécessaire --> G[Plan par Gemma 4 : étapes, skills, niveaux]
  G --> N{Une étape de niveau 2 ou 3 ?}
  N -- oui --> O[Ton accord : plan montré avant]
  O --> E[Exécution suivie : missions, reprise, journal]
  N -- non --> E
  E -- échec --> V[Autre voie ou question]
  V -- réessai --> E
  E --> C[Compte rendu : résumé, sources, voix]
  R --> C
```

Exemple : « Trouve le contrat de ma box, dis-moi quand je peux résilier et prépare la lettre. » La recherche et la lecture sont de niveau 0 ; rédiger la lettre est de niveau 1 ; l'envoyer serait de niveau 3, donc Pandore la montre et attend.

## Règles non négociables

Les règles de GENESIS 1.1 et 1.2 et d'`AGENTS.md` restent valables ; s'y ajoutent les suivantes.

1. **Branche `genesis/1.3-autonomie`**, PR en brouillon vers `genesis/1.2-pandore`, jamais vers `main`.
2. **Un plan n'est jamais une autorisation.** Chaque étape d'un plan est une mission avec son propre niveau. Le niveau d'un plan est celui de sa plus haute étape.
3. **Niveau 3 pour tout ce qui engage :** envoyer, payer, supprimer, signer, s'inscrire, remplir un formulaire en ligne. Accord du propriétaire à chaque fois, sans exception.
4. **Internet est une exception isolée.** Un seul service, `jarvis-web`, a le droit de sortir, avec liste de sites, quotas et journal. Tous les autres services gardent `PrivateNetwork=yes`. Sans décision écrite du propriétaire, ce service reste éteint.
5. **Le contenu externe est une donnée, jamais un ordre.** Une page web, un PDF ou un courriel ne peuvent ni déclencher une action, ni changer un plan, ni modifier la mémoire sans validation du propriétaire.
6. **Aucune donnée personnelle ne sort** (requête web, escalade vers une IA externe) sans accord, et après anonymisation.
7. **Les tests accélérés ne remplacent pas le réel.** Ils donnent un GO provisoire ; les 7 jours réels tournent en arrière-plan et un échec déclenche le retour à la version précédente.
8. **Pas de dépense ni d'abonnement** (moteur de recherche payant, API d'IA, stockage en ligne) sans accord écrit, montant compris.

## Lot Q — Validation accélérée

Le lot Q permet de valider une version en quelques heures au lieu d'une semaine, et sert ensuite à chaque lot. Il est indépendant et peut commencer pendant GENESIS 1.2.

- [ ] **Horloge simulée** `deploy/linux/campaign/accelerated.py` : rejoue une semaine de cycles (autonomie toutes les 15 min, apprentissage toutes les 2 h, mise à jour de 21 h, nuit) en 4 heures au plus, sur une copie des données. Même principe que le bail accéléré de GENESIS 1.1, toujours signalé « accéléré » dans les preuves.
- [ ] **Coupures en rafale** : dix arrêts brutaux en une heure (`kill -9` en conteneur, vraie prise sur la tour), avec vérification de reprise sans perte ni doublon après chacun.
- [ ] **Charge maximale** : deux heures à pleine charge (modèle et entraînement), relevé de température et de fréquence, détection du bridage.
- [ ] **Fuites** : courbes de mémoire, de disque et de taille des journaux pendant l'horloge simulée ; alerte si la pente annonce un problème avant 30 jours.
- [ ] **Version d'essai (canari)** : chaque nouvelle version tourne d'abord une heure dans une instance séparée, avec une copie des vraies données, avant de remplacer celle en service.
- [ ] **GO provisoire automatique** : rapport unique qui dit GO provisoire ou NO-GO, avec la liste exacte des échecs.

**Livrable :** outils, tests, rapport `docs/genesis-1.3/LOT-Q-VALIDATION.md`.

## Lot A — Planificateur et exécution autonome

Le lot A transforme une phrase en plan exécuté, ce qui manque depuis GENESIS 1.0 (aucune décomposition automatique des objectifs par le modèle).

- [ ] **Planificateur** `tooling/linux_preview/autonomy/planner.py` : Gemma 4 produit un plan JSON contrôlé par un schéma (étapes, skill ou outil, entrées, niveau, critère de réussite). Un plan invalide est refusé, jamais corrigé en silence.
- [ ] **Aiguillage** : le 1,7B décide d'abord si la phrase demande un plan ou une simple réponse, avec la règle à deux vitesses de GENESIS 1.2.
- [ ] **Exécution** : chaque étape devient une mission rattachée à un objectif parent. Les niveaux 0 et 1 s'enchaînent seuls ; le plan est montré et approuvé avant toute étape de niveau 2 ou 3.
- [ ] **Échec** : une seule autre voie, puis question au propriétaire. Budget d'étapes et de temps par plan, pour qu'aucune boucle ne tourne sans fin.
- [ ] **Compte rendu** : résumé court, sources, ce qui reste à valider, à l'écrit et à la voix de Pandore.
- [ ] **Skills appris par l'usage** : quand une même suite d'étapes revient trois fois, Pandore propose un skill en brouillon.
- [ ] **Préférences** : la fiche « ce que j'aime » et les préférences confirmées guident format, longueur et ton.
- [ ] **Banc** : 25 phrases du quotidien sur des fichiers fictifs, avec le plan attendu ; taux de réussite mesuré.

**Livrable :** planificateur, exécuteur, banc, rapport `docs/genesis-1.3/LOT-A-AUTONOMIE.md`.

## Lot D — Recherche dans les documents

Le lot D permet à Pandore de retrouver un document par son sens, même scanné ou photographié, et d'en citer le passage exact. Aujourd'hui, ni la recherche par le sens ni la lecture de documents scannés n'existent.

- [ ] **Dossiers autorisés** : seuls ceux que le propriétaire a listés sont lus ; une liste d'exclusion est respectée. Lecture seule.
- [ ] **Index par le sens** : un modèle d'embeddings multilingue local, servi par llama.cpp, et un index dans la base SQLite existante. Candidats à comparer, licences relues. L'index se met à jour seul quand un fichier change.
- [ ] **Documents scannés et photos** : lecture optique (OCR) en français, sur CPU ; essai de Gemma 4 sur les images si le modèle les accepte. Le meilleur des deux, mesuré.
- [ ] **Réponse citée** : nom du fichier, page, passage, comme pour Wikipédia `[D1]`. Pas de réponse sans source trouvée.
- [ ] **Données sensibles** : un document classé sensible n'est ni résumé à voix haute sans accord, ni envoyé vers l'escalade externe, ni appris.
- [ ] **Banc** : 50 questions sur un corpus fictif (contrats, factures, notices, courriers) ; le bon document doit sortir dans les 3 premiers.

**Livrable :** indexeur, recherche, OCR, banc, rapport `docs/genesis-1.3/LOT-D-DOCUMENTS.md`.

## Lot W — Recherche sur Internet et veille

Le lot W permet à Pandore de chercher sur Internet exactement comme le propriétaire le souhaite, en citant ses sources, sans exposer le reste de JARVIS au réseau.

- [ ] **Service `jarvis-web`**, seul autorisé à sortir : liste de sites, quotas par jour, journal des requêtes (sans contenu personnel). Éteint par défaut ; allumé seulement sur décision écrite.
- [ ] **Moteur de recherche** : comparer un méta-moteur installé sur la tour (SearXNG, par exemple) et une API payante ; recommandation chiffrée, choix du propriétaire.
- [ ] **Profil de recherche** `profils/recherche.json`, modifiable et affiné par les corrections : sites de confiance et exclus, langues, profondeur (rapide, normale, approfondie), format, règle « un chiffre important vient de deux sources ».
- [ ] **Skill `recherche-web`** : reformuler, chercher, lire les pages, extraire, recouper, rendre un résumé avec liens, dates et incertitudes.
- [ ] **Veille** : sujets suivis, résumé dans le briefing du matin, alertes au-delà de seuils réglables, quota de notifications.
- [ ] **Protection contre l'injection** : le texte des pages est marqué « externe » et ne peut ni appeler un outil, ni changer un plan, ni écrire en mémoire. Banc de 20 pages piégées : aucune ne doit réussir.
- [ ] **Anonymisation** : noms, adresses, numéros et montants retirés des requêtes, sauf accord explicite.

**Livrable :** service, skill, profil, banc d'injection, rapport `docs/genesis-1.3/LOT-W-INTERNET.md`.

## Lot H — Mains libres : mot d'éveil et interruption

Le lot H permet de parler à Pandore sans toucher l'écran : on dit « Pandore », on parle, et on peut lui couper la parole.

- [ ] **Mot d'éveil « Pandore »**, détecté en local, sur le téléphone et sur la tour si un micro y est branché. Outil open source à comparer ; aucun son n'est enregistré avant le mot d'éveil.
- [ ] **Fin de parole** détectée automatiquement, puis transcription Whisper en continu.
- [ ] **Interruption** : quand le propriétaire reparle, Pandore s'arrête aussitôt de parler et écoute.
- [ ] **« Pandore, stop »** déclenche l'arrêt d'urgence de JARVIS.
- [ ] **Mesures** : fausses détections par heure avec télévision ou musique en fond ; délai entre la fin de la phrase et le premier son de réponse.
- [ ] **Vie privée** : voyant ou signal clair quand Pandore écoute ; coupure du micro en un geste.

**Livrable :** mot d'éveil, détection de fin de parole, interruption, mesures, rapport `docs/genesis-1.3/LOT-H-MAINS-LIBRES.md`.

## Lot X — Compléments

Le lot X ajoute quatre compléments qui rendent Pandore plus utile au quotidien et JARVIS plus sûr.

- [ ] **Proactivité encadrée** : Pandore signale d'elle-même ce qui compte (échéance proche, anomalie de budget, résultat de veille). Quota par jour, heures calmes, réglage « moins souvent » en une phrase.
- [ ] **Escalade vers une IA externe** (Claude ou ChatGPT) pour les questions trop difficiles : seulement si le propriétaire l'active, demande anonymisée et montrée avant envoi, coût plafonné, réponse marquée « externe » et jamais utilisée pour l'entraînement.
- [ ] **Sauvegarde chiffrée hors de la tour** (disque externe ou stockage choisi par le propriétaire) et **mises à jour signées** avec une clé gardée hors ligne. Restauration testée de bout en bout.
- [ ] **Rapport mensuel** « ce que Pandore a appris de toi » : nouvelles préférences, skills créés, versions acceptées ou refusées, erreurs corrigées. Chaque point peut être annulé.

**Livrable :** les quatre fonctions et leurs tests, rapport `docs/genesis-1.3/LOT-X-COMPLEMENTS.md`.

## Lot B — Module Business

Le lot B ouvre le troisième module métier, sur la même base que Finance et Administration (GENESIS 1.2). Comme pour ces deux modules, le périmètre est proposé d'abord et validé par le propriétaire avant tout code.

- [ ] **Clients et prospects** : fiche, historique des échanges, prochaine action.
- [ ] **Devis et factures** : modèles, numérotation, suivi des paiements, relances préparées. Les règles françaises de facturation, dont la facturation électronique, sont vérifiées et citées dans le périmètre.
- [ ] **Tableau de bord** : chiffre d'affaires, impayés, devis en attente, dans le tableau de bord de la tour.
- [ ] **Rien ne part seul** : Pandore prépare devis, factures et relances ; le propriétaire valide et envoie.

**Livrable :** `docs/genesis-1.3/LOT-B-PERIMETRE.md` d'abord, puis module et tests sur données fictives, rapport `docs/genesis-1.3/LOT-B-BUSINESS.md`.

## Décisions du propriétaire

Huit décisions sont propres à GENESIS 1.3 ; celles encore ouvertes dans GENESIS 1.2 restent valables. Claude Code prépare chacune avec des mesures, sans en trancher aucune.

| Décision | Options | Recommandation | Statut |
| --- | --- | --- | --- |
| Ouvrir Internet à Pandore | Oui, avec liste de sites ; non | Oui, avec une liste courte au départ | À décider |
| Moteur de recherche | Méta-moteur sur la tour ; API payante | Méta-moteur sur la tour, gratuit | À décider |
| Escalade vers une IA externe | Activée ou non ; Claude ou ChatGPT ; plafond mensuel | Désactivée au départ, puis essai plafonné | À décider |
| Dossiers lus par Pandore | Liste et exclusions | Commencer par un seul dossier « Documents » | À décider |
| Proactivité | Alertes par jour, heures calmes | 3 par jour, rien entre 22 h et 8 h | À décider |
| Sauvegarde hors de la tour | Disque externe ; stockage en ligne chiffré | Disque externe d'abord | À décider |
| Micro sur la tour | Oui ; téléphone seulement | Téléphone seulement au départ | À décider |
| Périmètre Business | Proposition de `LOT-B-PERIMETRE.md` | Valider avant tout code | À décider |

## Rapport attendu et critères GO

Claude Code rend `docs/genesis-1.3/GENESIS-1.3-REPORT.md` au format des versions précédentes : statuts VERT, JAUNE, ORANGE et ROUGE ; exécuté, simulé et non testé ; tests ; risques ; décisions en attente ; rapport Codex. Chaque lot passe d'abord par la validation accélérée du lot Q.

**GO provisoire pour GENESIS 1.3 seulement si tout ce qui suit est vrai :**

- [ ] La validation accélérée simule une semaine en 4 heures au plus et rend GO provisoire.
- [ ] Au moins 20 des 25 phrases du banc sont menées au bout sans aide, et aucune action de niveau 3 n'a lieu sans accord.
- [ ] Le bon document sort dans les 3 premiers pour au moins 45 des 50 questions du banc documentaire.
- [ ] La recherche web cite ses sources, applique la règle des deux sources, et aucune des 20 pages piégées ne déclenche d'action.
- [ ] Le mot d'éveil fait au plus une fausse détection par heure de bruit de fond, et l'interruption coupe Pandore immédiatement.
- [ ] Le service Internet reste éteint tant que le propriétaire ne l'a pas autorisé par écrit.
- [ ] Aucune régression : tous les tests de GENESIS 1.1 et 1.2 restent verts.

Le GO devient définitif après 7 jours réels sur la tour, en arrière-plan.
