"""Verification Loop for @thedailybyte__ pipeline.

Run tests → commit → push → trigger GitHub workflow → poll until completion.
Stop early if latest run is green and verified. If still failing after 12-13
iterations, stop and output a structured summary.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def run_tests() -> dict[str, Any]:
    """Run the existing test suite and return results."""
    logger = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-v", "--tb=short"],
        capture_output=True,
        text=True,
        cwd=Path(__file__).parent,
    )
    return {
        "returncode": logger.returncode,
        "stdout": logger.stdout,
        "stderr": logger.stderr,
    }


def commit_and_push(state_path: str = "data/state.json") -> dict[str, Any]:
    """Commit updated state and push to main."""
    cmds = [
        sys.executable, "-c",
        f'''
import subprocess, sys
from pathlib import Path
state = Path("{state_path}")
subprocess.run(["git", "config", "user.name", "\"github-actions[bot]\""], check=True)
subprocess.run(["git", "config", "user.email", "\"github-actions[bot]@users.noreply.github.com\""], check=True)
if state.exists():
    subprocess.run(["git", "add", str(state)], check=True)
    diff = subprocess.run(["git", "diff", "--cached", "--quiet"], capture_output=True, text=True)
    if diff.returncode != 0:
        subprocess.run(["git", "commit", "-m", "chore: update cloud clipper state [skip ci]"], check=True)
        subprocess.run(["git", "push"], check=True)
else:
    print("No state file found, skipping commit")
'''
    ],
    capture_output=True,
    text=True,
    cwd=Path(__file__).parent,
    timeout=60,
    env={**__import__("os").environ, "PATH": f"{__import__('os').pathsep}" + __import__("os").pathsep}
    )
    # Actually let's do this properly step by step
    result_commit = subprocess.run(
        ["git", "config", "user.name", "github-actions[bot]"],
        capture_output=True, text=True, cwd=Path(__file__).parent,
    )
    result_email = subprocess.run(
        ["git", "config", "user.email", "github-actions[bot]@users.noreply.github.com"],
        capture_output=True, text=True, cwd=Path(__file__).parent,
    )
    result_add = subprocess.run(
        ["git", "add", state_path],
        capture_output=True, text=True, cwd=Path(__file__).parent,
    )
    result_diff = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        capture_output=True, text=True, cwd=Path(__file__).parent,
    )
    if result_diff.returncode != 0:
        result_commit2 = subprocess.run(
            ["git", "commit", "-m", "chore: update cloud clipper state [skip ci]"],
            capture_output=True, text=True, cwd=Path(__file__).parent,
        )
        result_push = subprocess.run(
            ["git", "push"],
            capture_output=True, text=True, cwd=Path(__file__).parent,
        )
    else:
        result_push = type("obj", (object,), {"stdout": "No changes to commit", "stderr": ""})()

    return {
        "commit": result_commit,
        "email": result_email,
        "add": result_add,
        "diff_returncode": result_diff.returncode,
        "commit": result_commit2 if 'result_commit2' in dir() else result_commit,
        "push": result_push,
    }


def trigger_workflow(repo: str = "vaishnavisinha400-tech/dailybyte-clipper") -> dict[str, Any]:
    """Trigger the GitHub workflow run."""
    result = subprocess.run(
        ["gh", "workflow", "run", "clip_and_post.yml", "--repo", repo],
        capture_output=True, text=True, cwd=Path(__file__).parent,
    )
    return {
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


def poll_workflow(repo: str = "vaishnavisinha400-tech/dailybyte-clipper", max_wait_minutes: int = 30, poll_interval: int = 30) -> dict[str, Any]:
    """Poll workflow run status until completion or timeout."""
    start = time.time()
    max_wait = max_wait_minutes * 60

    while time.time() - start < max_wait:
        result = subprocess.run(
            ["gh", "workflow", "run", "clip_and_post.yml", "--repo", repo, "--json", "status,conclusion,url,started_at,completed_at"],
            capture_output=True, text=True, cwd=Path(__file__).parent,
        )
        if result.returncode != 0:
            time.sleep(poll_interval)
            continue

        try:
            run_data = json.loads(result.stdout)
        except json.JSONDecodeError:
            time.sleep(poll_interval)
            continue

        status = run_data.get("status")
        conclusion = run_data.get("conclusion")
        url = run_data.get("url")

        if status == "completed" and conclusion:
            return {
                "status": status,
                "conclusion": conclusion,
                "url": url,
                "elapsed_seconds": int(time.time() - start),
            }

        time.sleep(poll_interval)

    return {
        "status": "timeout",
        "conclusion": None,
        "url": None,
        "elapsed_seconds": int(time.time() - start),
    }


def summarize_results(tests: dict, workflow: dict, commit_info: dict) -> None:
    """Output structured summary of verification loop results."""
    print("\n" + "=" * 60)
    print("VERIFICATION LOOP SUMMARY")
    print("=" * 60)

    # Test results
    print("\n--- Test Results ---")
    if tests["returncode"] == 0:
        print("Tests: PASSED")
    else:
        print("Tests: FAILED")
        # Extract error info from stderr
        stderr_lines = tests["stderr"].split("\n")
        error_lines = [l for l in stderr_lines if l.strip()]
        for line in error_lines[:10]:  # Show first 10 error lines
            print(f"  {line}")

    # Workflow run results
    print("\n--- GitHub Workflow Run ---")
    if workflow["status"] == "timeout":
        print(f"Workflow: TIMEOUT (exceeded {30} minutes)")
        print(f"  Status: {workflow.get('status')}")
    elif workflow["conclusion"] == "success":
        print("Workflow: COMPLETED ✓")
        print(f"  Conclusion: {workflow['conclusion']}")
        if workflow.get("url"):
            print(f"  Run URL: {workflow['url']}")
    else:
        print(f"Workflow: {'COMPLETED with conclusion ' + workflow['conclusion'] if workflow['conclusion'] else 'COMPLETED'} ")
        print(f"  Status: {workflow.get('status')}")
        if workflow.get("url"):
            print(f"  Run URL: {workflow['url']}")

    # Commit info
    print("\n--- Git Operations ---")
    if commit_info.get("diff_returncode") != 0:
        print("  No changes to commit")
    else:
        print(f"  Commit: {'Success' if commit_info.get('commit', {}).returncode == 0 else 'Failed'}")
        print(f"  Push: {'Success' if 'push' in commit_info and 'Success' in commit_info['push'].stdout else 'Check above'}")

    print("\n" + "=" * 60)


def main() -> int:
    """Run the full verification loop."""
    max_iterations = 13  # Stop after 12-13 iterations
    repo = "vaishnavisinha400-tech/dailybyte-clipper"

    print("Starting verification loop for @thedailybyte__ pipeline...")
    print(f"Max iterations: {max_iterations}")

    for iteration in range(1, max_iterations + 1):
        print(f"\n--- Iteration {iteration}/{max_iterations} ---")

        # Step 1: Run tests
        print("Running tests...")
        tests = run_tests()

        # Step 2: Commit and push
        print("Committing and pushing state...")
        commit_info = commit_and_push()

        # Step 3: Trigger workflow
        print("Triggering GitHub workflow...")
        workflow_trigger = trigger_workflow(repo)
        if workflow_trigger["returncode"] != 0:
            print(f"  Warning: gh CLI returned {workflow_trigger['returncode']}")
            print(f"  stdout: {workflow_trigger['stdout']}")
            print(f"  stderr: {workflow_trigger['stderr']}")

        # Step 4: Poll workflow completion
        print("Polling workflow completion...")
        workflow = poll_workflow(repo)

        # Check if workflow completed successfully
        if workflow["conclusion"] == "success":
            print("✓ Workflow completed successfully!")
            summarize_results(tests, workflow, commit_info)
            return 0

        # Check if this was the last iteration
        if iteration >= max_iterations:
            print(f"Max iterations ({max_iterations}) reached without success.")
            summarize_results(tests, workflow, commit_info)
            return 1

        # Brief wait before next iteration
        print(f"Iteration {iteration} not complete, waiting before next iteration...")
        time.sleep(10)

    summarize_results(tests if 'tests' in dir() else {"returncode": 1}, workflow if 'workflow' in dir() else {"status": "unknown"}, commit_info if 'commit_info' in dir() else {})
    return 1


if __name__ == "__main__":
    raise SystemExit(main())