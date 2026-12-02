import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Lock,
  ShieldCheck,
  User as UserIcon,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import { API_URL, apiRequest, reportFrontend404 } from './api.js';
import {
  clearRouteSeals,
  esModuloPermitido,
  inspectCurrentLocation,
  sealModuloRoute,
} from './securityRoutes.js';
import Layout from './components/Layout.jsx';
import DashboardView from './components/DashboardView.jsx';
import PacientesView from './components/PacientesView.jsx';
import { AgendaView, FichasView, RecordatoriosView } from './components/AgendaFichasView.jsx';
import HospitalizacionConsentimientosView from './components/HospitalizacionConsentimientosView.jsx';
import { CobrosView, FarmaciaView } from './components/FarmaciaCobrosView.jsx';
import PetCareBot from './components/PetCareBot.jsx';
import UsuariosView from './components/UsuariosView.jsx';
import SeguridadView from './components/SeguridadView.jsx';
import Error404View from './components/Error404View.jsx';
import CentroReportesModal from './components/CentroReportesModal.jsx';
import { BrandMark, btnEmerald, inputCls } from './components/UiParts.jsx';

const IDLE_TIMEOUT_MS = 30 * 60 * 1000;
const REALTIME_POLL_MS = 8000;

function readInitialUser() {
  try {
    return JSON.parse(localStorage.getItem('petcare_user') || 'null');
  } catch {
    return null;
  }
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem('petcare_token') || '');
  const [user, setUser] = useState(readInitialUser);
  const [health, setHealth] = useState(null);
  const [modulo, setModuloState] = useState(() => {
    const initialToken = localStorage.getItem('petcare_token') || '';
    const initialUser = readInitialUser();
    const check = inspectCurrentLocation(initialUser, initialToken);
    return check.valid ? check.modulo : 'resumen';
  });
  const [routeHash, setRouteHash] = useState(() => {
    const initialToken = localStorage.getItem('petcare_token') || '';
    const initialUser = readInitialUser();
    const check = inspectCurrentLocation(initialUser, initialToken);
    return check.valid && check.hash ? check.hash : '';
  });
  const [routeError, setRouteError] = useState(() => {
    const initialToken = localStorage.getItem('petcare_token') || '';
    const initialUser = readInitialUser();
    const check = inspectCurrentLocation(initialUser, initialToken);
    return check.valid ? null : check;
  });

  const [datos, setDatos] = useState({});
  const [aviso, setAviso] = useState(null);
  const [credenciales, setCredenciales] = useState({ username: '', password: '', codigo_2fa: '' });
  const [requiere2FA, setRequiere2FA] = useState(false);
  const [cargando, setCargando] = useState(false);
  const [ultimaSincronizacion, setUltimaSincronizacion] = useState('');
  const [modalReportes, setModalReportes] = useState({ abierto: false, tab: 'exportar' });

  useEffect(() => {
    apiRequest('/health/').then(setHealth).catch(() => setHealth({ status: 'offline' }));
  }, []);

  // Report initial 404 attempt if page opened on an invalid or forged domain path
  useEffect(() => {
    if (routeError?.attemptedUrl) {
      reportFrontend404(routeError.attemptedUrl, routeError.reason);
    }
  }, [routeError]);

  // Seal root "/" into a dynamic SHA-256 route hash whenever an authenticated session is active
  useEffect(() => {
    if (!routeError && token && user) {
      const check = inspectCurrentLocation(user, token);
      if (check.valid && check.isRoot) {
        const nuevoHash = sealModuloRoute('resumen', user, token);
        if (nuevoHash) setRouteHash(nuevoHash);
      }
    }
  }, [routeError, token, user]);

  // Listen to manual URL bar hash edits or browser history tampering
  useEffect(() => {
    function verificarCambioUrl() {
      const check = inspectCurrentLocation(user, token);
      if (!check.valid) {
        setRouteError(check);
      } else {
        setRouteError(null);
        setModuloState(check.modulo);
        setRouteHash(check.hash || '');
      }
    }
    window.addEventListener('popstate', verificarCambioUrl);
    window.addEventListener('hashchange', verificarCambioUrl);
    return () => {
      window.removeEventListener('popstate', verificarCambioUrl);
      window.removeEventListener('hashchange', verificarCambioUrl);
    };
  }, [user, token]);

  const limpiarSesionLocal = useCallback((mensajeExpiracion = '') => {
    localStorage.removeItem('petcare_token');
    localStorage.removeItem('petcare_user');
    clearRouteSeals();
    setModuloState('resumen');
    setRouteHash('');
    setToken('');
    setUser(null);
    setDatos({});
    setAviso(mensajeExpiracion ? { tipo: 'warn', texto: mensajeExpiracion } : null);
  }, []);

  const handleLogout = useCallback(async () => {
    try {
      if (token) await apiRequest('/auth/logout/', { method: 'POST', token });
    } catch {
      // ignore network/expired errors on logout
    } finally {
      limpiarSesionLocal();
    }
  }, [token, limpiarSesionLocal]);

  // Automatic inactivity lockout for unattended clinical workstations (30 min)
  useEffect(() => {
    if (!token) return undefined;
    let timerId = setTimeout(() => {
      apiRequest('/auth/logout/', { method: 'POST', token }).catch(() => {});
      limpiarSesionLocal('Sesión bloqueada automáticamente por inactividad clínica.');
    }, IDLE_TIMEOUT_MS);

    function reiniciarReloj() {
      clearTimeout(timerId);
      timerId = setTimeout(() => {
        apiRequest('/auth/logout/', { method: 'POST', token }).catch(() => {});
        limpiarSesionLocal('Sesión bloqueada automáticamente por inactividad clínica.');
      }, IDLE_TIMEOUT_MS);
    }

    const eventos = ['mousemove', 'keydown', 'click', 'touchstart'];
    eventos.forEach((ev) => window.addEventListener(ev, reiniciarReloj, { passive: true }));
    return () => {
      clearTimeout(timerId);
      eventos.forEach((ev) => window.removeEventListener(ev, reiniciarReloj));
    };
  }, [token, limpiarSesionLocal]);

  const navegarModuloSeguro = useCallback(
    (destino) => {
      if (!esModuloPermitido(destino, user)) {
        setAviso({ tipo: 'error', texto: 'Acceso restringido: esta sección requiere privilegios de Administrador Root.' });
        return;
      }
      const nuevoHash = sealModuloRoute(destino, user, token);
      setRouteError(null);
      setModuloState(destino);
      if (nuevoHash) setRouteHash(nuevoHash);
    },
    [user, token]
  );

  const recuperarDesde404 = useCallback(() => {
    setRouteError(null);
    if (token && user) {
      const nuevoHash = sealModuloRoute('resumen', user, token);
      setModuloState('resumen');
      setRouteHash(nuevoHash || '');
    } else {
      clearRouteSeals();
    }
  }, [token, user]);

  const cargarTodo = useCallback(
    async (activeToken, activeUser, { silent = false } = {}) => {
      if (!activeToken) return;
      if (!silent) setCargando(true);
      try {
        const metricas = await apiRequest('/metricas/', { token: activeToken });
        let extra = {};
        try {
          const requests = [
            apiRequest('/tutores/', { token: activeToken }),
            apiRequest('/mascotas/', { token: activeToken }),
            apiRequest('/veterinarios/', { token: activeToken }),
            apiRequest('/citas/', { token: activeToken }),
            apiRequest('/fichas/', { token: activeToken }),
            apiRequest('/recordatorios/', { token: activeToken }),
            apiRequest('/medicamentos-fefo/', { token: activeToken }),
            apiRequest('/caniles/', { token: activeToken }),
            apiRequest('/consentimientos/', { token: activeToken }),
          ];
          if (activeUser?.is_superuser) {
            requests.push(
              apiRequest('/servicios/', { token: activeToken }),
              apiRequest('/cuentas/', { token: activeToken }),
              apiRequest('/usuarios/', { token: activeToken }),
              apiRequest('/novedades-personal/', { token: activeToken })
            );
          }
          const [
            tutores,
            mascotas,
            veterinarios,
            citas,
            fichas,
            recordatorios,
            lotes,
            caniles,
            consentimientos,
            servicios,
            cuentas,
            usuarios,
            novedadesPersonal,
          ] = await Promise.all(requests);
          extra = {
            tutores,
            mascotas,
            veterinarios,
            citas,
            fichas,
            recordatorios,
            lotes,
            caniles: caniles || [],
            consentimientos: consentimientos || [],
            servicios: servicios || [],
            cuentas: cuentas || [],
            usuarios: usuarios || [],
            novedadesPersonal: novedadesPersonal || [],
          };
        } catch (err) {
          if (err.status === 403) {
            setAviso({ tipo: 'warn', texto: 'Tu cuenta no tiene permisos administrativos para listar ciertos recursos.' });
          } else {
            throw err;
          }
        }
        setDatos({ metricas, ...extra });
        setUltimaSincronizacion(
          new Date().toLocaleTimeString('es-CL', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
        );
      } catch (err) {
        if (err.status === 401) {
          limpiarSesionLocal('Tu sesión expiró o fue revocada por seguridad. Ingresa nuevamente.');
          return;
        }
        if (!silent) setAviso({ tipo: 'error', texto: err.message });
      } finally {
        if (!silent) setCargando(false);
      }
    },
    [limpiarSesionLocal]
  );

  useEffect(() => {
    if (!token || routeError) return undefined;
    cargarTodo(token, user);
    const intervalId = setInterval(() => {
      if (document.visibilityState === 'visible') {
        cargarTodo(token, user, { silent: true });
      }
    }, REALTIME_POLL_MS);
    return () => clearInterval(intervalId);
  }, [token, user, routeError, cargarTodo]);

  async function handleCreate(endpoint, body, successMsg) {
    setAviso(null);
    try {
      const created = await apiRequest(endpoint, { method: 'POST', token, body });
      setAviso({ tipo: 'ok', texto: successMsg });
      await cargarTodo(token, user);
      return created;
    } catch (err) {
      if (err.status === 401) {
        limpiarSesionLocal('Tu sesión expiró por seguridad.');
      } else {
        setAviso({ tipo: 'error', texto: err.message });
      }
      throw err;
    }
  }

  async function handlePatch(endpoint, body, successMsg) {
    setAviso(null);
    try {
      await apiRequest(endpoint, { method: 'PATCH', token, body });
      setAviso({ tipo: 'ok', texto: successMsg });
      await cargarTodo(token, user);
    } catch (err) {
      if (err.status === 401) {
        limpiarSesionLocal('Tu sesión expiró por seguridad.');
      } else {
        setAviso({ tipo: 'error', texto: err.message });
      }
    }
  }

  const handleNotify = useCallback((tipo, texto) => {
    setAviso({ tipo, texto });
  }, []);

  async function handleLogin(e) {
    e.preventDefault();
    setAviso(null);
    setCargando(true);
    try {
      const resp = await apiRequest('/auth/login/', { method: 'POST', body: credenciales });
      if (resp?.requires_2fa) {
        setRequiere2FA(true);
        setAviso({ tipo: 'warn', texto: resp.detail });
        return;
      }
      localStorage.setItem('petcare_token', resp.token);
      localStorage.setItem('petcare_user', JSON.stringify(resp.user));
      const nuevoHash = sealModuloRoute('resumen', resp.user, resp.token);
      setRouteError(null);
      setModuloState('resumen');
      setRouteHash(nuevoHash || '');
      setToken(resp.token);
      setUser(resp.user);
      setRequiere2FA(false);
      setCredenciales({ username: '', password: '', codigo_2fa: '' });
    } catch (err) {
      setAviso({ tipo: 'error', texto: err.message });
    } finally {
      setCargando(false);
    }
  }

  if (routeError) {
    return (
      <Error404View
        attemptedUrl={routeError.attemptedUrl}
        reason={routeError.reason}
        isAuthenticated={Boolean(token && user)}
        onRecover={recuperarDesde404}
      />
    );
  }

  if (!token) {
    const online = health?.status === 'ok';
    return (
      <div className="min-h-screen bg-gradient-to-br from-[#070b14] via-[#0b1120] to-[#06281e] flex items-center justify-center p-4">
        <div className="w-full max-w-md bg-white rounded-3xl shadow-2xl shadow-black/40 overflow-hidden border border-white/10">
          <div className="bg-gradient-to-r from-[#0b1120] to-slate-900 px-7 py-6 text-white flex items-center justify-between border-b border-slate-800">
            <div className="flex items-center gap-3">
              <BrandMark size="lg" />
              <div>
                <h1 className="text-lg font-bold tracking-tight">PetCare Cloud</h1>
                <p className="text-xs text-slate-300">Suite Clínica Veterinaria Modular</p>
              </div>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 text-[11px] px-2.5 py-1 rounded-full font-semibold ${
                online ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'
              }`}
            >
              {online ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
              {online ? 'En línea' : 'Offline'}
            </span>
          </div>

          <form onSubmit={handleLogin} className="p-7 space-y-4">
            <div className="text-xs text-slate-600 bg-emerald-50/70 px-3 py-2 rounded-xl border border-emerald-200/80 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>Acceso protegido · Rutas selladas con SHA-256 y control anti fuerza bruta</span>
            </div>
            {aviso && (
              <div
                className={`p-3 rounded-xl border text-sm flex items-center gap-2 ${
                  aviso.tipo === 'warn'
                    ? 'bg-amber-50 border-amber-200 text-amber-800'
                    : 'bg-rose-50 border-rose-200 text-rose-700'
                }`}
              >
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>{aviso.texto}</span>
              </div>
            )}
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Usuario</label>
              <div className="relative">
                <UserIcon className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  required
                  autoComplete="username"
                  value={credenciales.username}
                  onChange={(e) => setCredenciales((c) => ({ ...c, username: e.target.value }))}
                  className={`${inputCls} pl-9`}
                  placeholder="admin"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Contraseña</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  required
                  autoComplete="current-password"
                  value={credenciales.password}
                  onChange={(e) => setCredenciales((c) => ({ ...c, password: e.target.value }))}
                  className={`${inputCls} pl-9`}
                  placeholder="••••••••"
                />
              </div>
            </div>
            {requiere2FA && (
              <div>
                <label className="block text-xs font-semibold text-emerald-700 mb-1">
                  Código 2FA TOTP (6 dígitos · Google / Microsoft Authenticator)
                </label>
                <input
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  required
                  autoFocus
                  value={credenciales.codigo_2fa}
                  onChange={(e) => setCredenciales((c) => ({ ...c, codigo_2fa: e.target.value }))}
                  className={`${inputCls} font-mono text-center tracking-widest`}
                  placeholder="123456"
                />
              </div>
            )}
            <button type="submit" disabled={cargando} className={`${btnEmerald} w-full py-2.5`}>
              {cargando ? 'Ingresando...' : 'Iniciar sesión en PetCare'}
              <ArrowRight className="w-4 h-4" />
            </button>
            <div className="text-[11px] text-slate-400 text-center pt-1">
              API conectada: <span className="font-mono text-slate-500">{API_URL}</span>
            </div>
          </form>
        </div>
      </div>
    );
  }

  return (
    <Layout
      modulo={modulo}
      setModulo={navegarModuloSeguro}
      routeHash={routeHash}
      user={user}
      health={health}
      refreshing={cargando}
      ultimaSincronizacion={ultimaSincronizacion}
      onLogout={handleLogout}
      onRefresh={() => cargarTodo(token, user)}
      onOpenReportes={(tabElegido = 'exportar') => setModalReportes({ abierto: true, tab: tabElegido })}
    >
      {aviso && (
        <div
          className={`mb-5 px-4 py-3 rounded-2xl border text-sm font-medium flex items-center justify-between gap-3 ${
            aviso.tipo === 'error'
              ? 'bg-rose-50 border-rose-200 text-rose-800'
              : aviso.tipo === 'warn'
                ? 'bg-amber-50 border-amber-200 text-amber-800'
                : 'bg-emerald-50 border-emerald-200 text-emerald-800'
          }`}
        >
          <span className="flex items-center gap-2">
            {aviso.tipo === 'ok' ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <AlertTriangle className="w-4 h-4 shrink-0" />}
            {aviso.texto}
          </span>
          <button onClick={() => setAviso(null)} className="opacity-60 hover:opacity-100 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {cargando && !datos.metricas ? (
        <div className="py-20 text-center text-slate-500 text-sm">Cargando módulos clínicos desde RDS...</div>
      ) : (
        <>
          {modulo === 'resumen' && (
            <DashboardView
              isAdmin={Boolean(user?.is_superuser)}
              metricas={datos.metricas}
              citas={datos.citas}
              lotes={datos.lotes}
              fichas={datos.fichas}
              cuentas={datos.cuentas}
              onNavigate={navegarModuloSeguro}
            />
          )}
          {modulo === 'pacientes' && (
            <PacientesView
              token={token}
              tutores={datos.tutores}
              mascotas={datos.mascotas}
              citas={datos.citas}
              fichas={datos.fichas}
              recordatorios={datos.recordatorios}
              onCreate={handleCreate}
              onPatch={handlePatch}
              onNotify={handleNotify}
              onReload={() => cargarTodo(token, user)}
            />
          )}
          {modulo === 'agenda' && (
            <AgendaView
              token={token}
              mascotas={datos.mascotas}
              veterinarios={datos.veterinarios}
              citas={datos.citas}
              onCreate={handleCreate}
              onPatch={handlePatch}
            />
          )}
          {modulo === 'fichas' && (
            <FichasView
              token={token}
              mascotas={datos.mascotas}
              veterinarios={datos.veterinarios}
              lotes={datos.lotes}
              fichas={datos.fichas}
              onCreate={handleCreate}
              onNotify={handleNotify}
            />
          )}
          {modulo === 'recordatorios' && (
            <RecordatoriosView
              mascotas={datos.mascotas}
              recordatorios={datos.recordatorios}
              onCreate={handleCreate}
              onPatch={handlePatch}
            />
          )}
          {modulo === 'hospitalizacion' && (
            <HospitalizacionConsentimientosView
              token={token}
              caniles={datos.caniles}
              mascotas={datos.mascotas}
              veterinarios={datos.veterinarios}
              consentimientos={datos.consentimientos}
              onCreate={handleCreate}
              onNotify={handleNotify}
              onReload={() => cargarTodo(token, user)}
            />
          )}
          {modulo === 'farmacia' && (
            <FarmaciaView token={token} lotes={datos.lotes} onCreate={handleCreate} onPatch={handlePatch} />
          )}
          {modulo === 'cobros' && user?.is_superuser && (
            <CobrosView
              token={token}
              isAdmin={Boolean(user?.is_superuser)}
              servicios={datos.servicios}
              cuentas={datos.cuentas}
              fichas={datos.fichas}
              onCreate={handleCreate}
              onNotify={handleNotify}
              onReload={() => cargarTodo(token, user)}
            />
          )}
          {modulo === 'usuarios' && user?.is_superuser && (
            <UsuariosView
              token={token}
              usuarios={datos.usuarios}
              novedades={datos.novedadesPersonal}
              currentUserId={user?.id}
              onCreate={handleCreate}
              onNotify={handleNotify}
              onReload={() => cargarTodo(token, user)}
            />
          )}
          {modulo === 'seguridad' && user?.is_superuser && (
            <SeguridadView token={token} onNotify={handleNotify} />
          )}
        </>
      )}

      <CentroReportesModal
        abierto={modalReportes.abierto}
        tabInicial={modalReportes.tab}
        moduloSugerido={modulo}
        token={token}
        isAdmin={Boolean(user?.is_superuser)}
        mascotas={datos.mascotas || []}
        onClose={() => setModalReportes((m) => ({ ...m, abierto: false }))}
        onNotify={handleNotify}
        onReload={() => cargarTodo(token, user)}
      />

      <PetCareBot
        isAdmin={Boolean(user?.is_superuser)}
        metricas={datos.metricas}
        citas={datos.citas}
        lotes={datos.lotes}
        recordatorios={datos.recordatorios}
        cuentas={datos.cuentas}
        novedades={datos.novedadesPersonal}
        onNavigate={navegarModuloSeguro}
      />
    </Layout>
  );
}
