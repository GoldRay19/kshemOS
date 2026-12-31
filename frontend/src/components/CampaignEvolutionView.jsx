import React from 'react';

export function CampaignEvolutionView({ campaign }) {
  if (!campaign) {
    return (
      <div className="rounded-lg border border-slate-700 bg-slate-900/60 p-4 text-sm text-slate-400">
        Select a campaign to inspect its evolution timeline and shared indicators.
      </div>
    );
  }

  const history = Array.isArray(campaign.evolution_history) ? campaign.evolution_history : [];
  const domains = Array.isArray(campaign.shared_domains) ? campaign.shared_domains : [];
  const paymentIds = Array.isArray(campaign.shared_payment_ids) ? campaign.shared_payment_ids : [];
  const channels = Array.isArray(campaign.channels) ? campaign.channels : [];
  const orgs = Array.isArray(campaign.impersonated_orgs) ? campaign.impersonated_orgs : [];

  return (
    <div className="rounded-lg border border-slate-700 bg-slate-900/60 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-base font-semibold text-slate-100">
            Campaign {campaign.campaign_id}
          </h3>
          <p className="text-xs text-slate-400">
            Category: {campaign.category || 'unknown'} | Incidents: {campaign.incident_count ?? history.length}
          </p>
        </div>
        <span className="rounded-full bg-indigo-900/50 px-2.5 py-0.5 text-xs text-indigo-200">
          Confidence: {Math.round((campaign.confidence || 0) * 100)}%
        </span>
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
        <div className="rounded bg-slate-800/70 p-2.5">
          <div className="font-semibold text-slate-400">Channels</div>
          <div className="mt-1 text-slate-200">{channels.length ? channels.join(', ') : 'None'}</div>
        </div>
        <div className="rounded bg-slate-800/70 p-2.5">
          <div className="font-semibold text-slate-400">Impersonated Orgs</div>
          <div className="mt-1 text-slate-200">{orgs.length ? orgs.join(', ') : 'None'}</div>
        </div>
        <div className="rounded bg-slate-800/70 p-2.5">
          <div className="font-semibold text-slate-400">Shared Domains</div>
          <div className="mt-1 text-slate-200 break-all">{domains.length ? domains.join(', ') : 'None'}</div>
        </div>
        <div className="rounded bg-slate-800/70 p-2.5">
          <div className="font-semibold text-slate-400">Shared Payment IDs</div>
          <div className="mt-1 text-slate-200 break-all">{paymentIds.length ? paymentIds.join(', ') : 'None'}</div>
        </div>
      </div>

      <div className="mt-4">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
          Evolution History
        </h4>
        {history.length === 0 ? (
          <p className="mt-2 text-sm text-slate-400">No variant events recorded.</p>
        ) : (
          <ol className="mt-2 space-y-2 border-l border-slate-700 pl-4 text-sm">
            {history.map((entry, index) => (
              <li key={`${entry.incident_id || index}-${entry.timestamp || index}`} className="relative">
                <div className="text-xs text-slate-400">{entry.timestamp || 'Unknown timestamp'}</div>
                <div className="font-medium text-slate-200">
                  {entry.channel || 'Unknown channel'}
                  {entry.impersonated_org ? ` — ${entry.impersonated_org}` : ''}
                </div>
                {entry.script_excerpt && (
                  <p className="mt-0.5 text-xs text-slate-300">{entry.script_excerpt}</p>
                )}
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}

export default CampaignEvolutionView;
