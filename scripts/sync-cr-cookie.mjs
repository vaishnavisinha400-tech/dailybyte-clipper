#!/usr/bin/env node
import { parseArgs } from 'node:util';
import fs from 'node:fs';
import { spawnSync } from 'node:child_process';

// Parse command line arguments
const { values } = parseArgs({
  options: {
    'state-path': {
      type: 'string',
      default: 'data/content-rewards-state.json',
      short: 's',
    },
    'repo': {
      type: 'string',
      short: 'r',
    },
    'dry-run': {
      type: 'boolean',
      default: false,
      short: 'd',
    },
    'sync-state-json': {
      type: 'boolean',
      default: true,
    },
  },
});

const statePath = values['state-path'];
const repo = values['repo'];
const dryRun = values['dry-run'];
const syncStateJson = values['sync-state-json'];

console.log(`[sync-cr-cookie] Reading storage state from: ${statePath}`);

if (!fs.existsSync(statePath)) {
  console.error(`[ERROR] State file not found: ${statePath}`);
  console.error('Please generate content-rewards-state.json first or specify --state-path');
  process.exit(1);
}

let stateData;
try {
  const content = fs.readFileSync(statePath, 'utf8');
  stateData = JSON.parse(content);
} catch (err) {
  console.error(`[ERROR] Failed to read or parse JSON from ${statePath}:`, err.message);
  process.exit(1);
}

const cookies = stateData.cookies || [];
if (!Array.isArray(cookies) || cookies.length === 0) {
  console.error(`[ERROR] No cookies found in storage state file: ${statePath}`);
  process.exit(1);
}

// Format as cookie header string: name=value; name2=value2
const cookieString = cookies
  .filter((c) => c && c.name && c.value)
  .map((c) => `${c.name}=${c.value}`)
  .join('; ');

if (!cookieString) {
  console.error('[ERROR] Extracted cookie string is empty');
  process.exit(1);
}

console.log(`[sync-cr-cookie] Successfully extracted ${cookies.length} cookie(s)`);

function runGhSecretSet(secretName, secretValue) {
  const repoArgs = repo ? ['--repo', repo] : [];
  const cmdArgs = ['secret', 'set', secretName, ...repoArgs];

  if (dryRun) {
    console.log(`[DRY RUN] Would set secret ${secretName} in ${repo || 'current repo'} (${secretValue.length} chars)`);
    return true;
  }

  // Pass value via stdin to prevent leaking in process lists or logs
  const result = spawnSync('gh', cmdArgs, {
    input: secretValue,
    encoding: 'utf-8',
    stdio: ['pipe', 'pipe', 'pipe'],
  });

  if (result.error) {
    console.error(`[ERROR] Failed to execute 'gh' CLI:`, result.error.message);
    if (result.error.code === 'ENOENT') {
      console.error('Make sure GitHub CLI (gh) is installed and available in PATH.');
    }
    return false;
  }

  if (result.status !== 0) {
    console.error(`[ERROR] Failed to set secret ${secretName}:`);
    console.error(result.stderr || result.stdout);
    return false;
  }

  console.log(`[SUCCESS] Updated GitHub secret: ${secretName}`);
  return true;
}

// 1. Set CONTENT_REWARDS_COOKIE
const okCookie = runGhSecretSet('CONTENT_REWARDS_COOKIE', cookieString);
if (!okCookie) {
  process.exit(1);
}

// 2. Set CONTENT_REWARDS_STATE_JSON if enabled
if (syncStateJson) {
  const stateJsonStr = JSON.stringify(stateData);
  const okState = runGhSecretSet('CONTENT_REWARDS_STATE_JSON', stateJsonStr);
  if (!okState) {
    process.exit(1);
  }
}

console.log('[sync-cr-cookie] Done!');
