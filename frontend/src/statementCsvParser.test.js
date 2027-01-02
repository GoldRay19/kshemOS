import test from 'node:test';
import assert from 'node:assert/strict';
import { SAMPLE_STATEMENT_CSV, scanStatementCsvLocally } from './statementCsvParser.js';

const scan = csvText => scanStatementCsvLocally({ csvText });

test('quoted headers and grouped amounts preserve the full statement report', () => {
    const csv = SAMPLE_STATEMENT_CSV.replace('amount', '"amount"')
        .replace('49000', '"49,000"').replaceAll('\n', '\r\n');
    const original = scan(SAMPLE_STATEMENT_CSV);
    assert.equal(original.total_transactions, 8);
    assert.deepEqual(scan(csv), original);
});

test('quoted counterparties keep commas, line breaks and escaped quotes', () => {
    const csv = SAMPLE_STATEMENT_CSV.replace('VICTIM-01', '"Vendor, ""ABC""\nLtd"');
    const report = scan(csv);
    assert.equal(report.total_transactions, 8);
    assert.equal(report.ranked_accounts[0].rapid_passthroughs[0].sender, 'Vendor, "ABC"\nLtd');
});

test('an unfinished quoted field cannot silently drop the rest of the statement', () => {
    assert.throws(() => scan(SAMPLE_STATEMENT_CSV.replace('49000', '"49,000')), /unclosed/i);
});

test('backend account and party aliases keep unrelated transfers separate offline', () => {
    const rows = [
        '2026-12-25T12:00:00,A,Sender,IN,1000',
        '2026-12-25T12:03:00,B,Receiver,OUT,950',
    ];
    const report = scan(['timestamp,acc_no,party,direction,amount', ...rows].join('\n'));
    assert.equal(report.unique_accounts, 2);
    assert.ok(report.ranked_accounts.every(account => account.rapid_passthrough_count === 0));
    assert.deepEqual(report, scan(['timestamp,account_id,counterparty,direction,amount', ...rows].join('\n')));
});

test('party aliases preserve the sender and receiver of a real match', () => {
    const report = scan([
        'timestamp,acc_no,party,direction,amount',
        '2026-12-25T12:00:00,A,Sender,IN,1000',
        '2026-12-25T12:03:00,A,Receiver,OUT,950',
    ].join('\n'));
    const [match] = report.ranked_accounts[0].rapid_passthroughs;
    assert.equal(match.sender, 'Sender');
    assert.equal(match.receiver, 'Receiver');
});
