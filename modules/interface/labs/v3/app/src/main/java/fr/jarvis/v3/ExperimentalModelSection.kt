package fr.jarvis.v3

import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import fr.jarvis.v3.conv.ConvApp
import fr.jarvis.v3.conv.ModelId

@Composable
internal fun ExperimentalModelSection(app: ConvApp) {
    var enabled by remember(app) { mutableStateOf(app.experimental1p7b) }
    Text("MODÈLE LOCAL", style = Holo.label)
    Text(
        if (enabled) "Demandé : Qwen3 1,7B expérimental (contexte 1536 · 2 threads)."
        else "Demandé : Qwen3 0,6B (ÉCO, par défaut).",
        style = Holo.body
    )
    Text(
        "Sans téléchargement automatique. Importe ${ModelId.QWEN3_1_7B.filename}. " +
            "JARVIS utilise le 0,6B si le fichier n’est pas vérifié ou si la mémoire ou la température ne permettent pas le 1,7B.",
        style = Holo.small
    )
    Text("Le changement s’applique à la prochaine session. Ferme la session pour libérer le modèle actif.", style = Holo.small)
    Pill(if (enabled) "Revenir au 0,6B" else "Essayer le 1,7B expérimental", "settings-experimental-1p7b", active = enabled) {
        enabled = !enabled
        app.experimental1p7b = enabled
    }
}
