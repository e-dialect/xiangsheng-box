import zlib from 'node:zlib';

const WOFF_SIGNATURE = 'wOFF';
const TRUETYPE_FLAVOR = 0x00010000;
const CHECKSUM_MAGIC = 0xB1B0AFBA;

const ARG_1_AND_2_ARE_WORDS = 0x0001;
const WE_HAVE_A_SCALE = 0x0008;
const MORE_COMPONENTS = 0x0020;
const WE_HAVE_AN_X_AND_Y_SCALE = 0x0040;
const WE_HAVE_A_TWO_BY_TWO = 0x0080;

function pad4(buffer) {
  const remainder = buffer.length % 4;
  return remainder === 0 ? buffer : Buffer.concat([buffer, Buffer.alloc(4 - remainder)]);
}

export function sfntChecksum(buffer) {
  const padded = pad4(buffer);
  let sum = 0;
  for (let offset = 0; offset < padded.length; offset += 4) {
    sum = (sum + padded.readUInt32BE(offset)) % 0x100000000;
  }
  return sum;
}

export function parseWoffTables(woffBuffer) {
  if (!Buffer.isBuffer(woffBuffer) || woffBuffer.length < 44) {
    throw new Error('Invalid WOFF1 buffer');
  }
  if (woffBuffer.toString('ascii', 0, 4) !== WOFF_SIGNATURE) {
    throw new Error('Unsupported font container: expected WOFF1');
  }
  const numTables = woffBuffer.readUInt16BE(12);
  const tables = Object.create(null);
  for (let i = 0; i < numTables; i += 1) {
    const dirOffset = 44 + i * 20;
    const tag = woffBuffer.toString('ascii', dirOffset, dirOffset + 4);
    const offset = woffBuffer.readUInt32BE(dirOffset + 4);
    const compLength = woffBuffer.readUInt32BE(dirOffset + 8);
    const origLength = woffBuffer.readUInt32BE(dirOffset + 12);
    const rawSlice = woffBuffer.subarray(offset, offset + compLength);
    tables[tag] = compLength === origLength
      ? Buffer.from(rawSlice)
      : zlib.inflateSync(rawSlice);
  }
  return {
    majorVersion: woffBuffer.readUInt16BE(20),
    minorVersion: woffBuffer.readUInt16BE(22),
    tables,
  };
}

function parseCmapCodepoints(cmap) {
  const numSubtables = cmap.readUInt16BE(2);
  let format12Offset = -1;
  let format4Offset = -1;
  for (let i = 0; i < numSubtables; i += 1) {
    const subOffset = cmap.readUInt32BE(8 + i * 8);
    const format = cmap.readUInt16BE(subOffset);
    if (format === 12 && format12Offset < 0) format12Offset = subOffset;
    if (format === 4 && format4Offset < 0) format4Offset = subOffset;
  }

  const map = new Map();
  if (format12Offset >= 0) {
    const numGroups = cmap.readUInt32BE(format12Offset + 12);
    for (let g = 0; g < numGroups; g += 1) {
      const groupOffset = format12Offset + 16 + g * 12;
      const startChar = cmap.readUInt32BE(groupOffset);
      const endChar = cmap.readUInt32BE(groupOffset + 4);
      const startGlyph = cmap.readUInt32BE(groupOffset + 8);
      for (let cp = startChar; cp <= endChar; cp += 1) {
        map.set(cp, startGlyph + (cp - startChar));
      }
    }
    return map;
  }

  if (format4Offset >= 0) {
    const segCount = cmap.readUInt16BE(format4Offset + 6) / 2;
    const endOffset = format4Offset + 14;
    const startOffset = endOffset + segCount * 2 + 2;
    const deltaOffset = startOffset + segCount * 2;
    const rangeOffset = deltaOffset + segCount * 2;
    for (let s = 0; s < segCount; s += 1) {
      const endCode = cmap.readUInt16BE(endOffset + s * 2);
      const startCode = cmap.readUInt16BE(startOffset + s * 2);
      if (startCode === 0xFFFF && endCode === 0xFFFF) break;
      const idDelta = cmap.readInt16BE(deltaOffset + s * 2);
      const idRangeOff = cmap.readUInt16BE(rangeOffset + s * 2);
      for (let cp = startCode; cp <= endCode; cp += 1) {
        let gid = 0;
        if (idRangeOff === 0) {
          gid = (cp + idDelta) % 0x10000;
          if (gid < 0) gid += 0x10000;
        } else {
          const glyphAddr = rangeOffset + s * 2 + idRangeOff + (cp - startCode) * 2;
          const rawGid = cmap.readUInt16BE(glyphAddr);
          if (rawGid !== 0) {
            gid = (rawGid + idDelta) % 0x10000;
            if (gid < 0) gid += 0x10000;
          }
        }
        if (gid > 0) map.set(cp, gid);
      }
    }
  }
  return map;
}

function readGlyphSlice(glyf, loca, indexToLocFormat, gid) {
  const start = indexToLocFormat === 1
    ? loca.readUInt32BE(gid * 4)
    : loca.readUInt16BE(gid * 2) * 2;
  const end = indexToLocFormat === 1
    ? loca.readUInt32BE((gid + 1) * 4)
    : loca.readUInt16BE((gid + 1) * 2) * 2;
  return glyf.subarray(start, end);
}

function hasFlag(flags, mask) {
  return Math.floor(flags / mask) % 2 === 1;
}

function walkCompositeGlyph(glyphBuffer, onComponent) {
  if (glyphBuffer.length < 10 || glyphBuffer.readInt16BE(0) >= 0) return;
  let offset = 10;
  let hasMore = true;
  while (hasMore && offset + 4 <= glyphBuffer.length) {
    const flags = glyphBuffer.readUInt16BE(offset);
    const componentGid = glyphBuffer.readUInt16BE(offset + 2);
    onComponent(offset + 2, componentGid);
    offset += 4;
    offset += hasFlag(flags, ARG_1_AND_2_ARE_WORDS) ? 4 : 2;
    if (hasFlag(flags, WE_HAVE_A_SCALE)) offset += 2;
    else if (hasFlag(flags, WE_HAVE_AN_X_AND_Y_SCALE)) offset += 4;
    else if (hasFlag(flags, WE_HAVE_A_TWO_BY_TWO)) offset += 8;
    hasMore = hasFlag(flags, MORE_COMPONENTS);
  }
}

function buildFormat4Cmap(cpPairs) {
  const segments = [];
  for (let i = 0; i < cpPairs.length; i += 1) {
    const [cp, gid] = cpPairs[i];
    const prev = segments[segments.length - 1];
    if (prev && cp === prev.end + 1 && gid === prev.endGid + 1) {
      prev.end = cp;
      prev.endGid = gid;
    } else {
      segments.push({
        start: cp,
        end: cp,
        startGid: gid,
        endGid: gid,
        sentinel: false,
      });
    }
  }
  segments.push({
    start: 0xFFFF,
    end: 0xFFFF,
    startGid: 0,
    endGid: 0,
    sentinel: true,
  });

  const segCount = segments.length;
  const entrySelector = Math.floor(Math.log2(segCount));
  const searchRange = 2 * (2 ** entrySelector);
  const rangeShift = segCount * 2 - searchRange;
  const subtableLength = 16 + segCount * 8;
  const cmap = Buffer.alloc(20 + subtableLength);

  cmap.writeUInt16BE(0, 0);
  cmap.writeUInt16BE(2, 2);
  cmap.writeUInt16BE(0, 4);
  cmap.writeUInt16BE(3, 6);
  cmap.writeUInt32BE(20, 8);
  cmap.writeUInt16BE(3, 12);
  cmap.writeUInt16BE(1, 14);
  cmap.writeUInt32BE(20, 16);

  cmap.writeUInt16BE(4, 20);
  cmap.writeUInt16BE(subtableLength, 22);
  cmap.writeUInt16BE(0, 24);
  cmap.writeUInt16BE(segCount * 2, 26);
  cmap.writeUInt16BE(searchRange, 28);
  cmap.writeUInt16BE(entrySelector, 30);
  cmap.writeUInt16BE(rangeShift, 32);

  for (let i = 0; i < segCount; i += 1) {
    const seg = segments[i];
    cmap.writeUInt16BE(seg.end, 34 + i * 2);
    cmap.writeUInt16BE(seg.start, 36 + segCount * 2 + i * 2);
    let delta = 1;
    if (!seg.sentinel) {
      delta = (seg.startGid - seg.start) % 0x10000;
      if (delta < 0) delta += 0x10000;
    }
    cmap.writeUInt16BE(delta, 36 + segCount * 4 + i * 2);
    cmap.writeUInt16BE(0, 36 + segCount * 6 + i * 2);
  }
  return cmap;
}

export function subsetWoffFont(woffBuffer, codepoints) {
  const { majorVersion, minorVersion, tables: orig } = parseWoffTables(woffBuffer);
  const cpToOldGid = parseCmapCodepoints(orig.cmap);
  const indexToLocFormat = orig.head.readInt16BE(50);

  const uniqueBmpCps = [...new Set(
    [...codepoints].filter((cp) => Number.isInteger(cp) && cp > 0 && cp < 0xFFFF),
  )].sort((a, b) => a - b);

  const oldToNew = new Map([[0, 0]]);
  const oldGids = [0];
  const cpPairs = [];

  for (let i = 0; i < uniqueBmpCps.length; i += 1) {
    const cp = uniqueBmpCps[i];
    const oldGid = cpToOldGid.get(cp);
    if (oldGid) {
      let newGid = oldToNew.get(oldGid);
      if (newGid === undefined) {
        newGid = oldGids.length;
        oldToNew.set(oldGid, newGid);
        oldGids.push(oldGid);
      }
      cpPairs.push([cp, newGid]);
    }
  }

  for (let cursor = 0; cursor < oldGids.length; cursor += 1) {
    const slice = readGlyphSlice(orig.glyf, orig.loca, indexToLocFormat, oldGids[cursor]);
    walkCompositeGlyph(slice, (_pos, componentGid) => {
      if (!oldToNew.has(componentGid)) {
        oldToNew.set(componentGid, oldGids.length);
        oldGids.push(componentGid);
      }
    });
  }

  const glyfSlices = [];
  const locaOffsets = [0];
  let runningGlyfOffset = 0;
  for (let i = 0; i < oldGids.length; i += 1) {
    const copy = Buffer.from(readGlyphSlice(orig.glyf, orig.loca, indexToLocFormat, oldGids[i]));
    walkCompositeGlyph(copy, (pos, componentGid) => {
      copy.writeUInt16BE(oldToNew.get(componentGid) || 0, pos);
    });
    const padded = pad4(copy);
    glyfSlices.push(padded);
    runningGlyfOffset += padded.length;
    locaOffsets.push(runningGlyfOffset);
  }
  const newGlyf = Buffer.concat(glyfSlices);
  const newLoca = Buffer.alloc(locaOffsets.length * 4);
  for (let i = 0; i < locaOffsets.length; i += 1) {
    newLoca.writeUInt32BE(locaOffsets[i], i * 4);
  }

  const origNumHMetrics = orig.hhea.readUInt16BE(34);
  const newHmtx = Buffer.alloc(oldGids.length * 4);
  let maxAdvance = 0;
  for (let i = 0; i < oldGids.length; i += 1) {
    const oldGid = oldGids[i];
    const advance = orig.hmtx.readUInt16BE(Math.min(oldGid, origNumHMetrics - 1) * 4);
    const lsb = oldGid < origNumHMetrics
      ? orig.hmtx.readInt16BE(oldGid * 4 + 2)
      : orig.hmtx.readInt16BE(origNumHMetrics * 4 + (oldGid - origNumHMetrics) * 2);
    if (advance > maxAdvance) maxAdvance = advance;
    newHmtx.writeUInt16BE(advance, i * 4);
    newHmtx.writeInt16BE(lsb, i * 4 + 2);
  }

  const newHhea = Buffer.from(orig.hhea);
  newHhea.writeUInt16BE(maxAdvance, 10);
  newHhea.writeUInt16BE(oldGids.length, 34);

  const newMaxp = Buffer.from(orig.maxp);
  newMaxp.writeUInt16BE(oldGids.length, 4);

  const newCmap = buildFormat4Cmap(cpPairs);

  const newOs2 = Buffer.from(orig['OS/2']);
  if (cpPairs.length > 0) {
    newOs2.writeUInt16BE(cpPairs[0][0], 64);
    newOs2.writeUInt16BE(cpPairs[cpPairs.length - 1][0], 66);
  } else {
    newOs2.writeUInt16BE(0xFFFF, 64);
    newOs2.writeUInt16BE(0xFFFF, 66);
  }

  const newPost = Buffer.from(orig.post.subarray(0, 32));
  newPost.writeUInt32BE(0x00030000, 0);

  const newName = Buffer.from(orig.name);

  const newHead = Buffer.from(orig.head);
  newHead.writeUInt32BE(0, 8);
  newHead.writeInt16BE(1, 50);

  const tableMap = {
    'OS/2': newOs2,
    cmap: newCmap,
    glyf: newGlyf,
    head: newHead,
    hhea: newHhea,
    hmtx: newHmtx,
    loca: newLoca,
    maxp: newMaxp,
    name: newName,
    post: newPost,
  };
  const tags = Object.keys(tableMap).sort();
  const checksums = Object.create(null);
  for (let i = 0; i < tags.length; i += 1) {
    checksums[tags[i]] = sfntChecksum(tableMap[tags[i]]);
  }

  const numTables = tags.length;
  const entrySelector = Math.floor(Math.log2(numTables));
  const searchRange = 16 * (2 ** entrySelector);
  const rangeShift = numTables * 16 - searchRange;
  const sfntDir = Buffer.alloc(12 + numTables * 16);
  sfntDir.writeUInt32BE(TRUETYPE_FLAVOR, 0);
  sfntDir.writeUInt16BE(numTables, 4);
  sfntDir.writeUInt16BE(searchRange, 6);
  sfntDir.writeUInt16BE(entrySelector, 8);
  sfntDir.writeUInt16BE(rangeShift, 10);

  let totalSfntSize = 12 + numTables * 16;
  for (let i = 0; i < numTables; i += 1) {
    const tag = tags[i];
    const recOffset = 12 + i * 16;
    const origLength = tableMap[tag].length;
    sfntDir.write(tag, recOffset, 4, 'ascii');
    sfntDir.writeUInt32BE(checksums[tag], recOffset + 4);
    sfntDir.writeUInt32BE(totalSfntSize, recOffset + 8);
    sfntDir.writeUInt32BE(origLength, recOffset + 12);
    totalSfntSize += pad4(tableMap[tag]).length;
  }

  let totalChecksum = sfntChecksum(sfntDir);
  for (let i = 0; i < numTables; i += 1) {
    totalChecksum = (totalChecksum + checksums[tags[i]]) % 0x100000000;
  }
  let adjustment = (CHECKSUM_MAGIC - totalChecksum) % 0x100000000;
  if (adjustment < 0) adjustment += 0x100000000;
  newHead.writeUInt32BE(adjustment, 8);

  const headerSize = 44 + numTables * 20;
  const woffHeader = Buffer.alloc(headerSize);
  const chunks = [woffHeader];
  let currentOffset = headerSize;

  for (let i = 0; i < numTables; i += 1) {
    const tag = tags[i];
    const raw = tableMap[tag];
    const compressed = zlib.deflateSync(raw, { level: 9 });
    const stored = compressed.length < raw.length ? compressed : raw;
    const padded = pad4(stored);
    const dirOffset = 44 + i * 20;
    woffHeader.write(tag, dirOffset, 4, 'ascii');
    woffHeader.writeUInt32BE(currentOffset, dirOffset + 4);
    woffHeader.writeUInt32BE(stored.length, dirOffset + 8);
    woffHeader.writeUInt32BE(raw.length, dirOffset + 12);
    woffHeader.writeUInt32BE(checksums[tag], dirOffset + 16);
    chunks.push(padded);
    currentOffset += padded.length;
  }

  woffHeader.write(WOFF_SIGNATURE, 0, 4, 'ascii');
  woffHeader.writeUInt32BE(TRUETYPE_FLAVOR, 4);
  woffHeader.writeUInt32BE(currentOffset, 8);
  woffHeader.writeUInt16BE(numTables, 12);
  woffHeader.writeUInt16BE(0, 14);
  woffHeader.writeUInt32BE(totalSfntSize, 16);
  woffHeader.writeUInt16BE(majorVersion, 20);
  woffHeader.writeUInt16BE(minorVersion, 22);

  return Buffer.concat(chunks);
}
