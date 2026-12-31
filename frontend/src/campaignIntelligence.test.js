import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

test('campaignIntelligenceService uses VITE_API_URL and exposes expected endpoints', () => {
  const servicePath = path.join(__dirname, 'campaignIntelligenceService.js');
  const source = fs.readFileSync(servicePath, 'utf8');

  assert.match(source, /import\.meta\.env\?\.VITE_API_URL/);
  assert.doesNotMatch(source, /localhost/);
  assert.match(source, /\/api\/intelligence\/campaigns/);
  assert.match(source, /\/api\/intelligence\/emerging-threats/);
  assert.match(source, /\/api\/intelligence\/trends/);
  assert.match(source, /\/api\/intelligence\/forecast/);
});

test('Campaign intelligence dashboard and views are present', () => {
  const files = [
    'components/ThreatForecastTimeline.jsx',
    'components/CampaignEvolutionView.jsx',
    'components/EmergingThreatDashboard.jsx',
  ];

  for (const rel of files) {
    const fullPath = path.join(__dirname, rel);
    assert.ok(fs.existsSync(fullPath), `${rel} should exist`);
    const content = fs.readFileSync(fullPath, 'utf8');
    assert.match(content, /export function /);
    assert.match(content, /export default /);
  }
});
