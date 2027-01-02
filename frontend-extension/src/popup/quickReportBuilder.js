const SECRET_PARAMETER_NAMES = new Set([
  'token',
  'access_token',
  'refresh_token',
  'id_token',
  'otp',
  'code',
  'authorization',
  'auth',
  'password',
  'passwd',
  'secret',
  'api_key',
  'apikey',
  'session',
  'sessionid',
]);

const MAX_RISK_ITEMS = 20;
const MAX_RISK_TEXT_LENGTH = 240;

function normalizeRisk(item) {
  if (typeof item === 'string') return item.trim().slice(0, MAX_RISK_TEXT_LENGTH);
  if (!item || typeof item !== 'object') return '';
  const candidate = item.label ?? item.reason ?? item.type ?? item.name;
  return typeof candidate === 'string'
    ? candidate.trim().slice(0, MAX_RISK_TEXT_LENGTH)
    : '';
}

/** Remove credentials and query parameters that commonly contain secrets. */
export function sanitizeReportUrl(rawUrl) {
  if (typeof rawUrl !== 'string' || !rawUrl.trim()) return '';

  try {
    const url = new URL(rawUrl);
    if (!['http:', 'https:'].includes(url.protocol)) return '';

    url.username = '';
    url.password = '';
    for (const key of [...url.searchParams.keys()]) {
      if (SECRET_PARAMETER_NAMES.has(key.toLowerCase())) {
        url.searchParams.delete(key);
      }
    }
    return url.toString();
  } catch {
    return '';
  }
}

function classifyRisk({ verdict, matchedInDatabase, detectedRisks, isOfficialWhitelisted }) {
  if (matchedInDatabase || detectedRisks.length > 0 ||
      String(verdict).toUpperCase().includes('PHISH')) {
    return 'high';
  }
  if (isOfficialWhitelisted || String(verdict).toUpperCase().includes('SAFE')) {
    return 'low';
  }
  return 'unknown';
}

function explainRisk(band, risks, brand) {
  if (band === 'high') {
    const signal = risks.length ? ` Detected signal: ${risks[0]}.` : '';
    const target = brand ? ` The page may be impersonating ${brand}.` : '';
    return `This page may be trying to steal information or money.${target}${signal} Avoid entering passwords, OTPs, or payment details.`;
  }
  if (band === 'low') {
    return 'The page matches an official-site signal, but always check the address before sharing sensitive information.';
  }
  return 'The page has not been verified as safe or harmful. Be cautious before sharing personal or payment information.';
}

/** Build a shareable report without retaining URL credentials or secret query values. */
export function buildQuickReport(tab = {}, options = {}) {
  const risks = (Array.isArray(tab.detectedRisks) ? tab.detectedRisks : [])
    .map(normalizeRisk)
    .filter(Boolean)
    .slice(0, MAX_RISK_ITEMS);
  const verdict = typeof tab.verdict === 'string' ? tab.verdict : 'MONITORED';
  const matchedInDatabase = Boolean(tab.matchedInDatabase);
  const isOfficialWhitelisted = Boolean(tab.isOfficialWhitelisted);
  const impersonatedBrand = typeof tab.impersonatedBrand === 'string'
    ? tab.impersonatedBrand.trim().slice(0, 100)
    : '';
  const riskBand = classifyRisk({
    verdict,
    matchedInDatabase,
    detectedRisks: risks,
    isOfficialWhitelisted,
  });
  const safeUrl = sanitizeReportUrl(tab.url);
  let hostname = '';
  try {
    hostname = new URL(safeUrl).hostname.toLowerCase();
  } catch {
    // Invalid and non-web URLs intentionally yield no hostname.
  }

  return {
    schema: 'kshemos.quick-report.v1',
    createdAt: Number.isFinite(options.createdAt) ? options.createdAt : Date.now(),
    url: safeUrl,
    hostname,
    riskBand,
    explanation: explainRisk(riskBand, risks, impersonatedBrand),
    signals: risks,
    impersonatedBrand,
  };
}
