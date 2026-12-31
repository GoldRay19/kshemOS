import React, { useEffect, useState } from 'react';
import {
  createForecast,
  fetchCampaigns,
  fetchEmergingThreats,
} from '../campaignIntelligenceService';
import CampaignEvolutionView from './CampaignEvolutionView';
import ThreatForecastTimeline from './ThreatForecastTimeline';

export function EmergingThreatDashboard({ token = '' }) {
  const [region, setRegion] = useState('');
  const [language, setLanguage] = useState('');
  const [category, setCategory] = useState('');
  const [horizonDays, setHorizonDays] = useState(7);

  const [campaigns, setCampaigns] = useState([]);
  const [selectedCampaign, setSelectedCampaign] = useState(null);
  const [emergingThreats, setEmergingThreats] = useState([]);
  const [forecast, setForecast] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function loadIntelligence() {
    setLoading(true);
    setError('');
    try {
      const filters = { region, language, category };
      const [campaignRes, threatRes] = await Promise.all([
        fetchCampaigns(filters, token),
        fetchEmergingThreats({}, token),
      ]);
      const list = Array.isArray(campaignRes.campaigns) ? campaignRes.campaigns : [];
      setCampaigns(list);
      setSelectedCampaign(list[0] || null);
      setEmergingThreats(Array.isArray(threatRes.emerging_threats) ? threatRes.emerging_threats : []);
    } catch (err) {
      setError(err?.message || 'Failed to load campaign intelligence.');
    } finally {
      setLoading(false);
    }
  }

  async function handleGenerateForecast() {
    setError('');
    try {
      const result = await createForecast(
        {
          forecast_horizon_days: Number(horizonDays) || 7,
          region,
          language,
          category,
        },
        token,
      );
      setForecast(result);
    } catch (err) {
      setError(err?.message || 'Failed to generate forecast.');
    }
  }

  useEffect(() => {
    loadIntelligence();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <section className="space-y-4 rounded-xl border border-slate-800 bg-slate-950 p-5 text-slate-100">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">Emerging Threat Intelligence</h2>
          <p className="text-sm text-slate-400">
            Track evolving scam campaigns, emerging patterns, and historical trend forecasts.
          </p>
        </div>
        <button
          type="button"
          onClick={loadIntelligence}
          disabled={loading}
          className="rounded-lg bg-cyan-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-cyan-500 disabled:opacity-50"
        >
          {loading ? 'Refreshing…' : 'Refresh'}
        </button>
      </header>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <input
          type="text"
          value={region}
          onChange={(e) => setRegion(e.target.value)}
          placeholder="Region filter"
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100"
        />
        <input
          type="text"
          value={language}
          onChange={(e) => setLanguage(e.target.value)}
          placeholder="Language filter"
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100"
        />
        <input
          type="text"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          placeholder="Category filter"
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100"
        />
        <input
          type="number"
          min={1}
          max={90}
          value={horizonDays}
          onChange={(e) => setHorizonDays(e.target.value)}
          aria-label="Forecast horizon days"
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100"
        />
        <button
          type="button"
          onClick={handleGenerateForecast}
          className="rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-500"
        >
          Run Forecast
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-700/60 bg-rose-950/40 p-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="rounded-lg border border-slate-700 bg-slate-900/60 p-4">
          <h3 className="text-base font-semibold">Campaigns ({campaigns.length})</h3>
          {campaigns.length === 0 ? (
            <p className="mt-2 text-sm text-slate-400">No scam campaigns matched the current filters.</p>
          ) : (
            <ul className="mt-2 space-y-2">
              {campaigns.map((camp) => (
                <li key={camp.campaign_id}>
                  <button
                    type="button"
                    onClick={() => setSelectedCampaign(camp)}
                    className={`w-full rounded-lg border px-3 py-2 text-left text-sm transition ${
                      selectedCampaign?.campaign_id === camp.campaign_id
                        ? 'border-cyan-500 bg-cyan-950/40 text-cyan-100'
                        : 'border-slate-700 bg-slate-800/60 text-slate-200 hover:border-slate-500'
                    }`}
                  >
                    <div className="font-medium">{camp.campaign_id}</div>
                    <div className="text-xs text-slate-400">
                      {camp.category || 'unknown'} • {camp.incident_count} incidents
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="lg:col-span-2">
          <CampaignEvolutionView campaign={selectedCampaign} />
        </div>
      </div>

      <div className="rounded-lg border border-slate-700 bg-slate-900/60 p-4">
        <h3 className="text-base font-semibold">Emerging Threats ({emergingThreats.length})</h3>
        {emergingThreats.length === 0 ? (
          <p className="mt-2 text-sm text-slate-400">No emerging threat surges detected.</p>
        ) : (
          <ul className="mt-2 grid gap-2 md:grid-cols-2">
            {emergingThreats.map((threat, idx) => (
              <li
                key={`${threat.pattern || threat.category || idx}-${idx}`}
                className="rounded-lg border border-amber-700/40 bg-amber-950/20 p-3 text-sm"
              >
                <div className="font-semibold text-amber-200">
                  {threat.classification || 'emerging_threat'}
                </div>
                <div className="mt-0.5 text-slate-200">{threat.pattern || threat.category}</div>
                {threat.explanation && (
                  <p className="mt-1 text-xs text-slate-400">{threat.explanation}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>

      <ThreatForecastTimeline forecast={forecast} />
    </section>
  );
}

export default EmergingThreatDashboard;
