# suivi-budget 1.0.0

Lit un relevé CSV, totalise par catégorie au centime et signale les dépassements de limites.

**Niveau proposé :** 1 (données personnelles ou lecture élargie). Brouillon inactif tant que le propriétaire n'a pas approuvé cette empreinte exacte.

Totaux exacts par catégorie (pilote SERVICES `table_analyze`, sans formule ni macro), comparés aux limites données par le propriétaire. Niveau 1 : données financières personnelles. Aucune banque en ligne, aucun conseil d'investissement.

**Outils (registre fermé) :** `table.analyze`, `budget.check`, `outbox.write`.
