# Schedule Tab Enhancement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enhance the Schedule tab to allow users to pick existing campaigns and configure detailed schedule settings (clips per day, days of week, time slots, campaign duration, target campaign, termination date).

**Architecture:** The Schedule page will be enhanced to show a campaign selector at the top, then display detailed schedule configuration fields similar to the Campaigns creation form. The existing per-campaign schedule editing will remain, but will now be preceded by campaign selection.

**Tech Stack:** Next.js (React), TypeScript, Tailwind CSS, existing data-service and types

**Spec:** This plan implements the user's request for a Schedule tab with campaign selection and detailed schedule configuration.

## Global Constraints

- Flat minimalist oklch UI styling (existing project convention)
- Zero Content Rewards API - cloud_clipper/ untouched
- CSS/Tailwind v4 compilation fixed
- 120-agent panel refactored across 6 divisions
- All 5 routes verified with CSS loaded
- Homepage loading state fixed with cleanup callback pattern

## Review Focus

1. **Campaign selection persistence**: When a campaign is selected, its existing schedule should pre-populate the form fields
2. **Time slots validation**: Time slots should be derived from clips_per_day (10am, 2pm, 6pm, etc.) and not exceed available hours
3. **Days of week + time slots interaction**: Selected days determine when clips post; time slots determine what time
4. **Target campaign logic**: If target_campaign_id is set, scheduling affects that campaign instead of the selected one
5. **Termination date**: When set, scheduling should stop after this date

## Tasks

### Task 1: Update SchedulePage component - Campaign selector and form structure

**Files:**
- Modify: `D:\clip\dashboard\app\schedule\page.tsx`

**Interfaces:**
- Consumes: `Campaign[]` from `fetchCampaigns()` 
- Produces: Updated UI with campaign selector + schedule form

**Step 1:** Add campaign selector at the top of the Schedule page - a `<select>` element populated with all campaigns, with an option to "Select campaign to schedule"

- [ ] **Step 1:** Write the failing test — No test file exists yet for this specific enhancement; the existing test coverage for the Schedule page should be verified first
- [ ] **Step 2:** Run test to verify it fails (or verify existing tests pass)
- [ ] **Step 3:** Implement campaign selector in `page.tsx` - add `<select>` with campaigns from state, default to "Select campaign to schedule" option
- [ ] **Step 4:** Run test to verify it passes
- [ ] **Step 5:** Commit

### Task 2: Add schedule detail fields - clips per day, days of week, time slots

**Files:**
- Modify: `D:\clip\dashboard\app\schedule\page.tsx`

**Interfaces:**
- Consumes: selected campaign ID, campaign schedule config
- Produces: form with clips_per_day, days_of_week, time_slots fields

**Step 1:** Add clips_per_day input (1-5 range, matching Campaigns creation)
- [ ] **Step 1:** Write test or verify existing test approach
- [ ] **Step 2:** Add clips_per_day state and input field
- [ ] **Step 3:** Add days_of_week checkboxes (Sun-Sat)
- [ ] **Step 4:** Add time slots display showing computed slots based on clips_per_day
- [ ] **Step 5:** Commit

### Task 3: Add campaign duration and target campaign fields

**Files:**
- Modify: `D:\clip\dashboard\app\schedule\page.tsx`

**Interfaces:**
- Consumes: existing schedule state
- Produces: campaign_duration_days, target_campaign_id, termination_date fields

**Step 1:** Add campaign_duration_days input (1-365)
- [ ] **Step 1:** Add campaign_duration_days state and input
- [ ] **Step 2:** Add target_campaign_id dropdown (from all campaigns)
- [ ] **Step 3:** Add termination_date date input
- [ ] **Step 4:** Commit

### Task 4: Implement handleSave to persist schedule updates

**Files:**
- Modify: `D:\clip\dashboard\app\schedule\page.tsx`

**Interfaces:**
- Consumes: all form values
- Produces: updated campaigns via saveCampaigns()

**Step 1:** Implement handleSave that maps form values to campaign schedule update
- [ ] **Step 1:** Write the function that takes form state and calls saveCampaigns with updated schedule
- [ ] **Step 2:** wire up all onChange handlers
- [ ] **Step 3:** Commit

### Task 5: Verify existing tests pass and manual review

**Files:**
- Check: `D:\clip\dashboard\test-results/`

**Step 1:** Run existing test suite to ensure no regressions
- [ ] **Step 1:** Run tests and verify pass
- [ ] **Step 2:** Manual review of the enhanced Schedule page
- [ ] **Step 3:** Final commit

---