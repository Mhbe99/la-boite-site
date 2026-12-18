# Déposer un épisode

Dépose un fichier `.json` (recommandé) ou `.txt` dans ce dossier, puis valide (Commit).
La vidéo arrive en quelques minutes dans **Releases**.

## Format JSON (recommandé)

```
{
  "titre": "Eternel Incompris - S’en sortir",
  "voix_edge": "fr-FR-HenriNeural",
  "vitesse": "-5%",
  "segments": [
    {"n": 1, "texte": "...", "mots_cles_visuels": ["mot-clé en anglais", "..."]}
  ]
}
```

- `voix_edge` et `vitesse` sont facultatifs.
- Une photo Pexels par segment si le secret `PEXELS_API_KEY` est configuré.
- Les autres champs (question_finale, resume…) sont ignorés par le rendu.

## Images perso (prioritaires sur Pexels)

Dossier du même nom que l'épisode : `episodes/ep01/1.jpg`, `2.jpg`… à ajouter AVANT le fichier épisode.
