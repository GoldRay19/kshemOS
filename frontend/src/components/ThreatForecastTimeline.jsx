import React from 'react';

export function ThreatForecastTimeline({ forecast }) {
  if (!forecast) {
    return (
      <div className="rounded-lg border border-slate-700 bg-slate-900/60 p-4 text-sm text-slate-400">
        No forecast generated yet. Select filters and run a forecast to view trend projections.
      </div>
    );
  }

  if (forecast.data_sufficiency === 'insufficient_data') {
    return (
      <div className="rounded-lg border border-amber-600/50 bg-amber-950/30 p-4 text-sm text-amber-200">
        <p className="font-semibold">Insufficient historical data for forecasting</p>
        <p className="mt-1 text-amber-100/90">{forecast.explanation}</p>
        {forecast.disclaimer && (
          <p className="mt-2 text-xs text-amber-300/80">{forecast.disclaimer}</p>
        )}
      </div>
    );
  }

  const historical = Array.isArray(forecast.historical) ? forecast.historical : [];
  const predictions = Array.isArray(forecast.predictions) ? forecast.predictions : [];

  return (
    <div className="rounded-lg border border-slate-700 bg-slate-900/60 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-semibold text-slate-100">Threat Forecast Timeline</h3>
        <span className="rounded-full bg-cyan-900/50 px-2.5 py-0.5 text-xs text-cyan-200">
          Confidence: {Math.round((forecast.confidence || 0) * 100)}%
        </span>
      </div>

      {forecast.explanation && (
        <p className="mt-2 text-sm text-slate-300">{forecast.explanation}</p>
      )}

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
            Observed Historical Trend ({historical.length})
          </h4>
          <ul className="mt-2 space-y-1 text-sm text-slate-200">
            {historical.map((point) => (
              <li
                key={`hist-${point.date}`}
                className="flex items-center justify-between rounded bg-slate-800/70 px-3 py-1.5"
              >
                <span>{point.date}</span>
                <span className="font-mono text-emerald-300">{point.count}</span>
              </li>
            ))}
          </ul>
        </div>

        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
            Projected Window ({forecast.forecast_horizon_days}d)
          </h4>
          <ul className="mt-2 space-y-1 text-sm text-slate-200">
            {predictions.map((point) => (
              <li
                key={`pred-${point.day_offset}`}
                className="flex items-center justify-between rounded bg-slate-800/70 px-3 py-1.5"
              >
                <span>Day +{point.day_offset}</span>
                <span className="font-mono text-cyan-300">{point.predicted_count}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {forecast.disclaimer && (
        <p className="mt-3 text-xs text-slate-400">{forecast.disclaimer}</p>
      )}
    </div>
  );
}

export default ThreatForecastTimeline;
