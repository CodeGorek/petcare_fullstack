import { useEffect, useRef, useState } from 'react';
import {
  Activity,
  BedDouble,
  CheckCircle2,
  Eraser,
  FileSignature,
  HeartPulse,
  PenTool,
  Plus,
  QrCode,
  ShieldAlert,
} from 'lucide-react';
import { apiDownloadBlob, apiRequest, validarRutChileno } from '../api.js';
import { KpiCard, Panel, btnEmerald, inputCls } from './UiParts.jsx';

const ZONA_BADGE = {
  CANILES: 'bg-sky-50 text-sky-700 border-sky-200',
  GATIL: 'bg-violet-50 text-violet-700 border-violet-200',
  UCI: 'bg-rose-50 text-rose-700 border-rose-200',
  AISLAMIENTO: 'bg-amber-50 text-amber-800 border-amber-200',
};

export default function HospitalizacionConsentimientosView({
  token,
  caniles = [],
  mascotas = [],
  veterinarios = [],
  consentimientos = [],
  onCreate,
  onNotify,
  onReload,
}) {
  const [busy, setBusy] = useState(false);
  const [hospForm, setHospForm] = useState({
    canil: '',
    mascota: '',
    veterinario: '',
    nivel_cuidado: 'OBSERVACION',
    motivo_ingreso: '',
    protocolo_medicacion: '',
    fluidoterapia_dieta: '',
    signos_vitales: 'FC 105 lpm · FR 24 rpm · T° 38.6 °C',
  });

  const [consForm, setConsForm] = useState({
    mascota: '',
    veterinario: '',
    procedimiento: '',
    nombre_firmante: '',
    rut_firmante: '',
    autoriza_examenes_previos: true,
  });
  const [rutError, setRutError] = useState('');
  const [hayTrazo, setHayTrazo] = useState(false);
  const canvasRef = useRef(null);
  const dibujandoRef = useRef(false);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = '#0f172a';
    ctx.lineWidth = 2.4;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
  }, []);

  function obtenerCoordenadas(e) {
    const canvas = canvasRef.current;
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    const touch = e.touches?.[0] || e.changedTouches?.[0];
    const clientX = touch ? touch.clientX : e.clientX;
    const clientY = touch ? touch.clientY : e.clientY;
    return {
      x: (clientX - rect.left) * scaleX,
      y: (clientY - rect.top) * scaleY,
    };
  }

  function iniciarTrazo(e) {
    e.preventDefault();
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const { x, y } = obtenerCoordenadas(e);
    dibujandoRef.current = true;
    ctx.beginPath();
    ctx.moveTo(x, y);
  }

  function moverTrazo(e) {
    if (!dibujandoRef.current) return;
    e.preventDefault();
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const { x, y } = obtenerCoordenadas(e);
    ctx.lineTo(x, y);
    ctx.stroke();
    if (!hayTrazo) setHayTrazo(true);
  }

  function terminarTrazo() {
    dibujandoRef.current = false;
  }

  function limpiarFirma() {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = '#0f172a';
    ctx.lineWidth = 2.4;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    setHayTrazo(false);
  }

  const canilesLibres = caniles.filter((c) => c.estado === 'DISPONIBLE');
  const ocupadosCount = caniles.filter((c) => c.internacion_activa).length;
  const criticosCount = caniles.filter((c) => c.internacion_activa?.nivel_cuidado === 'CRITICO_UCI').length;
  const aislamientoCount = caniles.filter((c) => c.estado === 'AISLAMIENTO').length;

  async function submitHospitalizacion(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await onCreate(
        '/hospitalizaciones/',
        {
          ...hospForm,
          canil: Number(hospForm.canil),
          mascota: Number(hospForm.mascota),
          veterinario: Number(hospForm.veterinario),
        },
        'Paciente internado correctamente y canil actualizado en el mapa.'
      );
      setHospForm((f) => ({
        ...f,
        canil: '',
        mascota: '',
        motivo_ingreso: '',
        protocolo_medicacion: '',
        fluidoterapia_dieta: '',
      }));
    } finally {
      setBusy(false);
    }
  }

  async function actualizarSignosCanil(internacion) {
    const nuevos = window.prompt('Actualizar signos vitales del paciente:', internacion.signos_vitales || '');
    if (!nuevos || !nuevos.trim()) return;
    setBusy(true);
    try {
      await apiRequest(`/hospitalizaciones/${internacion.id}/`, {
        method: 'PATCH',
        token,
        body: { signos_vitales: nuevos.trim() },
      });
      onNotify?.('ok', `Signos vitales de ${internacion.mascota_nombre} actualizados.`);
      await onReload?.();
    } catch (err) {
      onNotify?.('error', err.message);
    } finally {
      setBusy(false);
    }
  }

  async function darAltaPaciente(internacion) {
    setBusy(true);
    try {
      await apiRequest(`/hospitalizaciones/${internacion.id}/dar-alta/`, {
        method: 'POST',
        token,
        body: { indicaciones_alta: 'Alta clínica otorgada con control ambulatorio.' },
      });
      onNotify?.('ok', `Alta médica registrada para ${internacion.mascota_nombre}. Canil disponible.`);
      await onReload?.();
    } catch (err) {
      onNotify?.('error', err.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitConsentimiento(e) {
    e.preventDefault();
    const rErr = validarRutChileno(consForm.rut_firmante);
    if (rErr) {
      setRutError(rErr);
      return;
    }
    if (!hayTrazo || !canvasRef.current) {
      onNotify?.('error', 'El tutor debe dibujar su firma manuscrita en el recuadro antes de sellar el acta.');
      return;
    }
    setRutError('');
    setBusy(true);
    try {
      const firmaPng = canvasRef.current.toDataURL('image/png');
      const creado = await onCreate(
        '/consentimientos/',
        {
          ...consForm,
          mascota: Number(consForm.mascota),
          veterinario: Number(consForm.veterinario),
          firma_base64: firmaPng,
        },
        'Consentimiento informado firmado y sellado con SHA-256.'
      );
      setConsForm((f) => ({ ...f, procedimiento: '', nombre_firmante: '', rut_firmante: '' }));
      limpiarFirma();
      if (creado?.id) {
        await descargarConsentimientoPdf(creado.id, creado.mascota_nombre);
      }
    } finally {
      setBusy(false);
    }
  }

  async function descargarConsentimientoPdf(id, mascotaNombre = 'paciente') {
    try {
      const res = await apiDownloadBlob(`/consentimientos/${id}/pdf/`, {
        token,
        fallbackFilename: `consentimiento_${mascotaNombre}.pdf`,
      });
      onNotify?.('ok', `Acta legal PDF con firma y código QR descargada: ${res.filename}`);
    } catch (err) {
      onNotify?.('error', err.message);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KpiCard
          title="Caniles Disponibles"
          value={canilesLibres.length}
          subtitle={`De ${caniles.length} boxes clínicos`}
          icon={BedDouble}
          tone="emerald"
        />
        <KpiCard
          title="Pacientes Internados"
          value={ocupadosCount}
          subtitle="Monitoreo horario activo"
          icon={HeartPulse}
          tone="info"
        />
        <KpiCard
          title="Monitoreo Crítico UCI"
          value={criticosCount}
          subtitle={aislamientoCount > 0 ? `${aislamientoCount} en aislamiento` : 'Sin aislados infecciosos'}
          icon={ShieldAlert}
          tone="danger"
          highlightRed={criticosCount > 0}
        />
        <KpiCard
          title="Actas Quirúrgicas Firmadas"
          value={consentimientos.length}
          subtitle="Selladas con firma PNG + QR"
          icon={FileSignature}
          tone="purple"
        />
      </div>

      <Panel
        title="Mapa en Tiempo Real de Caniles, Gatil, UCI y Aislamiento"
        subtitle="Haz clic en un canil libre para asignarlo o gestiona los signos vitales y el alta médica"
        icon={Activity}
      >
        <div className="p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
          {caniles.map((c) => {
            const activa = c.internacion_activa;
            const esCritico = activa?.nivel_cuidado === 'CRITICO_UCI';
            const cardTone = activa
              ? esCritico
                ? 'border-rose-400 bg-rose-50/50 ring-2 ring-rose-500/15'
                : c.zona === 'AISLAMIENTO'
                  ? 'border-amber-400 bg-amber-50/50'
                  : 'border-sky-300 bg-sky-50/40'
              : 'border-emerald-200 bg-emerald-50/30 hover:border-emerald-400';

            return (
              <div
                key={c.id}
                onClick={() => {
                  if (!activa && c.estado === 'DISPONIBLE') {
                    setHospForm((f) => ({ ...f, canil: String(c.id) }));
                  }
                }}
                className={`rounded-2xl border p-4 transition flex flex-col justify-between gap-3 ${cardTone} ${
                  !activa ? 'cursor-pointer' : ''
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-extrabold text-slate-900">{c.codigo}</span>
                    <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${ZONA_BADGE[c.zona] || ZONA_BADGE.CANILES}`}>
                      {c.zona}
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-slate-700 mt-1">{c.nombre}</p>
                  <p className="text-[11px] text-slate-400">Máx. {c.capacidad_kg} kg</p>

                  {activa ? (
                    <div className="mt-3 pt-2.5 border-t border-slate-200/80 space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-extrabold text-slate-900">{activa.mascota_nombre}</span>
                        <span
                          className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                            esCritico ? 'bg-rose-600 text-white' : 'bg-sky-600 text-white'
                          }`}
                        >
                          {activa.nivel_cuidado}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-600 line-clamp-2">{activa.motivo_ingreso}</p>
                      <p className="text-[11px] font-mono text-emerald-800 bg-white/80 px-2 py-1 rounded-lg border border-slate-200">
                        {activa.signos_vitales}
                      </p>
                      <p className="text-[10px] text-slate-500">Medicación: {activa.protocolo_medicacion}</p>
                    </div>
                  ) : (
                    <div className="mt-4 py-3 text-center rounded-xl border border-dashed border-emerald-300 bg-white/70 text-emerald-700 text-xs font-bold">
                      DISPONIBLE · Clic para internar
                    </div>
                  )}
                </div>

                {activa && (
                  <div className="flex gap-1.5 pt-1">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => actualizarSignosCanil(activa)}
                      className="flex-1 py-1.5 px-2 rounded-lg bg-white border border-slate-200 hover:bg-slate-50 text-[11px] font-semibold text-slate-700 cursor-pointer"
                    >
                      Signos
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => darAltaPaciente(activa)}
                      className="flex-1 py-1.5 px-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-[11px] font-bold text-white cursor-pointer"
                    >
                      Dar Alta
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </Panel>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Panel
          title="Ingresar Paciente a Hospitalización"
          subtitle="Asigna box disponible, pauta horaria de fármacos y nivel de monitoreo"
          icon={BedDouble}
        >
          <form onSubmit={submitHospitalizacion} className="p-5 grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-semibold text-slate-600">Canil Disponible</label>
              <select
                className={inputCls}
                required
                value={hospForm.canil}
                onChange={(e) => setHospForm({ ...hospForm, canil: e.target.value })}
              >
                <option value="">Selecciona canil libre...</option>
                {canilesLibres.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.codigo} — {c.nombre} ({c.zona})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs font-semibold text-slate-600">Paciente</label>
              <select
                className={inputCls}
                required
                value={hospForm.mascota}
                onChange={(e) => setHospForm({ ...hospForm, mascota: e.target.value })}
              >
                <option value="">Selecciona mascota...</option>
                {mascotas.filter((m) => m.activo).map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.nombre} ({m.especie} · {m.tutor_nombre})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs font-semibold text-slate-600">Médico Tratante</label>
              <select
                className={inputCls}
                required
                value={hospForm.veterinario}
                onChange={(e) => setHospForm({ ...hospForm, veterinario: e.target.value })}
              >
                <option value="">Selecciona especialista...</option>
                {veterinarios.filter((v) => v.activo).map((v) => (
                  <option key={v.id} value={v.id}>Dr(a). {v.nombre}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs font-semibold text-slate-600">Nivel de Cuidado</label>
              <select
                className={inputCls}
                value={hospForm.nivel_cuidado}
                onChange={(e) => setHospForm({ ...hospForm, nivel_cuidado: e.target.value })}
              >
                <option value="ESTABLE">Estable / Post-Operatorio</option>
                <option value="OBSERVACION">Observación Continua</option>
                <option value="CRITICO_UCI">Crítico / Monitoreo UCI</option>
              </select>
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-semibold text-slate-600">Motivo de Internación</label>
              <input
                className={inputCls}
                required
                placeholder="Ej: Gastroenteritis hemorrágica / Observación post cirugía"
                value={hospForm.motivo_ingreso}
                onChange={(e) => setHospForm({ ...hospForm, motivo_ingreso: e.target.value })}
              />
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-semibold text-slate-600">Protocolo Horario de Medicación</label>
              <input
                className={inputCls}
                required
                placeholder="Ej: Maropitant cada 24h · Ringer Lactato 25 ml/h · Analgesia c/8h"
                value={hospForm.protocolo_medicacion}
                onChange={(e) => setHospForm({ ...hospForm, protocolo_medicacion: e.target.value })}
              />
            </div>
            <div>
              <label className="text-xs font-semibold text-slate-600">Signos Vitales Iniciales</label>
              <input
                className={inputCls}
                required
                value={hospForm.signos_vitales}
                onChange={(e) => setHospForm({ ...hospForm, signos_vitales: e.target.value })}
              />
            </div>
            <div>
              <label className="text-xs font-semibold text-slate-600">Dieta / Fluidoterapia</label>
              <input
                className={inputCls}
                placeholder="Dieta blanda gastrointestinal"
                value={hospForm.fluidoterapia_dieta}
                onChange={(e) => setHospForm({ ...hospForm, fluidoterapia_dieta: e.target.value })}
              />
            </div>
            <div className="sm:col-span-2 flex justify-end pt-1">
              <button disabled={busy} className={btnEmerald}>
                <Plus className="w-4 h-4" /> Internar Paciente en Canil
              </button>
            </div>
          </form>
        </Panel>

        <Panel
          title="Consentimiento Quirúrgico con Firma Digital en Pantalla"
          subtitle="El tutor firma con mouse o pantalla táctil y descarga el acta legal PDF con QR"
          icon={PenTool}
        >
          <form onSubmit={submitConsentimiento} className="p-5 space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-semibold text-slate-600">Paciente</label>
                <select
                  className={inputCls}
                  required
                  value={consForm.mascota}
                  onChange={(e) => {
                    const id = e.target.value;
                    const masc = mascotas.find((x) => String(x.id) === id);
                    setConsForm((f) => ({
                      ...f,
                      mascota: id,
                      nombre_firmante: masc?.tutor_nombre || f.nombre_firmante,
                    }));
                  }}
                >
                  <option value="">Selecciona paciente...</option>
                  {mascotas.filter((m) => m.activo).map((m) => (
                    <option key={m.id} value={m.id}>{m.nombre} ({m.tutor_nombre})</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-xs font-semibold text-slate-600">Cirujano / Especialista</label>
                <select
                  className={inputCls}
                  required
                  value={consForm.veterinario}
                  onChange={(e) => setConsForm({ ...consForm, veterinario: e.target.value })}
                >
                  <option value="">Selecciona profesional...</option>
                  {veterinarios.filter((v) => v.activo).map((v) => (
                    <option key={v.id} value={v.id}>Dr(a). {v.nombre}</option>
                  ))}
                </select>
              </div>
              <div className="sm:col-span-2">
                <label className="text-xs font-semibold text-slate-600">Procedimiento Quirúrgico / Anestésico</label>
                <input
                  className={inputCls}
                  required
                  placeholder="Ej: Ovariohisterectomía bajo anestesia inhalatoria"
                  value={consForm.procedimiento}
                  onChange={(e) => setConsForm({ ...consForm, procedimiento: e.target.value })}
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-slate-600">Nombre Completo Firmante</label>
                <input
                  className={inputCls}
                  required
                  placeholder="Camila Soto"
                  value={consForm.nombre_firmante}
                  onChange={(e) => setConsForm({ ...consForm, nombre_firmante: e.target.value })}
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-slate-600">RUT Firmante (Módulo 11)</label>
                <input
                  className={`${inputCls} ${rutError ? 'border-rose-400' : ''}`}
                  required
                  placeholder="18456789-K"
                  value={consForm.rut_firmante}
                  onChange={(e) => {
                    setConsForm({ ...consForm, rut_firmante: e.target.value });
                    if (rutError) setRutError(validarRutChileno(e.target.value));
                  }}
                />
                {rutError && <p className="text-[11px] text-rose-600 mt-0.5">{rutError}</p>}
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs font-bold text-slate-700">
                  Firma Manuscrita del Tutor (dibuja con mouse o dedo)
                </label>
                <button
                  type="button"
                  onClick={limpiarFirma}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-rose-600 cursor-pointer"
                >
                  <Eraser className="w-3.5 h-3.5" /> Limpiar firma
                </button>
              </div>
              <div className="rounded-2xl border-2 border-dashed border-slate-300 bg-white overflow-hidden">
                <canvas
                  ref={canvasRef}
                  width={520}
                  height={145}
                  onMouseDown={iniciarTrazo}
                  onMouseMove={moverTrazo}
                  onMouseUp={terminarTrazo}
                  onMouseLeave={terminarTrazo}
                  onTouchStart={iniciarTrazo}
                  onTouchMove={moverTrazo}
                  onTouchEnd={terminarTrazo}
                  className="w-full h-32 cursor-crosshair touch-none block"
                />
              </div>
            </div>

            <div className="flex items-center justify-between gap-3 pt-1">
              <label className="inline-flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
                <input
                  type="checkbox"
                  checked={consForm.autoriza_examenes_previos}
                  onChange={(e) => setConsForm({ ...consForm, autoriza_examenes_previos: e.target.checked })}
                  className="rounded border-slate-300 text-emerald-600"
                />
                <span>Autoriza perfil bioquímico prequirúrgico</span>
              </label>
              <button disabled={busy} className={btnEmerald}>
                <CheckCircle2 className="w-4 h-4" /> Firmar y Descargar Acta PDF
              </button>
            </div>
          </form>
        </Panel>
      </div>

      <Panel
        title={`Historial de Consentimientos Quirúrgicos Sellados (${consentimientos.length})`}
        subtitle="Actas legales con firma manuscrita incrustada, sello SHA-256 y código QR verificable"
        icon={FileSignature}
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50/80 text-[11px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">Folio</th>
                <th className="px-4 py-3">Paciente</th>
                <th className="px-4 py-3">Procedimiento</th>
                <th className="px-4 py-3">Tutor Firmante</th>
                <th className="px-4 py-3">Sello SHA-256</th>
                <th className="px-4 py-3 text-right">Acta PDF + QR</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {consentimientos.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50/80">
                  <td className="px-4 py-3 font-mono font-bold text-slate-700">#CON-{String(c.id).padStart(5, '0')}</td>
                  <td className="px-4 py-3 font-semibold text-slate-900">{c.mascota_nombre}</td>
                  <td className="px-4 py-3 text-slate-700">{c.procedimiento}</td>
                  <td className="px-4 py-3 text-xs">
                    <div className="font-semibold text-slate-800">{c.nombre_firmante}</div>
                    <div className="font-mono text-slate-500">{c.rut_firmante}</div>
                  </td>
                  <td className="px-4 py-3 font-mono text-[11px] text-emerald-700">{(c.sha256_sello || '').slice(0, 16)}…</td>
                  <td className="px-4 py-3 text-right">
                    <button
                      type="button"
                      onClick={() => descargarConsentimientoPdf(c.id, c.mascota_nombre)}
                      className="inline-flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-semibold cursor-pointer"
                    >
                      <QrCode className="w-3.5 h-3.5 text-emerald-400" /> Acta PDF + QR
                    </button>
                  </td>
                </tr>
              ))}
              {consentimientos.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-400">
                    Aún no se han firmado consentimientos quirúrgicos digitales.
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
