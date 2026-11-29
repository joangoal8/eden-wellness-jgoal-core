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
