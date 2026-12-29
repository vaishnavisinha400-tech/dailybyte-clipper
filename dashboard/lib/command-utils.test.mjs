import assert from "node:assert/strict";
import test from "node:test";
import { submissionCounts, submissionStatus } from "./command-utils.ts";

const NOW = new Date("2026-12-29T18:00:00Z");
const UUID = "a2730f07-3202-4e24-8b92-9d7a34e29383";
const clip = (daysAgo, extra = {}) => ({
  timestamp: new Date(NOW.getTime() - daysAgo * 86400000).toISOString(),
  reel_permalink: "https://instagram.com/reel/x",
  cr_campaign_id: UUID,
  campaign_id: UUID,
  submitted: false,
  submit_attempts: 1,
  ...extra,
});

test("submissionStatus mirrors python classification", () => {
  assert.equal(submissionStatus(clip(1), NOW), "actionable");
  assert.equal(submissionStatus(clip(1, { cr_campaign_id: "", campaign_id: "slug" }), NOW), "manual");
  assert.equal(submissionStatus(clip(1, { submit_attempts: 5 }), NOW), "manual");
  assert.equal(submissionStatus(clip(8), NOW), "expired");
  assert.equal(submissionStatus(clip(30, { submitted: true }), NOW), "submitted");
});

test("submissionCounts splits actionable from dead backlog", () => {
  const counts = submissionCounts(
    [clip(0), clip(1, { cr_campaign_id: "", campaign_id: "slug" }), clip(9), clip(2, { submitted: true })],
    NOW
  );
  assert.deepEqual(counts, { submitted: 1, actionable: 1, manual: 1, expired: 1 });
});
