// Keep child processes (including the development API and Chrome profiles)
// on the project volume. Never change machine or user environment settings.
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

const work = fileURLToPath(new URL('../work/', import.meta.url))
for (const [folder, vars] of [
  ['temp', ['TEMP', 'TMP', 'TMPDIR']],
  ['npm-cache', ['npm_config_cache']],
  ['pip-cache', ['PIP_CACHE_DIR']],
  ['mpl-cache', ['MPLCONFIGDIR']],
  ['joblib', ['JOBLIB_TEMP_FOLDER']],
  ['browsers', ['PLAYWRIGHT_BROWSERS_PATH']],
]) {
  const dir = join(work, folder)
  mkdirSync(dir, { recursive: true })
  for (const key of vars) process.env[key] = dir
}
