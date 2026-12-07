const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const bundles = path.resolve(path.dirname(process.execPath), '..', 'node_modules');
const { chromium } = require(path.join(bundles, 'playwright'));

const destination = path.join(__dirname, 'approved-style-study');
const palettes = [
  ['A', '明亮原色'], ['B', '海蓝珊瑚'],
  ['C', '靛蓝赭金'], ['D', '森绿莓紫'],
];

function escapeText(value) {
  return String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}

function loadStyle(id) {
  const dir = path.join(destination, id);
  for (const asset of ['Figure3.svg', 'preview.png', 'Figure3.drawio']) {
    fs.accessSync(path.join(dir, asset), fs.constants.R_OK);
  }
  const style = JSON.parse(fs.readFileSync(path.join(dir, 'style.json'), 'utf8'));
  return { id, ...style };
}

function option(style) {
  const head = escapeText(style.heading);
  const body = escapeText(style.body);
  const families = head === body ? head : `${head} / ${body}`;
  return `<article>
    <div class="sample"><span class="id">${style.id}</span><span class="specimen" style="font-family:'${head}', serif">Two candidates</span></div>
    <div class="type" style="font-family:'${body}', sans-serif">${families}</div>
    <a class="figure" href="${style.id}/Figure3.svg" aria-label="放大 ${style.id} 矢量图"><img width="1200" height="1515" src="${style.id}/preview.png" alt="${style.id} 图三预览"></a>
  </article>`;
}

function column(letter, name) {
  const first = loadStyle(letter + '1');
  const second = loadStyle(letter + '2');
  const swatches = first.colors.slice(0, 3).map(color => {
    if (!/^#[0-9a-f]{6}$/i.test(color)) throw Error(`Invalid color ${color}`);
    return `<i style="background:${color}"></i>`;
  }).join('');
  return `<section><h2>${name}<span class="swatches">${swatches}</span></h2>${option(first)}${option(second)}</section>`;
}

function gallery() {
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>图三配色与字体对照</title><style>
    *{box-sizing:border-box}html{background:#f4f3f0}body{margin:0;padding:25px 27px 27px;font-family:'Microsoft YaHei',Arial,sans-serif;color:#1c252a}
    header{display:flex;gap:24px;align-items:baseline;justify-content:space-between;border-bottom:2px solid #323c40;padding:0 0 13px}
    h1{font-size:33px;line-height:1.2;letter-spacing:.02em;margin:0}header p{font-size:17px;line-height:1.3;margin:0;color:#556068}
    main{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:17px;margin-top:13px}
    h2{font-size:24px;line-height:1.25;display:flex;gap:10px;align-items:center;justify-content:space-between;margin:0;padding:0 3px 10px}
    .swatches{display:flex;gap:3px}.swatches i{width:20px;height:11px;display:block;border-radius:1px}
    article{background:#fff;border:1px solid #c9cdcd;margin:0 0 12px;padding:12px 12px 5px}article:last-child{margin-bottom:0}
    .sample{display:flex;align-items:baseline;gap:12px;white-space:nowrap}.id{font:700 19px/1.3 Arial,sans-serif;letter-spacing:.04em;color:#202d32}
    .specimen{font-size:24px;line-height:1.3;font-weight:bold;color:#283239}.type{font-size:16px;line-height:1.4;color:#525f65;margin:2px 0 7px}
    .figure{border-top:1px solid #d9dcdc;padding-top:4px;display:block;color:inherit;cursor:zoom-in}.figure:focus-visible{outline:3px solid #237ba2;outline-offset:3px}img{display:block;width:100%;height:auto}
    @media(max-width:950px){main{grid-template-columns:repeat(2,minmax(0,1fr))}header{display:block}header p{margin-top:7px}}
    @media(max-width:530px){body{padding:14px 10px}h1{font-size:25px}main{gap:9px}.swatches i{width:11px}h2{font-size:17px}.sample{display:block}.specimen{font-size:15px}.id{font-size:13px;margin-right:5px}.type{font-size:11px}article{padding:7px 5px 3px}}
  </style></head><body><header><h1>图三配色与字体对照</h1><p>同列比较字体，同排比较配色。点击图稿可放大。</p></header><main>
  ${palettes.map(([letter,name]) => column(letter,name)).join('\n')}
  </main></body></html>`;
}

async function render() {
  const html = path.join(destination, 'index.html');
  fs.writeFileSync(html, gallery(), 'utf8');
  const browser = await chromium.launch({ channel:'chrome', headless:true });
  try {
    const page = await browser.newPage({ viewport:{ width:1960,height:1000 },deviceScaleFactor:1 });
    await page.goto(pathToFileURL(html).href);
    const dimensions = await page.evaluate(async () => {
      await Promise.all([...document.images].map(img => img.decode()));
      await document.fonts.ready;
      return { images:document.images.length, width:document.documentElement.scrollWidth, height:document.documentElement.scrollHeight };
    });
    if (dimensions.images !== 8 || dimensions.width !== 1960) throw Error(`Unexpected contact layout ${JSON.stringify(dimensions)}`);
    await page.screenshot({ path:path.join(destination, 'contact.png'), fullPage:true });
    console.log(JSON.stringify(dimensions));
  } finally {
    await browser.close();
  }
}

render().catch(error => { console.error(error); process.exitCode = 1; });
