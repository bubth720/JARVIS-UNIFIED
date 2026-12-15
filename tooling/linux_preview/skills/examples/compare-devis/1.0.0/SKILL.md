# compare-devis 1.0.0

Compare 2 à 5 devis PDF : totaux exacts au centime, page citée, écart au moins cher.

**Niveau proposé :** 0 (local, lecture). Brouillon inactif tant que le propriétaire n'a pas approuvé cette empreinte exacte.

Chaque devis est comparé au premier par le pilote SERVICES (`quote_compare`) : total TTC exact au centime, page et ligne citées. Un devis ambigu est refusé et listé, jamais deviné. Égalité : aucun classement.

**Outils (registre fermé) :** `quote.compare`, `outbox.write`.
