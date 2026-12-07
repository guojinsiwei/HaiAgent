const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const dependencies = 'C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1112-611-0_26.1112.611.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules';
const { chromium } = require(path.join(dependencies, 'playwright'));
const requestedFolder = process.argv[2] && path.resolve(process.argv[2]);
const folders = requestedFolder ? [path.basename(requestedFolder)] : ['P1', 'P2', 'P3', 'P4', 'P5', 'P6'];
const study = requestedFolder ? path.dirname(requestedFolder) : path.join(__dirname, 'heavy-palette-study');
const drawioRenderer = pathToFileURL(path.join(__dirname, '../yz-five-overviews/.renderer/index.html')).href;
const readJson = file => JSON.parse(fs.readFileSync(file, 'utf8'));

async function fontAudit(page) {
  const protocol = await page.context().newCDPSession(page);
  try {
    await protocol.send('DOM.enable');
    await protocol.send('CSS.enable');
    const { root } = await protocol.send('DOM.getDocument');
    const { nodeIds } = await protocol.send('DOM.querySelectorAll', { nodeId: root.nodeId, selector: 'body > svg text' });
    const actualFonts = new Set();
    for (const nodeId of nodeIds) {
      const result = await protocol.send('CSS.getPlatformFontsForNode', { nodeId });
      result.fonts.filter(font => font.glyphCount > 0).forEach(font => actualFonts.add(font.postScriptName));
    }
    return [...actualFonts].sort();
  } finally { await protocol.detach(); }
}

async function render(browser, id) {
  const folder = path.join(study, id);
  const location = name => path.join(folder, name);
  const layout = readJson(location('layout.json'));
  const style = readJson(location('style.json'));
  const page = await browser.newPage({ viewport: { width: layout.width, height: layout.height } });
  try {
    const drawio = fs.readFileSync(location('Figure3.drawio'), 'utf8');
    await page.goto(drawioRenderer);
    await page.waitForFunction(() => window.rendererReady === true);
    await page.evaluate(xml => window.renderDrawio(xml), drawio);
    await page.evaluate(() => document.fonts.ready);
    const nativeFonts = await fontAudit(page);
    await page.locator('body > svg').screenshot({ path: location('native-preview.png') });

    const svg = fs.readFileSync(location('Figure3.svg'), 'utf8');
    await page.setContent('<style>html,body{margin:0}svg{display:block}</style>' + svg);
    await page.evaluate(() => document.fonts.ready);
    const svgFonts = await fontAudit(page);
    await page.locator('body > svg').screenshot({ path: location('preview.png') });
    const audit = await page.locator('svg text').evaluateAll(texts => texts.map(t => {
      const b = t.getBBox();
      return { id: t.id, text: t.textContent.trim(), font: getComputedStyle(t).fontFamily,
        x: b.x, y: b.y, width: b.width, height: b.height };
    }));
    const outside = audit.filter(t => t.x < -0.1 || t.y < -0.1 ||
      t.x+t.width > layout.width+0.1 || t.y+t.height > layout.height+0.1);
    const pairOverlaps = [];
    for (let a=0; a<audit.length; a++) {
      for (const b of audit.slice(a+1)) {
        const t = audit[a];
        const dx = Math.min(t.x+t.width, b.x+b.width) - Math.max(t.x, b.x);
        const dy = Math.min(t.y+t.height, b.y+b.height) - Math.max(t.y, b.y);
        if (dx > 1 && dy > 1) pairOverlaps.push([t.id,b.id,dx,dy]);
      }
    }
    const width = 7.2, height = width*layout.height/layout.width;
    await page.addStyleTag({content:`@page{size:${width}in ${height}in;margin:0} html,body,body>svg{width:${width}in;height:${height}in}`});
    await page.pdf({path:location('Figure3.pdf'), printBackground:true, preferCSSPageSize:true});
    const record = {...layout, renderer:'Chrome and mxGraph', native_cells:(drawio.match(/<mxCell\b/g)||[]).length,
      editable_text:audit.length, fonts:[...new Set(audit.map(t=>t.font))], heading:style.heading, body:style.body,
      native_fonts_rendered:nativeFonts, svg_fonts_rendered:svgFonts,
      outside, text_text_intersections:pairOverlaps};
    fs.writeFileSync(location('verification.json'),JSON.stringify(record,null,2));
    console.log(id, audit.length, 'labels;', outside.length, 'out of bounds;', pairOverlaps.length, 'text intersections');
  } finally { await page.close(); }
}
(async () => {
  const browser = await chromium.launch({channel:'chrome', headless:true});
  try { for (const id of folders) await render(browser,id); }
  finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});


