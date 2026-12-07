const fs = require('fs');
const path = require('path');
const sharp = require('C:/Users/54177/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp');
const root = __dirname;
const native = 'C:/Users/54177/Desktop/大创报销付款详情-20261026/电脑微信完整详情';
const patchSource = 'C:/Users/54177/.codex/generated_images/01a16879-fbac-79c3-b3c9-2770da0079cc/exec-b08ccb0e-446b-4ba1-9797-ce3955a767cb.png';
const bounds = JSON.parse(fs.readFileSync(path.join(root,'cursor-bounds.json'),'utf8'));
const audit = [];
(async()=>{
  fs.copyFileSync(patchSource,path.join(root,'cursor-cleanup-generated.png'));
  for(const name of Object.keys(bounds)) {
    const input=path.join(native,name);
    const {data,info}=await sharp(input).removeAlpha().raw().toBuffer({resolveWithObject:true});
    const original=Buffer.from(data);
    const boxes=[];
    for(const [x1,y1,x2,y2] of bounds[name]) {
      if(y1>=460) continue; // This pointer is below the complete receipt and outside the document crop.
      boxes.push([Math.max(450,x1-25),Math.max(170,y1-25),Math.min(info.width,x2+25),Math.min(info.height,y2+25)]);
    }
    if(name==='DS-15-document.png') boxes.push([503,385,530,418]);
    for(const [x1,y1,x2,y2] of boxes){
      const w=x2-x1,h=y2-y1;
      // The image editor supplies only a blank-space repair patch. Thresholding removes its faint raster noise.
      const cleaned=await sharp(patchSource).resize(w,h).removeAlpha().threshold(230).raw().toBuffer();
      for(let y=0;y<h;y++)for(let x=0;x<w;x++)for(let c=0;c<3;c++){
        const src=((y+y1)*info.width+850)*3+c;
        // Restore any original horizontal separator using the unobstructed blank area of the same row.
        data[((y+y1)*info.width+x+x1)*3+c]=original[src]<253?original[src]:cleaned[(y*w+x)*3+c];
      }
    }
    // All labels, names, timestamps, amounts and identifiers occupy this unchanged region.
    for(let y=220;y<460;y++)for(let x=0;x<450;x++)for(let c=0;c<3;c++){
      const k=(y*info.width+x)*3+c;if(data[k]!==original[k])throw new Error('Financial text changed: '+name);
    }
    const out=path.join(root,name.replace('-document.png','-clean.png'));
    await sharp(data,{raw:{width:info.width,height:info.height,channels:3}})
      .extract({left:20,top:15,width:600,height:445}).png().toFile(out);
    audit.push({source:input,output:out,cursorBoxes:boxes,financialPixelsUnchanged:true,crop:[20,15,620,460]});
  }
  const phoneRoot='C:/Users/54177/Documents/ChatGPT/mcts/output/pure-images-20261028/deepseek';
  for(let i=1;i<=7;i++){
    const p=path.join(phoneRoot,`original-${String(i).padStart(2,'0')}.jpg`);
    const out=path.join(root,`DS-phone-${i}.png`);
    await sharp(p).extract({left:70,top:300,width:1136,height:1850}).png().toFile(out);
  }
  const supplied='C:/Users/54177/Desktop/大创报销付款详情-20261026/用户补齐的DeepSeek详情';
  for(const name of fs.readdirSync(supplied).filter(x=>x.endsWith('.png')).sort()){
    const p=path.join(supplied,name);const m=await sharp(p).metadata();
    await sharp(p).extract({left:25,top:25,width:900,height:m.height-65}).png().toFile(path.join(root,name));
  }
  for(const name of ['DeepSeek-invoice','TaoToken-644-invoice']){
    await sharp(path.join(root,name+'.png')).rotate(90).png().toFile(path.join(root,name+'-rotated.png'));
  }
  fs.writeFileSync(path.join(root,'图片处理核对.json'),JSON.stringify(audit,null,2));
  console.log('Prepared lossless payment images; financial text pixels remain unchanged.');
})();
