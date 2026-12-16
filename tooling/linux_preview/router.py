"""Two-speed routing for jarvis-llm (GENESIS 1.2 lot M).

The fast model (Qwen3 1.7B) answers short exchanges, the voice and simple skills; the deep model (Gemma 4 26B A4B)
answers long or difficult requests. The rule is deterministic and owner-tunable ($R/config/routing.json); no model
decides where a request goes. Every decision carries its reason, so it can be audited and measured.
"""
import json
from pathlib import Path
import unicodedata

DEFAULTS = {
    # A prompt at least this long (characters) goes to the deep model.
    "deep_min_chars": 280,
    # Words or phrases that ask for depth (accent- and case-insensitive).
    "deep_keywords": ["analyse", "explique en detail", "en detail", "compare", "redige", "rediger", "plan detaille",
                      "dissertation", "argumente", "synthese", "strategie", "pourquoi exactement", "etape par etape",
                      "raisonne", "approfondi"],
    # The voice favours latency: voice requests stay on the fast model unless the owner asks for the deep one.
    "voice_always_fast": True,
}
BOUNDS = {"deep_min_chars": (40, 20000)}


def folded(text):
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def load_config(root):
    """Owner settings merged over the defaults; a malformed or out-of-bounds file is refused, never half-applied."""
    path = Path(root) / "config" / "routing.json"
    config = dict(DEFAULTS)
    if not path.exists():
        return config
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) - set(DEFAULTS):
        raise ValueError("routing.json : clés inconnues")
    for key, value in data.items():
        if key in BOUNDS:
            low, high = BOUNDS[key]
            if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                raise ValueError(f"routing.json : {key} hors bornes")
        elif key == "deep_keywords":
            if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
                raise ValueError("routing.json : deep_keywords invalide")
            value = [folded(v.strip()) for v in value]
        elif not isinstance(value, bool):
            raise ValueError(f"routing.json : {key} doit être vrai ou faux")
        config[key] = value
    return config


def route(request, config, deep_available):
    """Return (target, reason). target is "fast" or "deep"; the deep model is used only when it is loaded."""
    explicit = request.get("model")
    if explicit not in (None, "fast", "deep"):
        raise ValueError("model doit valoir fast ou deep")
    prompt = folded(request.get("prompt", ""))
    if explicit == "fast":
        return "fast", "explicit"
    if explicit == "deep":
        return ("deep", "explicit") if deep_available else ("fast", "deep_unavailable")
    if request.get("channel") == "voice" and config["voice_always_fast"]:
        return "fast", "voice"
    wanted = None
    if len(request.get("prompt", "")) >= config["deep_min_chars"]:
        wanted = "long_prompt"
    else:
        for word in config["deep_keywords"]:
            if folded(word) in prompt:
                wanted = "keyword:" + folded(word)
                break
    if wanted is None:
        return "fast", "short"
    return ("deep", wanted) if deep_available else ("fast", "deep_unavailable")
