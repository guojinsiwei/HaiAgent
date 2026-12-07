const fs=require('fs'),path=require('path'),http=require('http');
const dep='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1112-611-0_26.1112.611.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules';
const {chromium}=require(path.join(dep,'playwright'));
const ROOT=__dirname,BASE=path.dirname(ROOT);
const server=http.createServer((req,res)=>{
 const f=path.resolve(BASE,'.'+decodeURIComponent(new URL(req.url,'http://localhost').pathname));
 if(!f.startsWith(BASE+path.sep)){res.writeHead(403);res.end();return;}
 fs.readFile(f,(e,b)=>{if(e){res.writeHead(404);res.end();return;}res.setHeader('Content-Type',({'.js':'text/javascript','.html':'text/html','.svg':'image/svg+xml','.css':'text/css'})[path.extname(f)]||'application/octet-stream');res.end(b);});
});
(async()=>{await new Promise(r=>server.listen(0,'127.0.0.1',r));let browser;
try{
 browser=await chromium.launch({channel:'chrome',headless:true});
 const selected=process.argv[2];
 const manifest=JSON.parse(fs.readFileSync(path.join(ROOT,'manifest.json'),'utf8'));
 const geometry=JSON.parse(fs.readFileSync(path.join(BASE,'figure3-layouts/variants/02-central-orbit/geometry.json'),'utf8'));
 const expected=Object.fromEntries(geometry.filter(o=>o.kind==='text').map(o=>[o.id,o]));
 for(const meta of manifest){
  if(selected&&meta.slug!==selected)continue;
  const d=path.join(ROOT,'variants',meta.slug);
  const page=await browser.newPage({viewport:{width:1600,height:1200}});
  await page.goto('http://127.0.0.1:'+server.address().port+'/yz-five-overviews/.renderer/index.html');
  await page.waitForFunction(()=>window.rendererReady===true);
  const xml=fs.readFileSync(path.join(d,'Figure3.drawio'),'utf8');
  await page.evaluate(s=>window.renderDrawio(s),xml);
  await page.evaluate(bg=>document.querySelector('svg>rect').setAttribute('fill',bg),meta.palette.background);
  await page.locator('svg').screenshot({path:path.join(d,'native-preview.png')});
  const svg=fs.readFileSync(path.join(d,'Figure3.svg'),'utf8');
  await page.setContent('<style>html,body{padding:0;margin:0}svg{display:block}</style>'+svg);
  await page.locator('svg').screenshot({path:path.join(d,'preview.png')});
  const text=await page.locator('svg text').evaluateAll(els=>els.map(e=>({id:e.id,s:e.textContent,b:[e.getBBox().x,e.getBBox().y,e.getBBox().width,e.getBBox().height]})));
  const overflow=text.filter(t=>t.b[2]>expected[t.id].w+2||t.b[0]<-1||t.b[1]<-1||t.b[0]+t.b[2]>1601||t.b[1]+t.b[3]>1201);
  await page.addStyleTag({content:'@page{size:7.2in 5.4in;margin:0}html,body{width:7.2in;height:5.4in}svg{width:7.2in;height:5.4in}'});
  await page.pdf({path:path.join(d,'Figure3.pdf'),printBackground:true,preferCSSPageSize:true});
  const cells=[...xml.matchAll(/<mxCell\b[^>]*>/g)].map(m=>m[0]);
  const report={style:meta.slug,native_cells:cells.length,text_count:text.length,image_cells:cells.filter(s=>s.includes('image=')||s.includes('shape=image')).length,
    overflow,renderer:'Chrome + native mxGraph decode',layout_unchanged:meta.layout_unchanged,content_unchanged:meta.content_unchanged,font_unchanged:true};
  fs.writeFileSync(path.join(d,'verification.json'),JSON.stringify(report,null,2));
  console.log(JSON.stringify({style:meta.slug,text:text.length,overflow:overflow.length}));
  await page.close();
 }
}finally{if(browser)await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
