import {createHash} from 'node:crypto';

export const BASE_POLICY = Object.freeze({schema_version:1,memory:'native',information:'native'});
export function validatePolicy(input) {
  if (!input || Object.keys(input).sort().join(',') !== 'information,memory,schema_version' ||
      input.schema_version !== 1 || !['native','condition_relevance'].includes(input.memory) ||
      !['native','route_relevance'].includes(input.information)) throw Error('invalid harness policy');
  return {schema_version:1,memory:input.memory,information:input.information};
}
export function policyId(input) {
  return createHash('sha256').update(JSON.stringify(validatePolicy(input))).digest('hex');
}
export function validateHarnessConfig(value) {
  if(value == null)return null;
  if(Object.keys(value).sort().join(',') !== 'mode,policy,policy_id,schema_version' ||
     value.schema_version!==1 || !['shadow','enforce'].includes(value.mode)) throw Error('invalid harness evolution configuration');
  const policy=validatePolicy(value.policy);
  if(value.policy_id!==policyId(policy))throw Error('harness policy hash mismatch');
  return {schema_version:1,mode:value.mode,policy_id:value.policy_id,policy};
}
