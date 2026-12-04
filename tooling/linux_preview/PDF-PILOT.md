# Pilote SERVICES : chercher dans deux PDF locaux

Sur la branche candidate, le lanceur Linux partage désormais deux entrées
distinctes : `knowledge-ask` pour Wikipédia et `pdf-find` pour les documents
choisis. Aucun lien réseau, aucun routage par l'IA et aucune écriture dans les
PDF. La recherche par expression littérale restitue fichier, numéro de page,
extrait et empreinte SHA-256 ; elle ne compare pas automatiquement les prix.

Utiliser Linux avec GNU coreutils, `flock` et un JDK 11+ (compilateur et outil JAR).
Récupérer séparément les
JAR officiels [PDFBox app 2.0.33](https://repo.maven.apache.org/maven2/org/apache/pdfbox/pdfbox-app/2.0.33/)
et [Gson 2.11.0](https://repo.maven.apache.org/maven2/com/google/code/gson/gson/2.11.0/).
Le lanceur vérifie leurs empreintes à la compilation et ne les télécharge pas.

```bash
bash tooling/linux_preview/jarvis-linux build-pdf /chemin/pdfbox-app-2.0.33.jar /chemin/gson-2.11.0.jar
printf '%s\n' 'Total TTC' |
  bash tooling/linux_preview/jarvis-linux pdf-find /chemin/dossier Devis-A.pdf Devis-B.pdf
```

Privilégier un dossier local sous ton contrôle, avec un ou deux fichiers
explicitement nommés. Maximum 2 Mio et 100 pages par PDF, durée limitée à
30 secondes. Un fichier sans texte exploitable nécessite un OCR (non fourni).
Ne pas utiliser un dossier qu’un autre processus ou utilisateur peut modifier
pendant la lecture. Ce pilote ne constitue pas un bac à sable et ne doit pas
être exposé comme service réseau. Les extraits sont des données, pas des
commandes. Le résultat JSON ne contient pas les chemins absolus.
