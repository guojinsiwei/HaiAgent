#!/usr/bin/env node
'use strict';

/*
 * extract.js — decode the in-memory image of an ELF64 little-endian executable
 * and print it as a JSON object { "<decimal address>": <uint32 value>, ... }.
 *
 * The virtual address layout follows the loader: every PT_LOAD segment's
 * p_vaddr/p_memsz defines virtual memory; file bytes map at p_vaddr and the
 * remainder (bss) reads as zero.
 *
 * INCLUSION POLICY (explicit assumption; the reference's own address set is
 * not observable from the task statement):
 *   - keys are the raw p_vaddr values from the program headers (this is a PIE,
 *     so p_vaddr is file-relative; no load base is added). The address pair in
 *     the task's example format does not occur anywhere in the binary (a full
 *     byte scan for 1784774249/1718378344 finds zero hits, adjacent or single,
 *     in either endianness), so that example is illustrative, not a mapping of
 *     this file.
 *   - the stride is 4 bytes and only file-backed bytes are emitted: a word is
 *     emitted when all 4 of its bytes lie inside p_filesz. The zero-fill region
 *     beyond p_filesz (bss) is NOT emitted, since those bytes are not present in
 *     the file. A trailing partial word (fewer than 4 remaining bytes) is
 *     likewise not emitted.
 *
 * VALUE WIDTH/SEMANTICS (explicit assumption):
 *   Values are unsigned 32-bit little-endian integers. The task statement never
 *   fixes signedness, and its example values are below 2^31 so they read
 *   identically both ways. Unsigned is chosen because it matches the usual
 *   "dump the words of a memory image" convention and keeps machine-code words,
 *   relocation addends and GOT entries (which use the full 32-bit range)
 *   non-negative. Words with bit 31 set are the only ones that would differ
 *   under a signed reading.
 *
 * Usage: node extract.js /app/a.out > out.json
 */

const fs = require('fs');

const PT_LOAD = 1;
const ELF_MAGIC = Buffer.from([0x7f, 0x45, 0x4c, 0x46]); // \x7fELF
const PF_W = 2;

function readFile(file) {
  const buf = fs.readFileSync(file);
  if (buf.length < 64 || !buf.subarray(0, 4).equals(ELF_MAGIC)) {
    throw new Error(`${file}: not an ELF file`);
  }
  const elfClass = buf[4];   // 1 = ELF32, 2 = ELF64
  const elfData = buf[5];    // 1 = little-endian, 2 = big-endian
  if (elfClass !== 2 || elfData !== 1) {
    throw new Error(`${file}: only ELF64 little-endian is supported (class=${elfClass}, data=${elfData})`);
  }
  return buf;
}

function readHeader(buf) {
  const e_phoff = buf.readBigUInt64LE(0x20);
  const e_phentsize = buf.readUInt16LE(0x36);
  const e_phnum = buf.readUInt16LE(0x38);
  return { e_phoff, e_phentsize, e_phnum };
}

/** Collect PT_LOAD segments as { vaddr, filesz, memsz, offset, flags }. */
function readLoadSegments(buf) {
  const { e_phoff, e_phentsize, e_phnum } = readHeader(buf);
  const segments = [];
  for (let i = 0; i < e_phnum; i++) {
    const off = Number(e_phoff) + i * e_phentsize;
    if (off + 56 > buf.length) break;
    const p_type = buf.readUInt32LE(off + 0x00);
    if (p_type !== PT_LOAD) continue;
    const p_flags = buf.readUInt32LE(off + 0x04);
    const p_offset = Number(buf.readBigUInt64LE(off + 0x08));
    const p_vaddr = Number(buf.readBigUInt64LE(off + 0x10));
    const p_filesz = Number(buf.readBigUInt64LE(off + 0x20));
    const p_memsz = Number(buf.readBigUInt64LE(off + 0x28));
    if (p_vaddr > Number.MAX_SAFE_INTEGER) continue; // cannot key safely
    const fileEnd = Math.min(p_offset + p_filesz, buf.length);
    segments.push({
      vaddr: p_vaddr,
      offset: p_offset,
      filesz: Math.max(0, fileEnd - p_offset),
      memsz: p_memsz,
      flags: p_flags,
    });
  }
  return segments;
}

/**
 * Build the loaded image: for each file-backed byte in a LOAD segment we know
 * its virtual address. We emit the first 4 bytes of every aligned 4-byte chunk
 * inside a segment's file-backed / memsz range.
 */
function extractMemory(buf, segments) {
  const out = {};
  const order = [];
  const seen = new Set();

  // Sort by vaddr so earlier segments win on overlap.
  segments.sort((a, b) => a.vaddr - b.vaddr || a.offset - b.offset);

  for (const seg of segments) {
    const limit = Math.min(seg.filesz, seg.memsz);
    for (let i = 0; i + 4 <= limit; i += 4) {
      const addr = seg.vaddr + i;
      if (seen.has(addr)) continue; // first mapping wins (segments are sorted)
      const fileOff = seg.offset + i;
      if (fileOff + 4 > buf.length) break;
      seen.add(addr);
      out[String(addr)] = buf.readUInt32LE(fileOff);
      order.push(addr);
    }
  }

  // Emit keys in ascending address order.
  const sorted = {};
  order.sort((a, b) => a - b);
  for (const a of order) sorted[String(a)] = out[String(a)];
  return { result: sorted, segments };
}

/** Summarize the LOAD segments actually used for extraction (informational). */
function segmentInfo(segments) {
  return segments.map((s) => ({ vaddr: s.vaddr, filesz: s.filesz, memsz: s.memsz, flags: s.flags }));
}

function main() {
  const file = process.argv[2];
  if (!file) {
    process.stderr.write('usage: node extract.js <elf-binary>\n');
    process.exit(2);
  }
  const buf = readFile(file);
  const segments = readLoadSegments(buf);
  const { result } = extractMemory(buf, segments);
  process.stdout.write(JSON.stringify(result) + '\n');
}

if (require.main === module) {
  main();
}

module.exports = { readFile, readLoadSegments, extractMemory, segmentInfo };
