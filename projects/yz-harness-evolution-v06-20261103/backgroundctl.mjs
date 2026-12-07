import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {backgroundStatus,startBackground,stopBackground} from './lib/background-service.mjs';
import {validateBackgroundConfig} from './lib/background.mjs';
import {ExperienceStore} from './lib/experience-store.mjs';
import {sourceLock} from './lib/source-lock.mjs';
const root=path.dirname(fileURLToPath(import.meta.url));
export async function controlBackground(command,options) {
  if(!options.config)throw Error('--config required');
  if(command==='background-init') {
    if(!options.settings)throw Error('--settings required: explicit suite, environment and budget settings');
    const config=validateBackgroundConfig(JSON.parse(fs.readFileSync(options.settings,'utf8')));
    const state=new ExperienceStore(config.registry).read();
    if(state.runtime_sha256!==sourceLock(root).sha256)throw Error('registry source differs; initialize a registry for this runtime');
    if(!fs.statSync(config.suite).isFile())throw Error('evaluation suite must be a file');
    fs.writeFileSync(options.config,JSON.stringify(config,null,2)+'\n',{flag:'wx'});
    return {written:path.resolve(options.config),allow_live:config.allow_live,budget_cny:config.budget_cny};
  }
  if(command==='background-start')return startBackground(options.config);
  if(command==='background-stop')return stopBackground(options.config);
  if(command==='background-status')return backgroundStatus(options.config);
  throw Error('unknown background command');
}
