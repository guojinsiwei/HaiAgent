const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const runtime = path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules');
const {chromium} = require(path.join(runtime, 'playwright'));
const source = path.join(__dirname, '../case/图三-06桉叶绿');
const nativeRenderer = path.resolve(__dirname, '../../yz-five-overviews/.renderer/index.html');
(async () => {
  const browser = await chromium.launch({channel:'chrome', headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1200,height:1515}});
    await page.goto(pathToFileURL(nativeRenderer).href);
    await page.waitForFunction(() => window.rendererReady === true);
    await page.evaluate(xml => window.renderDrawio(xml), fs.readFileSync(source+'.drawio','utf8'));
    await page.evaluate(() => document.fonts.ready);
    await page.locator('body > svg').screenshot({path:path.join(__dirname,'native.png')});
    const svg = fs.readFileSync(source+'.svg','utf8');
    await page.setContent('<style>html,body{margin:0}svg{display:block}</style>'+svg);
    await page.evaluate(() => document.fonts.ready);
    const labels = await page.locator('svg text').evaluateAll(items=>items.map(t=>{
      const {x,y,width,height}=t.getBBox();
      return {id:t.id,x,y,width,height};
    }));
    const overlaps = [];
    for (const [i,a] of labels.entries()) {
      if (a.x < 0 || a.y < 0 || a.x+a.width>1200.1 || a.y+a.height>1515.1) throw Error('clipped '+a.id);
      for (const b of labels.slice(i+1)) {
        const dx=Math.min(a.x+a.width,b.x+b.width)-Math.max(a.x,b.x);
        const dy=Math.min(a.y+a.height,b.y+b.height)-Math.max(a.y,b.y);
        if(dx>1&&dy>1)overlaps.push([a.id,b.id,dx,dy]);
      }
    }
    if(overlaps.length) throw Error('text collisions '+JSON.stringify(overlaps));
    await page.locator('body > svg').screenshot({path:source+'.png'});
    await page.addStyleTag({content:'@page{size:7.2in 9.09in;margin:0}html,body,body>svg{width:7.2in;height:9.09in}'});
    await page.pdf({path:source+'.pdf',printBackground:true,preferCSSPageSize:true});
    console.log(labels.length+' text labels verified; no text collisions or clipping.');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
