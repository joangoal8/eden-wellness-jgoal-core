"""
Weekly plan engine, ported from the prototype.

Each day is built in passes:
1. Meals at the user's times, with their own cooking time (inside a work break if needed)
2. Work, with focus blocks inside it
3. Preparation outside work for packed meals
4. Personal routines by priority, within the minutes the user reserved and real free gaps

Anything that does not fit is returned as unplaced, with the reason.

Times are minutes from 00:00 of the day's date; values >= 1440 fall on the next day.
Days are 0 (Monday) to 6 (Sunday).
"""
from datetime import date, timedelta
from typing import Any

from core.content import library
from core.content import onboarding as catalog

ENGINE_VERSION = 1

MEAL_SLOTS = {"breakfast": "Desayuno", "lunch": "Comida", "snack": "Merienda", "dinner": "Cena"}
CARDIO_TITLES = {"walkcycle": "caminar / bicicleta", "cycle": "bicicleta", "swim": "natación", "elliptical": "elíptica"}
PORTIONS = (0.5, 1, 1.5, 2, 2.5, 3)

LEARNING_TASKS = {
    "learn": {
        "title": "Lee algo que te aporte",
        "pillar": "learn",
        "icon": "book",
        "color": "peach",
        "description": "Abre un libro que hayas elegido y dedica este momento a leer. Quédate con una idea que quieras recordar.",
    },
    "reflect": {
        "title": "Escribe lo que importa hoy",
        "pillar": "mind",
        "icon": "pen",
        "color": "lav",
        "description": "Anota cómo estás y una cosa que te gustaría cuidar hoy. Puede ser una frase; no hace falta escribir una página.",
    },
}

PROFESSIONAL_REVIEW = "Adaptación profesional del ejercicio pendiente"


def js_round(value: float) -> int:
    """Round half up, like JavaScript's Math.round (Python rounds half to even)."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def number_label(value: float) -> str:
    """Format like JavaScript: 655.0 is "655", 655.5 is "655.5"."""
    return str(int(value)) if value == int(value) else str(value)


def clock_minutes(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def clock_label(minutes: float) -> str:
    minutes = js_round(minutes) % 1440
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def time_on_day(clock: str, wake: int) -> int:
    """A clock time on this day: times before waking up belong to the night after."""
    minutes = clock_minutes(clock)
    return minutes + 1440 if minutes < wake else minutes


def interval_free(items: list[dict], start: int, end: int) -> bool:
    return end > start and not any(start < x["end"] and end > x["start"] for x in items)


def free_intervals(items: list[dict], start: int, end: int) -> list[dict]:
    overlapping = sorted((x for x in items if x["end"] > start and x["start"] < end), key=lambda x: x["start"])
    gaps = []
    cursor = start
    for item in overlapping:
        if item["start"] > cursor:
            gaps.append({"start": cursor, "end": min(item["start"], end)})
        cursor = max(cursor, item["end"])
    if cursor < end:
        gaps.append({"start": cursor, "end": end})
    return gaps


def find_slot(items: list[dict], wake: int, bed: int, minutes: int, preferred: int) -> int | None:
    """First free start at or after `preferred`, else the first gap long enough."""
    gaps = free_intervals(items, wake, bed)
    for gap in gaps:
        start = max(gap["start"], preferred)
        if start + minutes <= gap["end"]:
            return start
    for gap in gaps:
        if gap["end"] - gap["start"] >= minutes:
            return gap["start"]
    return None


def needs_review(p: dict) -> bool:
    return bool(p["health_flags"]) or (p["age"] is not None and p["age"] < 18)


def health_task(task_id, title, minutes, pillar, icon, color, description, evidence, **extra) -> dict:
    return {
        "id": task_id,
        "title": title,
        "minutes": minutes,
        "pillar": pillar,
        "icon": icon,
        "color": color,
        "category": catalog.PILLARS[pillar]["title"],
        "description": description,
        "why": "Este bloque se ha creado con las duraciones, días y preferencias que has elegido.",
        "evidence": evidence,
        "priority": 30,
        "scope": "personal",
        **extra,
    }


def meal_task(slot: str, recipe: dict | None, portion: float, minutes: int, kind: str = "meal") -> dict:
    title = f"Preparar {MEAL_SLOTS[slot].lower()}" if kind == "cook" else MEAL_SLOTS[slot]
    return health_task(
        f"{kind}-{slot}", title, minutes, "body", "leaf", "peach",
        recipe["title"] if recipe else "Elegir una receta compatible", "diet",
        kind=kind, scope="meal", meal_slot=slot, recipe_id=recipe["id"] if recipe else None,
        portion=portion, source={"id": recipe["sourceId"], "page": recipe["page"]} if recipe else None,
        priority=1,
    )


def learning_task(p: dict) -> dict:
    key = "reflect" if p["learning"] in ("none", "reflect") else "learn"
    task = {"id": key, **LEARNING_TASKS[key]}
    task["category"] = catalog.PILLARS[task["pillar"]]["title"]
    if key == "learn" and p["learning"] == "audio":
        task["title"] = "Escucha algo que te aporte"
        task["description"] = "Elige un audio o un fragmento de un audiolibro que te interese. Al terminar, quédate con una idea."
    if key == "learn" and p["books"]:
        task["description"] += " Puedes usar uno de los libros que has indicado."
    if key == "reflect" and p["learning"] == "none":
        task["title"] = "Piensa en lo que importa hoy"
        task["description"] = "Reserva un momento para identificar cómo estás y qué te gustaría cuidar hoy. Puedes hacerlo mentalmente."
    return {
        **task,
        "minutes": max(5, js_round(p["learn_minutes"] * p["extra_scale"])),
        "kind": "learning",
        "scope": "personal",
        "priority": 40,
        "why": "Has elegido estos días y esta duración para aprender o reflexionar.",
    }


def workout_for(p: dict, day: int) -> dict:
    """Strength days alternate session A (source page 44) and B (page 45)."""
    first = p["strength_days"].index(day) % 2 == 0
    return {
        "key": "A" if first else "B",
        "page": 44 if first else 45,
        "source_minutes": library.WORKOUT_SOURCE_MINUTES,
        "equipment": p["equipment"],
    }


def requests_for_day(p: dict, day: int, light: bool = False) -> list[dict]:
    """Personal routines requested for a day, by priority. A light day keeps only training and food."""
    review = needs_review(p)
    tasks = []
    if day in p["strength_days"]:
        workout = workout_for(p, day)
        blocked = PROFESSIONAL_REVIEW if review else None
        if not blocked and p["strength_minutes"] < workout["source_minutes"]:
            blocked = (
                f"La sesión de la fuente estima {workout['source_minutes']} min; has reservado "
                f"{p['strength_minutes']}. Amplía el bloque o elige otra sesión."
            )
        tasks.append(health_task(
            "strength", f"Fuerza {workout['key']} · Cuerpo completo",
            p["strength_minutes"] + p["transition_minutes"], "body", "strength", "sage",
            "Ejercicios y series de Exercise Plan, fase inicial. Conserva el bloque completo que has reservado "
            "y revisa las variantes según tu experiencia.",
            "activity", kind="strength", active_minutes=p["strength_minutes"], buffer=p["transition_minutes"],
            priority=10, blocked=blocked, workout=workout, source={"id": "exercise", "page": workout["page"]},
        ))
    if day in p["cardio_days"]:
        active = max(5, p["cardio_minutes"] - 10)
        blocked = PROFESSIONAL_REVIEW if review else None
        if not blocked and p["cardio_intensity"] == "vigorous" and p["experience"] == "new":
            blocked = "Revisa la intensidad con un profesional o elige moderada para esta demo"
        tasks.append(health_task(
            "cardio", f"Cardio · {CARDIO_TITLES[p['cardio_mode']]}",
            p["cardio_minutes"] + p["transition_minutes"], "body", "cardio", "sage",
            f"Bloque de {p['cardio_minutes']} min: 5 de inicio suave, {active} de actividad principal y 5 de "
            "vuelta a la calma. La modalidad y duración son tu adaptación de la estructura de la fuente.",
            "activity", kind="cardio", active_minutes=active, buffer=p["transition_minutes"],
            intensity=p["cardio_intensity"], priority=20, blocked=blocked,
            session_minutes=p["cardio_minutes"], source={"id": "exercise", "page": 45},
        ))
    if day in p["prep_days"]:
        tasks.append(health_task(
            "prep", "Compra y organización semanal", p["prep_minutes"], "body", "leaf", "peach",
            "Revisa las recetas de los próximos días y organiza la compra. La cocina de cada comida tiene su "
            "propio hueco en la agenda, sin asumir que este bloque prepara todos los platos.",
            "diet", kind="food", priority=30,
        ))
    if not light:
        if day in p["learn_days"]:
            tasks.append(learning_task(p))
        if day in p["connection_days"]:
            tasks.append(health_task(
                "connect", "Tiempo de calidad con alguien",
                max(5, js_round(p["connection_minutes"] * p["extra_scale"])), "connect", "heart", "peach",
                "Acuerda un espacio con alguien importante para ti. La duración y los días son los que has elegido.",
                None, kind="connection", priority=45,
            ))
        if day == 6:
            tasks.append(health_task(
                "review", "Revisión de la semana", 15, "mind", "plan", "lav",
                "Revisa qué ocurrió con tus sesiones, alimentación, descanso y prioridades. Ajusta el calendario "
                "con lo que hayas aprendido.",
                None, kind="review", priority=50,
            ))
    optional_blocked = "Revisión de idoneidad y práctica habitual pendiente"
    if not light and p["sauna"] and day in p["sauna_days"]:
        tasks.append(health_task(
            "sauna", "Sauna habitual · registro", p["sauna_minutes"], "rest", "heat", "lav",
            "Organiza una práctica que ya conoces, con el tiempo que tú has indicado. No es una recomendación "
            "nueva de exposición ni un protocolo para alargar la vida.",
            "sauna", kind="optional", priority=70,
            blocked=optional_blocked if review or not p["protocol_known"] else None,
        ))
    if not light and p["cold"] and day in p["cold_days"]:
        blocked = optional_blocked if review or not p["protocol_known"] else None
        if not blocked and p["body_goal"] == "muscle" and day in p["strength_days"]:
            blocked = "Este complemento no se añade al día de fuerza en el escenario de hipertrofia"
        tasks.append(health_task(
            "cold", "Ducha fresca habitual · registro", p["cold_minutes"], "rest", "drop", "lav",
            "Solo registra una ducha fresca que ya practicas. La demo no pauta temperatura, no propone "
            "inmersión y no asume beneficios de longevidad.",
            "cold", kind="optional", priority=80, blocked=blocked,
        ))
    return sorted(tasks, key=lambda t: t["priority"])


def choose_recipe(p: dict, day: int, slot: str, rotation: int, meal_choices: dict[str, str]) -> dict | None:
    """The user's choice if it still fits, else a rotating pick among the most protein-rich candidates."""
    custom = library.recipes().get(meal_choices.get(f"{day}:{slot}", ""))
    if custom and library.recipe_compatible(custom, p) and (not custom["requiresAirfryer"] or p["airfryer"]):
        return custom
    items = library.candidate_recipes(p, slot)
    if not items:
        return None
    # Prefer substantial dishes that fit the time available for the meal
    min_kcal = {"lunch": 280, "dinner": 250, "breakfast": 250}.get(slot, 100)
    max_minutes = {
        "lunch": max(5, p["lunch_break"] - p["meal_eat_minutes"]),
        "breakfast": 25,
        "snack": 15,
    }.get(slot, 45)
    main = [r for r in items if (r["nutrition"]["kcal"] or [0])[0] >= min_kcal and r["activeMinutes"] <= max_minutes]
    if not main:
        main = [r for r in items if r["activeMinutes"] <= 45] or items
    main = sorted(main, key=lambda r: (-((r["nutrition"]["protein"] or [0])[0] or 0), r["id"]))
    n = min(12, len(main))
    return main[((day + rotation) * 3 + {"dinner": 2, "snack": 1}.get(slot, 0)) % n]


def meal_portion(meal_portions: dict[str, float], day: int, slot: str) -> float:
    portion = meal_portions.get(f"{day}:{slot}", 1)
    return portion if portion in PORTIONS else 1


def generate_day(
    p: dict,
    day: int,
    day_date: date,
    rotation: int,
    light: bool,
    meal_choices: dict[str, str],
    meal_portions: dict[str, float],
    schedule_overrides: dict[str, str],
) -> dict[str, Any]:
    wake = clock_minutes(p["wake"])
    bed = time_on_day(p["bed"], wake)
    next_wake = wake + 1440
    work = day in p["work_days"]
    work_start = time_on_day(p["work_start"], wake)
    work_length = (clock_minutes(p["work_end"]) - clock_minutes(p["work_start"])) % 1440
    work_end = work_start + work_length
    reserved, timeline, actions, unplaced, notices, breaks, meals, meal_windows = [], [], [], [], [], [], [], []

    def add(task: dict, start: int) -> dict:
        action = {**task, "start": start, "end": start + task["minutes"]}
        actions.append(action)
        timeline.append({**action, "type": task["kind"]})
        reserved.append({"start": action["start"], "end": action["end"]})
        return action

    valid_work = work and work_length > 0 and work_start >= wake and work_end <= bed
    if work and work_length and not valid_work:
        notices.append("La jornada indicada cruza el descanso. Revisa las horas; ese trabajo queda sin ubicar.")

    # 1. Meals
    slots = ["breakfast", "lunch", "snack", "dinner"] if p["snack_enabled"] else ["breakfast", "lunch", "dinner"]
    for slot in slots:
        recipe = choose_recipe(p, day, slot, rotation, meal_choices)
        portion = meal_portion(meal_portions, day, slot)
        cook = recipe["activeMinutes"] if recipe else 0
        eat = 15 if slot == "snack" else p["meal_eat_minutes"]
        target = time_on_day(p[f"{slot}_time"], wake)
        if target >= bed:
            notices.append(f"{MEAL_SLOTS[slot]}: la hora elegida cae en el descanso.")
            unplaced.append({
                **meal_task(slot, recipe, portion, cook + eat),
                "reason": "La hora de esta comida coincide con el descanso. Revisa el horario.",
            })
            continue
        in_work = valid_work and work_start <= target < work_end
        tupper = in_work and (p["lunch_prep"] == "tupper" or slot == "snack")
        start = target if in_work else target - cook
        window = (15 if slot == "snack" else p["lunch_break"]) if in_work else cook + eat
        end = start + window
        if in_work and end > work_end:
            window = work_end - start
            end = work_end
        available_cook = 0 if tupper else cook
        needed = available_cook + eat
        overlaps_work = valid_work and not in_work and start < work_end and end > work_start
        if start < wake or end > bed or needed > window or not interval_free(meal_windows, start, end) or overlaps_work:
            if start < wake:
                reason = "La preparación empezaría antes de levantarte."
            elif needed > window:
                reason = f"Cocinar y comer necesitan {needed} min y la pausa tiene {window}."
            else:
                reason = "Esta comida se solapa con otra comida, el trabajo o el descanso."
            unplaced.append({**meal_task(slot, recipe, portion, needed), "reason": reason})
            notices.append(f"{MEAL_SLOTS[slot]} pendiente: {reason}")
            continue
        meal_windows.append({"start": start, "end": end})
        if in_work:
            breaks.append({"start": start, "end": end})
        meals.append({
            "slot": slot,
            "recipe_id": recipe["id"] if recipe else None,
            "portion": portion,
            "in_work": in_work,
            "tupper": tupper,
            "cook_minutes": cook,
            "source": {"id": recipe["sourceId"], "page": recipe["page"]} if recipe else None,
            "preparation_pending": False,
        })
        reserved.append({"start": start, "end": end})
        if available_cook:
            add(meal_task(slot, recipe, portion, available_cook, "cook"), start)
        served = start + available_cook
        add(meal_task(slot, recipe, portion, eat), served)
        if end > served + eat:
            timeline.append({
                "id": f"pause-{slot}", "title": "Pausa · comer con calma", "start": served + eat, "end": end,
                "minutes": end - served - eat, "type": "pause", "color": "peach", "icon": "leaf",
            })
        if not recipe:
            notices.append(f"{MEAL_SLOTS[slot]}: no hay recetas compatibles con tus preferencias. Elige una receta.")

    # 2. Work, with focus blocks inside it
    if valid_work:
        reserved.append({"start": work_start, "end": work_end})
        focus_remaining = p["focus_block"] if day in p["focus_days"] else 0
        focus_part = 0
        for gap in free_intervals(breaks, work_start, work_end):
            cursor = gap["start"]
            if focus_remaining:
                n = min(focus_remaining, gap["end"] - cursor)
                if n > 0:
                    add(health_task(
                        f"focus-{focus_part}" if focus_part else "focus", "Trabajo · Full focus", n,
                        "purpose", "target", "lav",
                        "Una prioridad concreta dentro de tu jornada. El tiempo de foco y el resto de trabajo se "
                        "cuentan una sola vez.",
                        None, kind="focus", scope="work",
                    ), cursor)
                    cursor += n
                    focus_remaining -= n
                    focus_part += 1
            if cursor < gap["end"]:
                timeline.append({
                    "id": f"work-{number_label(cursor)}", "title": "Trabajo · Proyectos y coordinación", "start": cursor,
                    "end": gap["end"], "minutes": gap["end"] - cursor, "type": "work", "color": "lav", "icon": "target",
                })

    # 3. Packed meals need their preparation outside work
    for meal in meals:
        if not (meal["tupper"] and meal["cook_minutes"]):
            continue
        task = meal_task(meal["slot"], library.recipes()[meal["recipe_id"]], meal["portion"], meal["cook_minutes"], "cook")
        start = find_slot(reserved, wake, bed, task["minutes"], wake + 10)
        if start is None:
            unplaced.append({
                **task,
                "reason": "La preparación del táper no tiene un hueco fuera del trabajo. La comida requiere preparación previa.",
            })
            meal["preparation_pending"] = True
        else:
            add({**task, "title": f"Preparar táper · {MEAL_SLOTS[meal['slot']].lower()}"}, start)

    # 4. Personal routines within the reserved minutes
    physical = max(0, sum(g["end"] - g["start"] for g in free_intervals(reserved, wake, bed)))
    capacity = min(p["capacity"][day], physical)
    used = 0
    for task in requests_for_day(p, day, light):
        if task.get("blocked"):
            unplaced.append({**task, "reason": task["blocked"]})
            continue
        if used + task["minutes"] > capacity:
            unplaced.append({
                **task,
                "reason": f"Necesita {task['minutes']} min completos; quedan {max(0, capacity - used)} de los "
                          "minutos que reservaste para tus rutinas.",
            })
            continue
        override = schedule_overrides.get(f"{day}:{task['id']}")
        if override:
            exact = time_on_day(override, wake)
            if exact >= wake and exact + task["minutes"] <= bed and interval_free(reserved, exact, exact + task["minutes"]):
                start = exact
            else:
                unplaced.append({
                    **task,
                    "reason": f"La hora elegida ({override}) se solapa con otra actividad o con el descanso.",
                })
                continue
        else:
            start = find_slot(reserved, wake + 10, bed - 20, task["minutes"], work_end + 15 if valid_work else wake + 90)
        if start is None:
            largest = max([0, *(g["end"] - g["start"] for g in free_intervals(reserved, wake, bed - 20))])
            unplaced.append({
                **task,
                "reason": f"Necesita un hueco seguido de {task['minutes']} min; el mayor disponible tiene {largest}.",
            })
            continue
        add(task, start)
        used += task["minutes"]

    rest_start = max(wake, bed)
    if next_wake > rest_start:
        timeline.append({
            "id": "sleep", "title": "Descanso nocturno", "start": rest_start, "end": next_wake,
            "minutes": next_wake - rest_start, "type": "sleep", "icon": "moon", "color": "lav",
        })
    for gap in free_intervals(timeline, wake, bed):
        timeline.append({
            "id": f"free-{number_label(gap['start'])}", "title": "Tiempo libre · Vida cotidiana", "start": gap["start"],
            "end": gap["end"], "minutes": gap["end"] - gap["start"], "type": "free", "icon": "sun", "color": "sage",
        })
    timeline.sort(key=lambda x: (x["start"], x["end"]))
    actions.sort(key=lambda x: x["start"])

    return {
        "day": day,
        "date": day_date.isoformat(),
        "capacity": capacity,
        "budget": used,
        "work_minutes": work_length - sum(b["end"] - b["start"] for b in breaks) if valid_work else 0,
        "work_presence": work_length if valid_work else 0,
        "sleep_hours": (next_wake - bed) / 60,
        "light": light,
        "wake": wake,
        "bed": bed,
        "requested_minutes": sum(t["minutes"] for t in requests_for_day(p, day)),
        "actions": actions,
        "unplaced": unplaced,
        "timeline": timeline,
        "meals": meals,
        "notices": notices,
    }


def generate_week(
    answers: dict[str, Any],
    week_start: date,
    rotation: int = 0,
    light_days: list[int] | None = None,
    meal_choices: dict[str, str] | None = None,
    meal_portions: dict[str, float] | None = None,
    schedule_overrides: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """
    Plan Monday to Sunday from validated wellness answers.

    Overrides are keyed "day:slot" (meals) or "day:task_id" (schedule), with day 0-6.
    `rotation` changes the automatic recipe picks from one week to the next.
    """
    light_days = light_days or []
    return [
        generate_day(
            answers, day, week_start + timedelta(days=day), rotation, day in light_days,
            meal_choices or {}, meal_portions or {}, schedule_overrides or {},
        )
        for day in range(7)
    ]


def weekly_metrics(days: list[dict], completed: set[str] | None = None) -> dict[str, int]:
    """Planned totals, or done totals when `completed` holds "day:task_id" keys."""
    tasks = [
        {**t, "day": d["day"]}
        for d in days
        for t in d["actions"]
        if completed is None or f"{d['day']}:{t['id']}" in completed
    ]
    strength = [t for t in tasks if t["kind"] == "strength"]
    cardio = [t for t in tasks if t["kind"] == "cardio"]
    weights = {"moderate": 1, "vigorous": 2}
    return {
        "strength_sessions": len(strength),
        "strength_minutes": sum(t["active_minutes"] for t in strength),
        "cardio_minutes": sum(t["active_minutes"] for t in cardio),
        "aerobic_equivalent_minutes": sum(t["active_minutes"] * weights.get(t["intensity"], 0) for t in cardio),
        "personal_minutes": sum(t["minutes"] for t in tasks if t["scope"] == "personal"),
        "work_focus_minutes": sum(t["minutes"] for t in tasks if t["scope"] == "work"),
        "unplaced": sum(len(d["unplaced"]) for d in days),
    }


def sleep_opportunity(p: dict) -> float:
    return ((clock_minutes(p["wake"]) - clock_minutes(p["bed"])) % 1440) / 60


def plan_explanation(p: dict, days: list[dict]) -> list[dict[str, str]]:
    """Why the plan looks like this, from the user's answers."""
    metrics = weekly_metrics(days)
    sleep = sleep_opportunity(p)
    return [
        {
            "icon": "strength",
            "title": "Sesiones completas",
            "text": f"Has elegido fuerza de {p['strength_minutes']} minutos y cardio de {p['cardio_minutes']}, más "
                    f"{p['transition_minutes']} minutos de margen por sesión. Las duraciones se conservan.",
        },
        {
            "icon": "clock",
            "title": "Agenda y recuperación",
            "text": f"Hay {metrics['personal_minutes']} minutos personales programados y {metrics['unplaced']} bloques "
                    f"sin encajar. El descanso dispone de {sleep:g} horas según tu horario.",
        },
        {
            "icon": "leaf",
            "title": "Nutrición con contexto",
            "text": "Edad, peso, estatura, coeficiente y actividad permiten explorar una estimación energética. "
                    "El objetivo físico modifica solo una hipótesis de ajuste; no es un cálculo exacto de necesidades.",
        },
        {
            "icon": "book",
            "title": "Una vida más amplia",
            "text": "Aprendizaje, relaciones y foco profesional conservan su propio espacio. El foco se organiza dentro "
                    "de la jornada, sin volver a contarlo como tiempo libre.",
        },
    ]
