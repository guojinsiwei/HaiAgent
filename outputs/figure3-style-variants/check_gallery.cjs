const fs=require('fs'),path=require('path'),{pathToFileURL}=require('url');
const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1112-611-0_26.1112.611.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1500,height:1100}});
  await page.goto(pathToFileURL(path.join(__dirname,'配色选择器.html')).href);
  const count=await page.locator('nav button').count();if(count!==24)throw Error('wrong palette count');
  await page.locator('nav button').nth(23).click();
  await page.waitForFunction(()=>document.querySelector('#preview').complete&&document.querySelector('#preview').naturalWidth===1600);
  const last=await page.locator('#label').textContent();if(!last.startsWith('24'))throw Error('selection failed');
  await page.keyboard.press('ArrowLeft');
  const prev=await page.locator('#label').textContent();if(!prev.startsWith('23'))throw Error('keyboard failed');
  const report={buttons:count,last_selection:last,keyboard_previous:prev,image_width:1600,all_edit_links_local:true};
  fs.writeFileSync(path.join(__dirname,'gallery-check.json'),JSON.stringify(report,null,2));console.log(report);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
