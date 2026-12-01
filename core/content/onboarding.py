"""
Onboarding questionnaire catalog.

Keys are stable API values; labels are the Spanish copy from the prototype.
Days are indexed 0 (Monday) to 6 (Sunday).
"""
import json
from pathlib import Path

DAY_NAMES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

PILLARS = {
    "body": {"title": "Cuerpo y energía", "icon": "walk"},
    "rest": {"title": "Descanso", "icon": "moon"},
    "mind": {"title": "Calma y claridad", "icon": "leaf"},
    "learn": {"title": "Aprendizaje", "icon": "book"},
    "connect": {"title": "Relaciones", "icon": "heart"},
    "purpose": {"title": "Propósito y disfrute", "icon": "compass"},
}

GOALS = {
    "energy": {"title": "Más energía", "description": "Cuidar cómo llegas al final del día", "icon": "sun", "pillar": "body"},
    "sleep": {"title": "Descansar mejor", "description": "Preparar una rutina de cierre", "icon": "moon", "pillar": "rest"},
    "consistency": {"title": "Recuperar constancia", "description": "Hacer espacio para pasos posibles", "icon": "target", "pillar": "purpose"},
    "clarity": {"title": "Calma y claridad", "description": "Bajar el ruido y elegir prioridades", "icon": "leaf", "pillar": "mind"},
    "growth": {"title": "Aprender y crecer", "description": "Alimentar tu curiosidad y aplicarla", "icon": "book", "pillar": "learn"},
    "connection": {"title": "Estar más presente", "description": "Dar espacio a vínculos y experiencias", "icon": "heart", "pillar": "connect"},
}

BARRIERS = {
    "time": "Me falta tiempo",
    "fatigue": "Llego sin energía",
    "overload": "Intento cambiar demasiadas cosas",
    "forget": "Se me olvida",
    "interrupt": "Mi día tiene interrupciones",
    "screens": "Me distraen las pantallas",
    "restart": "Abandono si fallo un día",
}

VALUES = {
    "presence": "Presencia",
    "vitality": "Vitalidad",
    "curiosity": "Curiosidad",
    "calm": "Calma",
    "freedom": "Autonomía",
    "connection": "Conexión",
}

INSPIRATIONS = {
    "ritual": {"title": "Empezar con intención", "description": "Moverte, reflexionar y aprender, a tu hora."},
    "balance": {"title": "Una vida más rica", "description": "Bienestar, vínculos, curiosidad y propósito."},
    "own": {"title": "Mi propio camino", "description": "Elegir lo que me aporta, sin seguir un método."},
}

# Any selected health flag means the plan needs professional adaptation.
HEALTH_FLAGS = {
    "injury": "Lesión o limitación para entrenar",
    "medical": "Afección cardiovascular, renal o metabólica",
    "medication": "Medicación que puede afectar ejercicio, glucosa o tolerancia al calor",
    "pregnancy": "Embarazo o lactancia",
    "eating": "Antecedentes de trastornos de la conducta alimentaria",
    "review": "Prefiero una adaptación profesional",
}

BODY_GOALS = {
    "maintain": "Mantener y cuidar mi salud",
    "muscle": "Ganar masa muscular",
    "fatloss": "Reducir grasa corporal",
    "fitness": "Mejorar mi capacidad física",
}

RHYTHMS = {
    "fixed": "Horarios bastante estables",
    "variable": "Cada día es diferente",
    "shifts": "Trabajo a turnos",
}

COEFFICIENTS = {
    "range": "Mostrar un rango, sin elegir coeficiente",
    "male": "Coeficiente masculino de la ecuación original",
    "female": "Coeficiente femenino de la ecuación original",
}

EXPERIENCE = {
    "new": "Estoy empezando o retomando",
    "some": "Entreno con cierta regularidad",
    "established": "Tengo una rutina consolidada",
}

PHASES = {
    "starting": "Una fase inicial de adaptación",
    "established": "Organizar mi volumen habitual",
}

CARDIO_MODES = {
    "walkcycle": "Paseo rápido o bicicleta",
    "cycle": "Bicicleta",
    "swim": "Natación",
    "elliptical": "Elíptica",
}

CARDIO_INTENSITIES = {
    "moderate": "Moderada",
    "light": "Suave",
    "vigorous": "Vigorosa, si es habitual y apropiada para mí",
}

DIETS = {
    "varied": "Variada (como de todo)",
    "pescetarian": "Pescetariana (sin carne, con pescado y marisco)",
    "vegetarian": "Vegetariana (con huevos y lácteos)",
    "vegan": "Vegana (sin productos de origen animal)",
}

# EU Regulation 1169/2011, Annex II. Also covers intolerances: gluten (celiac) and milk (lactose)
ALLERGENS = {
    a["key"]: a["labelEs"]
    for a in json.loads((Path(__file__).parent / "data" / "allergens.json").read_text(encoding="utf-8"))
}

ACTIVITY_FACTORS = {
    "1.4": "Actividad global ligera · factor 1,4",
    "1.6": "Actividad global moderada · factor 1,6",
    "1.8": "Actividad global alta · factor 1,8",
}

LEARNING_STYLES = {
    "read": "Leer",
    "audio": "Escuchar",
    "reflect": "Reflexionar",
    "none": "Pensar a mi manera",
}

TONES = {
    "kind": "Con cercanía",
    "direct": "Con claridad y concreción",
    "reflective": "Con preguntas para reflexionar",
}

REST_LEVELS = {
    "low": "Poco",
    "ok": "Normal",
    "good": "Bien",
}

EQUIPMENT = {
    "gym": "Gimnasio",
    "home": "En casa / material básico",
}

LUNCH_PREP = {
    "cook": "Preparar y comer en la pausa",
    "tupper": "Llevar preparado: reservar cocina fuera del trabajo",
}

# Multi-select limits from the prototype
MAX_GOALS = 2
MAX_BARRIERS = 2
MAX_VALUES = 2
MAX_OTHER_ALLERGIES = 10
MAX_DISLIKED_INGREDIENTS = 20
