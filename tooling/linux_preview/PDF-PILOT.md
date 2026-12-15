# Pilote SERVICES Linux : PDF, devis et tableaux locaux

Le même lanceur sert à chercher dans Wikipédia (`knowledge-ask`) et à lancer
les commandes SERVICES sur des fichiers choisis. Aucun réseau, aucun routage par
le modèle et aucune modification des fichiers d'origine. Les résultats sont
imprimés en JSON ; aucun rapport n'est enregistré automatiquement.

Utiliser Linux avec GNU coreutils, `flock` et un JDK 11+ (compilateur et outil JAR).
Récupérer séparément les JAR officiels
[PDFBox app 2.0.33](https://repo.maven.apache.org/maven2/org/apache/pdfbox/pdfbox-app/2.0.33/)
et [Gson 2.11.0](https://repo.maven.apache.org/maven2/com/google/code/gson/gson/2.11.0/).
Le lanceur vérifie leurs empreintes à la compilation et ne les télécharge pas.

```bash
bash tooling/linux_preview/jarvis-linux build-services /chemin/pdfbox-app-2.0.33.jar /chemin/gson-2.11.0.jar
printf '%s\n' 'garantie' |
  bash tooling/linux_preview/jarvis-linux pdf-find /chemin/dossier Devis-A.pdf Devis-B.pdf
bash tooling/linux_preview/jarvis-linux document-read /chemin/dossier Notice.docx
bash tooling/linux_preview/jarvis-linux quote-compare /chemin/dossier Devis-A.pdf Devis-B.pdf
bash tooling/linux_preview/jarvis-linux table-analyze /chemin/dossier budget.csv stats montant
bash tooling/linux_preview/jarvis-linux table-analyze /chemin/dossier budget.csv group-sum montant categorie
```

- **Aperçu de documents :** extraits bornés en lecture seule pour PDF textuel, DOCX, TXT, Markdown et CSV. Seuls les PDF sont paginés. Un DOCX avec révisions, champs ou marques complexes est refusé ; l’extrait n’est pas un rendu Word.
- **PDF :** recherche par expression littérale, résultat avec fichier, page,
  extrait et empreinte. Un PDF sans texte exploitable nécessite un OCR (non fourni).
- **Devis :** compare les deux totaux TTC, pas les prestations. Chaque PDF doit
  contenir exactement une ligne explicite telle que `Total TTC : 1 200,50 EUR`.
  La devise en euros doit être écrite. En cas d'ambiguïté, de ligne absente ou
  de format non pris en charge, aucun écart ni classement n'est donné. Deux
  copies identiques ne sont pas traitées comme deux devis distincts. Un
  total extrait est accompagné de la page, du texte et de l'empreinte.
- **Tableaux :** CSV UTF-8 séparé par des virgules ou JSON tabulaire, avec
  colonnes nommées explicitement. Les décimales utilisent le point. Indique
  une seule colonne de montants partageant la même unité ; le programme
  ne détecte pas les monnaies ni les unités. Les sommes sont décimales exactes.
  La moyenne peut être arrondie ; le rapport inclut aussi sa fraction exacte.

Utiliser un dossier local sous ton contrôle, avec les fichiers explicitement
nommés. Maximum 2 Mio par fichier et 100 pages par PDF, traitement limité à
30 secondes (hors attente éventuelle de compilation). Ne pas utiliser un
dossier qu'un autre processus ou utilisateur peut modifier pendant la lecture.
Ce pilote n'est pas un bac à sable et ne doit pas être exposé comme service
réseau. Les extraits sont des données, pas des commandes. Le résultat ne
contient pas les chemins absolus.
