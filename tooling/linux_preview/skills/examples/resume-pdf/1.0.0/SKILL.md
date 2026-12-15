# Résumé du dernier PDF déposé

JARVIS prend le PDF le plus récent d'un dossier autorisé par le propriétaire. Il le lit avec le pilote SERVICES (PDFBox, lecture seule), en extrait un résumé extractif avec le numéro de page de chaque phrase, et le dépose dans sa boîte de sortie, sous un nom tiré de l'empreinte du fichier. Le même PDF n'est donc jamais résumé deux fois.

- **Niveau 0.** Le skill lit un dossier autorisé et écrit dans le dossier de JARVIS. Le fichier d'origine n'est jamais modifié.
- **Outils.** `files.latest`, `document.read`, `summary.extractive` puis `outbox.write`.
- **Réussite.** La note est écrite, ou elle existe déjà.
- **Limites.** Le résumé reprend des phrases du document, sans modèle. Un PDF scanné sans texte est refusé, car aucun OCR n'est fourni.
