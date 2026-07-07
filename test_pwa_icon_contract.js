const fs = require('fs');
const assert = require('assert');
const zlib = require('zlib');

const manifest = JSON.parse(fs.readFileSync('manifest.json', 'utf8'));
const html = fs.readFileSync('index.html', 'utf8');

function readPng(path) {
  const buf = fs.readFileSync(path);
  assert(buf.slice(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10])), `${path} must be a PNG`);
  let offset = 8;
  let width = 0;
  let height = 0;
  let colorType = 0;
  const idat = [];
  while (offset < buf.length) {
    const length = buf.readUInt32BE(offset);
    const type = buf.slice(offset + 4, offset + 8).toString('ascii');
    const data = buf.slice(offset + 8, offset + 8 + length);
    if (type === 'IHDR') {
      width = data.readUInt32BE(0);
      height = data.readUInt32BE(4);
      assert.strictEqual(data[8], 8, `${path} must use 8-bit PNG channels`);
      colorType = data[9];
      assert([2, 6].includes(colorType), `${path} must be truecolor or RGBA PNG`);
    } else if (type === 'IDAT') {
      idat.push(data);
    } else if (type === 'IEND') {
      break;
    }
    offset += 12 + length;
  }
  const channels = colorType === 6 ? 4 : 3;
  const bytesPerPixel = channels;
  const stride = width * channels;
  const raw = zlib.inflateSync(Buffer.concat(idat));
  const pixels = Buffer.alloc(height * stride);
  let inOffset = 0;
  for (let y = 0; y < height; y++) {
    const filter = raw[inOffset++];
    const rowStart = y * stride;
    for (let x = 0; x < stride; x++) {
      const left = x >= bytesPerPixel ? pixels[rowStart + x - bytesPerPixel] : 0;
      const up = y > 0 ? pixels[rowStart + x - stride] : 0;
      const upLeft = y > 0 && x >= bytesPerPixel ? pixels[rowStart + x - stride - bytesPerPixel] : 0;
      const value = raw[inOffset++];
      let decoded;
      if (filter === 0) decoded = value;
      else if (filter === 1) decoded = value + left;
      else if (filter === 2) decoded = value + up;
      else if (filter === 3) decoded = value + Math.floor((left + up) / 2);
      else if (filter === 4) {
        const p = left + up - upLeft;
        const pa = Math.abs(p - left);
        const pb = Math.abs(p - up);
        const pc = Math.abs(p - upLeft);
        decoded = value + (pa <= pb && pa <= pc ? left : pb <= pc ? up : upLeft);
      } else {
        throw new Error(`${path} has unsupported PNG filter ${filter}`);
      }
      pixels[rowStart + x] = decoded & 255;
    }
  }
  let total = 0;
  for (let i = 0; i < pixels.length; i += channels) {
    total += (pixels[i] + pixels[i + 1] + pixels[i + 2]) / 3;
  }
  return { width, height, meanBrightness: total / (width * height * 255) };
}

for (const [path, size] of [
  ['static/icons/icon-192.png', '192x192'],
  ['static/icons/icon-512.png', '512x512'],
  ['static/icons/icon-512-maskable.png', '512x512'],
  ['static/icons/apple-touch-icon.png', '180x180'],
]) {
  const png = readPng(path);
  assert.strictEqual(`${png.width}x${png.height}`, size, `${path} must be ${size}`);
  assert(png.meanBrightness > 0.35, `${path} must use the light Tikplayer icon, not a black placeholder`);
}

const iconSrcs = manifest.icons.map(icon => icon.src);
assert(iconSrcs.every(src => src.includes('v=2.6-light-icon')), 'manifest icon URLs must be cache-busted for reinstall');
assert(html.includes('rel="manifest" href="/manifest.json?v=2.6-light-icon"'), 'HTML manifest link must be cache-busted for reinstall');
assert(html.includes('rel="icon"'), 'HTML must expose a favicon for browsers that request /favicon.ico');
assert(html.includes('apple-touch-icon') && html.includes('v=2.6-light-icon'), 'apple touch icon must use the cache-busted light icon');

console.log('pwa icon contract ok');
