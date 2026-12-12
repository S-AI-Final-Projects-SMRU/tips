#!/usr/bin/env python3
"""Reproducible failure-diagnosis check for R11-T007 (git diff HEAD)."""

import json
import pathlib
import subprocess
import sys
import tempfile


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORK_DIR = pathlib.Path(__file__).resolve().parent


def run_git(args, cwd=None, check=True):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=check,
        text=True,
        capture_output=True,
    )


def run_failure_and_recovery_check():
    with tempfile.TemporaryDirectory() as tmp:
        repo_dir = pathlib.Path(tmp) / "repo"
        run_git(["init", "-b", "main", str(repo_dir)])
        run_git(["config", "user.name", "Course Student"], cwd=repo_dir)
        run_git(["config", "user.email", "student@example.invalid"], cwd=repo_dir)

        # Bad case: unborn HEAD before any commit exists
        notes_file = repo_dir / "notes.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        run_git(["add", "notes.txt"], cwd=repo_dir)

        head_before = run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_dir, check=False)
        assert head_before.returncode != 0, "Expected HEAD to be unborn before first commit"

        bad_diff = run_git(["diff", "HEAD"], cwd=repo_dir, check=False)
        assert bad_diff.returncode != 0, "Expected `git diff HEAD` to fail on unborn HEAD"
        assert "HEAD" in bad_diff.stderr, f"Expected HEAD error category in stderr, got: {bad_diff.stderr!r}"

        # Pre-commit workaround: git diff --cached works even on unborn HEAD
        cached_before = run_git(["diff", "--cached"], cwd=repo_dir)
        assert "+alpha" in cached_before.stdout, "Expected staged alpha in git diff --cached"

        # Smallest correction: make commit A so HEAD resolves
        run_git(["commit", "-m", "A: add notes.txt"], cwd=repo_dir)
        commit_a = run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()

        # Commit B + topic branch at B
        with notes_file.open("a", encoding="utf-8") as f:
            f.write("beta\n")
        run_git(["add", "notes.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "B: append beta to notes.txt"], cwd=repo_dir)
        run_git(["branch", "topic"], cwd=repo_dir)
        commit_b = run_git(["rev-parse", "topic"], cwd=repo_dir).stdout.strip()

        # Commit C
        todo_file = repo_dir / "todo.txt"
        todo_file.write_text("one\n", encoding="utf-8")
        run_git(["add", "todo.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "C: add todo.txt"], cwd=repo_dir)
        commit_c = run_git(["rev-parse", "main"], cwd=repo_dir).stdout.strip()

        # Assert branch/commit topology dynamically
        assert run_git(["rev-parse", "topic^"], cwd=repo_dir).stdout.strip() == commit_a
        assert run_git(["rev-parse", "main^"], cwd=repo_dir).stdout.strip() == commit_b

        # Repaired case: stage a change to todo.txt and leave an unstaged change in notes.txt
        with todo_file.open("a", encoding="utf-8") as f:
            f.write("two\n")
        run_git(["add", "todo.txt"], cwd=repo_dir)

        with notes_file.open("a", encoding="utf-8") as f:
            f.write("gamma\n")

        staged_only = run_git(["diff", "--cached"], cwd=repo_dir).stdout
        unstaged_only = run_git(["diff"], cwd=repo_dir).stdout
        assert "+two" in staged_only and "+gamma" not in staged_only
        assert "+gamma" in unstaged_only and "+two" not in unstaged_only

        repaired_diff = run_git(["diff", "HEAD"], cwd=repo_dir)
        assert repaired_diff.returncode == 0
        assert "todo.txt" in repaired_diff.stdout and "+two" in repaired_diff.stdout, (
            f"Expected staged todo.txt change in git diff HEAD:\n{repaired_diff.stdout}"
        )
        assert "notes.txt" in repaired_diff.stdout and "+gamma" in repaired_diff.stdout, (
            f"Expected unstaged notes.txt change in git diff HEAD:\n{repaired_diff.stdout}"
        )

        return {
            "bad_case_returncode": bad_diff.returncode,
            "bad_case_head_unborn": head_before.returncode != 0,
            "commit_a": commit_a,
            "commit_b": commit_b,
            "commit_c": commit_c,
            "repaired_returncode": repaired_diff.returncode,
            "repaired_shows_staged_todo": "+two" in repaired_diff.stdout,
            "repaired_shows_unstaged_notes": "+gamma" in repaired_diff.stdout,
        }


def verify_docs():
    tips_path = REPO_ROOT / "tips.json"
    readme_path = REPO_ROOT / "README.md"

    tips = json.loads(tips_path.read_text(encoding="utf-8"))
    matches = [t for t in tips if t.get("title") == "Show both staged and unstaged changes"]
    assert len(matches) == 1, f"Expected 1 matching tip, found {len(matches)}"
    tip = matches[0]
    assert tip["tip"] == "git diff HEAD"
    alts = tip.get("alternatives") or []
    assert len(alts) >= 1, "Expected troubleshooting alternative in tips.json"
    alt_text = "\n".join(alts)
    assert "Triggering state:" in alt_text
    assert "Error category:" in alt_text
    assert "Smallest correction:" in alt_text

    readme = readme_path.read_text(encoding="utf-8")
    assert "* [Show both staged and unstaged changes](#show-both-staged-and-unstaged-changes)" in readme
    assert "### Show both staged and unstaged changes" in readme
    assert "git diff HEAD" in readme
    assert "Triggering state:" in readme
    fence_count = readme.count("```")
    assert fence_count % 2 == 0, f"Unbalanced Markdown code fences: {fence_count}"

    return {
        "tips_count": len(tips),
        "tip_title": tip["title"],
        "readme_fence_count": fence_count,
    }


def main():
    git_version = run_git(["--version"]).stdout.strip()
    python_version = sys.version.split()[0]

    check_result = run_failure_and_recovery_check()
    docs_check = verify_docs()

    evidence = {
        "task": "R11-T007",
        "tool_versions": {
            "git": git_version,
            "python": python_version,
        },
        "inputs": {
            "branch": "main",
            "topic_branch_at": "B",
            "author": "Course Student <student@example.invalid>",
            "commits": {
                "A": "notes.txt = 'alpha\\n'",
                "B": "notes.txt += 'beta\\n' (topic)",
                "C": "todo.txt = 'one\\n'",
            },
            "bad_command": "git diff HEAD (before first commit / unborn HEAD)",
            "repaired_command": "git diff HEAD (after initial commit, with staged +two and unstaged +gamma)",
        },
        "expected": {
            "bad_case_nonzero_exit": True,
            "repaired_case_exit_zero": True,
            "shows_both_staged_and_unstaged": True,
        },
        "actual": {
            "git_check": check_result,
            "docs_check": docs_check,
        },
        "status": "PASS",
    }

    out_file = WORK_DIR / "results.json"
    out_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("All R11-T007 checks passed.")


if __name__ == "__main__":
    main()
