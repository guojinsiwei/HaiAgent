import fs from 'node:fs/promises';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

// Antivirus/indexers can briefly hold the destination open on Windows. Retry only
// the atomic replace, never replay a role or its state mutation after a save error.
export async function persistSnapshot(directory, state) {
  const temp=path.join(directory,'controller.tmp'),target=path.join(directory,'controller.json');
  await fs.writeFile(temp,JSON.stringify(state,null,2));
  for(let attempt=0;;attempt++) {
    try {await fs.rename(temp,target);return;}
    catch(error) {
      if(attempt>=8||!['EPERM','EACCES','EBUSY'].includes(error.code))throw error;
      await delay(Math.min(1000,25*2**attempt));
    }
  }
}
