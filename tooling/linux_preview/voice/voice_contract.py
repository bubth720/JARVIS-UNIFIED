"""Pandore's voice contract on the tower: the same closed CORE -> VOICE v1 contract as Android.

`CoreVoiceRequestV1` mirrors modules/voice/expressionRuntime/.../ExpressionContract.kt field for field, with the same
limits and the same fail-closed parsing (docs: modules/voice/docs/mission005i/CONTRAT-CORE-VOICE.md). Nothing here
picks a voice: `identityId` names the voice identity (a timbre file or, later, an authorised recording profile).

Four ways of speaking are fixed presets of that contract (intent, intensity, speed, pause), never a new field:
neutre, chaleureuse, explicative, alerte. The pause values reuse the pandore-v1 style (500 / 250 / 0 ms by context,
ExpressionStyleProfiles.kt); Pandore's six sentence emotions map onto the four ways of speaking.

What a voice engine really applies is reported per field (applied / unsupported), as ExpressionPolicy does: the
Pocket engine applies nothing but the voice itself; the original-voice engine applies speed, pause, intensity and
intent through explicit, documented signal processing (voice_original.py).
"""
from dataclasses import dataclass, replace
import json
import math
import re
import uuid

VERSION = 1
KEYS = {"version", "utteranceText", "identityId", "personaId", "expressionIntent", "intensity", "priority",
        "speedRequested", "pauseMs", "flags"}
INTENTS = ("INFORMATIVE", "CONVERSATION", "SERIOUS", "URGENT", "CURIOUS", "SURPRISED", "HUMOROUS", "NEUTRAL")
RESERVED = re.compile(r"<(?:unk|s|/s|pad)>")


class ContractError(ValueError):
    """Never carries the received text (the contract forbids logging it)."""


def _uuid(value, what):
    try:
        ok = isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        ok = False
    if not ok:
        raise ContractError(f"{what} invalide")
    return value


@dataclass(frozen=True)
class CoreVoiceRequestV1:
    utteranceText: str
    identityId: str
    personaId: str | None = None
    expressionIntent: str = "NEUTRAL"
    intensity: float | None = None
    priority: int = 0
    speedRequested: float | None = None
    pauseMs: int | None = None
    allowSentencePauses: bool = False

    def __post_init__(self):
        t = self.utteranceText
        if not (isinstance(t, str) and 1 <= len(t) <= 300 and t.strip()
                and not any((ord(c) < 32 or 127 <= ord(c) < 160) and c != "\n" for c in t) and not RESERVED.search(t)):
            raise ContractError("Texte invalide ou jeton réservé")
        _uuid(self.identityId, "Identité")
        if self.personaId is not None:
            _uuid(self.personaId, "Persona")
        if not (isinstance(self.expressionIntent, str) and re.fullmatch(r"[A-Z_]{1,40}", self.expressionIntent)):
            raise ContractError("Intention invalide")
        if type(self.priority) is not int or not 0 <= self.priority <= 3:
            raise ContractError("Priorité invalide")
        for name, value, lo, hi in (("Intensité", self.intensity, 0.0, 1.0), ("Vitesse", self.speedRequested, 0.5, 2.0)):
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi):
                raise ContractError(f"{name} invalide")
        if self.pauseMs is not None and (type(self.pauseMs) is not int or not 0 <= self.pauseMs <= 1500):
            raise ContractError("Pause invalide")
        if type(self.allowSentencePauses) is not bool:
            raise ContractError("Booléen requis")

    @property
    def intent(self):
        """Known intent, else NEUTRAL (an unknown but well-formed intent degrades, it does not fail)."""
        return self.expressionIntent if self.expressionIntent in INTENTS else "NEUTRAL"

    def json(self):
        return json.dumps({"version": VERSION, "utteranceText": self.utteranceText, "identityId": self.identityId,
                           "personaId": self.personaId, "expressionIntent": self.expressionIntent,
                           "intensity": self.intensity, "priority": self.priority,
                           "speedRequested": self.speedRequested, "pauseMs": self.pauseMs,
                           "flags": {"allowSentencePauses": self.allowSentencePauses}},
                          ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def parse(raw):
        try:
            return _decode(raw)
        except ContractError:
            raise ContractError("Contrat v1 invalide : version, champs, types ou limites incompatibles") from None
        except (ValueError, TypeError, KeyError, AttributeError):
            raise ContractError("Contrat v1 invalide : version, champs, types ou limites incompatibles") from None


def _no_duplicates(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ContractError("Clé dupliquée")
    return dict(pairs)


def _reject_constant(_):
    raise ContractError("Nombre non fini")


def _decode(raw):
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > 8192 or raw.count("{") + raw.count("[") > 4:
        raise ContractError("Contrat trop grand ou profond")
    j = json.loads(raw, object_pairs_hook=_no_duplicates, parse_constant=_reject_constant)
    if not isinstance(j, dict) or set(j) != KEYS:
        raise ContractError("Champs v1 incompatibles")
    flags = j["flags"]
    if not isinstance(flags, dict) or set(flags) != {"allowSentencePauses"} or type(flags["allowSentencePauses"]) is not bool:
        raise ContractError("Flags inconnus")

    def number(key):
        v = j[key]
        if v is None:
            return None
        if type(v) not in (int, float):
            raise ContractError("Nombre requis")
        return float(v)

    def integer(key):
        v = number(key)
        if v is None or v != int(v):
            raise ContractError("Entier requis")
        return int(v)

    if integer("version") != VERSION:
        raise ContractError("Version non prise en charge")
    for key in ("utteranceText", "identityId", "expressionIntent"):
        if not isinstance(j[key], str):
            raise ContractError("Chaîne requise")
    if j["personaId"] is not None and not isinstance(j["personaId"], str):
        raise ContractError("Chaîne requise")
    return CoreVoiceRequestV1(j["utteranceText"], j["identityId"], j["personaId"], j["expressionIntent"],
                              number("intensity"), integer("priority"), number("speedRequested"),
                              None if j["pauseMs"] is None else integer("pauseMs"), flags["allowSentencePauses"])


# ---------------------------------------------------------------- the four ways of speaking
@dataclass(frozen=True)
class SpeakingStyle:
    id: str
    label: str
    intent: str          # expressionIntent
    intensity: float     # 0..1: how much the melody moves (0.5 = as synthesised)
    speed: float         # speedRequested
    pause_ms: int        # pause between sentences
    summary: str


STYLES = {s.id: s for s in (
    SpeakingStyle("neutre", "Neutre", "NEUTRAL", 0.50, 1.00, 250,
                  "Débit posé, mélodie telle que synthétisée, pause courte (contexte travail de pandore-v1)."),
    SpeakingStyle("chaleureuse", "Chaleureuse", "CONVERSATION", 0.40, 0.93, 500,
                  "Un peu plus lente et plus douce, mélodie arrondie, pause quotidienne de pandore-v1."),
    SpeakingStyle("explicative", "Explicative", "INFORMATIVE", 0.62, 0.90, 650,
                  "Plus lente, pauses longues entre les étapes, mélodie un peu plus marquée pour souligner."),
    SpeakingStyle("alerte", "Alerte", "URGENT", 0.80, 1.10, 0,
                  "Plus rapide, mélodie plus vive, aucune pause ajoutée (contexte urgent de pandore-v1)."),
)}

# Pandore's sentence emotions (pandore.EMOTIONS) -> way of speaking. Irony keeps a neutral voice: the words carry it.
EMOTION_STYLE = {"calme": "neutre", "joie": "chaleureuse", "tendresse": "chaleureuse", "serieux": "explicative",
                 "ironie": "neutre", "inquietude": "alerte"}


def style_for(emotion=None, urgent=False):
    return STYLES["alerte" if urgent else EMOTION_STYLE.get(emotion, "neutre")]


def request_for(text, identity_id, style, persona_id=None):
    """The contract request a way of speaking produces for a text (pauses allowed: the planner splits sentences)."""
    s = STYLES[style] if isinstance(style, str) else style
    return CoreVoiceRequestV1(text, identity_id, persona_id, s.intent, s.intensity, 0, s.speed, s.pause_ms, True)


def effects(request, capabilities):
    """What an engine with these capabilities really does with each requested field (as ExpressionPolicy.plan)."""
    out = []
    if request.expressionIntent != request.intent:
        out.append(("intent", "degraded", "Intention inconnue : repli NEUTRAL"))
    fields = (("intent", request.intent != "NEUTRAL"), ("intensity", request.intensity is not None),
              ("speed", request.speedRequested is not None),
              ("pause", request.pauseMs is not None and request.allowSentencePauses))
    for field, asked in fields:
        if asked:
            out.append((field, "applied", "") if field in capabilities else (field, "unsupported", "Non appliqué par ce moteur"))
    if request.pauseMs is not None and not request.allowSentencePauses:
        out.append(("pause", "unsupported", "Autorisation des pauses inter-phrases absente"))
    return [{"field": f, "status": s, "reason": r} for f, s, r in out]


def with_text(request, text):
    return replace(request, utteranceText=text)
