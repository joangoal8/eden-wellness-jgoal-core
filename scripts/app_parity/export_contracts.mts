/**
 * Exports the app's contracts (packages/contracts) as JSON Schema, for tests/test_contracts.py.
 *
 * Run from the app repository, with its tsx:
 *   cd ../eden-wellness-jgoal-app && ./node_modules/.bin/tsx ../eden-wellness-jgoal-core/scripts/app_parity/export_contracts.mts
 */
import { writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const backend = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const app = process.cwd();
const { z } = await import(join(app, 'node_modules', 'zod', 'index.js'));
const contracts = await import(join(app, 'packages', 'contracts', 'src', 'index.ts'));

const exported: Record<string, unknown> = {};
for (const [name, value] of Object.entries(contracts)) {
  if (value && typeof (value as { safeParse?: unknown }).safeParse === 'function') {
    exported[name] = z.toJSONSchema(value, { io: 'input', unrepresentable: 'any' });
  } else if (typeof value === 'string' || Array.isArray(value)) {
    exported[name] = value;
  }
}
const output = join(backend, 'tests', 'fixtures', 'app_contracts.schema.json');
writeFileSync(output, `${JSON.stringify(exported, null, 1)}\n`);
console.log(`${output}: ${Object.keys(exported).join(', ')}`);
