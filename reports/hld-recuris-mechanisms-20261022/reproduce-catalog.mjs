import fs from 'node:fs';
import {requirementCatalog, normalizeCritic} from './deployed-public-contract.mjs';
const fixtures=JSON.parse(fs.readFileSync(new URL('./catalog-fixtures.json',import.meta.url),'utf8').replace(/^\uFEFF/,''));
const results=fixtures.map(x=>{
  const catalog=requirementCatalog(x.task);
  let error=null;
  try{normalizeCritic({decision:'revise',new_gaps:[{requirement_ref:'Q1'}]},catalog);}catch(e){error=e.message;}
  return {group:x.group,source:x.file,line:x.line,catalog_count:catalog.length,matches_recorded_catalog:JSON.stringify(catalog)===JSON.stringify(x.catalog),normalization_error:error};
});
console.log(JSON.stringify({model_calls:0,results},null,2));
