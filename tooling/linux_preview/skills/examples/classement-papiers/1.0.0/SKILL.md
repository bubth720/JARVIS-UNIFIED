# classement-papiers 1.0.0

Range un dossier d'arrivée par type et par année ; déplace sans jamais supprimer ni écraser, avec journal d'annulation.

**Niveau proposé :** 2 (action déléguée et réversible). Brouillon inactif tant que le propriétaire n'a pas approuvé cette empreinte exacte.

Propose d'abord un plan (type d'après le nom du fichier, année d'après le nom ou la date du fichier), puis déplace chaque fichier dans `Type/Année/` sur le même disque : jamais d'écrasement, jamais de suppression, fichier modifié depuis le plan laissé en place. Chaque déplacement est écrit dans un journal avant d'être fait ; `skills.py undo JOURNAL` remet tout en place. Niveau 2 : action déléguée et réversible.

**Outils (registre fermé) :** `files.plan`, `files.move`, `outbox.write`.
