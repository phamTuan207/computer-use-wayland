import { writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { generateHeldoutCases } from '../heldout_dom_cases.mjs';

const directory = dirname(fileURLToPath(import.meta.url));
const cases = generateHeldoutCases(20261129, 12);
writeFileSync(resolve(directory, 'wrongmatch-cases.json'), `${JSON.stringify(cases, null, 2)}\n`);

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[character]);
}

for (const testCase of cases) {
  const controls = testCase.controls.map(control => {
    const name = escapeHtml(control.name);
    const id = escapeHtml(control.id);
    const { x, y, width, height } = control.rect;
    return `<button type="button" id="${id}" aria-label="${name}" style="left:${x}px;top:${y}px;width:${width}px;height:${height}px">${name}</button>`;
  }).join('\n');
  const html = `<!doctype html>
<meta charset="utf-8">
<title>DO-6 ${escapeHtml(testCase.id)}</title>
<style>
body{margin:0;font:14px sans-serif;background:#f7f8fa;color:#18202a}
button{position:absolute;box-sizing:border-box;margin:0;padding:0;overflow:hidden;font:8px sans-serif}
h1{position:absolute;top:110px;left:12px;font-size:18px}
</style>
${controls}
<h1>${escapeHtml(testCase.application)} held-out controls</h1>
<script>
window.__do6 = {last: null};
document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (button) window.__do6.last = button.id;
});
</script>
`;
  writeFileSync(resolve(directory, `wrongmatch-${testCase.id}.html`), html);
}
