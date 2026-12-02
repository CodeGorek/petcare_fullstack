import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  FileText,
  KeyRound,
  Lock,
  QrCode,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
} from 'lucide-react';
import { apiDownloadBlob, apiRequest } from '../api.js';
import { getActiveRouteHash } from '../securityRoutes.js';
import { KpiCard, Panel, SearchBar, btnEmerald, inputCls } from './UiParts.jsx';

const NIVEL_BADGE = {
  INFO: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  ADVERTENCIA: 'bg-amber-50 text-amber-800 border-amber-200',
  CRITICO: 'bg-rose-50 text-rose-700 border-rose-200',
};

export default function SeguridadView({ token, onNotify }) {
  const [estadoSeguridad, setEstadoSeguridad] = useState(null);
  const [cargando, setCargando] = useState(false);
  const [busqueda, setBusqueda] = useState('');
  const [filtroNivel, setFiltroNivel] = useState('TODOS');
  const [info2fa, setInfo2fa] = useState(null);
  const [setup2fa, setSetup2fa] = useState(null);
  const [pin2fa, setPin2fa] = useState('');
  const [claveDesactivar, setClaveDesactivar] = useState('');

  const cargarSeguridad = useCallback(async () => {
    if (!token) return;
    setCargando(true);
    try {
      const [data, est2fa] = await Promise.all([
        apiRequest('/seguridad/estado/', { token }),
        apiRequest('/seguridad/2fa/estado/', { token }).catch(() => null),
      ]);
      setEstadoSeguridad(data);
      if (est2fa) setInfo2fa(est2fa);
    } catch (err) {
      onNotify?.('error', err.message);
    } finally {
      setCargando(false);
    }
  }, [token, onNotify]);

  async function iniciarConfiguracion2FA() {
    try {
      const res = await apiRequest('/seguridad/2fa/configurar/', { method: 'POST', token });
      setSetup2fa(res);
      setPin2fa('');
      onNotify?.('ok', 'Llave TOTP generada. Escanea el código QR con Google o Microsoft Authenticator.');
    } catch (err) {
      onNotify?.('error', err.message);
    }
  }

  async function confirmarActivacion2FA(e) {
    e.preventDefault();
    try {
      await apiRequest('/seguridad/2fa/activar/', { method: 'POST', token, body: { codigo: pin2fa } });
      setSetup2fa(null);
      setPin2fa('');
      onNotify?.('ok', 'Segundo Factor (2FA TOTP) activado en tu cuenta Root.');
      cargarSeguridad();
    } catch (err) {
      onNotify?.('error', err.message);
    }
  }

  async function desactivar2FA(e) {
    e.preventDefault();
    try {
      await apiRequest('/seguridad/2fa/desactivar/', {
        method: 'POST',
        token,
        body: { password: claveDesactivar, codigo: claveDesactivar },
      });
      setClaveDesactivar('');
      onNotify?.('ok', 'Segundo Factor (2FA) desactivado correctamente.');
      cargarSeguridad();
    } catch (err) {
      onNotify?.('error', err.message);
    }
  }

  useEffect(() => {
    cargarSeguridad();
    const t = setInterval(() => {
      if (document.visibilityState === 'visible') {
        cargarSeguridad();
      }
    }, 10000);
    return () => clearInterval(t);
  }, [cargarSeguridad]);

  async function exportarBitacora(formato) {
    try {
      const endpoint =
        formato === 'excel'
          ? '/reportes/exportar-excel/?modulo=auditoria'
          : '/reportes/exportar-pdf/?modulo=auditoria';
      const res = await apiDownloadBlob(endpoint, {
        token,
        fallbackFilename: `auditoria_seguridad.${formato === 'excel' ? 'xlsx' : 'pdf'}`,
      });
      onNotify?.('ok', `Bitácora exportada: ${res.filename}`);
      cargarSeguridad();
    } catch (err) {
      onNotify?.('error', err.message);
    }
  }

  const resumen = estadoSeguridad?.resumen || {};
  const controles = estadoSeguridad?.controles || [];
  const auditoria = (estadoSeguridad?.auditoria || []).filter((ev) => {
    if (filtroNivel !== 'TODOS' && ev.nivel !== filtroNivel) return false;
    if (!busqueda.trim()) return true;
    const q = busqueda.toLowerCase();
    return (
      ev.accion.toLowerCase().includes(q) ||
      ev.actor.toLowerCase().includes(q) ||
      ev.ruta.toLowerCase().includes(q) ||
      ev.categoria_display.toLowerCase().includes(q)
    );
  });

  const activeHash = getActiveRouteHash();

  return (
    <div className="space-y-6">
      <div className="bg-gradient-to-r from-[#0b1120] via-slate-900 to-emerald-950 text-white rounded-3xl p-5 sm:p-6 border border-emerald-500/20 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="inline-flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-emerald-400">
            <KeyRound className="w-3.5 h-3.5" />
            Sello Criptográfico Activo en Barra de Dominio
          </div>
          <p className="font-mono text-xs sm:text-sm text-emerald-200 break-all">
            /s/{activeHash || 'generando-sello-sha256'}
          </p>
          <p className="text-xs text-slate-300">
            Si cualquier usuario escribe manualmente otra ruta o sección en el dominio y presiona Enter, se bloquea con
            vista HTTP 404 y queda registrado aquí.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => exportarBitacora('excel')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-xs font-bold text-white cursor-pointer"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" /> Excel Auditoría
          </button>
          <button
            type="button"
            onClick={() => exportarBitacora('pdf')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white/10 hover:bg-white/20 text-xs font-bold text-white border border-white/15 cursor-pointer"
          >
            <FileText className="w-3.5 h-3.5" /> PDF Auditoría
          </button>
          <button
            type="button"
            onClick={cargarSeguridad}
            disabled={cargando}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white/10 hover:bg-white/20 text-xs font-bold text-white border border-white/15 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${cargando ? 'animate-spin' : ''}`} /> Refrescar
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KpiCard
          title="Eventos Auditados"
          value={resumen.total_eventos ?? 0}
          subtitle="Trazabilidad inmutable en BD"
          icon={ShieldCheck}
          tone="emerald"
        />
        <KpiCard
          title="Rutas 404 / WAF Bloqueadas"
          value={resumen.rutas_404_bloqueadas ?? 0}
          subtitle="Intentos directos por URL"
          icon={Lock}
          tone="info"
        />
        <KpiCard
          title="Fallos de Autenticación"
          value={resumen.intentos_login_fallidos ?? 0}
          subtitle="Protegido anti fuerza bruta"
          icon={AlertTriangle}
          tone="purple"
        />
        <KpiCard
          title="Alertas Nivel Crítico"
          value={resumen.alertas_criticas ?? 0}
          subtitle="Bloqueos binarios / WAF / Lockout"
          icon={ShieldAlert}
          tone="danger"
          highlightRed={(resumen.alertas_criticas || 0) > 0}
        />
      </div>

      <Panel
        title="Segundo Factor de Autenticación (2FA TOTP — RFC 6238)"
        subtitle="Compatible con Google Authenticator y Microsoft Authenticator para blindar el acceso Root"
        icon={Smartphone}
      >
        <div className="p-5 space-y-4">
          {info2fa?.habilitado ? (
            <form onSubmit={desactivar2FA} className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-emerald-50/70 border border-emerald-200 rounded-2xl p-4">
              <div className="space-y-1">
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-600 text-white">
                  <CheckCircle2 className="w-3.5 h-3.5" /> 2FA ACTIVO ({info2fa.secreto_enmascarado})
                </span>
                <p className="text-xs text-slate-700">
                  Cada inicio de sesión Root exige el PIN dinámico de 6 dígitos que rota cada 30 segundos.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="password"
                  required
                  placeholder="PIN 2FA o contraseña Root"
                  value={claveDesactivar}
                  onChange={(e) => setClaveDesactivar(e.target.value)}
                  className={`${inputCls} bg-white w-48`}
                />
                <button
                  type="submit"
                  className="px-3.5 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold whitespace-nowrap cursor-pointer"
                >
                  Desactivar 2FA
                </button>
              </div>
            </form>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-50 border border-slate-200 rounded-2xl p-4">
                <p className="text-xs text-slate-700">
                  Activa el segundo factor criptográfico TOTP para requerir un código temporal de 6 dígitos al iniciar sesión como Administrador.
                </p>
                <button type="button" onClick={iniciarConfiguracion2FA} className={btnEmerald}>
                  <QrCode className="w-4 h-4" /> Generar Código QR 2FA
                </button>
              </div>

              {setup2fa && (
                <form onSubmit={confirmarActivacion2FA} className="rounded-2xl border border-emerald-200 bg-emerald-50/40 p-4 flex flex-col sm:flex-row items-center gap-5">
                  <img
                    src={setup2fa.qr_svg_data_uri}
                    alt="Código QR 2FA"
                    className="w-36 h-36 rounded-2xl bg-white p-2 border border-slate-200 shrink-0"
                  />
                  <div className="flex-1 space-y-2.5 w-full">
                    <p className="text-xs font-bold text-slate-900">
                      1. Escanea el QR en Google Authenticator o ingresa la llave manual:
                    </p>
                    <p className="font-mono text-xs bg-white px-3 py-1.5 rounded-xl border border-slate-200 text-emerald-800 select-all">
                      {setup2fa.secreto_base32}
                    </p>
                    <div className="flex flex-col sm:flex-row gap-2 pt-1">
                      <input
                        type="text"
                        inputMode="numeric"
                        pattern="[0-9]{6}"
                        maxLength={6}
                        required
                        placeholder="Código de 6 dígitos (ej: 123456)"
                        value={pin2fa}
                        onChange={(e) => setPin2fa(e.target.value)}
                        className={`${inputCls} bg-white font-mono`}
                      />
                      <button type="submit" className={`${btnEmerald} whitespace-nowrap`}>
                        Confirmar y Activar 2FA
                      </button>
                    </div>
                  </div>
                </form>
              )}
            </div>
          )}
        </div>
      </Panel>

      <Panel
        title="Capas de Defensa Activas en PetCare Cloud"
        subtitle="Controles técnicos verificados en Frontend SPA, API DRF y Servidor"
        icon={ShieldCheck}
      >
        <div className="p-5 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5">
          {controles.map((c) => (
            <div key={c.nombre} className="rounded-2xl border border-slate-200 p-4 bg-slate-50/60 space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-slate-900">{c.nombre}</span>
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                  <CheckCircle2 className="w-3 h-3" /> {c.estado}
                </span>
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">{c.descripcion}</p>
            </div>
          ))}
        </div>
      </Panel>

      <Panel
        title={`Bitácora de Auditoría y Eventos (${auditoria.length})`}
        subtitle="Registro cronológico de accesos, bloqueos 404, exportaciones y validación de archivos"
        icon={ShieldAlert}
        action={
          <div className="flex flex-wrap items-center gap-2">
            {['TODOS', 'INFO', 'ADVERTENCIA', 'CRITICO'].map((niv) => (
              <button
                key={niv}
                type="button"
                onClick={() => setFiltroNivel(niv)}
                className={`text-[11px] px-2.5 py-1 rounded-lg font-semibold border cursor-pointer ${
                  filtroNivel === niv
                    ? 'bg-slate-900 text-white border-slate-900'
                    : 'bg-white text-slate-600 border-slate-200 hover:bg-slate-50'
                }`}
              >
                {niv}
              </button>
            ))}
            <SearchBar value={busqueda} onChange={setBusqueda} placeholder="Filtrar acción, IP o usuario..." />
          </div>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50/80 text-[11px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">Fecha / Hora</th>
                <th className="px-4 py-3">Nivel</th>
                <th className="px-4 py-3">Categoría</th>
                <th className="px-4 py-3">Actor / IP</th>
                <th className="px-4 py-3">Ruta</th>
                <th className="px-4 py-3">Acción y Detalle</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {auditoria.map((ev) => (
                <tr key={ev.id} className="hover:bg-slate-50/80">
                  <td className="px-4 py-3 font-mono text-xs text-slate-700 whitespace-nowrap">
                    {new Date(ev.creado_en).toLocaleString('es-CL')}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${
                        NIVEL_BADGE[ev.nivel] || NIVEL_BADGE.INFO
                      }`}
                    >
                      {ev.nivel}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-xs font-semibold text-slate-700">{ev.categoria_display}</td>
                  <td className="px-4 py-3">
                    <div className="font-mono text-xs font-semibold text-slate-900">{ev.actor}</div>
                    <div className="font-mono text-[11px] text-slate-400">{ev.ip_origen}</div>
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-600 max-w-[180px] truncate" title={ev.ruta}>
                    {ev.ruta}
                  </td>
                  <td className="px-4 py-3">
                    <div className="text-xs font-semibold text-slate-900">{ev.accion}</div>
                    {ev.detalle && <div className="text-[11px] text-slate-500 mt-0.5">{ev.detalle}</div>}
                  </td>
                </tr>
              ))}
              {auditoria.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-400">
                    No hay eventos que coincidan con el filtro seleccionado.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
