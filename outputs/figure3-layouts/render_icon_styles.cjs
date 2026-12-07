const fs=require('fs'),path=require('path'),http=require('http');
const dep='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1112-611-0_26.1112.611.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules';
const {chromium}=require(path.join(dep,'playwright'));const sharp=require(path.join(dep,'sharp'));
const ROOT=__dirname,BASE=path.dirname(ROOT);
const server=http.createServer((req,res)=>{
 const f=path.resolve(BASE,'.'+decodeURIComponent(new URL(req.url,'http://localhost').pathname));
 if(!f.startsWith(BASE+path.sep)){res.writeHead(403);res.end();return;}
 fs.readFile(f,(e,b)=>{if(e){res.writeHead(404);res.end();return;}res.setHeader('Content-Type',({'.js':'text/javascript','.html':'text/html','.svg':'image/svg+xml','.css':'text/css'})[path.extname(f)]||'application/octet-stream');res.end(b);});
});
(async()=>{await new Promise(r=>server.listen(0,'127.0.0.1',r));let browser;
try{
 browser=await chromium.launch({channel:'chrome',headless:true});
 const folders=fs.readdirSync(path.join(ROOT,'variants')).filter(n=>!process.argv[2]||n.startsWith(process.argv[2])).sort();
 for(const folder of folders){
  const d=path.join(ROOT,'variants',folder),meta=JSON.parse(fs.readFileSync(path.join(d,'layout.json'),'utf8'));
  const page=await browser.newPage({viewport:{width:meta.width,height:meta.height}});
  await page.goto('http://127.0.0.1:'+server.address().port+'/yz-five-overviews/.renderer/index.html');
  await page.waitForFunction(()=>window.rendererReady===true);
  const xml=fs.readFileSync(path.join(d,'Figure3.drawio'),'utf8');
  const native=await page.evaluate(s=>window.renderDrawio(s),xml);
  fs.writeFileSync(path.join(d,'native.svg'),native);
  await page.locator('svg').first().screenshot({path:path.join(d,'native-preview.png')});
  const svg=fs.readFileSync(path.join(d,'Figure3.svg'),'utf8');
  await page.setContent('<style>html,body{padding:0;margin:0}svg{display:block}</style>'+svg);
  await page.locator('svg').first().screenshot({path:path.join(d,'preview.png')});
  const text=await page.locator('svg text').evaluateAll(els=>els.map(e=>({id:e.id,s:e.textContent,b:[e.getBBox().x,e.getBBox().y,e.getBBox().width,e.getBBox().height]})));
  const width=7.2,height=7.2*meta.height/meta.width;
  await page.addStyleTag({content:`@page{size:${width}in ${height}in;margin:0}html,body{width:${width}in;height:${height}in}body>svg{width:${width}in;height:${height}in}`});
  await page.pdf({path:path.join(d,'Figure3.pdf'),printBackground:true,preferCSSPageSize:true});
  const cells=[...xml.matchAll(/<mxCell\b[^>]*>/g)].map(m=>m[0]);
  const record={...meta,native_cells:cells.length,editable_text:text.length,image_cells:cells.filter(s=>s.includes('image=')||s.includes('shape=image')).length,
  outside:text.filter(t=>t.b[0]<-1||t.b[1]<-1||t.b[0]+t.b[2]>meta.width+1||t.b[1]+t.b[3]>meta.height+1),renderer:'Chrome and mxGraph',visual_review:'pending'};
  fs.writeFileSync(path.join(d,'verification.json'),JSON.stringify(record,null,2));
  console.log(JSON.stringify({layout:folder,objects:cells.length,text:text.length,outside:record.outside.length}));
  await page.close();
 }
}finally{if(browser)await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

