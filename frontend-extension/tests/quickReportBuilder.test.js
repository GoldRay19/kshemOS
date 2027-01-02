import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildQuickReport,
  sanitizeReportUrl,
} from '../src/popup/quickReportBuilder.js';

test('removes authentication secrets from query strings and URL credentials', () => {
  const safe = sanitizeReportUrl(
    'https://user:pass@bank.example/login?next=%2Fhome&token=abc&OTP=123456&code=x&view=compact#section'
  );
  const parsed = new URL(safe);

  assert.equal(parsed.username, '');
  assert.equal(parsed.password, '');
  assert.equal(parsed.searchParams.get('next'), '/home');
  assert.equal(parsed.searchParams.get('view'), 'compact');
  for (const name of ['token', 'OTP', 'code']) {
    assert.equal(parsed.searchParams.has(name), false);
  }
  assert.equal(parsed.hash, '#section');
});

test('drops invalid and non-web URLs rather than sharing them', () => {
  assert.equal(sanitizeReportUrl('javascript:alert(1)'), '');
  assert.equal(sanitizeReportUrl('not a url'), '');
  assert.equal(sanitizeReportUrl(''), '');
});

test('formats high risk reports using plain-language explanations', () => {
  const report = buildQuickReport({
    url: 'https://evil.example/pay?otp=123456&campaign=alert',
    verdict: 'PHISHING DETECTED',
    detectedRisks: ['credential form detected', { type: 'urgent-payment' }],
    impersonatedBrand: 'SBI',
  }, { createdAt: 1234 });

  assert.equal(report.riskBand, 'high');
  assert.equal(report.createdAt, 1234);
  assert.equal(report.hostname, 'evil.example');
  assert.equal(report.signals.length, 2);
  assert.match(report.explanation, /steal information or money/i);
  assert.match(report.explanation, /SBI/);
  assert.match(report.explanation, /Avoid entering passwords, OTPs/);
  assert.equal(new URL(report.url).searchParams.has('otp'), false);
});

test('formats verified and unknown risk bands without overstating certainty', () => {
  const safe = buildQuickReport({
    url: 'https://official.example/',
    isOfficialWhitelisted: true,
  });
  const unknown = buildQuickReport({ url: 'ftp://files.example/payload' });

  assert.equal(safe.riskBand, 'low');
  assert.match(safe.explanation, /always check the address/i);
  assert.equal(unknown.riskBand, 'unknown');
  assert.equal(unknown.url, '');
  assert.match(unknown.explanation, /has not been verified/i);
});

test('bounds and normalizes untrusted risk-signal values', () => {
  const report = buildQuickReport({
    detectedRisks: [null, 42, { label: '  suspicious form  ' }, 'x'.repeat(400)],
  });

  assert.deepEqual(report.signals[0], 'suspicious form');
  assert.equal(report.signals[1].length, 240);
  assert.equal(report.signals.length, 2);
});
