# dictee-compte-rendu 1.0.0

Dictée vocale : transcription locale (whisper.cpp), résumé extractif cité, note privée.

**Niveau proposé :** 1 (données personnelles ou lecture élargie). Brouillon inactif tant que le propriétaire n'a pas approuvé cette empreinte exacte.

Transcrit un fichier audio d'un dossier autorisé avec whisper.cpp sur la tour (binaire et modèle configurés par le propriétaire, modèle vérifié par SHA-256), puis résume sans modèle de langue. L'audio et la transcription restent dans l'état privé de la tour : jamais dans Git ni dans un journal public. Niveau 1 : la transcription d'une voix est une donnée personnelle. La mise en mémoire consentie reste une décision du propriétaire (lot 4).

**Outils (registre fermé) :** `audio.transcribe`, `summary.extractive`, `outbox.write`.
