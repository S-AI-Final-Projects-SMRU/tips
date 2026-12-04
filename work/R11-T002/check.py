#!/usr/bin/env python3
"""Reproducible state-transition check for R11-T002 (git archive)."""

import json
import pathlib
import subprocess
import sys
import tempfile
import zipfile


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORK_DIR = pathlib.Path(__file__).resolve().parent


def run_git(args, cwd=None):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        text=True,
        capture_output=True,
    )


def snapshot_state(repo_dir):
    return {
        "head": run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip(),
        "head_symref": run_git(["symbolic-ref", "HEAD"], cwd=repo_dir).stdout.strip(),
        "main": run_git(["rev-parse", "main"], cwd=repo_dir).stdout.strip(),
        "topic": run_git(["rev-parse", "topic"], cwd=repo_dir).stdout.strip(),
        "show_ref": run_git(["show-ref"], cwd=repo_dir).stdout.strip().splitlines(),
        "ancestry": run_git(["rev-list", "--all", "--parents"], cwd=repo_dir).stdout.strip().splitlines(),
        "index_stage": run_git(["ls-files", "--stage"], cwd=repo_dir).stdout.strip().splitlines(),
        "status_short": run_git(["status", "--short"], cwd=repo_dir).stdout,
        "notes_txt": (repo_dir / "notes.txt").read_text(encoding="utf-8"),
        "todo_txt": (repo_dir / "todo.txt").read_text(encoding="utf-8"),
    }


def run_archive_check():
    with tempfile.TemporaryDirectory() as tmp:
        repo_dir = pathlib.Path(tmp) / "repo"

        run_git(["init", "-b", "main", str(repo_dir)])
        run_git(["config", "user.name", "Course Student"], cwd=repo_dir)
        run_git(["config", "user.email", "student@example.invalid"], cwd=repo_dir)

        # Commit A
        notes_file = repo_dir / "notes.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        run_git(["add", "notes.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "A: add notes.txt"], cwd=repo_dir)

        # Commit B + topic branch
        with notes_file.open("a", encoding="utf-8") as f:
            f.write("beta\n")
        run_git(["add", "notes.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "B: append beta to notes.txt"], cwd=repo_dir)
        run_git(["branch", "topic"], cwd=repo_dir)

        # Commit C
        todo_file = repo_dir / "todo.txt"
        todo_file.write_text("one\n", encoding="utf-8")
        run_git(["add", "todo.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "C: add todo.txt"], cwd=repo_dir)

        before = snapshot_state(repo_dir)

        # Execute the named operation
        run_git(["archive", "main", "--format=zip", "--output=main.zip"], cwd=repo_dir)

        after = snapshot_state(repo_dir)

        # Assert state transitions
        assert before["head"] == after["head"], "HEAD commit changed unexpectedly"
        assert before["head_symref"] == after["head_symref"] == "refs/heads/main"
        assert before["main"] == after["main"], "main ref changed unexpectedly"
        assert before["topic"] == after["topic"], "topic ref changed unexpectedly"
        assert before["main"] != before["topic"], "main and topic should point to different commits"
        assert before["show_ref"] == after["show_ref"], "Refs changed unexpectedly"
        assert before["ancestry"] == after["ancestry"], "Commit ancestry changed unexpectedly"
        assert before["index_stage"] == after["index_stage"], "Index state changed unexpectedly"
        assert before["notes_txt"] == after["notes_txt"] == "alpha\nbeta\n"
        assert before["todo_txt"] == after["todo_txt"] == "one\n"
        assert before["status_short"] == "", f"Expected clean initial status, got {before['status_short']!r}"
        assert after["status_short"] == "?? main.zip\n", f"Expected untracked main.zip, got {after['status_short']!r}"

        zip_path = repo_dir / "main.zip"
        assert zip_path.exists(), "Expected main.zip to be created"
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = sorted(zf.namelist())
            assert names == ["notes.txt", "todo.txt"], f"Unexpected archive entries: {names}"
            assert zf.read("notes.txt").decode("utf-8") == "alpha\nbeta\n"
            assert zf.read("todo.txt").decode("utf-8") == "one\n"

        return {
            "before": before,
            "after": after,
            "archive_entries": names,
        }


def verify_docs():
    tips_path = REPO_ROOT / "tips.json"
    readme_path = REPO_ROOT / "README.md"

    tips = json.loads(tips_path.read_text(encoding="utf-8"))
    matches = [t for t in tips if t.get("title") == "Archive the `master` branch"]
    assert len(matches) == 1, f"Expected 1 matching tip, found {len(matches)}"
    tip = matches[0]
    assert tip["tip"] == "git archive master --format=zip --output=master.zip"
    assert tip.get("alternatives"), "Expected alternatives with state-transition diagram"

    readme = readme_path.read_text(encoding="utf-8")
    assert "* [Archive the `master` branch](#archive-the-master-branch)" in readme
    assert "### Archive the `master` branch" in readme
    assert "git archive master --format=zip --output=master.zip" in readme
    assert "git archive main --format=zip --output=main.zip" in readme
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

    archive_result = run_archive_check()
    docs_check = verify_docs()

    evidence = {
        "task": "R11-T002",
        "tool_versions": {
            "git": git_version,
            "python": python_version,
        },
        "inputs": {
            "branch": "main",
            "topic_branch_at": "B",
            "author": "Course Student <student@example.invalid>",
            "commits": [
                {"id": "A", "file": "notes.txt", "content": "alpha\\n"},
                {"id": "B", "file": "notes.txt", "append": "beta\\n"},
                {"id": "C", "file": "todo.txt", "content": "one\\n"},
            ],
            "command": "git archive main --format=zip --output=main.zip",
        },
        "expected": {
            "refs_unchanged": True,
            "ancestry_unchanged": True,
            "index_unchanged": True,
            "before_status_short": "",
            "after_status_short": "?? main.zip\n",
            "archive_entries": ["notes.txt", "todo.txt"],
        },
        "actual": {
            "archive_check": archive_result,
            "docs_check": docs_check,
        },
        "status": "PASS",
    }

    out_file = WORK_DIR / "results.json"
    out_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("All R11-T002 checks passed.")


if __name__ == "__main__":
    main()
