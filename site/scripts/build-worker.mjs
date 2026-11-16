import { readFile, readdir, writeFile } from 'node:fs/promises';
import path from 'node:path';

const root = process.cwd();
const client = path.join(root, 'client-dist');
const mime = {
  '.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.woff': 'font/woff',
  '.woff2': 'font/woff2', '.txt': 'text/plain; charset=utf-8',
};
const assets = {};
async function walk(dir) {
  for (const item of await readdir(dir, { withFileTypes: true })) {
    const absolute = path.join(dir, item.name);
    if (item.isDirectory()) { await walk(absolute); continue; }
    if (!item.isFile()) throw new Error(`Unexpected asset: ${absolute}`);
    const key = `/${path.relative(client, absolute).split(path.sep).join('/')}`;
    assets[key] = { type: mime[path.extname(item.name)] ?? 'application/octet-stream',
      data: (await readFile(absolute)).toString('base64') };
  }
}
await walk(client);
const catalog = JSON.parse(await readFile(path.join(root, 'worker/catalog.json'), 'utf8'));
let international = { routes: [], carriers: [] };
try {
  international = JSON.parse(await readFile(path.join(root, 'worker/international.json'), 'utf8'));
} catch (error) {
  if (error.code !== 'ENOENT') throw error;
}
catalog.international_routes = international.routes;
for (const added of international.carriers) {
  const existing = catalog.carriers.find((carrier) => carrier.code === added.code);
  if (existing) {
    if (!existing.markets.includes('INTL')) existing.markets.push('INTL');
    if (added.name_ko) existing.name_ko = added.name_ko;
  } else catalog.carriers.push(added);
}
const source = await readFile(path.join(root, 'worker/index.js'), 'utf8');
const bundle = source.replace('__SITE_ASSETS__', JSON.stringify(assets))
  .replace('__FLIGHT_CATALOG__', JSON.stringify(catalog));
await writeFile(path.join(root, 'dist/server/index.js'), bundle);
console.log(`Embedded ${Object.keys(assets).length} assets in the Worker.`);
