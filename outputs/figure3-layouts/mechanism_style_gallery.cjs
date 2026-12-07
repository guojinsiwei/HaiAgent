const fs=require('fs'),path=require('path');
const dep='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1112-611-0_26.1112.611.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules';
const {chromium}=require(path.join(dep,'playwright'));const root=__dirname;
const arrowNames={block:'实心箭头',hollow:'空心箭头',open:'开口箭头',classic:'燕尾箭头'};
const profiles=Array.from({length:8},(_,i)=>JSON.parse(fs.readFileSync(path.join(root,'variants','25-icon-style-'+String(i+1).padStart(2,'0'),'style.json'),'utf8')));
function arrow(p){let d=p.arrow==='open'?'M50 4 L65 12 L50 20':p.arrow==='classic'?'M49 3 L66 12 L49 21 L54 12 Z':'M50 4 L66 12 L50 20 Z';return `<svg width="72" height="26" viewBox="0 0 72 26"><path d="M2 12H62" stroke="${p.c[0]}" stroke-width="3.4"/><path d="${d}" fill="${p.arrow==='hollow'?'white':p.arrow==='open'?'none':p.c[0]}" stroke="${p.c[0]}" stroke-width="2.2"/></svg>`}
function cards(list){return list.map(p=>`<article><header><b>${p.id} ${p.name}</b><span>${p.c.map(c=>`<i style="background:${c}"></i>`).join('')}</span></header><div class="sample" style="font-family:'${p.head}';font-weight:700">Semantic exploration ${arrow(p)}</div><p>${p.head} · ${arrowNames[p.arrow]} · ${p.library==='lucide'?'线性图标':'双色图标'}</p><a href="variants/25-icon-style-${p.id}/Figure3.svg"><img src="variants/25-icon-style-${p.id}/preview.png"></a></article>`).join('')}
function html(list,cols,width,title){return `<!doctype html><html lang="zh"><meta charset="utf-8"><title>${title}</title><style>*{box-sizing:border-box}body{width:${width}px;margin:0;padding:28px;background:#eef0f2;color:#253943;font-family:"Microsoft YaHei",Arial,sans-serif}h1{font-size:34px;margin:0 0 12px}.sub{font-size:20px;color:#60717a;margin:0 0 22px}.grid{display:grid;grid-template-columns:repeat(${cols},1fr);gap:20px}article{padding:18px;background:white;border:1px solid #d5dde1;border-radius:8px}header{display:flex;align-items:center;justify-content:space-between;font-size:25px}header span{display:flex;gap:5px}i{display:block;width:18px;height:18px;border-radius:50%}.sample{font-size:22px;margin-top:13px;display:flex;justify-content:space-between;align-items:center}p{font-size:16px;margin:7px 0 15px;color:#6a7780}img{width:100%;height:auto;display:block}</style><h1>${title}</h1><div class="sub">保留细高双列与粗体粗线 · 增加语义图标 · 点击图片可查看矢量大图</div><div class="grid">${cards(list)}</div></html>`}
(async()=>{const browser=await chromium.launch({channel:'chrome',headless:true});try{
 for(const [file,list,cols,width,title] of [['八版图标样式总览',profiles,4,2240,'图三 · 8 种配色、字体与箭头样式'],['01与03重点对照',[profiles[0],profiles[2]],2,1600,'01 海蓝珊瑚 / 03 森林书刊']]){
  fs.writeFileSync(path.join(root,file+'.html'),html(list,cols,width,title),'utf8');
  const page=await browser.newPage({viewport:{width,height:1000},deviceScaleFactor:1});
  await page.goto('file:///'+path.join(root,file+'.html').replaceAll('\\','/'));
  await page.evaluate(()=>Promise.all([...document.images].map(i=>i.decode())));
  await page.screenshot({path:path.join(root,file+'.png'),fullPage:true});
  console.log(file,await page.evaluate(()=>({width:document.body.scrollWidth,height:document.body.scrollHeight})));
  await page.close();
 }
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1});
