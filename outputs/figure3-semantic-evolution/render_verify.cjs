const fs=require('fs'),path=require('path'),http=require('http');
const dep='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1112-611-0_26.1112.611.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules';
const {chromium}=require(path.join(dep,'playwright'));
const sharp=require(path.join(dep,'sharp'));
const ROOT=__dirname,BASE=path.dirname(ROOT);
const server=http.createServer((req,res)=>{
  const f=path.resolve(BASE,'.'+decodeURIComponent(new URL(req.url,'http://localhost').pathname));
  if(!f.startsWith(BASE+path.sep)){res.writeHead(403);res.end();return;}
  fs.readFile(f,(err,bytes)=>{if(err){res.writeHead(404);res.end();return;}
    res.setHeader('Content-Type',({'.js':'text/javascript','.html':'text/html','.svg':'image/svg+xml','.css':'text/css'})[path.extname(f)]||'application/octet-stream');res.end(bytes);});
});
(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 let browser;
 try{
  browser=await chromium.launch({channel:'chrome',headless:true});
  const page=await browser.newPage({viewport:{width:1800,height:1400},deviceScaleFactor:1});
  const url='http://127.0.0.1:'+server.address().port+'/';
  await page.goto(url+'yz-five-overviews/.renderer/index.html');
  await page.waitForFunction(()=>window.rendererReady===true);
  const drawio=fs.readFileSync(path.join(ROOT,'Figure3.drawio'),'utf8');
  const rendered=await page.evaluate(xml=>window.renderDrawio(xml),drawio);
  fs.writeFileSync(path.join(ROOT,'Figure3-drawio-render.svg'),rendered);
  await page.locator('svg').screenshot({path:path.join(ROOT,'Figure3-drawio-preview.png')});
  const svg=fs.readFileSync(path.join(ROOT,'Figure3.svg'),'utf8');
  await page.setContent('<style>html,body{margin:0;padding:0}svg{display:block;width:1800px;height:1400px}</style>'+svg);
  await page.locator('svg').screenshot({path:path.join(ROOT,'Figure3-preview.png')});
  const boxes=await page.locator('svg text').evaluateAll(els=>els.map(e=>({id:e.id,text:e.textContent,box:[e.getBBox().x,e.getBBox().y,e.getBBox().width,e.getBBox().height]})));
  await page.addStyleTag({content:'@page{size:7.2in 5.6in;margin:0}html,body{width:7.2in;height:5.6in}svg{width:7.2in;height:5.6in}'});
  await page.pdf({path:path.join(ROOT,'Figure3.pdf'),printBackground:true,preferCSSPageSize:true});
  await sharp(path.join(ROOT,'Figure3.svg'),{density:144}).png().toFile(path.join(ROOT,'Figure3.png'));
  const cells=[...drawio.matchAll(/<mxCell\b[^>]*>/g)].map(x=>x[0]);
  const report={renderer:'Chrome + mxGraph native decode',canvas:[1800,1400],native_cells:cells.length,
    text_cells:boxes.length,image_cells:cells.filter(s=>s.includes('image=')||s.includes('shape=image')).length,
    unique_ids:new Set(cells.map(x=>x.match(/id="([^"]+)"/)[1])).size===cells.length,
    bounds_outside_canvas:boxes.filter(t=>t.box[0]<0||t.box[1]<0||t.box[0]+t.box[2]>1800||t.box[1]+t.box[3]>1400),
    editable_formats:['drawio','svg'],pdf_exported:true,visual_qa:'Agent review pending'};
  fs.writeFileSync(path.join(ROOT,'verification.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));
 }finally{if(browser)await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
