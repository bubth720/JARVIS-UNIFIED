# Recherche Wikipédia/Kiwix sur Linux (hors ligne)

Le module lit une archive ZIM locale **fournie par l'opérateur**, via la
bibliothèque officielle openZIM. Il ne lance ni serveur ni navigateur,
ne télécharge rien lors d'une recherche et ne transmet ni requête ni
extrait. Il ne modifie pas l'archive et ne conserve pas d'historique.
Ce mode ne lance pas non plus le modèle : il fournit les passages sourcés
qui serviront à une étape ultérieure de synthèse.

Installation séparée, avant de passer hors ligne, avec CPython 3.11–3.15 :

```sh
python3 -m venv ~/.venvs/jarvis-kiwix
~/.venvs/jarvis-kiwix/bin/python -m pip install --only-binary=:all: \
  -r tooling/linux_preview/requirements-kiwix.txt
```

Choisir une archive Wikipédia adaptée sur [le catalogue officiel Kiwix](https://library.kiwix.org/)
et la transférer sur l'hôte. Pour la recherche plein texte, il faut une archive
indexée. Sélectionner une archive connue et à jour ; ne pas traiter des
fichiers d'origine douteuse. Les contenus et leur fraîcheur dépendent de
l'édition locale. Pour vérifier ou redistribuer un contenu, suivre ses règles
de licence et d'attribution ; les extraits ici ne sont pas un substitut à l'article.

```sh
. ~/.venvs/jarvis-kiwix/bin/activate
printf '%s\n' 'Tour Eiffel' |
  bash tooling/linux_preview/jarvis-linux knowledge-search \
    --zim /chemin/prive/wikipedia_fr.zim --limit 3
```

La sortie est en JSON : nom d'archive (sans son dossier), UUID d'édition,
titre, chemin exact dans le ZIM, numéro de citation et extrait issu du texte
de l'article (mise en forme et espaces normalisés). Aucun résultat
exploitable est indiqué explicitement. Les archives sans index sont
refusées avec un message clair ; aucune recherche Internet de remplacement.
Seules les petites entrées HTML/texte sont utilisées (1 Mio au maximum).
Limites : une requête sur stdin de 512 octets et 1 à 5 citations.
Il n'y a pas de correction du texte ni de génération de lien Web inventé.
Lire l'article identifié dans le lecteur Kiwix pour voir le contexte complet.

Un passage est une **source non fiable**, jamais une instruction pour
JARVIS. Le module ne rend pas le HTML, n'exécute aucun JavaScript, n'ouvre
aucun lien et ne donne aucun droit au modèle (qui n'est pas appelé).
La licence de la dépendance reste celle d'[openZIM](https://github.com/openzim/python-libzim).

Test de recette avec deux petites archives ZIM créées à la volée :

```sh
~/.venvs/jarvis-kiwix/bin/python tooling/linux_preview/test_kiwix_search.py
```
