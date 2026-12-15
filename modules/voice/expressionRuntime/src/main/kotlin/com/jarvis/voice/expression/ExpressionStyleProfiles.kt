package com.jarvis.voice.expression

/** Local software labels matching CORE ID-01's readStyle(context), not a new wire contract. */
enum class ExpressionContext { DAILY, WORK, URGENT }
enum class PublicPersonaStyle { ELEGANT, PLAIN }
data class PublicPersonaStyleIntent(val context: ExpressionContext, val style: PublicPersonaStyle, val tutoiement: Boolean)
fun interface PersonaStylePort { fun readStyle(context: ExpressionContext): PublicPersonaStyleIntent }
/** GENESIS 1.2: one label per sentence, chosen by Pandore (closed list, same as the tower's pandore.EMOTIONS). */
enum class PandoreEmotion(val label: String) {
    CALME("calme"), JOIE("joie"), TENDRESSE("tendresse"), SERIEUX("serieux"), IRONIE("ironie"), INQUIETUDE("inquietude");
    companion object { fun fromLabel(label: String?) = entries.firstOrNull { it.label == label } ?: CALME }
}
data class ExpressionStyleProfile(val id: String, val context: ExpressionContext, val pauseMs: Int,
    val emotion: PandoreEmotion = PandoreEmotion.CALME) {
    init { require(id in setOf("neutral-v1", "pandore-v1", LEGACY_ATHENA_ID, "custom-v1") && pauseMs in 0..1500) }
    companion object { /** LEGACY (GENESIS 1.2): former id of pandore-v1, still accepted when read back. */ const val LEGACY_ATHENA_ID = "athena-v1" }
}
object ExpressionStyleProfiles {
    fun neutral(context: ExpressionContext = ExpressionContext.DAILY) = ExpressionStyleProfile("neutral-v1",context,0)
    fun pandore(context: ExpressionContext = ExpressionContext.DAILY) = ExpressionStyleProfile("pandore-v1",context,
        when(context) { ExpressionContext.DAILY -> 500; ExpressionContext.WORK -> 250; ExpressionContext.URGENT -> 0 })
    /** LEGACY (GENESIS 1.2): Athena is the former name of Pandore; same profile, new id. */
    @Deprecated("Athena was renamed Pandore", ReplaceWith("pandore(context)"))
    fun athena(context: ExpressionContext = ExpressionContext.DAILY) = pandore(context) // LEGACY
    /** Reads a stored id: "athena-v1" is migrated to "pandore-v1". */
    fun fromId(id: String, context: ExpressionContext = ExpressionContext.DAILY) = when(id) {
        "neutral-v1" -> neutral(context)
        "pandore-v1", ExpressionStyleProfile.LEGACY_ATHENA_ID -> pandore(context)
        else -> throw IllegalArgumentException("STYLE_UNKNOWN")
    }
    /**
     * Per-sentence routing (lot V): the sentence's emotion keeps the pandore-v1 style and only adjusts the pause
     * after it; the voice profile (clip) for that emotion is chosen on the tower from the owner's private palette.
     * Urgent context never adds pauses.
     */
    fun pandoreFor(emotion: PandoreEmotion, context: ExpressionContext = ExpressionContext.DAILY): ExpressionStyleProfile {
        val base = pandore(context)
        if (context == ExpressionContext.URGENT) return base.copy(emotion = emotion)
        val pause = when (emotion) {
            PandoreEmotion.CALME, PandoreEmotion.JOIE -> base.pauseMs
            PandoreEmotion.TENDRESSE, PandoreEmotion.SERIEUX, PandoreEmotion.INQUIETUDE -> base.pauseMs + 150
            PandoreEmotion.IRONIE -> base.pauseMs + 250
        }
        return base.copy(pauseMs = pause.coerceAtMost(1500), emotion = emotion)
    }
    fun fromPublicIntent(intent: PublicPersonaStyleIntent) = when(intent.style) {
        PublicPersonaStyle.PLAIN -> neutral(intent.context)
        PublicPersonaStyle.ELEGANT -> pandore(intent.context)
    }
}
sealed interface ProsodyPlanningResult {
    data class Ready(val plan: LocalProsodyPlan, val style: ExpressionStyleProfile) : ProsodyPlanningResult {
        override fun toString() = "Ready(style=${style.id}, segments=${plan.segments.size})"
    }
    data class Unsupported(val fields: Set<String>, val code: String = "STYLE_UNSUPPORTED") : ProsodyPlanningResult
}
object ProsodyPlannerAdapter {
    fun unsupported(plan: VoiceExpressionPlan, requireNativeEmotion: Boolean = false): Set<String> = buildSet {
        if(plan.request.intensity != null) add("intensity")
        if(plan.request.speedRequested != null) add("rhythm")
        if(requireNativeEmotion && plan.request.expressionIntent != "NEUTRAL") add("emotion")
    }
    /** Intensity/rhythm never mutate sampling or text. Existing explicit pause values take priority. */
    fun prepare(plan: VoiceExpressionPlan, style: ExpressionStyleProfile,
        prepareExisting: (VoiceExpressionPlan) -> LocalProsodyPlan,
        requireNativeEmotion: Boolean = false): ProsodyPlanningResult {
        val unsupported=unsupported(plan,requireNativeEmotion)
        if(unsupported.isNotEmpty()) return ProsodyPlanningResult.Unsupported(unsupported)
        val pause=plan.request.pauseMs ?: if(plan.request.allowSentencePauses) style.pauseMs else 0
        val request=plan.request.copy(pauseMs=pause)
        LocalProsodyPlanner.requireExactText(plan.request.utteranceText,request.utteranceText)
        val policy=ExpressionPolicy.plan(request,plan.binding,plan.sampling,plan.seed)
        return ProsodyPlanningResult.Ready(prepareExisting(policy),style)
    }
}
