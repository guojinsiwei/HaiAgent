const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { pathToFileURL } = require('node:url');
const { chromium } = require(path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));

(async () => {
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const page = await browser.newPage({viewport:{width:2200,height:1200}});
    const renderer = path.resolve(__dirname, '../../yz-five-overviews/.renderer/index.html');
    await page.goto(pathToFileURL(renderer).href);
    await page.waitForFunction(() => window.rendererReady === true);
    await page.evaluate(xml => window.renderDrawio(xml), fs.readFileSync(path.join(__dirname,'../overview/SAGE总览图.drawio'),'utf8'));
    await page.evaluate(() => document.fonts.ready);
    await page.locator('body > svg').screenshot({path:path.join(__dirname, 'overview-native.png')});
    console.log(await page.locator('body > svg').boundingBox());
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode = 1; });

