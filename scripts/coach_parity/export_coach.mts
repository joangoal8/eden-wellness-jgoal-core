/**
 * Exports the app's coach (eden-wellness-jgoal-app, apps/api/src/coach) for tests/test_coach_parity.py: prompt version,
 * system prompt, the tool definitions exactly as sent to the API, and the user context rendered for a sample state.
 *
 * Run from the app repository, with its tsx:
 *   cd ../eden-wellness-jgoal-app && ./node_modules/.bin/tsx ../eden-wellness-jgoal-core/scripts/coach_parity/export_coach.mts
 */
import { writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const backend = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const app = process.cwd();
const prompt = await import(join(app, 'apps', 'api', 'src', 'coach', 'prompt.ts'));
const { buildCoachTools } = await import(join(app, 'apps', 'api', 'src', 'coach', 'tools.ts'));
const { toApiTool } = await import(join(app, 'apps', 'api', 'src', 'infrastructure', 'claude.ts'));
const { buildProfile } = await import(join(app, 'packages', 'domain', 'test', 'fixtures.ts'));

const every = [0, 1, 2, 3, 4, 5, 6];
const state = {
  profile: buildProfile({
    supplements: [
      { supplementId: 'coffee', days: every, doses: [{ anchor: 'breakfast', servings: 2 }, { anchor: 'clock', servings: 1, time: '16:00' }] },
    ],
  }),
  adjustments: {},
  completions: {},
  checkIns: [
    { date: '2026-11-20', energy: 6, rest: 'ok' },
    { date: '2026-11-23', energy: 8, rest: 'good' },
    { date: '2026-11-25', energy: 3, rest: 'low' },
  ],
  reviews: [
    { weekStart: '2026-11-09', ease: 'ok', next: 'maintain', note: '', completedBlocks: 20, totalBlocks: 30, balance: { body: 7, mind: 7, spirit: 7, work: 8, relationships: 7 } },
    { weekStart: '2026-11-16', ease: 'hard', next: 'simplify', note: 'Semana dura', completedBlocks: 12, totalBlocks: 30, balance: { body: 7, mind: 6, spirit: 3, work: 8, relationships: 7 } },
  ],
  updatedAt: '2026-11-23T10:00:00.000Z',
};
const tools = (eatingSupport: boolean) =>
  buildCoachTools({ state, today: '2026-11-24', eatingSupport, journal: null, emit: () => {} }).map(toApiTool);

const exported = {
  promptVersion: prompt.PROMPT_VERSION,
  systemPrompt: prompt.COACH_SYSTEM_PROMPT,
  state,
  contexts: {
    default: prompt.renderUserContext(state, { date: '2026-11-24', timeZone: 'Europe/Madrid', eatingSupport: false }),
    eatingSupportShared: prompt.renderUserContext(state, { date: '2026-11-24', timeZone: 'Europe/Madrid', eatingSupport: true, journalShared: true }),
  },
  tools: tools(false),
  eatingSupportToolNames: tools(true).map((tool: { name: string }) => tool.name),
};
const output = join(backend, 'tests', 'coach_fixtures', 'app_coach.json');
writeFileSync(output, `${JSON.stringify(exported, null, 1)}\n`);
console.log(`${output}: ${exported.tools.length} tools, prompt ${exported.promptVersion}`);
