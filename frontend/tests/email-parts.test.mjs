import assert from 'node:assert/strict';
import { test } from 'node:test';
import { emailDestination, reviewPassages, splitEmail } from '../src/lib/email-parts.ts';

test('splits the labelled subject and preview from the body', () => {
  const parts = splitEmail(
    'Subject: A delivered test is only one path\nPreview text: Compare it first.\n\nHi there,\n\nBody line.\n\n- the team',
  );
  assert.deepEqual(parts, {
    subject: 'A delivered test is only one path',
    preview: 'Compare it first.',
    body: 'Hi there,\n\nBody line.\n\n- the team',
  });
});

test('keeps an empty preview line rather than refusing the email', () => {
  const parts = splitEmail('Subject: Hello\nPreview text: \n\nBody');
  assert.equal(parts?.preview, '');
  assert.equal(parts?.body, 'Body');
});

test('tolerates CRLF line endings', () => {
  assert.equal(splitEmail('Subject: S\r\nPreview text: P\r\n\r\nBody')?.body, 'Body');
});

test('returns null for anything that is not a labelled email', () => {
  assert.equal(splitEmail('Hi Anna, quick question about your team.'), null);
  assert.equal(splitEmail('Subject: only a subject\n\nBody'), null);
  assert.equal(splitEmail('Subject: S\nPreview text: P\n\n'), null);
});

test('previews the actual exported destination and preserves affiliate tracking', () => {
  const affiliate = 'https://example.com/signup?ref=newsletter&source=email';
  const body = `See pricing → https://example.com/pricing\n\nStart the trial → ${affiliate}\n\n- Newsletter`;
  assert.deepEqual(emailDestination(body, affiliate), { label: 'Start the trial', url: affiliate });
  assert.equal(emailDestination(body, 'https://example.com/'), undefined);
  assert.equal(emailDestination('Start the trial → [insert link]', affiliate), undefined);
});

test('highlights literal review passages without duplicating or changing the body', () => {
  const body = 'The plan includes 50 forms.\n\nStart the trial.';
  const quotes = ['The plan', 'The plan includes 50 forms.', 'Not in this version.'];
  const passages = reviewPassages(body, quotes);
  assert.equal(passages.map(({ text }) => text).join(''), body);
  assert.deepEqual(passages.filter(({ claimIndex }) => claimIndex !== null), [
    { text: quotes[1], claimIndex: 1 },
  ]);
});
