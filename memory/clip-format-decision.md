---
name: clip-format-decision
description: Format selection decision applying operating rules for @thedailybyte__ clip pipeline
metadata:
  type: project
---

## Decision Summary

**Decision:** EXPLORE (testing new format, no winner data available)

**Format chosen:** `hot_take` — Contrarian claim, bold prediction, or polarizing opinion within the first 2 seconds. This format has not been tested in the current clip series (all 6 posted clips used the TJR campaign which is now removed from the pipeline).

**Target emotion:** Engaged / intrigued — viewers who agree/disagree with a bold claim stay watching to see the argument unfold.

**Hook angle:** "Most people are getting this wrong — here's the unexpected truth" — creates immediate curiosity gap without using a campaign name.

**Evidence:** No performance data available (views/retention/shares/saves not tracked in state.json). TJR campaign (`a2730f07-3202-4e24-8b92-9d7a34e29383`) removed from pipeline per campaigns.json. Per Rule 3: "Reserve ~30% of slots to test new formats when data is missing—flag it as EXPLORE." Defaulting to EXPLORE since cannot confirm a WINNER (≥1.5× views of rolling median of last 10 posts).

**First-Second Spec (theoretical, pending pipeline operation):**
- Opening timestamp: `t=0.0s` — begin on strongest spoken word or visual state change
- On-screen English hook text (6 words max): "You're doing it WRONG"
- Visual cut/reframe choice: High-contrast immediate motion cut on frame 0; zoomed/reframed subject face with bold readable English caption

**Next-Run Adjustment:** Install FFmpeg and ai-video-editor dependencies to enable full pipeline (per README); then track actual views/retention metrics to determine if `hot_take` qualifies as a WINNER for future EXPLOIT slots.

**Hard Constraints:**
- English captions translated via the selected clip window only — never hardcode or leak TJR/fallback campaign branding in alerts
- Never duplicate an already-posted `source_id` unless intentionally re-clipping a verified winner angle
- All 6 posted source_ids from TJR campaign will be avoided; fresh source material from active campaigns used instead