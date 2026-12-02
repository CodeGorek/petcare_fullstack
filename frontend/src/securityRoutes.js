const K = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

function rotr(n, x) {
  return (x >>> n) | (x << (32 - n));
}

/**
 * Pure synchronous SHA-256 implementation so dynamic URL hashing works on
 * both HTTPS origins and non-TLS HTTP EC2 IP addresses where crypto.subtle is unavailable.
 */
export function sha256Hex(message) {
  const bytes = new TextEncoder().encode(String(message));
  const bitLen = bytes.length * 8;
  const totalLen = (((bytes.length + 9 + 63) >> 6) << 6);
  const buf = new Uint8Array(totalLen);
  buf.set(bytes);
  buf[bytes.length] = 0x80;
  const view = new DataView(buf.buffer);
  view.setUint32(totalLen - 8, Math.floor(bitLen / 0x100000000), false);
  view.setUint32(totalLen - 4, bitLen >>> 0, false);

  let h0 = 0x6a09e667;
  let h1 = 0xbb67ae85;
  let h2 = 0x3c6ef372;
  let h3 = 0xa54ff53a;
  let h4 = 0x510e527f;
  let h5 = 0x9b05688c;
  let h6 = 0x1f83d9ab;
  let h7 = 0x5be0cd19;

  const w = new Uint32Array(64);
  for (let i = 0; i < totalLen; i += 64) {
    for (let j = 0; j < 16; j += 1) {
      w[j] = view.getUint32(i + j * 4, false);
    }
    for (let j = 16; j < 64; j += 1) {
      const s0 = rotr(7, w[j - 15]) ^ rotr(18, w[j - 15]) ^ (w[j - 15] >>> 3);
      const s1 = rotr(17, w[j - 2]) ^ rotr(19, w[j - 2]) ^ (w[j - 2] >>> 10);
      w[j] = (w[j - 16] + s0 + w[j - 7] + s1) >>> 0;
    }

    let a = h0;
    let b = h1;
    let c = h2;
    let d = h3;
    let e = h4;
    let f = h5;
    let g = h6;
    let h = h7;

    for (let j = 0; j < 64; j += 1) {
      const S1 = rotr(6, e) ^ rotr(11, e) ^ rotr(25, e);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + K[j] + w[j]) >>> 0;
      const S0 = rotr(2, a) ^ rotr(13, a) ^ rotr(22, a);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;

      h = g;
      g = f;
      f = e;
      e = (d + temp1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (temp1 + temp2) >>> 0;
    }

    h0 = (h0 + a) >>> 0;
    h1 = (h1 + b) >>> 0;
    h2 = (h2 + c) >>> 0;
    h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0;
    h5 = (h5 + f) >>> 0;
    h6 = (h6 + g) >>> 0;
    h7 = (h7 + h) >>> 0;
  }

  return [h0, h1, h2, h3, h4, h5, h6, h7]
    .map((v) => v.toString(16).padStart(8, '0'))
    .join('');
}

function randomHex(byteCount = 16) {
  const arr = new Uint8Array(byteCount);
  if (typeof window !== 'undefined' && window.crypto?.getRandomValues) {
    window.crypto.getRandomValues(arr);
  } else {
    for (let i = 0; i < byteCount; i += 1) {
      arr[i] = Math.floor(Math.random() * 256);
    }
  }
  return Array.from(arr, (b) => b.toString(16).padStart(2, '0')).join('');
}

const SALT_KEY = 'petcare_route_salt_v1';
const ACTIVE_SEAL_KEY = 'petcare_active_route_v1';

export const MODULOS_CLINICOS = new Set([
  'resumen',
  'pacientes',
  'agenda',
  'fichas',
  'recordatorios',
  'hospitalizacion',
  'farmacia',
]);
export const MODULOS_ADMIN = new Set(['cobros', 'usuarios', 'seguridad']);

export function esModuloPermitido(modulo, user) {
  if (MODULOS_CLINICOS.has(modulo)) return true;
  if (MODULOS_ADMIN.has(modulo)) return Boolean(user?.is_superuser);
  return false;
}

function getSessionSalt() {
  try {
    let salt = sessionStorage.getItem(SALT_KEY);
    if (!salt || salt.length < 32) {
      salt = randomHex(24);
      sessionStorage.setItem(SALT_KEY, salt);
    }
    return salt;
  } catch {
    return randomHex(24);
  }
}

export function clearRouteSeals() {
  try {
    sessionStorage.removeItem(SALT_KEY);
    sessionStorage.removeItem(ACTIVE_SEAL_KEY);
  } catch {
    // ignore storage errors
  }
  if (typeof window !== 'undefined' && window.location.pathname !== '/') {
    window.history.replaceState(null, '', '/');
  }
}

/**
 * Seal an in-app navigation action with a fresh per-click SHA-256 digest and update
 * the browser address bar to /s/<32-hex>. Previous hashes are immediately invalidated
 * so nobody can jump across sections by typing or pasting URLs in the domain bar.
 */
export function sealModuloRoute(modulo, user, token) {
  if (!token || !user || !esModuloPermitido(modulo, user)) {
    return null;
  }
  const salt = getSessionSalt();
  const nonce = randomHex(12);
  const raw = `${salt}|u:${user.id}|r:${user.is_superuser ? 'root' : 'staff'}|t:${token.slice(0, 14)}|m:${modulo}|n:${nonce}`;
  const hash = sha256Hex(raw).slice(0, 32);
  const seal = {
    hash,
    modulo,
    userId: user.id,
    isAdmin: Boolean(user.is_superuser),
    issuedAt: Date.now(),
  };
  try {
    sessionStorage.setItem(ACTIVE_SEAL_KEY, JSON.stringify(seal));
  } catch {
    // ignore storage errors
  }
  if (typeof window !== 'undefined') {
    const targetPath = `/s/${hash}`;
    if (window.location.pathname !== targetPath || window.location.search || window.location.hash) {
      window.history.replaceState({ petcareHash: hash }, '', targetPath);
    }
  }
  return hash;
}

export function getActiveRouteHash() {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(ACTIVE_SEAL_KEY) || 'null');
    return parsed?.hash || '';
  } catch {
    return '';
  }
}

/**
 * Validate the current browser URL. Any arbitrary path (/hola, /pacientes, /usuarios),
 * query string, URL fragment (#/...), or stale/forged /s/<hash> returns valid: false
 * so the application renders the dedicated 404 Security View.
 */
export function inspectCurrentLocation(user, token) {
  if (typeof window === 'undefined') {
    return { valid: true, isRoot: true, modulo: 'resumen' };
  }
  const { pathname, search, hash } = window.location;
  const fullAttempt = `${pathname}${search || ''}${hash || ''}`;

  if (search || hash) {
    return {
      valid: false,
      attemptedUrl: fullAttempt,
      reason: 'Parámetros o fragmentos manuales en la URL no permitidos por seguridad.',
    };
  }

  if (pathname === '/' || pathname === '/index.html') {
    return { valid: true, isRoot: true, modulo: 'resumen' };
  }

  const match = /^\/s\/([a-f0-9]{32})$/.exec(pathname);
  if (!match) {
    return {
      valid: false,
      attemptedUrl: fullAttempt,
      reason: 'La ruta ingresada en el dominio no existe o el acceso directo por URL está bloqueado.',
    };
  }

  if (!token || !user) {
    return {
      valid: false,
      attemptedUrl: fullAttempt,
      reason: 'Hash de sesión inválido o expirado (requiere autenticación activa).',
    };
  }

  try {
    const active = JSON.parse(sessionStorage.getItem(ACTIVE_SEAL_KEY) || 'null');
    if (
      !active ||
      active.hash !== match[1] ||
      active.userId !== user.id ||
      !esModuloPermitido(active.modulo, user)
    ) {
      return {
        valid: false,
        attemptedUrl: fullAttempt,
        reason: 'El hash ingresado en el dominio no coincide con el sello criptográfico activo de esta sesión.',
      };
    }
    return { valid: true, isRoot: false, modulo: active.modulo, hash: active.hash };
  } catch {
    return {
      valid: false,
      attemptedUrl: fullAttempt,
      reason: 'No se pudo verificar el sello criptográfico de la ruta.',
    };
  }
}
