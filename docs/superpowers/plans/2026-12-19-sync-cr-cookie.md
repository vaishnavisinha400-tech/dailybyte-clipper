# Sync CR Cookie Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a script `scripts/sync-cr-cookie.mjs` to synchronize Playwright storage state to GitHub Actions secrets.

**Architecture:** A Node.js module using `fs` to read the state file, `JSON.parse` to extract the cookie, and `child_process` (or `execSync`) to invoke `gh secret set`.

**Tech Stack:** Node.js, `gh` CLI.

**Spec:** Provided in conversation prompt.

## Global Constraints
- Must read `data/content-rewards-state.json` by default.
- Must extract cookies from Playwright storage state format.
- Must use `gh secret set CONTENT_REWARDS_COOKIE --body "<cookie>"` for update.
- Must never print secrets to logs.
- Must support `--state-path`, `--repo`, `--dry-run`.

## Review Focus
1. State file missing: Script should exit gracefully with error.
2. Invalid JSON in state file: Script should exit gracefully with error.
3. No cookies found in storage state: Script should exit gracefully with error.
4. `gh` CLI not authenticated: Script should report authentication error.
5. `gh secret set` failure: Script should report command failure.

---

### Task 1: Scaffolding and Arguments Parsing

**Files:**
- Create: `scripts/sync-cr-cookie.mjs`

**Interfaces:**
- Produces: Command-line interface with `--state-path`, `--repo`, `--dry-run`.

- [ ] **Step 1: Create `scripts/sync-cr-cookie.mjs` with basic argument parsing**

```javascript
#!/usr/bin/env node
import { parseArgs } from 'node:util';

const { values } = parseArgs({
  options: {
    'state-path': { type: 'string', default: 'data/content-rewards-state.json' },
    'repo': { type: 'string' },
    'dry-run': { type: 'boolean', default: false },
  },
});

console.log('Syncing cookie...', values);
```

- [ ] **Step 2: Commit**

```bash
git add scripts/sync-cr-cookie.mjs
git commit -m "feat: scaffold sync-cr-cookie.mjs"
```

### Task 2: Cookie Extraction and Validation

**Files:**
- Modify: `scripts/sync-cr-cookie.mjs`

**Interfaces:**
- Consumes: `state-path` from Task 1.

- [ ] **Step 1: Implement file reading and cookie extraction**

```javascript
import fs from 'node:fs';

function extractCookie(statePath) {
  const data = JSON.parse(fs.readFileSync(statePath, 'utf8'));
  const cookies = data.cookies || [];
  // Assuming standard Playwright state format.
  // We need to format them as "name=value; name2=value2"
  return cookies.map(c => `${c.name}=${c.value}`).join('; ');
}
```

- [ ] **Step 2: Commit**

```bash
git add scripts/sync-cr-cookie.mjs
git commit -m "feat: implement cookie extraction"
```

### Task 3: GitHub Secret Update Integration

**Files:**
- Modify: `scripts/sync-cr-cookie.mjs`

**Interfaces:**
- Consumes: `cookie` string from Task 2, `repo`, `dry-run` from Task 1.

- [ ] **Step 1: Implement `gh secret set` logic**

```javascript
import { execSync } from 'node:child_process';

function updateSecret(cookie, repo, dryRun) {
  const args = ['secret', 'set', 'CONTENT_REWARDS_COOKIE', '--body', cookie];
  if (repo) args.push('--repo', repo);
  
  if (dryRun) {
    console.log(`[DRY RUN] gh ${args.join(' ')}`);
    return;
  }
  
  execSync(`gh ${args.join(' ')}`, { stdio: 'inherit' });
}
```

- [ ] **Step 2: Commit**

```bash
git add scripts/sync-cr-cookie.mjs
git commit -m "feat: implement gh secret update"
```
