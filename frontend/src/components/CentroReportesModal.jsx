import { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  Download,
  FileSpreadsheet,
  FileText,
  FileUp,
  Lock,
  ShieldCheck,
  X,
} from 'lucide-react';
import { apiDownloadBlob, apiRequest, apiUploadFile } from '../api.js';
import { btnEmerald, inputCls } from './UiParts.jsx';

const OPCIONES_REPORTE = [
  {
    id: 'consolidado',
    label: 'Consolidado Completo (Multi-Hoja / Ejecutivo)',
    desc: 'Incluye todos los módulos autorizados para tu rol con portada ejecutiva de KPIs.',
    adminOnly: false,
  },
  {
    id: 'pacientes',
    label: 'Tutores y Pacientes',
    desc: 'RUT validado, contacto, especie, raza, peso actual y microchip ISO.',
    adminOnly: false,
  },
  {
    id: 'agenda',
    label: 'Agenda Médica y Asistencia',
    desc: 'Citas programadas, asistencias, especialistas y motivos de consulta.',
    adminOnly: false,
  },
  {
    id: 'fichas',
    label: 'Fichas Clínicas y Dispensaciones',
    desc: 'Signos vitales, diagnósticos, tratamientos y lotes FEFO entregados.',
    adminOnly: false,
  },
  {
    id: 'farmacia',
    label: 'Inventario Farmacia FEFO',
    desc: 'Lotes ordenados por vencimiento, stock crítico y valorización en CLP ($#,##0).',
    adminOnly: false,
  },
  {
    id: 'cobros',
    label: 'Finanzas, Cuentas y Transbank Webpay',
    desc: 'Detalle de cobros clínicos, órdenes de compra, recaudación y saldos pendientes.',
    adminOnly: true,
  },
  {
    id: 'personal',
    label: 'Nómina de Personal y Asistencias',
    desc: 'Usuarios, especialistas, WhatsApp institucional, licencias, vacaciones y bajas.',
    adminOnly: true,
  },
  {
    id: 'auditoria',
    label: 'Bitácora de Ciberseguridad y Auditoría',
    desc: 'Eventos de seguridad, bloqueos 404, intentos de login y exportaciones.',
    adminOnly: true,
  },
];

export default function CentroReportesModal({
  abierto,
  tabInicial = 'exportar',
  moduloSugerido = 'consolidado',
  token,
  isAdmin = false,
  mascotas = [],
  onClose,
  onNotify,
  onReload,
}) {
  const [tab, setTab] = useState(tabInicial);
  const [moduloSel, setModuloSel] = useState('consolidado');
  const [descargando, setDescargando] = useState('');
  const [ultimoHash, setUltimoHash] = useState(null);

  const [archivoPdf, setArchivoPdf] = useState(null);
  const [tituloPdf, setTituloPdf] = useState('');
  const [mascotaId, setMascotaId] = useState('');
  const [anexarObs, setAnexarObs] = useState(true);
  const [subiendoPdf, setSubiendoPdf] = useState(false);
  const [ultimoPdfImportado, setUltimoPdfImportado] = useState(null);
  const [historialPdfs, setHistorialPdfs] = useState([]);

  const [tipoExcelImport, setTipoExcelImport] = useState('farmacia');
  const [archivoExcel, setArchivoExcel] = useState(null);
  const [importandoExcel, setImportandoExcel] = useState(false);
  const [resumenExcel, setResumenExcel] = useState(null);

  const opcionesVisibles = OPCIONES_REPORTE.filter((o) => !o.adminOnly || isAdmin);

  useEffect(() => {
    if (abierto) {
      setTab(tabInicial);
      const mapModulo = {
        resumen: 'consolidado',
        pacientes: 'pacientes',
        agenda: 'agenda',
        fichas: 'fichas',
        recordatorios: 'agenda',
        farmacia: 'farmacia',
        cobros: isAdmin ? 'cobros' : 'consolidado',
        usuarios: isAdmin ? 'personal' : 'consolidado',
        seguridad: isAdmin ? 'auditoria' : 'consolidado',
      };
      setModuloSel(mapModulo[moduloSugerido] || 'consolidado');
    }
  }, [abierto, tabInicial, moduloSugerido, isAdmin]);

  const cargarDocumentosPdf = useCallback(async () => {
    if (!token) return;
    try {
      const lista = await apiRequest('/documentos-pdf/', { token });
      setHistorialPdfs(Array.isArray(lista) ? lista : []);
    } catch {
      // ignore background fetch errors
    }
  }, [token]);

  useEffect(() => {
    if (abierto && tab === 'importar') {
      cargarDocumentosPdf();
    }
  }, [abierto, tab, cargarDocumentosPdf]);

  if (!abierto) return null;

  async function ejecutarExportacion(formato) {
    setDescargando(formato);
    setUltimoHash(null);
    try {
      const endpoint =
        formato === 'excel'
          ? `/reportes/exportar-excel/?modulo=${encodeURIComponent(moduloSel)}`
          : `/reportes/exportar-pdf/?modulo=${encodeURIComponent(moduloSel)}`;
      const ext = formato === 'excel' ? 'xlsx' : 'pdf';
      const res = await apiDownloadBlob(endpoint, {
        token,
        fallbackFilename: `petcare_${moduloSel}.${ext}`,
      });
      setUltimoHash({ formato: formato.toUpperCase(), filename: res.filename, sha256: res.sha256 });
      onNotify?.('ok', `Reporte ${res.filename} generado y descargado correctamente.`);
    } catch (err) {
      onNotify?.('error', err.message);
    } finally {
      setDescargando('');
    }
  }

  async function handleImportarPdf(e) {
    e.preventDefault();
    if (!archivoPdf) {
      onNotify?.('error', 'Selecciona un archivo .pdf válido.');
      return;
    }
    setSubiendoPdf(true);
    try {
      const creado = await apiUploadFile('/reportes/importar-pdf/', {
        token,
        file: archivoPdf,
        fieldName: 'archivo',
        extraFields: {
          titulo: tituloPdf.trim(),
          mascota_id: mascotaId,
          anexar_observaciones: anexarObs ? '1' : '0',
        },
      });
      setUltimoPdfImportado(creado);
      setArchivoPdf(null);
      setTituloPdf('');
      onNotify?.('ok', `PDF "${creado.titulo}" verificado (${creado.paginas} pág.) e importado sin amenazas.`);
      await cargarDocumentosPdf();
      if (mascotaId && anexarObs) {
        await onReload?.();
      }
    } catch (err) {
      onNotify?.('error', err.message);
    } finally {
      setSubiendoPdf(false);
    }
  }

  async function descargarPdfImportado(doc) {
    try {
      await apiDownloadBlob(`/documentos-pdf/${doc.id}/descargar/`, {
        token,
        fallbackFilename: doc.nombre_original || `documento_${doc.id}.pdf`,
      });
    } catch (err) {
      onNotify?.('error', err.message);
    }
  }

  async function descargarPlantilla(tipo) {
    try {
      await apiDownloadBlob(`/reportes/plantilla-excel/?tipo=${encodeURIComponent(tipo)}`, {
        token,
        fallbackFilename: `plantilla_petcare_${tipo}.xlsx`,
      });
      onNotify?.('ok', `Plantilla oficial Excel (${tipo}) descargada.`);
    } catch (err) {
      onNotify?.('error', err.message);
    }
  }

  async function handleImportarExcelMasivo(e) {
    e.preventDefault();
    if (!archivoExcel) {
      onNotify?.('error', 'Selecciona un archivo .xlsx válido.');
      return;
    }
    setImportandoExcel(true);
    setResumenExcel(null);
    try {
      const res = await apiUploadFile('/reportes/importar-excel/', {
        token,
        file: archivoExcel,
        fieldName: 'archivo',
        extraFields: { tipo: tipoExcelImport },
      });
      setResumenExcel(res);
      setArchivoExcel(null);
      onNotify?.('ok', `Carga masiva Excel completada: ${res.creados} creados y ${res.actualizados} actualizados.`);
      await onReload?.();
    } catch (err) {
      onNotify?.('error', err.message);
    } finally {
      setImportandoExcel(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/70 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white w-full max-w-3xl rounded-3xl shadow-2xl border border-slate-200 overflow-hidden max-h-[90vh] flex flex-col">
        <div className="bg-[#0b1120] text-white px-6 py-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex items-center justify-center">
              <FileSpreadsheet className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold">Centro Oficial de Reportes Excel y Documentos PDF</h2>
              <p className="text-xs text-slate-300">
                Exportación ordenada con sello SHA-256 e importación segura de PDFs clínicos
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-xl text-slate-400 hover:text-white hover:bg-white/10 cursor-pointer"
            aria-label="Cerrar ventana"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="px-6 pt-4 border-b border-slate-200 flex gap-2 bg-slate-50/70">
          <button
            type="button"
            onClick={() => setTab('exportar')}
            className={`px-4 py-2.5 text-xs font-bold rounded-t-xl border-b-2 transition cursor-pointer flex items-center gap-2 ${
              tab === 'exportar'
                ? 'border-emerald-600 text-emerald-700 bg-white'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <Download className="w-4 h-4" />
            Exportar a Excel (.xlsx) y PDF (.pdf)
          </button>
          <button
            type="button"
            onClick={() => setTab('importar')}
            className={`px-4 py-2.5 text-xs font-bold rounded-t-xl border-b-2 transition cursor-pointer flex items-center gap-2 ${
              tab === 'importar'
                ? 'border-emerald-600 text-emerald-700 bg-white'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <FileUp className="w-4 h-4" />
            Importar PDF (.pdf)
          </button>
          <button
            type="button"
            onClick={() => setTab('excel_masivo')}
            className={`px-4 py-2.5 text-xs font-bold rounded-t-xl border-b-2 transition cursor-pointer flex items-center gap-2 ${
              tab === 'excel_masivo'
                ? 'border-emerald-600 text-emerald-700 bg-white'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <FileSpreadsheet className="w-4 h-4" />
            Carga Masiva Excel (.xlsx)
          </button>
        </div>

        <div className="p-6 overflow-y-auto space-y-5">
          {tab === 'exportar' ? (
            <>
              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-slate-500 mb-2.5">
                  1. Selecciona los datos a estructurar
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {opcionesVisibles.map((op) => {
                    const activo = moduloSel === op.id;
                    return (
                      <button
                        key={op.id}
                        type="button"
                        onClick={() => setModuloSel(op.id)}
                        className={`text-left p-3.5 rounded-2xl border transition cursor-pointer ${
                          activo
                            ? 'border-emerald-500 bg-emerald-50/60 ring-2 ring-emerald-500/20'
                            : 'border-slate-200 hover:border-slate-300 bg-white'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-bold text-slate-900">{op.label}</span>
                          {op.adminOnly && (
                            <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full bg-violet-100 text-violet-700">
                              <Lock className="w-2.5 h-2.5" /> Root
                            </span>
                          )}
                        </div>
                        <p className="text-[11px] text-slate-500 mt-1 leading-snug">{op.desc}</p>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-2xl bg-slate-50 border border-slate-200 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="text-xs text-slate-600 space-y-1">
                  <p className="font-bold text-slate-800">Formato Corporativo Ordenado Incluido:</p>
                  <p>
                    Encabezados congelados, autofiltros, columnas autoajustadas, moneda chilena{' '}
                    <code className="font-mono text-emerald-700">$#,##0</code>, semáforo de estados y KPIs.
                  </p>
                </div>
                <div className="flex flex-wrap sm:flex-nowrap gap-2.5 shrink-0">
                  <button
                    type="button"
                    disabled={Boolean(descargando)}
                    onClick={() => ejecutarExportacion('excel')}
                    className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-sm cursor-pointer disabled:opacity-60"
                  >
                    <FileSpreadsheet className="w-4 h-4" />
                    {descargando === 'excel' ? 'Generando Excel...' : 'Exportar Excel (.xlsx)'}
                  </button>
                  <button
                    type="button"
                    disabled={Boolean(descargando)}
                    onClick={() => ejecutarExportacion('pdf')}
                    className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold shadow-sm cursor-pointer disabled:opacity-60"
                  >
                    <FileText className="w-4 h-4" />
                    {descargando === 'pdf' ? 'Generando PDF...' : 'Exportar PDF (.pdf)'}
                  </button>
                </div>
              </div>

              {ultimoHash && (
                <div className="rounded-2xl bg-emerald-50 border border-emerald-200 p-3.5 text-xs text-emerald-900 flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <div className="min-w-0">
                    <p className="font-bold">
                      Archivo {ultimoHash.formato} descargado: <span className="font-mono">{ultimoHash.filename}</span>
                    </p>
                    {ultimoHash.sha256 && (
                      <p className="font-mono text-[11px] text-emerald-700 break-all mt-0.5">
                        Sello SHA-256: {ultimoHash.sha256}
                      </p>
                    )}
                  </div>
                </div>
              )}
            </>
          ) : tab === 'excel_masivo' ? (
            <div className="space-y-4">
              <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 space-y-3">
                <p className="text-xs font-bold text-slate-800">
                  1. Descarga la plantilla oficial Excel (.xlsx) con validaciones listas:
                </p>
                <div className="flex flex-wrap gap-2.5">
                  <button
                    type="button"
                    onClick={() => descargarPlantilla('farmacia')}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-slate-300 hover:bg-slate-100 text-xs font-bold text-slate-800 cursor-pointer"
                  >
                    <Download className="w-3.5 h-3.5 text-emerald-600" /> Plantilla Farmacia FEFO (.xlsx)
                  </button>
                  <button
                    type="button"
                    onClick={() => descargarPlantilla('pacientes')}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-slate-300 hover:bg-slate-100 text-xs font-bold text-slate-800 cursor-pointer"
                  >
                    <Download className="w-3.5 h-3.5 text-emerald-600" /> Plantilla Tutores y Pacientes (.xlsx)
                  </button>
                </div>
              </div>

              <form onSubmit={handleImportarExcelMasivo} className="rounded-2xl border border-slate-200 p-4 space-y-3.5">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Destino de Carga Masiva</label>
                    <select
                      value={tipoExcelImport}
                      onChange={(e) => setTipoExcelImport(e.target.value)}
                      className={inputCls}
                    >
                      <option value="farmacia">Inventario de Lotes Farmacia FEFO</option>
                      <option value="pacientes">Directorio de Tutores y Pacientes</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Archivo Excel (.xlsx)</label>
                    <input
                      type="file"
                      accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                      required
                      onChange={(e) => setArchivoExcel(e.target.files?.[0] || null)}
                      className={`${inputCls} file:mr-2 file:px-3 file:py-1 file:rounded-lg file:border-0 file:bg-slate-900 file:text-white file:text-xs file:font-semibold`}
                    />
                  </div>
                </div>
                <div className="flex justify-end">
                  <button type="submit" disabled={importandoExcel} className={btnEmerald}>
                    <FileUp className="w-4 h-4" />
                    {importandoExcel ? 'Procesando filas...' : 'Validar e Importar Excel (.xlsx)'}
                  </button>
                </div>
              </form>

              {resumenExcel && (
                <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4 text-xs space-y-1.5">
                  <p className="font-bold text-emerald-900">
                    Resultado Carga ({resumenExcel.tipo}): {resumenExcel.creados} creados · {resumenExcel.actualizados} actualizados
                  </p>
                  {resumenExcel.errores?.length > 0 && (
                    <ul className="list-disc pl-5 text-rose-700 space-y-0.5">
                      {resumenExcel.errores.map((er, i) => (
                        <li key={i}>{er}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-5">
              <form onSubmit={handleImportarPdf} className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 bg-slate-50 p-4 rounded-2xl border border-slate-200">
                <div className="sm:col-span-2 flex items-center gap-2 text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 px-3 py-2 rounded-xl">
                  <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
                  <span>
                    Escaneo de ciberseguridad automático: valida cabecera real <code className="font-mono">%PDF-</code>,
                    bloquea scripts <code className="font-mono">/JavaScript</code> y extrae el texto clínico.
                  </span>
                </div>

                <div className="sm:col-span-2">
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Archivo PDF (.pdf, máx. 10 MB)</label>
                  <input
                    type="file"
                    accept="application/pdf,.pdf"
                    required
                    onChange={(e) => setArchivoPdf(e.target.files?.[0] || null)}
                    className={`${inputCls} bg-white file:mr-3 file:px-3 file:py-1 file:rounded-lg file:border-0 file:bg-emerald-600 file:text-white file:text-xs file:font-semibold`}
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Título del Documento</label>
                  <input
                    type="text"
                    placeholder="Ej: Hemograma Laboratorio Externo"
                    value={tituloPdf}
                    onChange={(e) => setTituloPdf(e.target.value)}
                    className={`${inputCls} bg-white`}
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Asociar a Paciente (opcional)</label>
                  <select
                    value={mascotaId}
                    onChange={(e) => setMascotaId(e.target.value)}
                    className={`${inputCls} bg-white`}
                  >
                    <option value="">Documento general de clínica</option>
                    {mascotas.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.nombre} ({m.especie} · Tutor: {m.tutor_nombre || `#${m.tutor}`})
                      </option>
                    ))}
                  </select>
                </div>

                {mascotaId && (
                  <label className="sm:col-span-2 inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={anexarObs}
                      onChange={(e) => setAnexarObs(e.target.checked)}
                      className="rounded border-slate-300 text-emerald-600"
                    />
                    <span>Anexar resumen del texto extraído del PDF a las observaciones clínicas del paciente</span>
                  </label>
                )}

                <div className="sm:col-span-2 flex justify-end">
                  <button type="submit" disabled={subiendoPdf} className={btnEmerald}>
                    <FileUp className="w-4 h-4" />
                    {subiendoPdf ? 'Escaneando e importando...' : 'Escanear e Importar PDF'}
                  </button>
                </div>
              </form>

              {ultimoPdfImportado && (
                <div className="rounded-2xl border border-emerald-200 bg-emerald-50/60 p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-bold text-emerald-900">
                      Importado: {ultimoPdfImportado.titulo} ({ultimoPdfImportado.paginas} pág.)
                    </p>
                    <span className="text-[10px] font-mono font-bold px-2.5 py-0.5 rounded-full bg-emerald-600 text-white">
                      {ultimoPdfImportado.escaneo_seguridad}
                    </span>
                  </div>
                  <p className="text-[11px] font-mono text-slate-600 break-all">
                    SHA-256: {ultimoPdfImportado.sha256_hash}
                  </p>
                  {ultimoPdfImportado.texto_extraido && (
                    <div className="bg-white rounded-xl border border-emerald-200 p-3 text-xs text-slate-700 max-h-32 overflow-y-auto whitespace-pre-wrap">
                      {ultimoPdfImportado.texto_extraido.slice(0, 700)}
                    </div>
                  )}
                </div>
              )}

              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                  Documentos PDF Importados y Verificados ({historialPdfs.length})
                </h3>
                <div className="border border-slate-200 rounded-2xl overflow-hidden">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-slate-50 text-slate-500 uppercase text-[10px]">
                      <tr>
                        <th className="px-3.5 py-2.5">Documento</th>
                        <th className="px-3.5 py-2.5">Paciente</th>
                        <th className="px-3.5 py-2.5">Págs.</th>
                        <th className="px-3.5 py-2.5">Seguridad</th>
                        <th className="px-3.5 py-2.5 text-right">Acción</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {historialPdfs.slice(0, 8).map((doc) => (
                        <tr key={doc.id} className="hover:bg-slate-50">
                          <td className="px-3.5 py-2.5 font-semibold text-slate-800">{doc.titulo}</td>
                          <td className="px-3.5 py-2.5 text-slate-600">{doc.mascota_nombre}</td>
                          <td className="px-3.5 py-2.5 font-mono">{doc.paginas}</td>
                          <td className="px-3.5 py-2.5">
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                              {doc.escaneo_seguridad}
                            </span>
                          </td>
                          <td className="px-3.5 py-2.5 text-right">
                            <button
                              type="button"
                              onClick={() => descargarPdfImportado(doc)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 hover:bg-slate-100 font-semibold text-slate-700 cursor-pointer"
                            >
                              <Download className="w-3 h-3" /> Descargar
                            </button>
                          </td>
                        </tr>
                      ))}
                      {historialPdfs.length === 0 && (
                        <tr>
                          <td colSpan={5} className="px-4 py-6 text-center text-slate-400">
                            Aún no hay documentos PDF importados.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
