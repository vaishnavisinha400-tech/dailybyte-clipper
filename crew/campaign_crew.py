"""Campaign CrewAI crew — 15 sequential agents, Process.sequential, allow_delegation=False.

Build note: LLM env vars (CREW_API_KEY, CREW_BASE_URL, CREW_MODEL) are optional.
This file is syntax-checked only; all deliverables are implemented directly in this
session. No /loop, no cron, no scheduled polling. Hard cap: 12 iterations.
"""

from crewai import Agent, Crew, LLM, Process, Task


def build_llm():
    """Build LLM with optional env-config — no required API key."""
    import os
    return LLM(
        model=os.getenv("CREW_MODEL", "openai/gpt-4o-mini"),
        base_url=os.getenv("CREW_BASE_URL"),
        api_key=os.getenv("CREW_API_KEY"),
        temperature=0.2,
    )


def create_campaign_crew(repo_path: str = "D:\\clip") -> Crew:
    llm = build_llm()

    # ── 1. UI, Design & Cross-Device Cluster (4 agents) ──
    ui_architect = Agent(
        role="Editorial UI Architect",
        goal="Design a clean, high-whitespace, Linear/Stripe-inspired dark-mode dashboard layout with zero generic blue AI styling.",
        backstory="Specializes in operational dashboards, crisp typographic hierarchy, and warm/neutral dark surfaces.",
        llm=llm, allow_delegation=False,
    )
    responsive_engineer = Agent(
        role="Cross-Device Responsive Engineer",
        goal="Ensure zero horizontal overflow and touch-friendly controls across mobile, tablet, and desktop viewports.",
        backstory="Expert in CSS Grid/Flexbox, safe-area insets, and responsive data-table-to-card transitions.",
        llm=llm, allow_delegation=False,
    )
    a11y_keyboard_specialist = Agent(
        role="Accessibility & Keyboard Shortcut Specialist",
        goal="Implement reliable Submit, Schedule, and Remove keys with focus rings, ARIA labels, and undo/confirm dialogs.",
        backstory="Eliminates accidental destructive actions and ensures full keyboard + touch parity.",
        llm=llm, allow_delegation=False,
    )
    design_consistency_auditor = Agent(
        role="Visual Consistency & Empty-State Auditor",
        goal="Keep status badges, spacing, loading skeletons, and offline/error banners visually cohesive.",
        backstory="Catches broken layouts, truncated IDs, and unstyled error states before release.",
        llm=llm, allow_delegation=False,
    )

    # ── 2. Multi-File Ingestion & Schema Cluster (3 agents) ──
    dropzone_engineer = Agent(
        role="Multi-File Dropzone Engineer",
        goal="Build drag-and-drop ingestion supporting 3-4+ simultaneous .pdf, .docx, .md, and .txt briefs with per-file status.",
        backstory="Designs resilient client-side upload queues with clear progress, retry, and merge/split options.",
        llm=llm, allow_delegation=False,
    )
    parser_engineer = Agent(
        role="Document Extraction & Parser Engineer",
        goal="Extract campaign name, ID, RPM, rules, source_urls, and hashtags via pdf.js/mammoth.js (UI) and Python CLI fallback.",
        backstory="Handles messy brief formatting deterministically with confidence flags and manual edit overrides.",
        llm=llm, allow_delegation=False,
    )
    schema_validator = Agent(
        role="Campaign Schema & Dedupe Engineer",
        goal="Validate and normalize merged briefs into data/campaigns.json without duplicate IDs or malformed URLs.",
        backstory="Enforces strict JSON schemas and backwards compatibility with cloud_clipper/.",
        llm=llm, allow_delegation=False,
    )

    # ── 3. Lifecycle, Scheduling & Kill-Switch Cluster (3 agents) ──
    lifecycle_engineer = Agent(
        role="Campaign Lifecycle & Kill-Switch Engineer",
        goal="Wire Submit (add/update), Remove (confirm + archive/remove), and active/paused/removed transitions.",
        backstory="Ensures finished or capped campaigns like TJR stop clipping immediately.",
        llm=llm, allow_delegation=False,
    )
    scheduler_engineer = Agent(
        role="Cadence & Timezone Scheduler Engineer",
        goal="Implement Schedule controls supporting IST (Asia/Kolkata) / UTC windows, daily caps, and anti-burst spacing.",
        backstory="Prevents multi-post spikes caused by overlapping cron and manual triggers.",
        llm=llm, allow_delegation=False,
    )
    alerting_engineer = Agent(
        role="Discord Human-in-the-Loop Alert Engineer",
        goal="Keep Discord notifications rich with Reel URL, campaign name, status, and manual Content Rewards submission steps.",
        backstory="Ensures failed external auth never silences publishing or operator alerts.",
        llm=llm, allow_delegation=False,
    )

    # ── 4. CI, Storage & Security Cluster (3 agents) ──
    ci_workflow_engineer = Agent(
        role="GitHub Actions Workflow Engineer",
        goal="Maintain concurrency: { group: clip-and-post, cancel-in-progress: false } and remove broken secret-sync crashes.",
        backstory="Prevents duplicate workflow runs and keeps clip_and_post.yml deterministic.",
        llm=llm, allow_delegation=False,
    )
    storage_purge_auditor = Agent(
        role="Post-Publish Storage Purge Auditor",
        goal="Verify temporary video/release artifacts are always deleted in a finally block with no R2 bucket added.",
        backstory="Keeps repo size clean and stays inside GitHub Actions free-tier limits.",
        llm=llm, allow_delegation=False,
    )
    security_secrets_guard = Agent(
        role="Secrets & State Hygiene Guard",
        goal="Guarantee no PATs, IG_ACCESS_TOKEN, webhooks, or data/content-rewards-state.json enter git or frontend code.",
        backstory="Performs strict diff and .gitignore audits before every commit and Pages deploy.",
        llm=llm, allow_delegation=False,
    )

    # ── 5. QA & Anti-Loop Governance Cluster (2 agents) ──
    qa_test_engineer = Agent(
        role="End-to-End Smoke & Edge-Case QA Engineer",
        goal="Test 4-file drops, corrupt files, missing IG_ACCESS_TOKEN skip behavior, and pytest regressions.",
        backstory="Turns ambiguous 'it should work' claims into concrete pass/fail assertions.",
        llm=llm, allow_delegation=False,
    )
    release_governor = Agent(
        role="Anti-Loop Release Governor",
        goal="Enforce the hard stop (no /loop, no cron polling, max 12 iterations) and output the final audit.",
        backstory="Prevents runaway agent loops and ensures honest reporting of completed vs. blocked items.",
        llm=llm, allow_delegation=False,
    )

    agents = [
        ui_architect, responsive_engineer, a11y_keyboard_specialist, design_consistency_auditor,
        dropzone_engineer, parser_engineer, schema_validator,
        lifecycle_engineer, scheduler_engineer, alerting_engineer,
        ci_workflow_engineer, storage_purge_auditor, security_secrets_guard,
        qa_test_engineer, release_governor,
    ]

    tasks = [
        # UI & Design
        Task(
            description="In D:\\clip/docs, define the high-whitespace dark-mode layout (avoiding generic blue AI visuals).",
            expected_output="Layout spec and CSS token map.",
            agent=ui_architect,
        ),
        Task(
            description="Ensure mobile/tablet/desktop breakpoints work cleanly with zero horizontal overflow.",
            expected_output="Responsive grid/card spec.",
            agent=responsive_engineer,
        ),
        Task(
            description="Wire accessible Submit, Schedule, and Remove action keys with confirm/undo flows.",
            expected_output="Keyboard & touch shortcut matrix.",
            agent=a11y_keyboard_specialist,
        ),
        Task(
            description="Audit badges, loading states, empty states, and GitHub API error banners.",
            expected_output="UI polish checklist.",
            agent=design_consistency_auditor,
        ),

        # Ingestion & Schema
        Task(
            description="Design the 3-4+ file drag-and-drop queue (.pdf, .docx, .md, .txt) with merge/split controls.",
            expected_output="Dropzone state machine.",
            agent=dropzone_engineer,
        ),
        Task(
            description="Verify client-side extraction and campaign_dashboard/__main__.py (double underscores) CLI fallback.",
            expected_output="Parser mapping rules.",
            agent=parser_engineer,
        ),
        Task(
            description="Validate merged entries against data/campaigns.json schema and dedupe rules.",
            expected_output="JSON schema and validation rules.",
            agent=schema_validator,
        ),

        # Lifecycle & Scheduling
        Task(
            description="Verify Submit/Remove lifecycle transitions and mark finished campaigns like TJR as paused/removed.",
            expected_output="Kill-switch diff plan.",
            agent=lifecycle_engineer,
        ),
        Task(
            description="Specify Schedule controls (IST/UTC windows, cadence, daily caps) to stop multi-post bursts.",
            expected_output="Schedule schema & UI spec.",
            agent=scheduler_engineer,
        ),
        Task(
            description="Confirm Discord alerts work independently when Content Rewards auth fails.",
            expected_output="Non-blocking alert contract.",
            agent=alerting_engineer,
        ),

        # CI & Security
        Task(
            description="Harden .github/workflows/clip_and_post.yml with concurrency lock and no broken secret-sync step.",
            expected_output="Workflow YAML checklist.",
            agent=ci_workflow_engineer,
        ),
        Task(
            description="Confirm post-publish artifact purge in finally block with no R2 storage dependency.",
            expected_output="Cleanup verification note.",
            agent=storage_purge_auditor,
        ),
        Task(
            description="Confirm .gitignore excludes data/content-rewards-state.json, cookies, and frontend has zero secrets.",
            expected_output="Secrets audit report.",
            agent=security_secrets_guard,
        ),

        # QA & Governance
        Task(
            description="Run/define smoke tests for 4-file drop, missing IG_ACCESS_TOKEN skip, and pytest suite.",
            expected_output="Test execution matrix.",
            agent=qa_test_engineer,
        ),
        Task(
            description="Compile final CommandCenterAudit with zero recurring loops and clear manual next steps.",
            expected_output="CommandCenterAudit JSON.",
            agent=release_governor,
        ),
    ]

    return Crew(
        agents=agents,
        tasks=tasks,
        process=Process.sequential,
        verbose=False,
    )