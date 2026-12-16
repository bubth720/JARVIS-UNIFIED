# briefing-matin 1.0.0

Chaque matin : missions des dernières 24 h, accords en attente, santé de la tour et rappels du jour.

**Niveau proposé :** 0 (local, lecture). Brouillon inactif tant que le propriétaire n'a pas approuvé cette empreinte exacte.

Pandore lit le journal des missions (`missions.py`), la santé (`health.py`) et les rappels enregistrés, puis écrit une note dans la boîte de sortie privée de JARVIS. Lecture seule : rien n'est envoyé, rien n'est modifié.

**Outils (registre fermé) :** `status.digest`, `outbox.write`.
