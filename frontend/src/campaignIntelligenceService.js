const API_BASE = (import.meta.env?.VITE_API_URL || '').replace(/\/$/, '');

async function requestJson(path, options = {}) {
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => '');
    throw new Error(text || `Request failed with status ${response.status}`);
  }
  return response.json();
}

function buildQuery(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && String(value).trim() !== '') {
      search.set(key, String(value).trim());
    }
  });
  const qs = search.toString();
  return qs ? `?${qs}` : '';
}

export function fetchCampaigns(filters = {}, token = '') {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  return requestJson(`/api/intelligence/campaigns${buildQuery(filters)}`, { headers });
}

export function fetchCampaignById(campaignId, token = '') {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  return requestJson(`/api/intelligence/campaigns/${encodeURIComponent(campaignId)}`, { headers });
}

export function fetchEmergingThreats(params = {}, token = '') {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  return requestJson(`/api/intelligence/emerging-threats${buildQuery(params)}`, { headers });
}

export function fetchTrends(filters = {}, token = '') {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  return requestJson(`/api/intelligence/trends${buildQuery(filters)}`, { headers });
}

export function createForecast(payload = {}, token = '') {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  return requestJson('/api/intelligence/forecast', {
    method: 'POST',
    headers,
    body: JSON.stringify(payload),
  });
}

export function fetchForecastById(forecastId, token = '') {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  return requestJson(`/api/intelligence/forecast/${encodeURIComponent(forecastId)}`, { headers });
}
