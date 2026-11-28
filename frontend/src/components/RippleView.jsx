import { useState } from 'react';
import {
  Send,
  Upload,
  Users,
  Mail,
  CheckCircle2,
  RotateCcw,
  AlertCircle,
  Loader2,
  Sparkles,
  Download,
} from 'lucide-react';
import { downloadCsv, downloadJson } from '../utils/export';

const SAMPLE_DECISIONS = [
  'Reduce refund window to 14 days.',
  'Require VP approval for discounts over 20%.',
  'Pause enterprise onboarding for Q4 security audit.',
];

export default function RippleView({ apiBase, datasets = [] }) {
  const [decisionText, setDecisionText] = useState(SAMPLE_DECISIONS[0]);
  const [scenario, setScenario] = useState('approve');
  const [datasetId, setDatasetId] = useState('refund_demo');
  const [roleFilter, setRoleFilter] = useState('');
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);

  const datasetOptions =
    datasets.length > 0
      ? datasets
      : [
          { id: 'refund_demo', name: 'PS02_refund_demo.xlsx', available: true },
          { id: 'refund_policy_demo', name: 'PS02_refund_policy_demo.xlsx', available: true },
          { id: 'ripple_effect', name: 'PS02_Ripple_Effect.xlsx', available: true },
        ];

  async function handleAnalyze(e) {
    e.preventDefault();
    if (!decisionText.trim()) {
      setError('Please enter a plain-English decision.');
      return;
    }
    setLoading(true);
    setError('');

    try {
      const form = new FormData();
      const effectiveText =
        scenario === 'reverse'
          ? `Reverse decision: ${decisionText.trim()}`
          : decisionText.trim();
      form.append('decision_text', effectiveText);
      form.append('dataset_id', datasetId);
      form.append('role_filter', roleFilter.trim());
      if (file) form.append('file', file);

      const res = await fetch(`${apiBase}/api/ps02/analyze`, {
        method: 'POST',
        body: form,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Request failed (${res.status})`);
      }
      setResult(data);
    } catch (err) {
      setError(err.message || 'Failed to run Ripple analysis.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="space-y-2.5">
        <span className="inline-flex items-center rounded-full border border-[#B76D68]/40 bg-[#B76D68]/15 px-3 py-1 text-xs font-medium text-[#f0c7c4]">
          PS-02 · The Ripple Effect
        </span>
        <h1 className="text-3xl font-semibold tracking-tight text-white">
          Downstream Consequence &amp; Reversal Engine
        </h1>
        <p className="max-w-2xl text-sm leading-relaxed text-gray-300">
          Enter a business decision to identify affected stakeholders, route
          clearance-redacted notifications, track actions, and preview unwind
          steps if reversed.
        </p>
      </div>

      {/* Input Form */}
      <form
        onSubmit={handleAnalyze}
        className="glass-card space-y-5 rounded-2xl p-6"
      >
        <div className="space-y-2.5">
          <label className="block text-xs font-semibold uppercase tracking-wider text-gray-400">
            Decision Statement
          </label>
          <textarea
            rows={2}
            value={decisionText}
            onChange={(e) => setDecisionText(e.target.value)}
            placeholder="e.g., Reduce refund window to 14 days."
            className="w-full rounded-xl border border-white/10 bg-[#121420]/70 px-4 py-3 text-sm text-gray-100 placeholder-gray-500 focus:border-[#B76D68] focus:outline-none focus:ring-2 focus:ring-[#B76D68]/25"
          />
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <span className="text-xs text-gray-400">Quick samples:</span>
            {SAMPLE_DECISIONS.map((sample) => (
              <button
                key={sample}
                type="button"
                onClick={() => setDecisionText(sample)}
                className="rounded-full border border-white/10 bg-[#2C2B3C]/70 px-3 py-1 text-xs font-medium text-gray-200 transition hover:border-[#B76D68]/50 hover:bg-[#403F4C] cursor-pointer"
              >
                {sample}
              </button>
            ))}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-gray-300">
              Demo Dataset
            </label>
            <select
              value={datasetId}
              onChange={(e) => setDatasetId(e.target.value)}
              className="w-full rounded-xl border border-white/10 bg-[#121420]/75 px-3 py-2.5 text-sm text-gray-100 focus:border-[#B76D68] focus:outline-none"
            >
              {datasetOptions.map((d) => (
                <option key={d.id} value={d.id} className="bg-[#1B2432] text-gray-100">
                  {d.id} ({d.name})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-gray-300">
              Role Filter (optional)
            </label>
            <input
              type="text"
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
              placeholder="e.g., Manager, Support"
              className="w-full rounded-xl border border-white/10 bg-[#121420]/75 px-3 py-2.5 text-sm text-gray-100 placeholder-gray-500 focus:border-[#B76D68] focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-gray-300">
              Upload Dataset (.xlsx / .csv)
            </label>
            <label className="flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-white/15 bg-[#121420]/50 px-3 py-2 text-sm text-gray-300 transition hover:border-[#B76D68]/50 hover:bg-[#121420]/75">
              <Upload className="h-4 w-4 shrink-0 text-[#B76D68]" />
              <span className="truncate">{file ? file.name : 'Choose file (optional)'}</span>
              <input
                type="file"
                accept=".xlsx,.csv"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                className="hidden"
              />
            </label>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
          <div className="inline-flex items-center gap-1 rounded-full border border-white/10 bg-[#121420]/70 p-1">
            <button
              type="button"
              onClick={() => setScenario('approve')}
              className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition cursor-pointer ${
                scenario === 'approve'
                  ? 'bg-[#403F4C] text-white shadow-sm'
                  : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              Approve Decision
            </button>
            <button
              type="button"
              onClick={() => setScenario('reverse')}
              className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition cursor-pointer ${
                scenario === 'reverse'
                  ? 'bg-[#B76D68] text-white shadow-sm'
                  : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              Reverse / Unwind
            </button>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl bg-[#B76D68] px-5 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-[#a55f5a] disabled:opacity-60 cursor-pointer"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
            <span>{loading ? 'Analyzing Ripple...' : 'Run Ripple Analysis'}</span>
          </button>
        </div>
      </form>

      {error && (
        <div
          role="alert"
          className="glass-card flex items-start gap-3 rounded-2xl border border-red-400/35 bg-red-950/40 p-4 text-sm text-red-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
          <div>
            <div className="font-semibold">Analysis Error</div>
            <div className="mt-0.5 text-red-200/85">{error}</div>
          </div>
        </div>
      )}

      {result && (
        <div className="space-y-6">
          {/* Export Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs font-medium text-gray-400">
              Ripple analysis complete
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => downloadJson('ripple-report.json', result)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-[#2C2B3C]/70 px-3.5 py-2 text-xs font-medium text-gray-200 transition hover:border-[#B76D68]/50 hover:bg-[#403F4C] cursor-pointer"
              >
                <Download className="h-3.5 w-3.5 text-[#B76D68]" />
                <span>Download JSON</span>
              </button>
              <button
                type="button"
                onClick={() =>
                  downloadCsv(
                    'ripple-notifications.csv',
                    result.notifications?.length
                      ? result.notifications
                      : result.understanding?.candidates || []
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#B76D68] px-3.5 py-2 text-xs font-medium text-white transition hover:bg-[#a55f5a] cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Download CSV</span>
              </button>
            </div>
          </div>

          {/* Understanding Summary */}
          <div className="glass-card rounded-2xl p-6">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-[#B76D68]" />
                <h2 className="text-base font-semibold text-white">
                  Decision Understanding
                </h2>
              </div>
              <div className="flex flex-wrap gap-2 text-xs">
                <span className="rounded-full border border-white/10 bg-[#2C2B3C] px-2.5 py-1 font-medium text-gray-200">
                  Topic: {result.understanding?.topic || 'general'}
                </span>
                <span className="rounded-full border border-white/10 bg-[#403F4C] px-2.5 py-1 font-medium text-gray-200">
                  Type: {result.understanding?.decision_type || 'policy'}
                </span>
                <span className="rounded-full border border-[#B76D68]/40 bg-[#B76D68]/20 px-2.5 py-1 font-medium text-[#f0c7c4]">
                  Visibility: {result.understanding?.visibility || 'internal'}
                </span>
              </div>
            </div>
            {result.understanding?.detail && (
              <p className="text-sm text-gray-300">{result.understanding.detail}</p>
            )}
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            {/* Affected Stakeholders */}
            <div className="glass-card rounded-2xl p-6">
              <div className="mb-4 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Users className="h-4 w-4 text-[#B76D68]" />
                  <h2 className="text-base font-semibold text-white">
                    Affected Stakeholders
                  </h2>
                </div>
                <span className="rounded-full bg-[#2C2B3C] px-2.5 py-0.5 text-xs font-medium text-gray-200">
                  {result.affected_stakeholders?.length ?? 0}
                </span>
              </div>
              {result.affected_stakeholders?.length ? (
                <ul className="space-y-2.5">
                  {result.affected_stakeholders.map((s, idx) => (
                    <li
                      key={idx}
                      className="rounded-xl border border-white/10 bg-[#121420]/55 px-4 py-3 text-sm"
                    >
                      <div className="font-medium text-white">
                        {typeof s === 'string'
                          ? s
                          : s.name || s.employee_id || JSON.stringify(s)}
                      </div>
                      {typeof s === 'object' && (s.role || s.team || s.reason) && (
                        <div className="mt-0.5 text-xs text-gray-400">
                          {[s.role, s.team, s.reason].filter(Boolean).join(' · ')}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-gray-400">
                  No affected stakeholders returned for this decision.
                </p>
              )}
            </div>

            {/* Clearance-Redacted Notifications */}
            <div className="glass-card rounded-2xl p-6">
              <div className="mb-4 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Mail className="h-4 w-4 text-[#B76D68]" />
                  <h2 className="text-base font-semibold text-white">
                    Clearance-Redacted Notifications
                  </h2>
                </div>
                <span className="rounded-full bg-[#2C2B3C] px-2.5 py-0.5 text-xs font-medium text-gray-200">
                  {result.notifications?.length ?? 0}
                </span>
              </div>
              {result.notifications?.length ? (
                <ul className="space-y-2.5">
                  {result.notifications.map((n, idx) => (
                    <li
                      key={idx}
                      className="rounded-xl border border-white/10 bg-[#121420]/55 px-4 py-3 text-sm"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-white">
                          {n.to || n.recipient || n.employee_id || `Notification #${idx + 1}`}
                        </span>
                        {n.role && (
                          <span className="rounded-full border border-[#B76D68]/35 bg-[#B76D68]/15 px-2 py-0.5 text-xs text-[#f0c7c4]">
                            {n.role}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-gray-300">
                        {n.body || n.subject || n.message || JSON.stringify(n)}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-gray-400">
                  No notifications generated (or filtered out by role).
                </p>
              )}
            </div>

            {/* Action Tracking */}
            <div className="glass-card rounded-2xl p-6">
              <div className="mb-4 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-[#B76D68]" />
                  <h2 className="text-base font-semibold text-white">
                    Action Tracking
                  </h2>
                </div>
                <span className="rounded-full bg-[#2C2B3C] px-2.5 py-0.5 text-xs font-medium text-gray-200">
                  {result.action_tracking?.length ?? 0}
                </span>
              </div>
              {result.action_tracking?.length ? (
                <ul className="space-y-2.5">
                  {result.action_tracking.map((a, idx) => (
                    <li
                      key={idx}
                      className="rounded-xl border border-white/10 bg-[#121420]/55 px-4 py-3 text-sm"
                    >
                      <div className="font-medium text-white">
                        {a.title || a.action || a.work_id || `Action #${idx + 1}`}
                      </div>
                      <div className="mt-0.5 text-xs text-gray-400">
                        {[a.owner_id, a.kind, a.status].filter(Boolean).join(' · ')}
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-gray-400">
                  No downstream actions required.
                </p>
              )}
            </div>

            {/* Reversal / Unwind Plan */}
            <div className="glass-card rounded-2xl p-6">
              <div className="mb-4 flex items-center gap-2">
                <RotateCcw className="h-4 w-4 text-[#B76D68]" />
                <h2 className="text-base font-semibold text-white">
                  Reversal &amp; Unwind Plan
                </h2>
              </div>
              <div className="space-y-3 text-sm text-gray-300">
                <div className="flex items-center gap-2">
                  <span className="rounded-full border border-[#B76D68]/40 bg-[#B76D68]/20 px-2.5 py-0.5 text-xs font-medium text-[#f0c7c4]">
                    {result.reversal_insights?.reversible ? 'Reversible' : 'Manual Review'}
                  </span>
                  <span className="text-xs text-gray-400">
                    Dependent actions: {result.reversal_insights?.dependent_actions_count ?? 0}
                  </span>
                </div>
                <p className="leading-relaxed">
                  {result.reversal_insights?.summary}
                </p>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
