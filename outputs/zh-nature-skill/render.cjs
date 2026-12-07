const fs=require('fs');
const path=require('path');
const deps='C:/Users/54177/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules';
const {chromium}=require(path.join(deps,'playwright'));
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:691,height:454},deviceScaleFactor:4});
 const svg=fs.readFileSync(path.join(__dirname,'ZH-nature.svg'),'utf8');
 await page.setContent('<style>@page{size:518pt 340pt;margin:0}html,body{margin:0;padding:0;background:white}svg{display:block}</style>'+svg);
 await page.locator('svg').screenshot({path:path.join(__dirname,'ZH-nature.png')});
 await page.pdf({path:path.join(__dirname,'ZH-nature.pdf'),width:(518/72)+'in',height:(340/72)+'in',printBackground:true,preferCSSPageSize:true});
 const bounds=await page.locator('text').evaluateAll(ts=>ts.map(t=>({text:t.textContent,box:{x:t.getBBox().x,y:t.getBBox().y,width:t.getBBox().width,height:t.getBBox().height}})));
 fs.writeFileSync(path.join(__dirname,'rendered-text-bounds.json'),JSON.stringify(bounds,null,2));
 await browser.close();
})();
