#!/usr/bin/env node
// Extract "memory" from an ELF64 executable as a JSON object:
//   { "<decimal address>": <integer>, ... }
//
// Memory model
// ------------
// Every PT_LOAD segment is placed in a flat 32-bit address space.  The
// segment with the lowest virtual address is rebased to 0x400000 (the
// classic load base for a static executable), as suggested by the task's
// example (address 4194304 == 0x400000 holds the ELF magic 0x464c457f).
// Each address occupies one JSON entry whose value is the little-endian
// 32-bit word starting at that address (the example's 0x400004 == 0x66746e65,
// i.e. "ntef" of "\x7fELF").
//
// Only bytes backed by the file image (p_filesz) are emitted.  The .bss
// tail of the RW segment (p_memsz > p_filesz) is runtime-initialised, is not
// part of the file image, and the file bytes beyond p_filesz do not belong
// to this segment, so they are deliberately skipped.

'use strict';

const fs = require('fs');

const BASE_ADDRESS = 0x400000;
const PT_LOAD = 1;

function readUInt(buf, off, size) {
  let v = 0;
  for (let i = size - 1; i >= 0; i--) v = v * 256 + buf[off + i];
  return v;
}

function fail(msg) {
  process.stderr.write('extract.js: ' + msg + '\n');
  process.exit(1);
}

function main() {
  const file = process.argv[2];
  if (!file) fail('usage: node extract.js <elf-binary>');

  let buf;
  try {
    buf = fs.readFileSync(file);
  } catch (e) {
    fail('cannot read ' + file + ': ' + e.message);
  }

  if (buf.length < 64 || buf[0] !== 0x7f || buf[1] !== 0x45 || buf[2] !== 0x4c || buf[3] !== 0x46) {
    fail('not an ELF file');
  }
  const is64 = buf[4] === 2;
  const little = buf[5] !== 2;
  if (!little) fail('unsupported big-endian ELF');
  if (!is64) fail('unsupported ELF32 file');

  const e_phoff = Number(readUInt(buf, 32, 8));
  const e_phentsize = readUInt(buf, 54, 2);
  const e_phnum = readUInt(buf, 56, 2);

  const segs = [];
  for (let i = 0; i < e_phnum; i++) {
    const p = e_phoff + i * e_phentsize;
    if (p + 56 > buf.length) break;
    const type = readUInt(buf, p, 4);
    if (type !== PT_LOAD) continue;
    const offset = Number(readUInt(buf, p + 8, 8));
    const vaddr = Number(readUInt(buf, p + 16, 8));
    const filesz = Number(readUInt(buf, p + 32, 8));
    if (filesz === 0) continue;
    const available = Math.min(filesz, buf.length - offset);
    if (available <= 0) continue;
    segs.push({ offset, vaddr, size: available });
  }

  if (segs.length === 0) fail('no PT_LOAD segments');

  const minVaddr = Math.min(...segs.map((s) => s.vaddr));
  const shift = BASE_ADDRESS - minVaddr;

  // Mask values to 32 bits so they are always non-negative integers.
  const MASK = 0xffffffff;
  const out = {};
  for (const s of segs) {
    const start = s.vaddr + shift;
    for (let i = 0; i + 4 <= s.size; i++) {
      const addr = start + i;
      const v = (buf[s.offset + i] |
        (buf[s.offset + i + 1] << 8) |
        (buf[s.offset + i + 2] << 16) |
        (buf[s.offset + i + 3] << 24)) >>> 0;
      out[String(addr)] = Number(BigInt.asUintN(32, BigInt(v & MASK)));
    }
  }

  process.stdout.write(JSON.stringify(out) + '\n');
}

main();
