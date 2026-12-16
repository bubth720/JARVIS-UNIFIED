# resume-contrat 1.0.0

Résume un contrat : durée, préavis, montants, reconduction et pénalités, avec pages citées.

**Niveau proposé :** 0 (local, lecture). Brouillon inactif tant que le propriétaire n'a pas approuvé cette empreinte exacte.

Lecture seule du document (pilote SERVICES), puis repérage déterministe des clauses (durée, préavis, montants, reconduction, résiliation, pénalités, engagement), chacune avec sa page. Ce que le skill ne trouve pas est dit explicitement. Ce n'est pas un avis juridique.

**Outils (registre fermé) :** `document.read`, `contract.clauses`, `outbox.write`.
