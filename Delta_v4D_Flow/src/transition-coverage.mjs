import {reviewInstructionLines} from './public-contract.mjs';

const interrupt=/\b(?:cancel(?:l?(?:ing|ed|ation))?|interrupt(?:ed|ion)?|SIGINT|Ctrl-C)\b/i;
const cleanup=/\b(?:clean[ -]?up|finali[sz](?:e|er|ation)|tear[ -]?down)\b/i;
const waived=/\b(?:skip|disable|omit|without|no|do not|must not|should not|need not|don't)\s+(?:(?:run|perform|execute|finish|complete|await|the)\s+)*(?:clean[ -]?up|tear[ -]?down|finali[sz]\w*)\b/i;
const optional=/\b(?:clean[ -]?up|tear[ -]?down|finali[sz]\w*)\s+(?:is\s+)?(?:not required|optional|unnecessary|need not|must not|should not)\b/i;

// A recommendation for the existing review. A successful entry marker alone
// cannot establish that cancellation let asynchronous cleanup finish.
export function transitionCoverage(publicTask) {
  const prose=reviewInstructionLines(publicTask).filter(line=>!line.includes('\n')).join(' ');
  if(!/\b(?:async(?:hronous(?:ly)?)?|awaitables?|coroutines?)\b/i.test(prose))return null;
  const clauses=prose.split(/(?<=[.!?])\s+/u);
  const requirement=clauses.find(clause=>interrupt.test(clause) && cleanup.test(clause) &&
    !waived.test(clause) && !optional.test(clause));
  if(!requirement)return null;
  const bounded=/\b(?:max(?:imum)?[_ -]concurren\w*|bounded concurrency|concurrency (?:limit|cap))\b/i.test(prose);
  return {
    public_requirement:requirement.trim(),
    probe:'Through the public consumer API, trigger the specified interruption while work is active. '+
      (bounded?'Keep additional work waiting at the public concurrency limit. ':'')+
      'Let an active job suspend during its cleanup and record a visible effect only after it resumes.',
    observation:'Compare the identities of started jobs with those that completed cleanup before the caller returns or propagates the interruption. '+
      'A synchronous marker on handler entry covers only entry. Reuse a current observation if it already exercises this boundary.'
  };
}
