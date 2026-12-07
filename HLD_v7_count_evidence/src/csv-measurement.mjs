import path from 'node:path';
import {readVersionedArtifact} from './artifacts.mjs';

const maxBytes = 512 * 1024;
const maxRecords = 10000;
const maxColumns = 64;
const restricted = /(?:^|[_. -])(?:hidden|private|secrets?|credentials?|verifier|grader|grading|oracle|solutions?|tests?|api[ _-]?key|access[ _-]?token|id_(?:rsa|ed25519|ecdsa|dsa))(?:[_. -]|$)/iu;
const device = /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/iu;

function publicCsv(root, name) {
  return typeof root === 'string' && path.isAbsolute(root) && root === path.resolve(root)
    && root !== path.parse(root).root && typeof name === 'string' && /\.csv$/iu.test(name)
    && name.split('/').every(part => /^[\p{L}\p{N}_][\p{L}\p{N}_. -]*$/u.test(part)
      && !/[. ]$/u.test(part) && !restricted.test(part) && !device.test(part));
}

export function boundedDistinctRecordValues(values, rows, distinctCount, columns) {
  if (!Number.isInteger(rows) || rows < 0 || rows > 8 ||
      !Number.isInteger(distinctCount) || distinctCount < 0 || distinctCount > rows ||
      (rows > 0 && distinctCount === 0) || !Array.isArray(values) || values.length !== distinctCount ||
      !Array.isArray(columns) || columns.length < 1 || columns.length > 4) return undefined;
  const printable = cell => typeof cell === 'string' && cell.length <= 40 && !/[\p{C}\p{Zl}\p{Zp}]/u.test(cell);
  if (![...columns].every(cell=>printable(cell) && cell.trim()) || new Set(columns).size !== columns.length) return undefined;
  const result = [], distinct = new Set();
  for (const row of values) {
    if (!Array.isArray(row) || row.length !== columns.length) return undefined;
    const cells = [...row];
    if (!cells.every(printable)) return undefined;
    const key = JSON.stringify(cells);
    if (distinct.has(key)) return undefined;
    distinct.add(key);
    result.push(cells);
  }
  return JSON.stringify(result).length <= 480 ? result : undefined;
}

// Headered UTF-8 comma-separated records. Quoting, embedded newlines and
// doubled quotes are decoded; cell whitespace and numeric spelling are kept.
function counts(bytes) {
  const text = new TextDecoder('utf-8', {fatal:true}).decode(bytes);
  if (!text || /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F]/u.test(text)) return null;
  const field = /(?:"((?:[^"]|"")*)"|([^",\r\n]*))(,|\r\n|\n|$)/guy;
  const distinct = new Set();
  let columns, rows = 0, cells = [];
  while (true) {
    const token = field.exec(text);
    if (!token || cells.length >= maxColumns) return null;
    const [,quoted, plain, delimiter] = token;
    cells.push(quoted === undefined ? plain : quoted.replaceAll('""','"'));
    if (delimiter === ',') continue;
    if (!delimiter && field.lastIndex !== text.length) return null;
    // Blank physical lines have dialect-specific skip behavior.
    if (cells.length === 1 && plain !== undefined && !plain.trim()) return null;
    if (!columns) {
      if (cells.some(name => !name.trim() || name.length > 128) || new Set(cells).size !== cells.length) return null;
      columns = cells;
    } else {
      if (cells.length !== columns.length || ++rows > maxRecords) return null;
      distinct.add(JSON.stringify(cells));
    }
    if (field.lastIndex === text.length) break;
    cells = [];
  }
  const result = {rows, distinct_records:distinct.size, columns};
  if (rows <= 8 && columns.length <= 4) {
    const serialized = '['+[...distinct].join(',')+']';
    if (serialized.length <= 480) {
      const values = boundedDistinctRecordValues(JSON.parse(serialized),rows,distinct.size,columns);
      if (values) result.distinct_record_values = values;
    }
  }
  return result;
}

export async function measureCsvRecords(root, target, expectedFingerprint) {
  if (!publicCsv(root,target)) return null;
  const bytes=await readVersionedArtifact(root,target,expectedFingerprint,maxBytes);
  if (!bytes) return null;
  try {
    const result = counts(bytes);
    return result && {kind:'csv_record_counts', source:target, fingerprint:expectedFingerprint, ...result,
      semantics:'Distinct complete records across all columns, comparing decoded cell text exactly; the header is excluded.'+
        (result.distinct_record_values ? ' The listed values are complete observed data in column order, with each distinct record shown once.' : '')};
  } catch {
    return null;
  }
}
