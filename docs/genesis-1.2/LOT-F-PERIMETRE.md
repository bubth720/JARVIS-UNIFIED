# Lot F — Périmètre des modules Finance et Administration

16 décembre 2026 · GENESIS 1.2 · **proposition, à valider par le propriétaire avant tout code**

Ce document fixe ce que les deux premiers modules métier feront et ce qu'ils ne feront pas. **Aucun code n'est écrit pour ce lot** tant que le propriétaire ne l'a pas validé, comme le demande la mission. Le détail prévu par le cahier GENESIS (§7 à §12) n'est pas dans le dépôt : ce périmètre en tient lieu, à corriger. Chaque point à trancher est marqué **À décider**.

## 1. Principes communs

1. **Local uniquement.** Pas d'accès bancaire en ligne, pas d'agrégateur, pas de DSP2, pas de compte chez un tiers. Les données entrent par des fichiers que le propriétaire dépose.
2. **Sensible par défaut.** Toute donnée financière ou administrative est marquée sensible :
   - elle n'est jamais rappelée dans le contexte d'un modèle sans demande explicite ;
   - elle n'entre jamais dans un jeu d'entraînement, sauf consentement explicite et révocable (mémoire consentie de GENESIS 1.1, `consented_memory.py`) ;
   - elle n'apparaît dans aucun journal en clair ni dans aucune preuve publique.
3. **Stockage :** sur le disque chiffré de la tour, sous `$R/finance/` et `$R/admin/` (en 0700), hors de tout dépôt Git, inclus dans la sauvegarde chiffrée existante.
4. **JARVIS prépare, le propriétaire décide.** Rien ne part sans lui : aucun paiement, aucun envoi de courrier, aucune signature, aucun virement. Il n'existe aucun outil qui le ferait.
5. **Pandore informe sans promettre.** Elle montre les chiffres, les écarts et les options, sans jamais présenter un placement, un crédit ou une économie comme certains. Pour un enjeu important, elle suggère un professionnel (conseiller, notaire, expert-comptable).
6. **Même chemin d'action que le reste.** Le module passe par des skills et `missions.py`, aux niveaux de la grille. Pandore n'a aucun droit de plus.
7. **Briques réutilisées.** Côté SERVICES : `TableService`, `StructuredAnalyst`, la lecture de PDF et la comparaison de devis. Les skills du lot S : `suivi-budget`, `rappels-echeances`, `classement-papiers`, `compare-devis` et `resume-contrat`.

## 2. Finance

### Ce qui est dans le périmètre

| Fonction | Description | Données | Niveau proposé |
| --- | --- | --- | --- |
| F1. Import de relevés | CSV des principales banques françaises (séparateur, décimale à virgule, dates jj/mm/aaaa) ; PDF texte via `document-read`. Doublons détectés par empreinte de ligne. | Relevés déposés | 1 |
| F2. Catégories | Règles d'abord (libellé, montant, récurrence), corrigeables à la main. Une correction devient une règle locale, sans modèle de langue. | Table de règles locale | 1 |
| F3. Budget mensuel | Limite par catégorie, suivi du mois, alerte à 80 % et à 100 % (seuils réglables). | Budgets | 0 (lecture), 1 (réglage) |
| F4. Abonnements | Détection des prélèvements récurrents (même libellé, montant stable, période de 7, 30 ou 365 jours ± 3). Liste avec date de reconduction, en lien avec `rappels-echeances`. | Relevés | 0 |
| F5. Vue Finance | Page du tableau de bord local de la tour (127.0.0.1) : mois en cours, catégories, alertes, abonnements. Lecture seule. | — | 0 |
| F6. Questions à Pandore | « Combien en courses ce mois-ci ? », « Quels abonnements ? ». La réponse est calculée par les outils ; le modèle ne fait que la formuler. | — | 0 |

### Ce qui est hors périmètre

- La connexion à une banque, l'import automatique ou le stockage d'identifiants bancaires.
- Les ordres de paiement, virements et résiliations envoyés automatiquement.
- Le conseil en investissement, les prévisions de marché et le choix de placements.
- La déclaration d'impôts. Seul un rappel d'échéance est prévu, via `rappels-echeances`.
- OFX/QIF et la multidevise. **À décider** : faut-il les ajouter plus tard ?

### Tests prévus, sur données fictives uniquement

- Import CSV et PDF : banque A, banque B, fichier corrompu, doublons.
- Catégories : apprentissage après correction, et la même règle donne le même résultat.
- Budget : alertes aux seuils.
- Abonnements : un mensuel, un annuel, un faux positif (achat ponctuel au même magasin).
- Confidentialité :
  - aucune donnée dans les journaux ;
  - refus de stocker dans un dépôt Git ;
  - exclusion de l'entraînement vérifiée avec la boucle d'apprentissage.

## 3. Administration

### Ce qui est dans le périmètre

| Fonction | Description | Niveau proposé |
| --- | --- | --- |
| A1. Coffre de documents | Classement par type et par année (`classement-papiers`), index local en texte intégral (PDF texte), recherche (« mon contrat d'assurance habitation »). Déplacements avec journal d'annulation, jamais de suppression. | 2 (classement), 0 (recherche) |
| A2. Échéances | Garanties, préavis, renouvellements, impôts, contrôle technique, extraits des documents (`deadlines.scan`, `contract.clauses`), puis rappels. | 1 |
| A3. Courriers types | Modèles relus par le propriétaire : résiliation (avec rappel du préavis), réclamation, demande de remboursement, changement d'adresse. Remplis à partir des documents du coffre et écrits dans `outbox/`, en texte ou en PDF. | 0 (brouillon) |
| A4. Résumé de contrat | `resume-contrat` appliqué au coffre. | 0 |
| A5. Suivi des démarches | Liste locale « envoyé le / réponse attendue le », tenue par le propriétaire, avec relance proposée. | 1 |

### Ce qui est hors périmètre

- L'envoi d'un courrier : ni e-mail, ni recommandé électronique, ni impression automatique.
- La signature électronique.
- La connexion aux sites administratifs (impots.gouv, ameli, CAF…).
- Le conseil juridique : Pandore résume, cite le passage et suggère un professionnel.
- La reconnaissance de documents scannés (OCR). **À décider** : faut-il ajouter Tesseract en local plus tard ?

### Tests prévus, sur données fictives uniquement

- Classement et annulation.
- Recherche dans le coffre.
- Extraction des échéances sur 5 contrats fictifs.
- Courrier de résiliation rempli à partir d'un contrat fictif, sans aucun envoi possible (vérifié par l'absence d'outil réseau).

## 4. Livraison prévue, après validation

1. Un module `tooling/linux_preview/finance/` et un module `tooling/linux_preview/admin/`, avec leurs outils ajoutés au registre fermé et leurs skills en brouillon.
2. Les tests sur données fictives, de 20 à 30 cas pour les deux modules.
3. La vue Finance du tableau de bord.
4. Le rapport `docs/genesis-1.2/LOT-F-FINANCE-ADMIN.md`.

## 5. À décider par le propriétaire

1. Valider ou corriger ce périmètre (F1 à F6, A1 à A5).
2. Les banques dont il faut lire le format CSV en premier. Il faudra un relevé d'exemple **anonymisé**, que tu fournis.
3. Les seuils d'alerte du budget (80 % et 100 % proposés).
4. Les niveaux de permission proposés.
5. OFX/QIF, multidevise et OCR : plus tard ou jamais.
6. La liste des courriers types à écrire en premier.
