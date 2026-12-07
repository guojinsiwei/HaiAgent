// Test-only resolution of the two missing DSH packages from an existing frozen
// workspace install. Keep every shared DSH/Cordis singleton in HLD's own tree.
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const primary=createRequire(new URL('../package.json',import.meta.url));
const fallback=createRequire(new URL('../../projects/kz-dsh/package.json',import.meta.url));
const missing=new Set(['@deepseek-ai/dsh-jobs-local','@deepseek-ai/dsh-llm-deepseek']);
export async function resolve(specifier,context,nextResolve){
 if(specifier.startsWith('@deepseek-ai/')){
  try{return{url:pathToFileURL(primary.resolve(specifier)).href,shortCircuit:true};}
  catch(e){if(e.code!=='MODULE_NOT_FOUND'&&e.code!=='ERR_PACKAGE_PATH_NOT_EXPORTED')throw e;}
  if(missing.has(specifier))return{url:pathToFileURL(fallback.resolve(specifier)).href,shortCircuit:true};
 }
 return nextResolve(specifier,context);
}
