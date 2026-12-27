import { useMemo, useState } from 'react';

function computeBattingAndBowlingFromDeliveries(inningsDeliveries) {
  const battersMap = new Map();
  const bowlersMap = new Map();
  let extrasTotal = 0;
  let foursTotal = 0;
  let sixesTotal = 0;

  for (const d of inningsDeliveries) {
    const extraRuns = Number(d.extras || 0);
    const batRuns = Number(d.runs || 0);
    const isWide = d.extra_type === 'wide';
    const isNoBall = d.extra_type === 'no_ball';
    extrasTotal += extraRuns;

    const legalBatRuns = isWide ? 0 : batRuns;
    if (legalBatRuns === 4) foursTotal += 1;
    if (legalBatRuns === 6) sixesTotal += 1;

    const batterName = (d.batsman || '').trim();
    if (batterName) {
      const existing = battersMap.get(batterName) || {
        name: batterName,
        runs: 0,
        balls: 0,
        fours: 0,
        sixes: 0,
        out: false,
        dismissal: '',
      };
      existing.runs += legalBatRuns;
      if (!isWide) existing.balls += 1;
      if (legalBatRuns === 4) existing.fours += 1;
      if (legalBatRuns === 6) existing.sixes += 1;

      if (d.is_wicket) {
        const wicketBatter = (d.wicket_details?.batsman || d.wicket_details?.batter || '').trim();
        if (!wicketBatter || wicketBatter.toLowerCase() === batterName.toLowerCase()) {
          existing.out = true;
          existing.dismissal =
            d.wicket_details?.kind ||
            d.wicket_details?.dismissal ||
            'out';
        }
      }
      battersMap.set(batterName, existing);
    }

    const bowlerName = (d.bowler || '').trim();
    if (bowlerName) {
      const existing = bowlersMap.get(bowlerName) || {
        name: bowlerName,
        legalBalls: 0,
        runs: 0,
        wickets: 0,
      };
      if (!isWide && !isNoBall) {
        existing.legalBalls += 1;
      }
      existing.runs += batRuns + extraRuns;
      if (d.is_wicket) {
        existing.wickets += 1;
      }
      bowlersMap.set(bowlerName, existing);
    }
  }

  const bowling = Array.from(bowlersMap.values()).map((bw) => ({
    name: bw.name,
    overs: `${Math.floor(bw.legalBalls / 6)}.${bw.legalBalls % 6}`,
    maidens: 0,
    runs: bw.runs,
    wickets: bw.wickets,
    econ:
      bw.legalBalls > 0
        ? ((bw.runs / bw.legalBalls) * 6).toFixed(2)
        : '-',
  }));

  return {
    batting: Array.from(battersMap.values()),
    bowling,
    extrasTotal,
    foursTotal,
    sixesTotal,
  };
}

export default function ScorecardPanel({
  inningsSummaries = [],
  deliveries = [],
  providerScorecards = null,
}) {
  const [selectedIndex, setSelectedIndex] = useState(0);

  const normalizedScorecards = useMemo(() => {
    if (Array.isArray(providerScorecards)) {
      return providerScorecards.map((inn, idx) => ({
        key: inn.inning ?? idx,
        label: `Innings ${inn.inning ?? idx + 1}`,
        totalText: `${inn.batting_runs ?? 0}`,
        extras: inn.extras ?? 0,
        batting: Array.isArray(inn.batting) ? inn.batting : [],
        bowling: Array.isArray(inn.bowling) ? inn.bowling : [],
        oversText: null,
        runRateText: null,
        hasDeliveries: false,
      }));
    }

    return inningsSummaries.map((inn, idx) => {
      const innDeliveries = deliveries.filter(
        (d) =>
          d.innings === inn.id ||
          d.innings_number === inn.innings_number
      );
      const stats = computeBattingAndBowlingFromDeliveries(innDeliveries);
      return {
        key: inn.id ?? idx,
        label: `Innings ${inn.innings_number} • ${inn.batting_team}`,
        totalText: `${inn.total_runs}/${inn.wickets} (${inn.overs} ov)`,
        extras: stats.extrasTotal,
        foursTotal: stats.foursTotal,
        sixesTotal: stats.sixesTotal,
        runRateText: Number(inn.run_rate || 0).toFixed(2),
        batting: stats.batting,
        bowling: stats.bowling,
        hasDeliveries: innDeliveries.length > 0,
      };
    });
  }, [providerScorecards, inningsSummaries, deliveries]);

  const safeIndex =
    selectedIndex < normalizedScorecards.length ? selectedIndex : 0;
  const active = normalizedScorecards[safeIndex] || null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <h2 className="text-sm font-bold uppercase tracking-wide text-slate-900">
          Scorecard
        </h2>
        {normalizedScorecards.length > 1 && (
          <div
            className="flex flex-wrap gap-1.5"
            role="tablist"
            aria-label="Innings scorecards"
          >
            {normalizedScorecards.map((inn, idx) => (
              <button
                key={inn.key}
                type="button"
                role="tab"
                aria-selected={safeIndex === idx}
                onClick={() => setSelectedIndex(idx)}
                className={`rounded px-3 py-1 text-xs font-semibold transition-colors ${
                  safeIndex === idx
                    ? 'bg-[#007A4D] text-white'
                    : 'border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
                }`}
              >
                {inn.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {!active ? (
        <p className="text-sm text-slate-600">
          Detailed batting and bowling scorecard is not available yet.
        </p>
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-slate-50 px-4 py-2.5 text-xs">
            <span className="font-bold text-[#006B44]">{active.label}</span>
            <span className="font-mono font-semibold tabular-nums text-slate-800">
              Total: {active.totalText} • Extras: {active.extras}
              {active.runRateText ? ` • RR ${active.runRateText}` : ''}
            </span>
          </div>

          {active.batting.length > 0 && (
            <div className="overflow-x-auto rounded-md border border-slate-200">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-600">
                  <tr>
                    <th className="px-3.5 py-2.5">Batter</th>
                    <th className="px-3.5 py-2.5">Dismissal</th>
                    <th className="px-3.5 py-2.5 text-right">R</th>
                    <th className="px-3.5 py-2.5 text-right">B</th>
                    <th className="px-3.5 py-2.5 text-right">4s</th>
                    <th className="px-3.5 py-2.5 text-right">6s</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 bg-white">
                  {active.batting.map((batter, bIdx) => (
                    <tr
                      key={`${batter.name}-${bIdx}`}
                      className="hover:bg-slate-50"
                    >
                      <td className="whitespace-nowrap px-3.5 py-2.5 font-semibold text-slate-900">
                        {batter.name}
                      </td>
                      <td className="px-3.5 py-2.5 text-slate-600">
                        {batter.dismissal || (batter.out ? 'out' : 'not out')}
                      </td>
                      <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono font-bold tabular-nums text-slate-900">
                        {batter.runs ?? 0}
                      </td>
                      <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                        {batter.balls ?? 0}
                      </td>
                      <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                        {batter.fours ?? 0}
                      </td>
                      <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                        {batter.sixes ?? 0}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {active.bowling.length > 0 && (
            <div className="overflow-x-auto rounded-md border border-slate-200">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-600">
                  <tr>
                    <th className="px-3.5 py-2.5">Bowler</th>
                    <th className="px-3.5 py-2.5 text-right">O</th>
                    <th className="px-3.5 py-2.5 text-right">M</th>
                    <th className="px-3.5 py-2.5 text-right">R</th>
                    <th className="px-3.5 py-2.5 text-right">W</th>
                    <th className="px-3.5 py-2.5 text-right">Econ</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 bg-white">
                  {active.bowling.map((bowler, bwIdx) => (
                    <tr
                      key={`${bowler.name}-${bwIdx}`}
                      className="hover:bg-slate-50"
                    >
                      <td className="whitespace-nowrap px-3.5 py-2.5 font-semibold text-slate-900">
                        {bowler.name}
                      </td>
                      <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-700">
                        {bowler.overs ?? 0}
                      </td>
                      <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                        {bowler.maidens ?? 0}
                      </td>
                      <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-700">
                        {bowler.runs ?? 0}
                      </td>
                      <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono font-bold tabular-nums text-[#007A4D]">
                        {bowler.wickets ?? 0}
                      </td>
                      <td className="whitespace-nowrap px-3.5 py-2.5 text-right font-mono tabular-nums text-slate-600">
                        {bowler.econ ?? '-'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {active.batting.length === 0 && active.bowling.length === 0 && (
            <p className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs text-slate-600">
              {active.hasDeliveries
                ? `Individual batter and bowler names were not recorded for this innings (${active.foursTotal} fours, ${active.sixesTotal} sixes, ${active.extras} extras recorded).`
                : 'No deliveries recorded for this innings yet.'}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
