const fs=require('fs');
const path=require('path');
const sharp=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1112-611-0_26.1112.611.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/sharp');
(async()=>{
 const root=__dirname; const dest=path.join(root,'previews'); fs.mkdirSync(dest,{recursive:true});
 for(const name of fs.readdirSync(path.join(root,'editable')).filter(n=>n.endsWith('.svg'))){
   await sharp(path.join(root,'editable',name),{density:144}).png().toFile(path.join(dest,name.replace('.svg','.png')));
 }
 console.log('Rendered three SVG previews.');
})();
