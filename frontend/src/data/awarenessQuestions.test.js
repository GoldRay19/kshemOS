import test from 'node:test';
import assert from 'node:assert/strict';
import { awarenessQuestions, QUIZ_CATEGORIES } from './awarenessQuestions.js';

test('quiz contains at least 10 questions across multiple scam categories', () => {
  assert.ok(awarenessQuestions.length >= 10);
  assert.ok(QUIZ_CATEGORIES.length >= 5);
});

test('every question has valid options, answer, explanation and safety recommendation', () => {
  for (const question of awarenessQuestions) {
    assert.ok(question.id);
    for (const field of ['category', 'scenario', 'question', 'explanation', 'safetyTip']) {
      assert.equal(typeof question[field], 'string');
      assert.ok(question[field].trim().length > 0);
    }
    assert.equal(question.options.length, 4);
    const trimmedOptions = question.options.map((opt) => {
      assert.equal(typeof opt, 'string');
      assert.ok(opt.trim().length > 0);
      return opt.trim().toLowerCase();
    });
    assert.equal(new Set(trimmedOptions).size, question.options.length);
    assert.ok(Number.isInteger(question.answer));
    assert.ok(question.answer >= 0 && question.answer < question.options.length);
  }
});

test('question IDs are unique', () => {
  const ids = awarenessQuestions.map((question) => question.id);
  assert.equal(new Set(ids).size, ids.length);
});
