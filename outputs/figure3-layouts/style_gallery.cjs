const fs=require('fs'),path=require('path');
const dep='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1112-611-0_26.1112.611.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules';
const {chromium}=require(path.join(dep,'playwright'));
const root=__dirname;
const names=['01','02','03','04','05','06'];
const cards=names.map(n=>{
 const s=JSON.parse(fs.readFileSync(path.join(root,'variants','22-style-'+n,'style.json'),'utf8'));
 return `<article><header><div class="title"><b>${n}</b> ${s.name}</div><div class="swatches">${s.c.map(c=>`<i style="background:${c}"></i>`).join('')}</div></header><div class="desc">${s.en}</div><a href="variants/22-style-${n}/Figure3.svg"><img src="variants/22-style-${n}/preview.png"></a></article>`;
}).join('');
const html=`<!doctype html><html lang="zh"><meta charset="utf-8"><title>图三 · 六种配色与样式</title><style>
*{box-sizing:border-box}body{width:1800px;margin:0;padding:34px;background:#eef0f2;color:#24333e;font-family:"Microsoft YaHei",Arial,sans-serif}h1{font-size:32px;margin:0 0 10px}p{font-size:20px;color:#60717a;margin:0 0 24px}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:24px}article{padding:20px;background:white;border:1px solid #d6dce0;border-radius:8px;overflow:hidden}header{display:flex;align-items:center;justify-content:space-between}.title{font-size:25px;font-weight:600}.title b{color:#73828b;margin-right:8px}.swatches{display:flex;gap:5px}.swatches i{display:block;width:19px;height:19px;border-radius:50%}.desc{font-size:17px;color:#6e7c84;margin:8px 0 14px}img{display:block;width:100%;height:auto}</style><h1>图三 · 六种配色与样式</h1><p>同一布局、同一真实案例；比较颜色、字体与线条。点击任一图可打开矢量版本。</p><div class="grid">${cards}</div></html>`;
fs.writeFileSync(path.join(root,'六种样式总览.html'),html,'utf8');
(async()=>{const browser=await chromium.launch({channel:'chrome',headless:true});try{
 const page=await browser.newPage({viewport:{width:1800,height:1000},deviceScaleFactor:1});
 await page.goto('file:///'+path.join(root,'六种样式总览.html').replaceAll('\\','/'));
 await page.evaluate(()=>Promise.all([...document.images].map(im=>im.decode())));
 await page.screenshot({path:path.join(root,'六种样式总览.png'),fullPage:true});
 console.log(await page.evaluate(()=>({width:document.body.scrollWidth,height:document.body.scrollHeight,images:document.images.length})));
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1});
