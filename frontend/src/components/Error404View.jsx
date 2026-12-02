import { AlertOctagon, ArrowLeft, Lock, ShieldAlert, Terminal } from 'lucide-react';
import { BrandMark, btnEmerald } from './UiParts.jsx';

export default function Error404View({ attemptedUrl = '/', reason = '', isAuthenticated = false, onRecover }) {
  return (
    <div className="min-h-screen bg-gradient-to-br from-[#060913] via-[#0b1120] to-[#052e22] flex items-center justify-center p-4 text-slate-100">
      <div className="w-full max-w-xl bg-slate-900/95 border border-rose-500/30 rounded-3xl shadow-2xl shadow-black/60 overflow-hidden backdrop-blur-md">
        <div className="px-7 py-5 bg-slate-950/90 border-b border-white/10 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <BrandMark />
            <div>
              <p className="text-sm font-bold text-white tracking-tight">PetCare Cloud · Escudo de Rutas</p>
              <p className="text-[11px] text-emerald-400 font-medium">Protección de Dominio con Hash SHA-256</p>
            </div>
          </div>
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-mono font-bold bg-rose-500/20 text-rose-300 border border-rose-500/30">
            <AlertOctagon className="w-3.5 h-3.5" />
            HTTP 404
          </span>
        </div>

        <div className="p-7 sm:p-8 space-y-5">
          <div className="flex items-start gap-4">
            <div className="w-14 h-14 rounded-2xl bg-rose-500/15 border border-rose-500/30 text-rose-400 flex items-center justify-center shrink-0">
              <ShieldAlert className="w-7 h-7" />
            </div>
            <div>
              <h1 className="text-xl sm:text-2xl font-extrabold text-white tracking-tight">
                404 — Página o Sección No Encontrada
              </h1>
              <p className="text-sm text-slate-300 mt-1 leading-relaxed">
                {reason ||
                  'La dirección escrita en el navegador no corresponde a una ruta válida o fue bloqueada por el blindaje criptográfico de secciones.'}
              </p>
            </div>
          </div>

          <div className="rounded-2xl bg-slate-950/90 border border-white/10 p-4 space-y-2">
            <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <Terminal className="w-3.5 h-3.5 text-rose-400" />
              Ruta bloqueada e informada a auditoría
            </div>
            <p className="font-mono text-xs sm:text-sm text-rose-300 break-all bg-rose-950/30 px-3 py-2 rounded-xl border border-rose-500/20">
              {attemptedUrl}
            </p>
          </div>

          <div className="rounded-2xl bg-emerald-950/30 border border-emerald-500/25 p-4 flex items-start gap-3 text-xs text-emerald-200/90 leading-relaxed">
            <Lock className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
            <div>
              <span className="font-bold text-emerald-300">Política de Ciberseguridad Activa:</span> En PetCare Cloud las
              secciones internas utilizan sellos dinámicos <code className="font-mono text-emerald-300">/s/&lt;sha256&gt;</code> de un
              solo uso por navegación, impidiendo saltar de un módulo a otro escribiendo en la barra del dominio.
            </div>
          </div>

          <div className="pt-1 flex flex-col sm:flex-row items-center justify-between gap-3">
            <span className="text-[11px] text-slate-400">
              Código de referencia: <span className="font-mono text-slate-300">ERR_PETCARE_404_SEAL</span>
            </span>
            <button onClick={onRecover} className={`${btnEmerald} w-full sm:w-auto py-2.5 px-5`}>
              <ArrowLeft className="w-4 h-4" />
              {isAuthenticated ? 'Volver al Panel Seguro' : 'Ir al Inicio de Sesión'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
