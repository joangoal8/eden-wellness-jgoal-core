/**
 * Records weekly plans from the app's TypeScript planner (eden-wellness-jgoal-app, packages/domain) as
 * fixtures for tests/test_app_parity.py. Both engines run on the backend's catalog, so they get the same input.
 *
 * Run from the app repository, with its tsx:
 *   cd ../eden-wellness-jgoal-app && ./node_modules/.bin/tsx ../eden-wellness-jgoal-core/scripts/app_parity/record.mts
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const backend = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const app = process.cwd();
const domain = await import(join(app, 'packages', 'domain', 'src', 'index.ts'));
const { buildProfile } = await import(join(app, 'packages', 'domain', 'test', 'fixtures.ts'));

const read = (name: string) => JSON.parse(readFileSync(join(backend, 'core', 'content', 'data', name), 'utf8'));
const recipes = read('recipes.json');
const supplements = read('supplements.json');
const recipesById = new Map(recipes.map((recipe: { id: string }) => [recipe.id, recipe]));

const base = buildProfile();
const every = [0, 1, 2, 3, 4, 5, 6];
const fasting = { enabled: true, days: [0, 1, 2, 3, 4], firstMeal: '12:00', lastMeal: '20:00' };
const batch = (days: number[], overrides = {}) => ({ meals: { ...base.meals, prep: { style: 'batch', days } }, ...overrides });
const routines = (changes: object) => ({ routines: { ...base.routines, ...changes } });

// [name, profile overrides, date, adjustments, with supplements catalog]
const CASES: [string, object, string, object, boolean][] = [
  ['base', {}, '2026-11-25', {}, false],
  ['little_capacity', { dailyCapacity: [30, 45, 60, 20, 120, 0, 360] }, '2026-11-25', {}, false],
  ['night_shifts', {
    rhythm: 'shifts', wake: '14:30', bed: '06:30',
    work: { days: [0, 1, 2, 3, 4], start: '22:00', end: '06:00', lunchBreakMinutes: 30 },
    meals: { ...base.meals, times: { breakfast: '15:00', lunch: '19:00', snack: '02:00', dinner: '21:00' }, lunchPrep: 'cook', prep: { style: 'fresh', days: [] } },
  }, '2026-11-25', {}, false],
  ['light_days_and_overrides', {}, '2026-11-25', {
    lightDays: [0, 3], scheduleOverrides: { '0:strength': '10:00', '2:learning': '21:30', '1:cardio': '18:00', '6:connection': '11:00' },
  }, false],
  ['health_flag_medical', { healthFlags: ['medical'] }, '2026-11-25', {}, false],
  ['health_flag_eating_with_fasting', { healthFlags: ['eating'], fasting }, '2026-11-25', {}, false],
  ['minor', { body: { ...base.body, age: 16 }, fasting }, '2026-11-25', {}, false],
  ['vigorous_beginner', { experience: 'new', ...routines({ cardio: { ...base.routines.cardio, intensity: 'vigorous' } }) }, '2026-11-25', {}, false],
  ['vegan_gluten_soy', { diet: 'vegan', allergens: ['gluten', 'soy'] }, '2026-11-25', {}, false],
  ['pescetarian_milk_airfryer', { diet: 'pescetarian', allergens: ['milk'], hasAirfryer: true }, '2026-12-02', {}, false],
  ['vegetarian_no_snack_cook_morning', {
    diet: 'vegetarian', preferredWindow: 'morning', meals: { ...base.meals, snackEnabled: false, lunchPrep: 'cook' },
  }, '2026-11-25', {}, false],
  ['fasting_weekdays', { fasting }, '2026-11-25', {}, false],
  ['fasting_after_midnight', { bed: '02:00', fasting: { ...fasting, days: [0, 4], firstMeal: '15:00', lastMeal: '00:30' } }, '2026-11-25', {}, false],
  ['batch_two_sessions', batch([2, 6]), '2026-11-25', {}, false],
  ['batch_one_session', batch([6]), '2026-11-25', {}, false],
  ['batch_no_body_data', batch([2, 6], { body: { ...base.body, age: null } }), '2026-11-25', {}, false],
  ['batch_with_swaps', batch([2, 6]), '2026-11-25', {
    mealChoices: { '5:lunch': 'lunch-10', '3:dinner': 'dinner-12' }, mealPortions: { '4:lunch': 1.5, '0:dinner': 0.5 },
  }, false],
  ['batch_shift_worker', {
    ...batch([1, 5]), wake: '06:00', bed: '22:00', work: { days: [0, 1, 2, 3, 4, 5], start: '07:00', end: '15:00', lunchBreakMinutes: 30 },
  }, '2026-11-25', {}, false],
  ['big_person_sides', { body: { ...base.body, weightKg: 95, heightCm: 190, activityFactor: 1.8, goal: 'muscle' } }, '2026-11-25', {}, false],
  ['short_breakfast_window', { wake: '07:30', meals: { ...base.meals, times: { ...base.meals.times, breakfast: '08:00' } } }, '2026-11-25', {}, false],
  ['no_strength_no_protein_target', routines({ strength: { days: [], minutes: 60 } }), '2026-11-25', {}, false],
  ['female_fatloss', { body: { ...base.body, coefficient: 'female', goal: 'fatloss', weightKg: 68, heightCm: 165, age: 41 } }, '2026-11-25', {}, false],
  ['range_coefficient_fitness', { body: { ...base.body, coefficient: 'range', goal: 'fitness', activityFactor: 1.4 } }, '2026-11-25', {}, false],
  ['supplements', {
    supplements: [
      { supplementId: 'vegan-protein-isolate', days: every, doses: [{ anchor: 'training', servings: 1 }] },
      { supplementId: 'coffee', days: every, doses: [{ anchor: 'breakfast', servings: 2 }] },
      { supplementId: 'matcha', days: [0, 2], doses: [{ anchor: 'dinner', servings: 1 }] },
      { supplementId: 'creatine', days: every, doses: [{ anchor: 'lunch', servings: 1 }] },
      { supplementId: 'unknown-id', days: every, doses: [{ anchor: 'lunch', servings: 1 }] },
    ],
  }, '2026-11-25', {}, true],
  ['supplements_flags_vegan_milk', {
    healthFlags: ['medication'], diet: 'vegan', allergens: ['milk'],
    supplements: [
      { supplementId: 'turmeric', days: every, doses: [{ anchor: 'lunch', servings: 1 }] },
      { supplementId: 'whey-isolate', days: [1, 3], doses: [{ anchor: 'breakfast', servings: 1.5 }] },
    ],
  }, '2026-11-25', {}, true],
  ['supplements_pregnancy_caffeine', {
    healthFlags: ['pregnancy'], supplements: [{ supplementId: 'coffee', days: every, doses: [{ anchor: 'breakfast', servings: 3 }] }],
  }, '2026-11-25', {}, true],
  ['meal_choices_and_portions', {}, '2026-11-25', {
    mealChoices: { '0:lunch': 'lunch-10', '1:breakfast': 'breakfast-20', '2:dinner': 'snack-5', '4:lunch': 'airfryer-3' },
    mealPortions: { '0:lunch': 2, '1:snack': 0.5, '3:dinner': 3, '5:breakfast': 1.7 },
  }, false],
  ['optional_practices', {
    body: { ...base.body, goal: 'muscle' }, complementScale: 0.5,
    ...routines({ sauna: { days: [6, 3], minutes: 15, enabled: true }, cold: { days: [0, 1], minutes: 0.5, enabled: true }, practiceKnown: true }),
  }, '2026-11-25', {}, false],
  ['optional_practices_not_confirmed', routines({ sauna: { days: [6], minutes: 20, enabled: true }, cold: { days: [1], minutes: 2, enabled: true } }), '2026-11-25', {}, false],
  ['no_work', { work: { ...base.work, days: [] } }, '2026-11-25', {}, false],
  ['work_crosses_sleep', { work: { ...base.work, start: '18:00', end: '02:00' } }, '2026-11-25', {}, false],
  ['next_week_rotation', {}, '2026-12-01', {}, false],
  ['far_week_rotation', {}, '2027-03-10', {}, false],
  ['focus_long', routines({ focus: { days: [0, 1, 2, 3, 4], minutes: 240 } }), '2026-11-25', {}, false],
  // The person's own commitments, one-off and repeating: everything else is planned around them.
  ['events_around_meals', {}, '2026-11-25', {
    events: [
      { id: 'doctor', day: 0, title: 'Médico', start: '12:30', end: '13:30' },
      { id: 'meeting', day: 1, title: 'Reunión', start: '09:30', end: '11:00' },
      { id: 'dinner-out', day: 2, title: 'Cena fuera', start: '20:00', end: '22:00' },
      { id: 'concert', day: 5, title: 'Concierto', start: '22:30', end: '01:00' },
      { id: 'breakfast-call', day: 6, title: 'Llamada', start: '07:00', end: '08:30' },
    ],
  }, false],
  ['recurring_commitments', {
    commitments: [
      { id: 'walk', title: 'Paseo', start: '07:30', end: '08:00', recurrence: { frequency: 'daily', interval: 2, days: [], startDate: '2026-11-20' }, exceptions: ['2026-11-24'] },
      { id: 'english', title: 'Inglés', start: '18:00', end: '19:30', recurrence: { frequency: 'weekly', interval: 1, days: [1, 3], startDate: '2026-11-01', until: '2026-11-26' }, exceptions: [] },
      { id: 'board', title: 'Consejo', start: '10:00', end: '11:00', recurrence: { frequency: 'monthly', interval: 1, days: [], startDate: '2026-10-25' }, exceptions: [] },
      { id: 'climbing', title: 'Escalada', start: '11:00', end: '13:00', recurrence: { frequency: 'weekly', interval: 2, days: [5, 6], startDate: '2026-11-09' }, exceptions: [] },
      { id: 'choir', title: 'Coro', start: '19:00', end: '21:00', recurrence: { frequency: 'weekly', interval: 2, days: [4], startDate: '2026-11-16' }, exceptions: [] },
    ],
  }, '2026-11-25', {}, false],
  ['work_tasks', {}, '2026-11-25', {
    workTasks: {
      '0': [
        { id: 'demo', title: 'Demo con cliente', kind: 'meeting', minutes: 60, start: '10:00' },
        { id: 'api', title: 'Integración API', kind: 'focus', minutes: 120 },
        { id: 'crm', title: 'Emails del CRM', kind: 'admin', minutes: 45 },
        { id: 'late', title: 'Llamada tarde', kind: 'meeting', minutes: 30, start: '18:00' },
        { id: 'huge', title: 'Informe anual', kind: 'other', minutes: 600 },
      ],
      '2': [
        { id: 'prs', title: 'Revisar PRs', kind: 'focus', minutes: 90 },
        { id: 'clash', title: 'Choque', kind: 'meeting', minutes: 30, start: '13:15' },
      ],
    },
    events: [{ id: 'dentist', day: 0, title: 'Dentista', start: '15:00', end: '16:00' }],
  }, false],
  ['work_hours_and_day_off', {}, '2026-11-25', {
    workHours: { '0': { start: '07:30', end: '12:00' }, '1': null, '5': { start: '10:00', end: '14:00' }, '3': { start: '22:00', end: '02:00' } },
  }, false],
  ['one_day_edits', {}, '2026-11-25', {
    durationOverrides: { '0:learning': 5, '2:focus': 30, '0:strength': 30, '2:learning': 2, '5:prep': 20 },
    skippedBlocks: ['1:cardio', '0:meal-snack', '4:focus', '6:connection', '3:meal-breakfast'],
    extraMinutes: { '3': 60, '1': 15 },
    mealTimes: { '1:lunch': '14:30', '4:dinner': '19:00', '5:breakfast': '06:00' },
    scheduleOverrides: { '0:focus': '14:00', '2:focus': '16:30' },
  }, false],
  ['batch_and_packed_at_chosen_time', batch([2, 6]), '2026-11-25', {
    scheduleOverrides: { '6:batch': '16:00', '2:batch': '07:50', '0:packed-lunch': '21:00', '1:packed-lunch': '07:00' },
  }, false],
  ['supplement_moments', {
    fasting,
    supplements: [
      { supplementId: 'coffee', days: every, doses: [{ anchor: 'wake', servings: 1 }, { anchor: 'clock', servings: 1, time: '15:30' }] },
      { supplementId: 'vegan-protein-isolate', days: every, doses: [{ anchor: 'breakfast', servings: 1 }, { anchor: 'dinner', servings: 0.5 }] },
      { supplementId: 'creatine', days: [0, 5], doses: [{ anchor: 'training', servings: 1 }] },
      { supplementId: 'matcha', days: [6], doses: [{ anchor: 'clock', servings: 1, time: '23:30' }] },
      { supplementId: 'matcha', days: [0, 2], doses: [{ anchor: 'after_wake', servings: 1 }] },
    ],
  }, '2026-11-25', {}, true],
  ['tight_evenings', {
    bed: '22:00', dailyCapacity: [150, 90, 200, 60, 240, 300, 300],
    ...routines({
      learning: { days: every, minutes: 60 }, connection: { days: every, minutes: 60 }, prep: { days: [0, 2, 4], minutes: 60 },
      focus: { days: [0, 1, 2, 3, 4], minutes: 180 },
    }),
  }, '2026-11-25', { events: [{ id: 'late', day: 2, title: 'Clase', start: '18:00', end: '20:00' }] }, false],
  ['everything_together', {
    fasting,
    commitments: [
      { id: 'yoga', title: 'Yoga', start: '18:30', end: '19:30', recurrence: { frequency: 'weekly', interval: 1, days: [0, 2, 4], startDate: '2026-11-02' }, exceptions: ['2026-11-25'] },
    ],
    supplements: [{ supplementId: 'coffee', days: every, doses: [{ anchor: 'wake', servings: 2 }] }],
  }, '2026-11-25', {
    events: [{ id: 'lunch-meeting', day: 2, title: 'Comida de trabajo', start: '13:00', end: '14:30' }],
    workTasks: { '2': [{ id: 'plan', title: 'Planificar', kind: 'other', minutes: 45 }, { id: 'review', title: 'Revisión', kind: 'focus', minutes: 60, start: '15:00' }] },
    workHours: { '4': { start: '08:00', end: '13:00' } },
    durationOverrides: { '0:learning': 10 },
    skippedBlocks: ['2:strength'],
    extraMinutes: { '6': 30 },
    mealTimes: { '6:lunch': '15:00' },
    lightDays: [4],
  }, true],
];

const fixtures = CASES.map(([name, overrides, date, adjustments, withSupplements]) => {
  const profile = buildProfile(overrides);
  const catalog = withSupplements ? supplements : [];
  const week = domain.planWeek({ profile, recipes, date, adjustments, supplements: catalog });
  return {
    name,
    profile,
    date,
    adjustments,
    withSupplements,
    expected: {
      week,
      metrics: domain.weeklyMetrics(week),
      completedMetrics: domain.weeklyMetrics(week, (day: string, id: string) => day === week.days[0].date || id === 'cardio'),
      estimate: domain.estimateNutrition(profile),
      totals: week.days.map((day: unknown) => domain.mealTotals(day, recipesById)),
      gaps: week.days.map((day: unknown) => domain.nutritionGap(day, profile, recipesById)),
      mealPrep: domain.recommendMealPrep(profile),
      review: Object.fromEntries(['simplify', 'maintain', 'grow'].map((d) => [d, domain.adaptProfileAfterReview(profile, d)])),
    },
  };
});

const output = join(backend, 'tests', 'fixtures', 'app_planner_parity.json');
writeFileSync(output, `${JSON.stringify(fixtures)}\n`);
console.log(`${output}: ${fixtures.length} cases`);

// One-day edits and repeating commitments, as plain functions of their inputs.
const EDITS = [
  { type: 'move_block', blockId: 'strength', time: '18:00' },
  { type: 'set_duration', blockId: 'learning', minutes: 5 },
  { type: 'skip_block', blockId: 'cardio' },
  { type: 'skip_block', blockId: 'cardio' },
  { type: 'extend_time', minutes: 30 },
  { type: 'move_meal', slot: 'lunch', time: '14:00' },
  { type: 'set_work_hours', hours: { start: '10:00', end: '15:00' } },
  { type: 'set_work_hours', hours: null },
  { type: 'add_event', event: { id: 'e1', title: 'Médico', start: '10:00', end: '11:00' } },
  { type: 'add_event', event: { id: 'e1', title: 'Médico (cambiado)', start: '12:00', end: '13:00' } },
  { type: 'add_event', event: { id: 'e2', title: 'Dentista', start: '16:00', end: '17:00' } },
  { type: 'remove_event', eventId: 'e2' },
  { type: 'set_work_tasks', tasks: [{ id: 't1', title: 'API', kind: 'focus', minutes: 90 }] },
];
let adjustments: Record<string, unknown> = { scheduleOverrides: { '3:cardio': '07:30' } };
const steps = EDITS.map((edit, index) => {
  adjustments = domain.applyDayEdit(adjustments, index % 2 === 0 ? 1 : 4, edit);
  return { day: index % 2 === 0 ? 1 : 4, edit, after: adjustments };
});
const blocks = [
  { id: 'learning', kind: 'learning', minutes: 15 },
  { id: 'focus', kind: 'focus', minutes: 120 },
  { id: 'strength', kind: 'strength', minutes: 70 },
  { id: 'batch', kind: 'cook', minutes: 90 },
  { id: 'packed-lunch', kind: 'cook', minutes: 20 },
  { id: 'cook-lunch', kind: 'cook', minutes: 20 },
  { id: 'meal-lunch', kind: 'meal', minutes: 20 },
];
const durations = { durationOverrides: { '1:learning': 3, '1:focus': 45, '1:strength': 20, '1:batch': 30, '1:meal-lunch': 5 } };
const commitments = [
  { id: 'daily', title: 'Paseo', start: '07:30', end: '08:00', recurrence: { frequency: 'daily', interval: 3, days: [], startDate: '2026-11-03', until: '2027-01-10' }, exceptions: ['2026-11-12'] },
  { id: 'weekly', title: 'Inglés', start: '18:00', end: '19:00', recurrence: { frequency: 'weekly', interval: 2, days: [1, 4], startDate: '2026-11-05' }, exceptions: [] },
  { id: 'monthly', title: 'Consejo', start: '10:00', end: '11:00', recurrence: { frequency: 'monthly', interval: 2, days: [], startDate: '2026-08-31' }, exceptions: [] },
];
const dates = Array.from({ length: 150 }, (_, index) => domain.addDays('2026-10-25', index));
const draft = { title: 'Inglés B2', start: '19:00', end: '20:00', recurrence: { frequency: 'weekly', interval: 1, days: [2] } };
const edits = {
  steps,
  cleared: { 1: domain.clearDayEdits(adjustments, 1), 4: domain.clearDayEdits(adjustments, 4) },
  hasEdits: [0, 1, 3, 4].map((day) => domain.hasDayEdits(adjustments, day)),
  durations: blocks.map((block) => ({
    block,
    effective: domain.effectiveMinutes(block, durations, 1),
    movable: domain.isMovable(block),
    skippable: domain.isSkippable(block),
    shortenable: domain.isShortenable(block),
  })),
  commitments,
  occurs: Object.fromEntries(commitments.map((item) => [item.id, dates.filter((date) => domain.occursOn(item, date))])),
  occurrences: ['2026-11-12', '2026-11-15', '2026-11-19', '2026-12-31'].map((date) => domain.occurrencesOn(commitments, date)),
  changes: (['this', 'following', 'all'] as const).flatMap((scope) =>
    [draft, { ...draft, recurrence: null }, null].map((change) => ({
      scope,
      draft: change,
      result: domain.changeOccurrence(commitments, 'weekly', '2026-11-19', scope, change, 'new-id'),
    })),
  ),
  endedOnFirstDay: domain.endedBefore(commitments[1], '2026-11-05'),
  // Every time conflict in these weeks, with the fixes the app offers, and previews of a few edits.
  conflicts: CASES.filter(([name]) => ['little_capacity', 'one_day_edits', 'work_tasks', 'focus_long', 'events_around_meals', 'batch_and_packed_at_chosen_time', 'tight_evenings'].includes(name)).map(
    ([name, overrides, date, adjustments, withSupplements]) => {
      const input = { profile: buildProfile(overrides), recipes, date, adjustments, supplements: withSupplements ? supplements : [] };
      const week = domain.planWeek(input);
      return {
        name,
        fixes: week.days.flatMap((day: { date: string; unplaced: { id: string }[] }) =>
          day.unplaced.map((block) => ({ date: day.date, blockId: block.id, fixes: domain.conflictFixes(input, day.date, block.id) })),
        ),
        impacts: [
          { date: week.days[0].date, edits: [{ type: 'move_block', blockId: 'strength', time: '06:00' }, { type: 'extend_time', minutes: 30 }] },
          { date: week.days[2].date, edits: [{ type: 'add_event', event: { id: 'x', title: 'Cita', start: '17:30', end: '19:30' } }] },
          { date: week.days[3].date, edits: [{ type: 'set_work_hours', hours: { start: '08:00', end: '18:30' } }, { type: 'move_meal', slot: 'dinner', time: '19:00' }] },
        ].map(({ date: day, edits: dayEdits }) => ({ date: day, edits: dayEdits, impact: domain.editImpact(input, day, dayEdits) })),
      };
    },
  ),
  everyWeek: (() => {
    const profile = buildProfile({ meals: { ...base.meals, prep: { style: 'batch', days: [2] } }, routines: { ...base.routines, sauna: { days: [6], minutes: 15, enabled: true } } });
    const blocks = [
      { id: 'strength', kind: 'strength', minutes: 70 }, { id: 'focus', kind: 'focus', minutes: 120 }, { id: 'sauna', kind: 'optional', minutes: 15 },
      { id: 'batch', kind: 'cook', minutes: 90 }, { id: 'meal-snack', kind: 'meal', minutes: 15, mealSlot: 'snack' },
      { id: 'meal-lunch', kind: 'meal', minutes: 20, mealSlot: 'lunch' }, { id: 'review', kind: 'review', minutes: 15 },
    ];
    return {
      profile,
      blocks: blocks.map((block) => ({ block, day: 2, result: domain.withoutBlockEveryWeek(profile, block, 2) })),
      workDay: domain.withoutWorkDayEveryWeek(profile, 1),
    };
  })(),
};
const editsOutput = join(backend, 'tests', 'fixtures', 'app_edits_parity.json');
writeFileSync(editsOutput, `${JSON.stringify(edits)}\n`);
console.log(`${editsOutput}: ${steps.length} edits, ${dates.length} dates`);
