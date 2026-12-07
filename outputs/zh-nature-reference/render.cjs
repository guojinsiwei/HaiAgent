const fs=require('fs'),path=require('path'),http=require('http');
const {chromium}=require('C:/Users/54177/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
(async()=>{
const root=path.resolve(__dirname,'..');
const server=http.createServer((req,res)=>{const file=path.resolve(root,'.'+decodeURIComponent(req.url.split('?')[0]));if(!file.startsWith(root+path.sep)){res.writeHead(403);res.end();return;}fs.readFile(file,(e,b)=>{if(e){res.writeHead(404);res.end();return;}res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.html')?'text/html':'application/octet-stream');res.end(b);});});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const browser=await chromium.launch({channel:'chrome',headless:true});
const page=await browser.newPage({viewport:{width:2200,height:1050},deviceScaleFactor:1.5});
await page.goto(require('url').pathToFileURL(path.join(root,'yz-five-overviews/.renderer/index.html')).href);
await page.waitForFunction('window.rendererReady===true');
const xml=fs.readFileSync(path.join(__dirname,'ZH-reference-overview.drawio'),'utf8');
await page.evaluate(xml=>window.renderDrawio(xml),xml);
await page.locator('svg').screenshot({path:path.join(__dirname,'ZH-reference-overview.png')});
const svg=await page.locator('svg').evaluate(el=>{el.setAttribute('width','518pt');el.setAttribute('height','247.2273pt');return el.outerHTML.replace(/font-size="([0-9.]+)px"/g,'font-size="$1"');});
fs.writeFileSync(path.join(__dirname,'ZH-reference-overview.svg'),svg);
await page.setContent('<style>@page{size:518pt 247.2273pt;margin:0}html,body{margin:0}svg{display:block}</style>'+svg);
await page.pdf({path:path.join(__dirname,'ZH-reference-overview.pdf'),width:(518/72)+'in',height:(247.2273/72)+'in',preferCSSPageSize:true,printBackground:true});
await browser.close();await new Promise(r=>server.close(r));
})();
