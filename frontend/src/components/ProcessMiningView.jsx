import { useState } from 'react';
import {
  Workflow,
  Upload,
  Play,
  AlertCircle,
  Loader2,
  Clock,
  Layers,
  CheckSquare,
  FileSearch,
  Download,
} from 'lucide-react';
import { downloadCsv, downloadJson } from '../utils/export';

const DEFAULT_DOMAINS = [
  { id: 'client_delivery', label: 'Client Delivery' },
  { id: 'procure_to_pay', label: 'Procure to Pay' },
  { id: 'it_incident', label: 'IT Incident' },
  { id: 'employee_onboarding', label: 'Employee Onboarding' },
];

export default function ProcessMiningView({ apiBase }) {
  const [domainId, setDomainId] = useState('client_delivery');
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);

  async function handleAnalyze(e) {
    e.preventDefault();
    setLoading(true);
    setError('');

    try {
      const form = new FormData();
      form.append('domain_id', domainId);
      if (file) form.append('file', file);

      const res = await fetch(`${apiBase}/api/ps03/analyze`, {
        method: 'POST',
        body: form,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Request failed (${res.status})`);
      }
      setResult(data);
    } catch (err) {
      setError(err.message || 'Failed to run Process Mining analysis.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="space-y-2">
        <span className="inline-flex items-center rounded-full bg-[#D9FFF5] px-3 py-1 text-xs font-medium text-[#1D1E18] ring-1 ring-[#AAD2BA]/60">
          PS-03 · The Unwritten Process
        </span>
        <h1 className="text-3xl font-semibold tracking-tight text-[#1D1E18]">
          SOP Conformance &amp; Bottleneck Engine
        </h1>
        <p className="max-w-2xl text-sm leading-relaxed text-[#1D1E18]/70">
          Select a domain workbook or upload an event log (.xlsx / .csv) to
          inspect process variants, conformance labels, queue bottlenecks, and
          recoverable minutes.
        </p>
      </div>

      {/* Controls */}
      <form onSubmit={handleAnalyze} className="glass-card space-y-5 rounded-2xl p-6">
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-[#1D1E18]/70">
              Domain Workbook
            </label>
            <select
              value={domainId}
              onChange={(e) => setDomainId(e.target.value)}
              className="w-full rounded-xl border border-[#AAD2BA]/60 bg-white/75 px-3 py-2.5 text-sm text-[#1D1E18] focus:border-[#6B8F71] focus:outline-none"
            >
              {DEFAULT_DOMAINS.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-[#1D1E18]/70">
              Event Log (.xlsx or .csv)
            </label>
            <label className="flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-[#AAD2BA] bg-white/60 px-3 py-2 text-sm text-[#1D1E18]/75 hover:bg-white/80">
              <Upload className="h-4 w-4 shrink-0 text-[#6B8F71]" />
              <span className="truncate">{file ? file.name : 'Upload event log (optional)'}</span>
              <input
                type="file"
                accept=".xlsx,.csv"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                className="hidden"
              />
            </label>
          </div>
        </div>

        <div className="flex items-center justify-end">
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl bg-[#6B8F71] px-5 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-[#5c7d62] disabled:opacity-60 cursor-pointer"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Play className="h-4 w-4" />
            )}
            <span>{loading ? 'Running Analysis...' : 'Run Process Analysis'}</span>
          </button>
        </div>
      </form>

      {error && (
        <div
          role="alert"
          className="glass-card flex items-start gap-3 rounded-2xl border border-red-300/70 bg-red-50/70 p-4 text-sm text-red-900"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
          <div>
            <div className="font-semibold">Analysis Error</div>
            <div className="mt-0.5 text-red-800/90">{error}</div>
          </div>
        </div>
      )}

      {result && (
        <div className="space-y-6">
          {/* Export Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs font-medium text-[#1D1E18]/60">
              Domain: <strong className="text-[#1D1E18]">{result.domain}</strong>
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => downloadJson(`ps03-${result.domain || 'report'}.json`, result)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#AAD2BA]/70 bg-white/75 px-3.5 py-2 text-xs font-medium text-[#1D1E18] transition hover:bg-[#D9FFF5]/70 cursor-pointer"
              >
                <Download className="h-3.5 w-3.5 text-[#6B8F71]" />
                <span>Download JSON</span>
              </button>
              <button
                type="button"
                onClick={() =>
                  downloadCsv(
                    `ps03-${result.domain || 'cases'}-scored.csv`,
                    result.conformance_cases || []
                  )
                }
                disabled={!result.conformance_cases?.length}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#6B8F71] px-3.5 py-2 text-xs font-medium text-white transition hover:bg-[#5c7d62] disabled:opacity-50 cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Download CSV</span>
              </button>
            </div>
          </div>
          {/* Warnings */}
          {result.kpis?.warnings?.length > 0 && (
            <div className="space-y-2">
              {result.kpis.warnings.map((w, i) => (
                <div
                  key={i}
                  className="rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-3 text-xs text-amber-900"
                >
                  {w}
                </div>
              ))}
            </div>
          )}

          {/* KPI Tiles */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiTile
              icon={CheckSquare}
              label="Total Cases"
              value={result.kpis?.total_cases ?? 0}
            />
            <KpiTile
              icon={Layers}
              label="Activity Instances"
              value={result.kpis?.total_instances ?? 0}
            />
            <KpiTile
              icon={Workflow}
              label="Distinct Variants"
              value={result.kpis?.distinct_variants ?? 0}
            />
            <KpiTile
              icon={Clock}
              label="Queue Delay Threshold"
              value={`${result.kpis?.queue_delay_min ?? 0} min`}
            />
          </div>

          {/* Standard Route */}
          {result.kpis?.standard_route?.length > 0 && (
            <div className="glass-card rounded-2xl p-6">
              <h2 className="mb-3 text-sm font-semibold text-[#1D1E18]">
                Standard SOP Route
              </h2>
              <div className="flex flex-wrap items-center gap-2">
                {result.kpis.standard_route.map((step, i) => (
                  <span
                    key={i}
                    className="rounded-full bg-[#D9FFF5] px-3 py-1 text-xs font-medium text-[#1D1E18] ring-1 ring-[#AAD2BA]/60"
                  >
                    {i + 1}. {step}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Recoverable-Minutes Savings */}
          <div className="glass-card rounded-2xl p-6">
            <h2 className="mb-4 text-base font-semibold text-[#1D1E18]">
              Recoverable-Minutes Savings
            </h2>
            {result.savings?.length ? (
              <div className="grid gap-3 sm:grid-cols-2">
                {result.savings.map((s, idx) => (
                  <div
                    key={idx}
                    className="rounded-xl border border-[#AAD2BA]/40 bg-white/60 p-4 text-sm"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-[#1D1E18]">
                        {s.issue || `Finding #${idx + 1}`}
                      </span>
                      <span className="rounded-full bg-[#B9F5D8]/80 px-2.5 py-0.5 text-xs font-medium text-[#1D1E18]">
                        {Number(s.minutes || 0).toLocaleString()} min
                      </span>
                    </div>
                    <div className="mt-1 text-xs text-[#1D1E18]/65">
                      {s.n_cases ? `${s.n_cases} cases · ` : ''}
                      {s.label || 'evidence'}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-[#1D1E18]/60">No recoverable-minutes findings.</p>
            )}
          </div>

          {/* Conformance Cases */}
          <div className="glass-card rounded-2xl p-6">
            <h2 className="mb-4 text-base font-semibold text-[#1D1E18]">
              Conformance Cases ({result.conformance_cases?.length ?? 0})
            </h2>
            {result.conformance_cases?.length ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#AAD2BA]/50 text-[#1D1E18]/65">
                      <th className="py-2 pr-4 font-semibold">Case ID</th>
                      <th className="py-2 pr-4 font-semibold">Path</th>
                      <th className="py-2 pr-4 font-semibold">Elapsed (min)</th>
                      <th className="py-2 pr-4 font-semibold">Labels</th>
                      <th className="py-2 font-semibold">Harm Class</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#AAD2BA]/30">
                    {result.conformance_cases.slice(0, 25).map((c, idx) => (
                      <tr key={idx} className="text-[#1D1E18]/85">
                        <td className="py-2.5 pr-4 font-medium">{c.case_id}</td>
                        <td className="py-2.5 pr-4">{c.path}</td>
                        <td className="py-2.5 pr-4">{c.elapsed_minutes ?? '—'}</td>
                        <td className="py-2.5 pr-4">{c.labels || '—'}</td>
                        <td className="py-2.5">{c.harm_class || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-sm text-[#1D1E18]/60">No conformance cases to display.</p>
            )}
          </div>

          {/* Evidence Ledger */}
          <div className="glass-card rounded-2xl p-6">
            <div className="mb-4 flex items-center gap-2">
              <FileSearch className="h-4 w-4 text-[#6B8F71]" />
              <h2 className="text-base font-semibold text-[#1D1E18]">
                Evidence Ledger ({result.evidence_ledger?.length ?? 0})
              </h2>
            </div>
            {result.evidence_ledger?.length ? (
              <div className="space-y-3">
                {result.evidence_ledger.slice(0, 20).map((item, idx) => (
                  <div
                    key={idx}
                    className="rounded-xl border border-[#AAD2BA]/40 bg-white/60 p-4 text-sm"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-[#1D1E18]">
                        {item.claim || item.id || `Entry #${idx + 1}`}
                      </span>
                      <span className="rounded-full bg-[#D9FFF5] px-2.5 py-0.5 text-xs font-medium text-[#1D1E18]">
                        {(item.label || 'evidence').toUpperCase()}
                      </span>
                    </div>
                    {item.caveat && (
                      <p className="mt-1 text-xs italic text-[#1D1E18]/65">
                        Caveat: {item.caveat}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-[#1D1E18]/60">No evidence ledger entries.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function KpiTile({ icon: Icon, label, value }) {
  return (
    <div className="glass-card rounded-2xl p-5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-[#1D1E18]/60">{label}</span>
        <Icon className="h-4 w-4 text-[#6B8F71]" />
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight text-[#1D1E18]">
        {value}
      </div>
    </div>
  );
}
