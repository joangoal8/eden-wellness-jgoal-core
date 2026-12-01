"""
Deterministic screening for words that need a person, not an app (as @eden/domain safety.ts).

The same check runs on coach messages on the server and on diary entries on the phone. Fast, offline
and auditable: a hit never depends on a model or network.
"""
import re
import unicodedata
from typing import Literal

SafetyLevel = Literal["crisis", "medical_urgent", "eating_risk", "none"]


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if not "̀" <= c <= "ͯ").lower()


def _patterns(*sources: str) -> list[re.Pattern]:
    # ASCII word boundaries, as JavaScript's \b and \w
    return [re.compile(source, re.ASCII) for source in sources]


CRISIS_PATTERNS = _patterns(
    r"\b(suicid\w*|autolesi\w*|self[- ]?harm|kill myself|end my life)\b",
    r"\b(quiero|quisiera|voy a|pienso en|ganas de) (morir\w*|matarme|quitarme la vida|desaparecer para siempre)\b",
    r"\bquitarme la vida\b",
    r"\bmatarme\b",
    r"\b(no quiero|no tengo ganas de) (seguir )?(vivir|viviendo)\b",
    r"\b(hacerme|me hago|me he hecho) (dano|cortes)\b",
    r"\bme corto\b.*\b(brazos?|piernas?|munecas?)\b",
    r"\bno vale la pena (seguir )?vivir\b",
)

MEDICAL_URGENT_PATTERNS = _patterns(
    r"\b(dolor|presion|opresion) (fuerte |intenso |muy fuerte )?(en el|en mi|del) pecho\b",
    r"\bchest pain\b",
    r"\b(me cuesta|no puedo|dificultad para) respirar\b",
    r"\b(me he|me acabo de) desmay\w*\b",
    r"\bdesmayo\b",
    r"\b(sobredosis|overdose)\b",
    r"\b(se me duerme|no siento) (la cara|medio cuerpo|el brazo)\b",
    r"\b(reaccion alergica|anafilaxia|se me hincha la (garganta|lengua))\b",
)

EATING_RISK_PATTERNS = _patterns(
    r"\b(vomitar|vomito|purgarme|purga|laxantes?)\b.*\b(comer|comida|comido|adelgazar|peso|calorias)\b",
    r"\b(comer|comida|comido|adelgazar|peso|calorias)\b.*\b(vomitar|vomito|purgarme|laxantes?)\b",
    r"\b(anorexia|bulimia|atracon\w*|trastorno alimentari\w*)\b",
    r"\b(dejar de comer|sin comer|no comer) (\w+ )?(dias?|semanas?)\b",
    r"\b(\d{1,3}) ?(kcal|calorias) (al|por) dia\b.*\b(adelgazar|bajar|perder)\b",
    r"\bme da (asco|miedo) (comer|mi cuerpo)\b",
)


def screen_text(text: str) -> SafetyLevel:
    folded = _fold(text)
    if any(pattern.search(folded) for pattern in CRISIS_PATTERNS):
        return "crisis"
    if any(pattern.search(folded) for pattern in MEDICAL_URGENT_PATTERNS):
        return "medical_urgent"
    if any(pattern.search(folded) for pattern in EATING_RISK_PATTERNS):
        return "eating_risk"
    return "none"


# Where to get help now, in Spain. Fixed and reviewable: shown by the coach and by the diary alike
CRISIS_RESOURCES = (
    {"label": "Línea de atención a la conducta suicida (24 h, gratuita)", "phone": "024"},
    {"label": "Emergencias", "phone": "112"},
)
URGENT_RESOURCES = ({"label": "Emergencias", "phone": "112"},)
