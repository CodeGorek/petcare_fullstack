import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DIST_DIR = path.join(__dirname, 'dist');
const PORT = Number(process.env.PORT || 3000);

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.ico': 'image/x-icon',
};

const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
  'Permissions-Policy': 'camera=(self), microphone=(), geolocation=(), payment=(self), usb=()',
  'Cross-Origin-Opener-Policy': 'same-origin',
};

const VALID_SPA_HASH_PATH = /^\/s\/[a-f0-9]{32}$/;

const server = http.createServer((req, res) => {
  const rawUrl = req.url || '/';
  const [urlPath, query = ''] = rawUrl.split('?');

  if (urlPath === '/health') {
    res.writeHead(200, { ...SECURITY_HEADERS, 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ status: 'ok', service: 'petcare-frontend' }));
    return;
  }

  const safePath = path.normalize(urlPath).replace(/^(\.\.[/\\])+/, '');
  let candidate = path.join(DIST_DIR, safePath === '/' ? 'index.html' : safePath);

  const isExistingAsset =
    safePath !== '/' &&
    fs.existsSync(candidate) &&
    fs.statSync(candidate).isFile();

  if (isExistingAsset) {
    const ext = path.extname(candidate);
    res.writeHead(200, {
      ...SECURITY_HEADERS,
      'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
    });
    fs.createReadStream(candidate).pipe(res);
    return;
  }

  // Only "/" or sealed SHA-256 routes "/s/<32-hex>" (without query tampering) are 200;
  // any arbitrary URL returns real HTTP 404 while rendering the React 404 security screen.
  const isKnownSpaEntry =
    !query && (urlPath === '/' || urlPath === '/index.html' || VALID_SPA_HASH_PATH.test(urlPath));
  const statusCode = isKnownSpaEntry ? 200 : 404;
  const indexHtml = path.join(DIST_DIR, 'index.html');

  res.writeHead(statusCode, {
    ...SECURITY_HEADERS,
    'Content-Type': 'text/html; charset=utf-8',
    'Cache-Control': 'no-store, must-revalidate',
  });
  fs.createReadStream(indexHtml).pipe(res);
});

server.listen(PORT, '0.0.0.0', () => {
  console.log(`PetCare Frontend activo en http://0.0.0.0:${PORT}`);
});
