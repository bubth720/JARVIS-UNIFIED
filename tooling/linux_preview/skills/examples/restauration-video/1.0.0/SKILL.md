# restauration-video 1.0.0

Lance une restauration STUDIO PERSONA décrite par une phrase, par processus et fichier JSON.

**Niveau proposé :** 2 (action déléguée et réversible). Brouillon inactif tant que le propriétaire n'a pas approuvé cette empreinte exacte.

La phrase choisit des traitements dans une liste fermée (débruitage, netteté, couleurs, stabilisation, agrandissement). Le skill écrit un fichier de travail JSON (`jarvis.studio-job/1`) et lance la CLI `studio-ia` configurée par le propriétaire ; la source n'est jamais modifiée (vérifiée par SHA-256) et le résultat est écrit sous un nouveau nom. Le format exact de la CLI STUDIO PERSONA est à confirmer : voir LOT-S-SKILLS.md.

**Outils (registre fermé) :** `studio.restore`, `outbox.write`.
