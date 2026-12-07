import {joinContextSections} from '@deepseek-ai/dsh-system-prompt';

// DSH has assembled this snapshot but has not committed the step yet.
// Rewrite just our section. Already queued messages and prior turns stay intact.
export function refreshPendingEvidence(messages, claimed, text) {
  const snapshot = messages.findLast(message =>
    message.role === 'user' && message.source?.kind === 'runtime-context' &&
    message.source.form === 'snapshot' && !claimed.some(item => item.id === message.id));
  const sections = snapshot?.source.sections;
  if (!Array.isArray(sections) || snapshot.content.length !== 1 ||
      snapshot.content[0].type !== 'text' || snapshot.content[0].text !== joinContextSections(sections)) return null;
  const owned = sections.filter(section => section.name === 'kz:evidence');
  if (owned.length !== 1) return null;
  if (owned[0].text === text) return {messages, changed:false};
  const updated = sections.map(section => section === owned[0] ? {...section, text} : section);
  const replacement = {...snapshot, source:{...snapshot.source, sections:updated},
    content:[{...snapshot.content[0], text:joinContextSections(updated)}]};
  return {messages:messages.map(message => message === snapshot ? replacement : message),
    changed:true, messageId:snapshot.id};
}
