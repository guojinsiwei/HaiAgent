import {verificationKey} from './verification-identity.mjs';

// Process-local receipt cache keyed by the exact reader and its witnessed input.
// Rebuilt on restart. A fresh request or a checker with unknown inputs bypasses it.
export class CriticCache {
  constructor() {this.entries=new Map();}
  get(check,task,prepared) {
    if(!this.eligible(check,task,prepared))return null;
    const value=this.entries.get(verificationKey(check.arguments));
    if(!value || value.target!==prepared.readTarget || value.scope!==task.state.scope ||
        value.file!==task.state.dependencies[value.target] || value.row.guard!==prepared.mode ||
        value.row.checker_version!==prepared.version || !task.state.evidence?.[value.row.id])return null;
    return value.row;
  }
  eligible(check,task,prepared) {
    return !!prepared?.readTarget && !!prepared.version && !!prepared.mode &&
      (check.cache_scope===undefined || check.cache_scope==='workspace') &&
      (check.fresh===undefined || check.fresh===false) &&
      /^sha256:[a-f0-9]{64}$/u.test(task.state.scope) &&
      /^file:[a-f0-9]{64}$/u.test(task.state.dependencies[prepared.readTarget]);
  }
  put(check,task,row,prepared,inputBefore) {
    if(!this.eligible(check,task,prepared) || !row?.executed || !row.complete || !row.clean ||
        row.exitCode!==0 || row.nativeToolError || row.before!==row.after ||
        row.after!==task.state.scope || inputBefore!==task.state.dependencies[prepared.readTarget])return;
    this.entries.set(verificationKey(check.arguments),{row:structuredClone(row),target:prepared.readTarget,
      scope:row.after,file:inputBefore});
    while(this.entries.size>4)this.entries.delete(this.entries.keys().next().value);
  }
}
