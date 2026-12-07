import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {requirementCatalog, normalizeCritic} from '../src/public-contract.mjs';

const reviews = JSON.parse(readFileSync(new URL('./critic-real-reviews.json', import.meta.url), 'utf8').replace(/^\uFEFF/, ''));
const catalogForReview = task => requirementCatalog(task, {includeProse: true});

test('both real prose assignments expose stable, exact paragraph citations throughout a review', () => {
  for (const task of new Set(reviews.map(row => row.original_task))) {
    const catalog = catalogForReview(task);
    assert.ok(catalog.length >= 2);
    assert.deepEqual(catalog.map(r => r.id), catalog.map((_, i) => 'Q' + (i + 1)));
    assert.ok(catalog.every(r => task.includes(r.quote)));
    const entry = catalog.at(-1);
    const cite = {requirement_ref: entry.id};
    const answer = normalizeCritic({
      requirement_refs: [entry.id],
      new_gaps: [cite], requirement_evidence: [cite],
      checks: [{requirement_refs: [entry.id], provenance: {sources: [{kind: 'task', ...cite}]}}],
    }, catalog);
    assert.deepEqual(answer.requirements, [entry.quote]);
    assert.equal(answer.new_gaps[0].requirement_quote, entry.quote);
    assert.equal(answer.requirement_evidence[0].requirement_quote, entry.quote);
    assert.equal(answer.checks[0].provenance.sources[0].quote, entry.quote);
    assert.equal(requirementCatalog(task).length, 0);
  }
});

test('original Critic outputs preserve strict filename, syntax and reference rejection', () => {
  const counts = {filename: 0, malformed: 0, normalized: 0, previouslyUnknownQ1: 0};
  for (const review of reviews) {
    let output;
    try { output = JSON.parse(review.output); }
    catch (e) {
      assert.ok(e instanceof SyntaxError);
      counts.malformed++;
      continue;
    }
    try { normalizeCritic(output, catalogForReview(review.original_task)); }
    catch (e) {
      assert.match(e.message, /^Unknown public requirement ID BENCHMARK_INSTRUCTION\.md$/);
      counts.filename++;
      continue;
    }
    counts.normalized++;
    try { normalizeCritic(output, review.catalog); }
    catch (e) {
      assert.equal(e.message, 'Unknown public requirement ID Q1');
      counts.previouslyUnknownQ1++;
    }
  }
  assert.deepEqual(counts, {filename: 8, malformed: 2, normalized: 2, previouslyUnknownQ1: 1});
});

test('existing structured IDs and exact quotes survive CRLF and alternate task formats', () => {
  const structured = '# Requirements\r\n- Store the result.\r\n\r\n# New Interfaces\r\n- Public output';
  assert.deepEqual(catalogForReview(structured), requirementCatalog(structured));
  const prose = 'Read the input.\r\nKeep the first line.\r\n \t\r\nWrite the output.';
  const catalog = catalogForReview(prose);
  assert.equal(catalog[0].quote, 'Read the input.\r\nKeep the first line.');
  assert.equal(catalog[1].quote, 'Write the output.');
  assert.throws(() => normalizeCritic({requirement_ref: 'Q3'}, catalog), /Unknown public requirement/);
  assert.throws(() => normalizeCritic({requirement_ref: 'Q1', requirement_quote: catalog[1].quote}, catalog), /Conflicting/);
});
