import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import Loading from '../components/Loading';
import { checkBackendHealth } from '../services/api';

const PLACEHOLDER_MATCHES = [
  {
    id: 'ind-vs-aus-1',
    series: 'Border-Gavaskar T20I Series • Match 1',
    status: 'LIVE',
    teamA: { code: 'IND', name: 'India', score: '184/4 (18.2)' },
    teamB: { code: 'AUS', name: 'Australia', score: 'Yet to bat' },
    venue: 'Melbourne Cricket Ground',
    note: 'Placeholder live fixture — real-time feed coming in next phase.',
  },
  {
    id: 'eng-vs-sa-2',
    series: 'Champions ODI Tri-Series • Match 2',
    status: 'UPCOMING',
    teamA: { code: 'ENG', name: 'England', score: 'Starts 14:30 UTC' },
    teamB: { code: 'SA', name: 'South Africa', score: 'Toss at 14:00 UTC' },
    venue: "Lord's, London",
    note: 'Fixture schedule & toss updates will appear here.',
  },
];

export default function HomePage() {
  const [health, setHealth] = useState({ loading: true, ok: false, label: '' });

  useEffect(() => {
    const controller = new AbortController();

    checkBackendHealth(controller.signal)
      .then((data) => {
        setHealth({
          loading: false,
          ok: data?.status === 'ok',
          label: data?.status === 'ok' ? 'API Online' : 'API Degraded',
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setHealth({
          loading: false,
          ok: false,
          label: 'API Offline',
        });
      });

    return () => controller.abort();
  }, []);

  return (
    <div className="space-y-8">
      <section className="rounded-xl border border-slate-800 bg-slate-900 p-5 sm:p-7">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-2">
            <span className="inline-block rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-400">
              Match Centre Foundation
            </span>
            <h1 className="text-2xl font-bold tracking-tight text-white sm:text-3xl">
              Live Cricket Scores, Predictions &amp; Match Chat
            </h1>
            <p className="max-w-2xl text-sm text-slate-400">
              Mobile-first cricket hub powered by React, Django REST Framework,
              WebSockets, PostgreSQL, and Redis.
            </p>
          </div>

          <div className="shrink-0 rounded-lg border border-slate-800 bg-slate-950 px-4 py-3 text-xs">
            <span className="block text-slate-400">Backend Health</span>
            {health.loading ? (
              <span className="mt-1 block font-medium text-slate-300">
                Checking...
              </span>
            ) : (
              <span
                className={`mt-1 inline-flex items-center gap-1.5 font-semibold ${
                  health.ok ? 'text-emerald-400' : 'text-amber-400'
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    health.ok ? 'bg-emerald-400' : 'bg-amber-400'
                  }`}
                />
                {health.label}
              </span>
            )}
          </div>
        </div>
      </section>

      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">Featured Matches</h2>
          <span className="text-xs text-slate-400">Placeholder fixtures</span>
        </div>

        {health.loading ? (
          <div className="rounded-xl border border-slate-800 bg-slate-900">
            <Loading label="Connecting to Match Centre..." />
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {PLACEHOLDER_MATCHES.map((match) => (
              <Link
                key={match.id}
                to={`/matches/${match.id}`}
                className="block rounded-xl border border-slate-800 bg-slate-900 p-5 transition-colors hover:border-emerald-500/50"
              >
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="truncate text-slate-400">{match.series}</span>
                  <span
                    className={`rounded px-2 py-0.5 font-semibold ${
                      match.status === 'LIVE'
                        ? 'bg-rose-500/15 text-rose-400'
                        : 'bg-slate-800 text-slate-300'
                    }`}
                  >
                    {match.status}
                  </span>
                </div>

                <div className="mt-4 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-white">
                      {match.teamA.code}{' '}
                      <span className="font-normal text-slate-400">
                        ({match.teamA.name})
                      </span>
                    </span>
                    <span className="font-mono text-sm font-semibold text-emerald-400">
                      {match.teamA.score}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-white">
                      {match.teamB.code}{' '}
                      <span className="font-normal text-slate-400">
                        ({match.teamB.name})
                      </span>
                    </span>
                    <span className="font-mono text-sm text-slate-300">
                      {match.teamB.score}
                    </span>
                  </div>
                </div>

                <div className="mt-4 border-t border-slate-800 pt-3 text-xs text-slate-400">
                  <p className="font-medium text-slate-300">{match.venue}</p>
                  <p className="mt-1">{match.note}</p>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          {
            title: 'Ball-by-Ball Feed',
            desc: 'Live over-by-over scoring and commentary placeholders.',
          },
          {
            title: 'Fan Predictions',
            desc: 'Pre-match and live innings prediction polls.',
          },
          {
            title: 'Live Match Chat',
            desc: 'Real-time WebSocket rooms powered by Channels & Redis.',
          },
          {
            title: 'AI Match Insights',
            desc: 'Gemini-powered tactical summaries planned in next phase.',
          },
        ].map((item) => (
          <div
            key={item.title}
            className="rounded-xl border border-slate-800 bg-slate-900 p-4"
          >
            <h3 className="text-sm font-semibold text-white">{item.title}</h3>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
              {item.desc}
            </p>
          </div>
        ))}
      </section>
    </div>
  );
}
