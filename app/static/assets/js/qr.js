/* ==========================================================================
   PeyPoints 2.0 — Pure JS QR Code SVG Generator (EC Level M, Versions 1..10)
   Generates scannable ISO/IEC 18004 QR codes locally with zero CDN dependency.
   ========================================================================== */

(function (global) {
  const EXP = new Uint8Array(512);
  const LOG = new Uint8Array(256);
  let x = 1;
  for (let i = 0; i < 255; i++) {
    EXP[i] = x;
    LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];

  function gfMul(a, b) {
    if (a === 0 || b === 0) return 0;
    return EXP[LOG[a] + LOG[b]];
  }

  function rsGenerator(degree) {
    let poly = [1];
    for (let i = 0; i < degree; i++) {
      const next = new Array(poly.length + 1).fill(0);
      const factor = EXP[i];
      for (let j = 0; j < poly.length; j++) {
        next[j] ^= poly[j];
        next[j + 1] ^= gfMul(poly[j], factor);
      }
      poly = next;
    }
    return poly;
  }

  function rsEncode(data, ecCount) {
    const gen = rsGenerator(ecCount);
    const res = new Uint8Array(data.length + ecCount);
    res.set(data);
    for (let i = 0; i < data.length; i++) {
      const coef = res[i];
      if (coef !== 0) {
        for (let j = 0; j < gen.length; j++) {
          res[i + j] ^= gfMul(gen[j], coef);
        }
      }
    }
    return res.slice(data.length);
  }

  // EC Level M specs for Versions 1..23: [totalCodewords, ecPerBlock, g1Blocks, g1Data, g2Blocks, g2Data]
  const SPECS = {
    1: [26, 10, 1, 16, 0, 0],
    2: [44, 16, 1, 28, 0, 0],
    3: [70, 26, 1, 44, 0, 0],
    4: [100, 18, 2, 32, 0, 0],
    5: [134, 24, 2, 43, 0, 0],
    6: [172, 16, 4, 27, 0, 0],
    7: [196, 18, 4, 31, 0, 0],
    8: [242, 22, 2, 38, 2, 39],
    9: [292, 22, 3, 36, 2, 37],
    10: [346, 26, 4, 43, 1, 44],
    11: [404, 30, 1, 50, 4, 51],
    12: [466, 22, 6, 36, 2, 37],
    13: [532, 22, 8, 37, 1, 38],
    14: [581, 24, 4, 40, 5, 41],
    15: [655, 24, 5, 41, 5, 42],
    16: [733, 28, 7, 45, 3, 46],
    17: [815, 28, 10, 46, 1, 47],
    18: [901, 26, 9, 43, 4, 44],
    19: [991, 26, 3, 44, 11, 45],
    20: [1085, 26, 3, 41, 13, 42],
    21: [1156, 26, 17, 42, 0, 0],
    22: [1258, 28, 17, 46, 0, 0],
    23: [1364, 28, 4, 47, 14, 48],
  };

  const ALIGN_POS = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
    11: [6, 30, 54],
    12: [6, 32, 58],
    13: [6, 34, 62],
    14: [6, 26, 46, 66],
    15: [6, 26, 48, 70],
    16: [6, 26, 50, 74],
    17: [6, 30, 54, 78],
    18: [6, 30, 56, 82],
    19: [6, 30, 58, 86],
    20: [6, 34, 62, 90],
    21: [6, 28, 50, 72, 94],
    22: [6, 26, 50, 74, 98],
    23: [6, 30, 54, 78, 102],
  };

  const MAX_QR_VERSION = 23;

  function encodeBytes(text) {
    const bytes = new TextEncoder().encode(text);
    let version = 1;
    while (version <= MAX_QR_VERSION) {
      const s = SPECS[version];
      const cap = s[2] * s[3] + s[4] * s[5];
      const headerBytes = version < 10 ? 2 : 3;
      if (bytes.length + headerBytes <= cap) break;
      version++;
    }
    if (version > MAX_QR_VERSION) {
      throw new Error("La cadena QR excede la capacidad máxima soportada (857 bytes).");
    }

    const spec = SPECS[version];
    const dataCap = spec[2] * spec[3] + spec[4] * spec[5];
    const bits = [];
    const pushBits = (val, len) => {
      for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
    };

    pushBits(0b0100, 4); // Byte mode
    pushBits(bytes.length, version < 10 ? 8 : 16);
    for (const b of bytes) pushBits(b, 8);
    const totalBits = dataCap * 8;
    const term = Math.min(4, totalBits - bits.length);
    for (let i = 0; i < term; i++) bits.push(0);
    while (bits.length % 8 !== 0) bits.push(0);

    const codewords = [];
    for (let i = 0; i < bits.length; i += 8) {
      let val = 0;
      for (let j = 0; j < 8; j++) val = (val << 1) | bits[i + j];
      codewords.push(val);
    }
    const pads = [0xec, 0x11];
    let p = 0;
    while (codewords.length < dataCap) {
      codewords.push(pads[p++ % 2]);
    }

    const blocks = [];
    const ecBlocks = [];
    let offset = 0;
    const addBlocks = (count, len) => {
      for (let i = 0; i < count; i++) {
        const blk = Uint8Array.from(codewords.slice(offset, offset + len));
        offset += len;
        blocks.push(blk);
        ecBlocks.push(rsEncode(blk, spec[1]));
      }
    };
    addBlocks(spec[2], spec[3]);
    addBlocks(spec[4], spec[5]);

    const finalBytes = [];
    const maxDataLen = Math.max(spec[3], spec[5]);
    for (let i = 0; i < maxDataLen; i++) {
      for (const blk of blocks) {
        if (i < blk.length) finalBytes.push(blk[i]);
      }
    }
    for (let i = 0; i < spec[1]; i++) {
      for (const ec of ecBlocks) finalBytes.push(ec[i]);
    }

    return { version, data: finalBytes };
  }

  function buildMatrix(version, dataBytes) {
    const size = version * 4 + 17;
    const grid = Array.from({ length: size }, () => new Int8Array(size).fill(-1));
    const isFunc = Array.from({ length: size }, () => new Uint8Array(size));

    const setFunc = (r, c, val) => {
      if (r >= 0 && r < size && c >= 0 && c < size) {
        grid[r][c] = val ? 1 : 0;
        isFunc[r][c] = 1;
      }
    };

    const drawFinder = (r0, c0) => {
      for (let r = -1; r <= 7; r++) {
        for (let c = -1; c <= 7; c++) {
          const rr = r0 + r;
          const cc = c0 + c;
          if (rr < 0 || rr >= size || cc < 0 || cc >= size) continue;
          const on =
            r >= 0 &&
            r <= 6 &&
            c >= 0 &&
            c <= 6 &&
            (r === 0 || r === 6 || c === 0 || c === 6 || (r >= 2 && r <= 4 && c >= 2 && c <= 4));
          setFunc(rr, cc, on);
        }
      }
    };

    drawFinder(0, 0);
    drawFinder(0, size - 7);
    drawFinder(size - 7, 0);

    for (let i = 8; i < size - 8; i++) {
      setFunc(6, i, i % 2 === 0);
      setFunc(i, 6, i % 2 === 0);
    }

    const aligns = ALIGN_POS[version];
    for (const r of aligns) {
      for (const c of aligns) {
        if (isFunc[r][c]) continue;
        for (let dr = -2; dr <= 2; dr++) {
          for (let dc = -2; dc <= 2; dc++) {
            const on = Math.max(Math.abs(dr), Math.abs(dc)) !== 1;
            setFunc(r + dr, c + dc, on);
          }
        }
      }
    }

    // Reserve format info + dark module
    for (let i = 0; i < 9; i++) {
      if (i !== 6) {
        setFunc(8, i, 0);
        setFunc(i, 8, 0);
      }
    }
    for (let i = 0; i < 8; i++) {
      setFunc(8, size - 1 - i, 0);
      setFunc(size - 1 - i, 8, 0);
    }
    setFunc(size - 8, 8, 1);

    // Reserve & draw 18-bit version info for versions >= 7
    if (version >= 7) {
      let vRem = version << 12;
      for (let i = 5; i >= 0; i--) {
        if ((vRem >> (i + 12)) & 1) vRem ^= 0b1111100100101 << i;
      }
      const vBits = (version << 12) | vRem;
      for (let i = 0; i < 18; i++) {
        const bit = (vBits >> i) & 1;
        const a = Math.floor(i / 3);
        const b = size - 11 + (i % 3);
        setFunc(a, b, bit);
        setFunc(b, a, bit);
      }
    }

    // Place data bits
    let bitIdx = 0;
    const totalBits = dataBytes.length * 8;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (let vert = 0; vert < size; vert++) {
        for (let j = 0; j < 2; j++) {
          const c = right - j;
          const upward = ((right + 1) & 2) === 0;
          const r = upward ? size - 1 - vert : vert;
          if (!isFunc[r][c]) {
            let bit = 0;
            if (bitIdx < totalBits) {
              bit = (dataBytes[bitIdx >> 3] >> (7 - (bitIdx & 7))) & 1;
              bitIdx++;
            }
            grid[r][c] = bit;
          }
        }
      }
    }

    // Apply mask 0 (r + c) % 2 == 0 and format bits for EC M (00) + mask 0 (000) -> 0x5412 -> wait compute BCH
    const mask = 0;
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (!isFunc[r][c] && (r + c) % 2 === 0) {
          grid[r][c] ^= 1;
        }
      }
    }

    // Format string for EC=M (00) & Mask=0 (000) -> 0b00000 with BCH + XOR 0x5412 = 0x5412? Let's compute exact BCH(15,5)
    let fmt = (0b00 << 3) | mask;
    let rem = fmt << 10;
    for (let i = 4; i >= 0; i--) {
      if ((rem >> (i + 10)) & 1) rem ^= 0b10100110111 << i;
    }
    const fmtBits = ((fmt << 10) | rem) ^ 0x5412;

    for (let i = 0; i < 6; i++) setFunc(8, i, (fmtBits >> i) & 1);
    setFunc(8, 7, (fmtBits >> 6) & 1);
    setFunc(8, 8, (fmtBits >> 7) & 1);
    setFunc(7, 8, (fmtBits >> 8) & 1);
    for (let i = 9; i < 15; i++) setFunc(14 - i, 8, (fmtBits >> i) & 1);

    for (let i = 0; i < 8; i++) setFunc(size - 1 - i, 8, (fmtBits >> i) & 1);
    for (let i = 8; i < 15; i++) setFunc(8, size - 15 + i, (fmtBits >> i) & 1);
    setFunc(size - 8, 8, 1);

    return { size, grid };
  }

  function renderQrSvg(text, pixelSize = 180) {
    const raw = String(text || "").trim();
    if (
      raw.startsWith("data:image/") ||
      raw.startsWith("https://") ||
      raw.startsWith("http://") ||
      raw.startsWith("iVBOR")
    ) {
      const src = raw.startsWith("iVBOR") ? `data:image/png;base64,${raw}` : raw;
      const safeSrc = src.replace(/[&"'<>]/g, (c) =>
        ({ "&": "&amp;", '"': "&quot;", "'": "&#39;", "<": "&lt;", ">": "&gt;" })[c]
      );
      return `<img src="${safeSrc}" width="${pixelSize}" height="${pixelSize}" style="display:block;width:${pixelSize}px;height:${pixelSize}px;border-radius:8px;background:#FFFFFF;object-fit:contain;" alt="Código QR CoDi" />`;
    }
    const encoded = encodeBytes(raw || "PEYPOINTS");
    const { size, grid } = buildMatrix(encoded.version, encoded.data);
    const paths = [];
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (grid[r][c] === 1) {
          paths.push(`M${c},${r}h1v1h-1z`);
        }
      }
    }
    const vb = size + 4;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${pixelSize}" height="${pixelSize}" viewBox="-2 -2 ${vb} ${vb}" shape-rendering="crispEdges" role="img" aria-label="Código QR CoDi">
      <rect x="-2" y="-2" width="${vb}" height="${vb}" fill="#FFFFFF"/>
      <path d="${paths.join("")}" fill="#18122B"/>
    </svg>`;
  }

  global.PeyQR = { renderQrSvg };
})(window);
