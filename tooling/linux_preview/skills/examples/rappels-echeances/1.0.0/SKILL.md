# rappels-echeances 1.0.0

Repère garanties, abonnements, impôts et échéances datés et crée des rappels locaux.

**Niveau proposé :** 1 (données personnelles ou lecture élargie). Brouillon inactif tant que le propriétaire n'a pas approuvé cette empreinte exacte.

Repère, dans les notes et tableaux d'un dossier autorisé, les dates proches d'un mot d'échéance (garantie, abonnement, impôt, expiration, résiliation, assurance) et les ajoute à `$R/state/reminders.jsonl` (sans doublon). Le briefing du matin les annonce. Rien n'est envoyé.

**Outils (registre fermé) :** `deadlines.scan`, `reminders.add`, `outbox.write`.
