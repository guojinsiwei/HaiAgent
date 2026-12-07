import { createHash } from 'node:crypto';

export const stable = value => {
  if (Array.isArray(value)) return value.map(stable);
  if (value && typeof value === 'object') return Object.fromEntries(
    Object.keys(value).sort().map(key => [key, stable(value[key])])
  );
  return value;
};

export const stableJson = value => JSON.stringify(stable(value));
export const digest = value => createHash('sha256').update(
  typeof value === 'string' ? value : stableJson(value)
).digest('hex');

export function deepFreeze(value) {
  if (!value || typeof value !== 'object' || Object.isFrozen(value)) return value;
  for (const child of Object.values(value)) deepFreeze(child);
  return Object.freeze(value);
}

export function exactObject(value, keys, label = 'object') {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new TypeError(`${label} must be an object`);
  const actual = Object.keys(value).sort();
  const expected = [...keys].sort();
  if (stableJson(actual) !== stableJson(expected)) throw new TypeError(`${label} fields must be ${expected.join(', ')}`);
  return value;
}

export function integer(value, { min = 0, max = Number.MAX_SAFE_INTEGER, label = 'value' } = {}) {
  if (!Number.isSafeInteger(value) || value < min || value > max) throw new TypeError(`${label} must be an integer in ${min}..${max}`);
  return value;
}

export function nonempty(value, label = 'value', max = 20000) {
  if (typeof value !== 'string' || !value.trim() || value.length > max) throw new TypeError(`${label} must be nonempty text`);
  return value.trim();
}

export function parseJsonObject(text, label = 'reply') {
  if (typeof text !== 'string') throw new TypeError(`${label} must be text`);
  const trimmed = text.trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '');
  const value = JSON.parse(trimmed);
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new TypeError(`${label} must contain one JSON object`);
  return value;
}

export function boundedList(values, limit) {
  const result = [];
  const seen = new Set();
  for (const value of values) {
    const key = typeof value === 'string' ? value : stableJson(value);
    if (!seen.has(key)) result.push(value);
    seen.add(key);
    if (result.length >= limit) break;
  }
  return result;
}
