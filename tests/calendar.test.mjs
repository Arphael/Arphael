import { test } from 'node:test';
import assert from 'node:assert/strict';
import { validGraphQL } from '../scripts/calendar.mjs';

export function fixture() {
  const days = Array.from({ length: 7 }, (_, i) => ({ contributionCount: i === 0 ? 2 : 0, contributionLevel: i === 0 ? 'FOURTH_QUARTILE' : 'NONE', date: `2026-11-${String(i+1).padStart(2, '0')}` }));
  return { data: { user: { repositories: { edges: [{ cursor: 'test-cursor' }], nodes: [{ forkCount: 0, stargazerCount: 0 }] }, contributionsCollection: {
    totalCommitContributions: 2, totalIssueContributions: 0, totalPullRequestContributions: 0, totalPullRequestReviewContributions: 0, totalRepositoryContributions: 1,
    contributionCalendar: { isHalloween: false, totalContributions: 2, weeks: [{ contributionDays: days }] },
    commitContributionsByRepository: [{ contributions: { totalCount: 2 }, repository: { primaryLanguage: { name: 'JavaScript', color: '#f1e05a' } } }],
  } } } };
}
test('reject errors even when a partial user exists', () => {
  assert.ok(!validGraphQL({ ...fixture(), errors: [{ message: 'rate limit' }] }));
});
test('reject missing user and missing data', () => {
  for (const data of [null, {}, { data: {} }, { data: { user: null } }]) assert.ok(!validGraphQL(data));
});
test('reject incomplete structure even if user exists', () => {
  assert.ok(!validGraphQL({ data: { user: { login: 'Arphael', bio: null } } }));
  const body = fixture();
  delete body.data.user.contributionsCollection.totalCommitContributions;
  assert.ok(!validGraphQL(body));
});
test('accept complete responses and legitimate null languages', () => {
  const body = fixture();
  assert.ok(validGraphQL(body));
  body.data.user.contributionsCollection.commitContributionsByRepository[0].repository.primaryLanguage = null;
  assert.ok(validGraphQL(body));
});
test('validate pagination independently', () => {
  const body = fixture();
  delete body.data.user.contributionsCollection;
  assert.ok(validGraphQL(body, 'query { repositories }'));
  body.data.user.repositories.nodes[0].forkCount = -1;
  assert.ok(!validGraphQL(body, 'query { repositories }'));
});
