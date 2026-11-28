import { useEffect, useRef, useState } from 'react';
import { Sparkles } from 'lucide-react';
import RippleView from './components/RippleView';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000';

export default function App() {
  const [health, setHealth] = useState({ status: 'checking', ps02_datasets: [] });
  const containerRef = useRef(null);

  useEffect(() => {
    let active = true;
    fetch(`${API_BASE}/api/health`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error('offline'))))
      .then((data) => {
        if (active) setHealth({ status: 'ok', ...data });
      })
      .catch(() => {
        if (active) setHealth({ status: 'offline', ps02_datasets: [] });
      });
    return () => {
      active = false;
    };
  }, []);

  function handleMouseMove(e) {
    if (!containerRef.current) return;
    containerRef.current.style.setProperty('--mx', `${e.clientX}px`);
    containerRef.current.style.setProperty('--my', `${e.clientY}px`);
  }

  return (
    <div
      ref={containerRef}
      onMouseMove={handleMouseMove}
      style={{ '--mx': '50vw', '--my': '25vh' }}
      className="relative min-h-screen overflow-hidden bg-[#121420] text-gray-100 selection:bg-[#B76D68]/35 selection:text-white"
    >
      {/* Subtle static ambient gradients */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 -z-20 overflow-hidden"
      >
        <div
          className="absolute -top-40 -left-32 h-[36rem] w-[36rem] rounded-full opacity-55 blur-3xl"
          style={{ background: 'radial-gradient(circle, #2C2B3C 0%, transparent 70%)' }}
        />
        <div
          className="absolute top-1/4 -right-32 h-[34rem] w-[34rem] rounded-full opacity-40 blur-3xl"
          style={{ background: 'radial-gradient(circle, #1B2432 0%, transparent 72%)' }}
        />
        <div
          className="absolute -bottom-40 left-1/3 h-[30rem] w-[30rem] rounded-full opacity-20 blur-3xl"
          style={{ background: 'radial-gradient(circle, #B76D68 0%, transparent 72%)' }}
        />
      </div>

      {/* Smooth mouse-interactive radial glow */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 -z-10 transition-opacity duration-300"
        style={{
          background:
            'radial-gradient(620px circle at var(--mx) var(--my), rgba(183, 109, 104, 0.11), rgba(64, 63, 76, 0.08) 40%, transparent 70%)',
        }}
      />

      {/* Main page container */}
      <div className="mx-auto flex min-h-screen max-w-6xl flex-col px-6 py-8 sm:px-10 sm:py-10">
        {/* Minimalist Top Bar */}
        <header className="glass-card mb-10 flex flex-wrap items-center justify-between gap-4 rounded-2xl px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#B76D68] text-white shadow-sm">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <span className="text-lg font-semibold tracking-tight text-white">
                TREÉ
              </span>
              <span className="ml-2.5 hidden text-xs font-medium text-gray-400 sm:inline">
                PS-02 · The Ripple Effect
              </span>
            </div>
          </div>

          <span
            className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${
              health.status === 'ok'
                ? 'border-[#B76D68]/40 bg-[#B76D68]/15 text-gray-100'
                : health.status === 'offline'
                  ? 'border-red-400/30 bg-red-500/15 text-red-200'
                  : 'border-white/10 bg-[#2C2B3C]/60 text-gray-300'
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                health.status === 'ok'
                  ? 'bg-[#B76D68]'
                  : health.status === 'offline'
                    ? 'bg-red-400'
                    : 'bg-amber-400'
              }`}
            />
            {health.status === 'ok'
              ? 'API Connected'
              : health.status === 'offline'
                ? 'API Offline'
                : 'Checking API'}
          </span>
        </header>

        {/* Spacious Glassmorphic Workspace Container */}
        <main className="glass-panel flex-1 rounded-3xl p-8 sm:p-10">
          <RippleView apiBase={API_BASE} datasets={health.ps02_datasets} />
        </main>
      </div>
    </div>
  );
}
