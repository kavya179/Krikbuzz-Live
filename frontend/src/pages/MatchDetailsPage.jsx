import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';

const TABS = [
  { id: 'commentary', label: 'Commentary' },
  { id: 'predictions', label: 'Predictions' },
  { id: 'chat', label: 'Live Chat' },
  { id: 'ai', label: 'AI Insights' },
];

export default function MatchDetailsPage() {
  const { matchId } = useParams();
  const [activeTab, setActiveTab] = useState('commentary');

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between text-xs text-slate-400">
        <Link to="/" className="hover:text-emerald-400">
          &larr; Back to Match Centre
        </Link>
        <span className="font-mono text-slate-500">ID: {matchId}</span>
      </div>

      <section className="rounded-xl border border-slate-800 bg-slate-900 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-medium text-slate-400">
            Match Details Placeholder
          </span>
          <span className="rounded bg-rose-500/15 px-2.5 py-0.5 text-xs font-semibold text-rose-400">
            LIVE PREVIEW
          </span>
        </div>

        <h1 className="mt-3 text-xl font-bold text-white sm:text-2xl">
          India vs Australia
        </h1>
        <p className="mt-1 text-xs text-slate-400">
          Melbourne Cricket Ground • T20 International
        </p>

        <div className="mt-5 grid gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-4">
            <div className="flex items-baseline justify-between">
              <span className="text-sm font-semibold text-white">IND</span>
              <span className="font-mono text-lg font-bold text-emerald-400">
                184/4
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-400">18.2 Overs • CRR: 10.03</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-4">
            <div className="flex items-baseline justify-between">
              <span className="text-sm font-semibold text-white">AUS</span>
              <span className="font-mono text-lg font-semibold text-slate-300">
                Yet to bat
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-400">Target will update after innings</p>
          </div>
        </div>
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900">
        <div className="flex overflow-x-auto border-b border-slate-800 px-3">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`shrink-0 border-b-2 px-4 py-3 text-sm font-medium transition-colors ${
                activeTab === tab.id
                  ? 'border-emerald-400 text-emerald-400'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="p-5 text-sm text-slate-300">
          {activeTab === 'commentary' && (
            <p className="text-slate-400">
              Ball-by-ball commentary placeholder for match{' '}
              <span className="font-mono text-slate-200">{matchId}</span>. Live
              scoring events will be connected here.
            </p>
          )}
          {activeTab === 'predictions' && (
            <p className="text-slate-400">
              Fan prediction polls and leaderboard integration will be wired to{' '}
              <code className="text-emerald-400">/api/predictions/</code>.
            </p>
          )}
          {activeTab === 'chat' && (
            <p className="text-slate-400">
              Real-time match chat room placeholder ready for WebSocket path{' '}
              <code className="text-emerald-400">/ws/chat/{matchId}/</code>.
            </p>
          )}
          {activeTab === 'ai' && (
            <p className="text-slate-400">
              Gemini AI tactical match insights will be added in a later phase via{' '}
              <code className="text-emerald-400">/api/ai/</code>.
            </p>
          )}
        </div>
      </section>
    </div>
  );
}
