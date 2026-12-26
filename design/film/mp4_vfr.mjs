// Patch an MP4 (single video track) to replace its stts box with exact per-frame tick durations,
// and update mdhd, tkhd, mvhd, and elst durations accordingly.
export function patchMp4VfrDurations(buf, ticksPerFrame, timescale = 60) {
  const totalTicks = ticksPerFrame.reduce((a, b) => a + b, 0);
  // Compress consecutive equal ticks into stts entries
  const sttsEntries = [];
  for (const t of ticksPerFrame) {
    if (sttsEntries.length && sttsEntries[sttsEntries.length - 1][1] === t) {
      sttsEntries[sttsEntries.length - 1][0]++;
    } else {
      sttsEntries.push([1, t]);
    }
  }
  // Build new stts box payload: version(1)+flags(3)+entry_count(4)+entries(8*N)
  const newSttsPayload = Buffer.alloc(8 + sttsEntries.length * 8);
  newSttsPayload.writeUInt32BE(0, 0); // version 0, flags 0
  newSttsPayload.writeUInt32BE(sttsEntries.length, 4);
  for (let i = 0; i < sttsEntries.length; i++) {
    newSttsPayload.writeUInt32BE(sttsEntries[i][0], 8 + i * 8);
    newSttsPayload.writeUInt32BE(sttsEntries[i][1], 12 + i * 8);
  }
  const newStts = Buffer.alloc(8 + newSttsPayload.length);
  newStts.writeUInt32BE(newStts.length, 0);
  newStts.write("stts", 4, "ascii");
  newSttsPayload.copy(newStts, 8);

  const CONTAINER_TYPES = new Set(["moov", "trak", "mdia", "minf", "stbl", "edts"]);
  let mvhdTimescale = 1000;

  function rewrite(slice) {
    const parts = [];
    let off = 0;
    while (off + 8 <= slice.length) {
      let size = slice.readUInt32BE(off);
      const type = slice.toString("ascii", off + 4, off + 8);
      if (size === 0) size = slice.length - off;
      if (size < 8 || off + size > slice.length) {
        parts.push(slice.subarray(off));
        break;
      }
      const box = slice.subarray(off, off + size);
      if (type === "stts") {
        parts.push(newStts);
      } else if (type === "mvhd") {
        const out = Buffer.from(box);
        const ver = out[8];
        if (ver === 0) {
          mvhdTimescale = out.readUInt32BE(20);
          out.writeUInt32BE(Math.round((totalTicks * mvhdTimescale) / timescale), 24);
        } else {
          mvhdTimescale = out.readUInt32BE(28);
          out.writeBigUInt64BE(BigInt(Math.round((totalTicks * mvhdTimescale) / timescale)), 32);
        }
        parts.push(out);
      } else if (type === "tkhd") {
        const out = Buffer.from(box);
        const ver = out[8];
        if (ver === 0) {
          out.writeUInt32BE(Math.round((totalTicks * mvhdTimescale) / timescale), 28);
        } else {
          out.writeBigUInt64BE(BigInt(Math.round((totalTicks * mvhdTimescale) / timescale)), 36);
        }
        parts.push(out);
      } else if (type === "mdhd") {
        const out = Buffer.from(box);
        const ver = out[8];
        if (ver === 0) {
          const ts = out.readUInt32BE(20);
          out.writeUInt32BE(Math.round((totalTicks * ts) / timescale), 24);
        } else {
          const ts = out.readUInt32BE(28);
          out.writeBigUInt64BE(BigInt(Math.round((totalTicks * ts) / timescale)), 32);
        }
        parts.push(out);
      } else if (type === "elst") {
        const out = Buffer.from(box);
        const ver = out[8];
        const count = out.readUInt32BE(12);
        if (count >= 1) {
          if (ver === 0) {
            out.writeUInt32BE(Math.round((totalTicks * mvhdTimescale) / timescale), 16);
          } else {
            out.writeBigUInt64BE(BigInt(Math.round((totalTicks * mvhdTimescale) / timescale)), 16);
          }
        }
        parts.push(out);
      } else if (CONTAINER_TYPES.has(type)) {
        const inner = rewrite(box.subarray(8));
        const hdr = Buffer.alloc(8);
        hdr.writeUInt32BE(8 + inner.length, 0);
        hdr.write(type, 4, "ascii");
        parts.push(hdr, inner);
      } else {
        parts.push(box);
      }
      off += size;
    }
    return Buffer.concat(parts);
  }

  // Note: if stts grew/shrank and moov is BEFORE mdat, stco offsets would shift!
  // With ffmpeg default mp4 (mdat BEFORE moov), moov is at the end so stco offsets are 100% untouched!
  return rewrite(buf);
}
