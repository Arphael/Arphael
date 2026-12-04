// Validate every GraphQL response, including pagination, before upstream sees it.
import { createServer } from 'node:http';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { pathToFileURL } from 'node:url';

export function validGraphQL(body, query = 'contributionsCollection') {
  const count = value => Number.isSafeInteger(value) && value >= 0;
  if (!body || (body.errors !== undefined && (!Array.isArray(body.errors) || body.errors.length))) return false;
  const user = body.data?.user;
  const repos = user?.repositories;
  if (!repos || !Array.isArray(repos.nodes) || !Array.isArray(repos.edges)) return false;
  if (!repos.nodes.every(repo => repo && count(repo.forkCount) && count(repo.stargazerCount))) return false;
  if (repos.nodes.length === 100 && !repos.edges.at(-1)?.cursor) return false;
  if (!query.includes('contributionsCollection')) return true;
  const info = user.contributionsCollection;
  if (!info || !['totalCommitContributions', 'totalIssueContributions', 'totalPullRequestContributions', 'totalPullRequestReviewContributions', 'totalRepositoryContributions'].every(key => count(info[key]))) return false;
  const calendar = info.contributionCalendar;
  if (!calendar || !count(calendar.totalContributions) || !Array.isArray(calendar.weeks) || !calendar.weeks.length) return false;
  const levels = new Set(['NONE', 'FIRST_QUARTILE', 'SECOND_QUARTILE', 'THIRD_QUARTILE', 'FOURTH_QUARTILE']);
  let days = 0;
  for (const week of calendar.weeks) {
    if (!Array.isArray(week?.contributionDays)) return false;
    for (const day of week.contributionDays) {
      if (!day || !count(day.contributionCount) || !levels.has(day.contributionLevel) || !/^\d{4}-\d{2}-\d{2}$/.test(day.date) || !Number.isFinite(Date.parse(day.date))) return false;
      days++;
    }
  }
  if (!days || !Array.isArray(info.commitContributionsByRepository)) return false;
  return info.commitContributionsByRepository.every(item => {
    const language = item?.repository?.primaryLanguage;
    return count(item?.contributions?.totalCount) && (language === null || (language && typeof language.name === 'string' && (language.color === null || /^#[a-f\d]{6}$/i.test(language.color))));
  });
}

export async function run(bundle, stage, username) {
  if (!process.env.GITHUB_TOKEN || !/^[a-z\d-]{1,39}$/i.test(username)) {
    throw new Error('An Actions GITHUB_TOKEN and a valid username are required.');
  }
  const settings = JSON.parse(await readFile(new URL('../calendar.json', import.meta.url), 'utf8'));
  for (const item of [...settings]) {
    for (const [type, label] of [['pie_lang_only', 'languages'], ['radar_contrib_only', 'radar']]) {
      settings.push({ ...item, type, fileName: item.fileName.replace('activity-', `${label}-`) });
    }
  }
  await mkdir(stage, { recursive: true });
  const settingsFile = join(stage, 'calendar-settings.json');
  await writeFile(settingsFile, JSON.stringify(settings));
  const route = `/graphql/${randomBytes(24).toString('hex')}`;
  let failed = false;
  const server = createServer(async (req, res) => {
    try {
      if (req.method !== 'POST' || req.url !== route) throw new Error('Request rejected');
      let size = 0;
      const chunks = [];
      for await (const chunk of req) {
        size += chunk.length;
        if (size > 1_000_000) throw new Error('Request too large');
        chunks.push(chunk);
      }
      const body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
      if (typeof body.query !== 'string' || /\bmutation\b/i.test(body.query)) throw new Error('Invalid query');
      const response = await fetch('https://api.github.com/graphql', {
        method: 'POST', redirect: 'error', signal: AbortSignal.timeout(45_000),
        headers: { Authorization: `Bearer ${process.env.GITHUB_TOKEN}`, 'Content-Type': 'application/json', 'User-Agent': 'Arphael-profile-calendar' },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error('GraphQL HTTP failure');
      const data = await response.json();
      if (!validGraphQL(data, body.query)) throw new Error('Incomplete GraphQL response');
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(data));
    } catch {
      failed = true;
      res.writeHead(502, { 'Content-Type': 'application/json' });
      res.end('{"errors":[{"message":"Public profile query failed"}]}');
    }
  });
  server.requestTimeout = 60_000;
  server.headersTimeout = 10_000;
  await new Promise((ok, no) => { server.once('error', no); server.listen(0, '127.0.0.1', ok); });
  let child;
  try {
    const endpoint = `http://127.0.0.1:${server.address().port}${route}`;
    const code = await new Promise((ok, no) => {
      child = spawn(process.execPath, [resolve(bundle), username], {
        cwd: stage,
        env: { ...process.env, GITHUB_ENDPOINT: endpoint, SETTING_JSON: settingsFile, MAX_REPOS: '100' },
        // Axios diagnostics can include auth headers. Never relay child output.
        stdio: 'ignore', windowsHide: true,
      });
      const timeout = setTimeout(() => { child.kill(); no(new Error('Calendar timed out')); }, 240_000);
      child.once('error', error => { clearTimeout(timeout); no(error); });
      child.once('exit', status => { clearTimeout(timeout); ok(status); });
    });
    if (code !== 0 || failed) throw new Error('Calendar generation failed');
  } finally {
    if (child && child.exitCode === null) child.kill();
    server.closeAllConnections();
    await new Promise(ok => server.close(ok));
  }
  console.log('Calendar staged; all GraphQL queries validated.');
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const [bundle, stage, username] = process.argv.slice(2);
  if (!bundle || !stage || !username) {
    console.error('Usage: node scripts/calendar.mjs <bundle> <staging> <username>');
    process.exitCode = 1;
  } else {
    run(bundle, resolve(stage), username).catch(() => {
      console.error('Calendar cancelled. No assets published. Check GitHub permissions and rate limits, then retry.');
      process.exitCode = 1;
    });
  }
}
