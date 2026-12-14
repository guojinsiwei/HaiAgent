import {anchors} from '../src/demand.mjs';

export function delayedSteps(steps) {
  const output = steps.map(step => step.receipts.map(r => anchors(r.stdout+'\n'+r.stderr)));
  const inputs = steps.map(step => anchors(step.inputText));
  const before = new Set();
  return steps.map((step,i) => {
    for (const word of inputs[i]) before.add(word);
    const owners = new Map();
    output[i].forEach((words,j) => {
      for (const word of words) if (!before.has(word)) owners.set(word,owners.has(word)?null:step.receipts[j].id);
    });
    for (const word of owners.keys()) before.add(word);
    const used = new Map(step.receipts.map(r=>[r.id,new Set()]));
    for (let j=i+1; j<steps.length && j<=i+4; j++) {
      if (!steps[j-1].nextText || steps[j-1].nextText!==steps[j].inputText) break;
      for (const word of inputs[j]) {
        const owner=owners.get(word);
        if (owner && j>i+1) used.get(owner).add(word);
        owners.delete(word);
      }
      for (const words of output[j]) for (const word of words) owners.delete(word);
    }
    return used;
  });
}
