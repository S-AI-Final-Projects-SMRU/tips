#!/usr/bin/env python3
"""Reproducible verification check for R11-T001 (git request-pull)."""

import json
import os
import pathlib
import subprocess
import sys
import tempfile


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


def run_reproducible_example():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        remote_dir = tmp_path / "remote.git"
        repo_dir = tmp_path / "repo"

        run_git(["init", "--bare", str(remote_dir)])
        run_git(["init", "-b", "main", str(repo_dir)])
        run_git(["config", "user.name", "Course Student"], cwd=repo_dir)
        run_git(["config", "user.email", "student@example.invalid"], cwd=repo_dir)

        # Commit A: create notes.txt with "alpha\n"
        notes_file = repo_dir / "notes.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        run_git(["add", "notes.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "A: add notes.txt"], cwd=repo_dir)
        commit_a = run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()

        # Commit B: append "beta\n" to notes.txt and create branch topic at B
        with notes_file.open("a", encoding="utf-8") as f:
            f.write("beta\n")
        run_git(["add", "notes.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "B: append beta to notes.txt"], cwd=repo_dir)
        run_git(["branch", "topic"], cwd=repo_dir)
        commit_b = run_git(["rev-parse", "topic"], cwd=repo_dir).stdout.strip()

        # Commit C: add todo.txt with "one\n" on main
        todo_file = repo_dir / "todo.txt"
        todo_file.write_text("one\n", encoding="utf-8")
        run_git(["add", "todo.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "C: add todo.txt"], cwd=repo_dir)
        commit_c = run_git(["rev-parse", "main"], cwd=repo_dir).stdout.strip()

        # Push main and topic to local bare repository via file:// URL
        remote_url = f"file://{remote_dir}"
        run_git(["remote", "add", "origin", remote_url], cwd=repo_dir)
        run_git(["push", "-u", "origin", "main", "topic"], cwd=repo_dir)

        # Execute the named operation
        req_pull = run_git(
            ["request-pull", "topic", remote_url, "main"], cwd=repo_dir
        ).stdout

        status_porcelain = run_git(
            ["status", "--porcelain=v1"], cwd=repo_dir
        ).stdout
        head_branch = run_git(
            ["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_dir
        ).stdout.strip()
        merge_base = run_git(
            ["merge-base", "topic", "main"], cwd=repo_dir
        ).stdout.strip()
        index_stage = run_git(["ls-files", "--stage"], cwd=repo_dir).stdout.strip()
        log_oneline = run_git(
            ["log", "--oneline", "--decorate"], cwd=repo_dir
        ).stdout.strip()

        notes_content = notes_file.read_text(encoding="utf-8")
        todo_content = todo_file.read_text(encoding="utf-8")

        # Meaningful state assertions
        assert notes_content == "alpha\nbeta\n", f"Unexpected notes.txt: {notes_content!r}"
        assert todo_content == "one\n", f"Unexpected todo.txt: {todo_content!r}"
        assert status_porcelain == "", f"Expected clean working tree, got: {status_porcelain!r}"
        assert head_branch == "main", f"Expected HEAD on main, got: {head_branch!r}"
        assert commit_a != commit_b != commit_c, "Expected three distinct commit hashes"
        assert merge_base == commit_b, f"Expected merge-base(topic, main) == {commit_b}, got {merge_base}"

        expected_snippets = [
            f"The following changes since commit {commit_b}:",
            f"{remote_url} main",
            f"for you to fetch changes up to {commit_c}:",
            "Course Student (1):",
            "C: add todo.txt",
            "todo.txt | 1 +",
            "create mode 100644 todo.txt",
        ]
        for snippet in expected_snippets:
            assert snippet in req_pull, f"Missing expected snippet {snippet!r} in:\n{req_pull}"

        return {
            "files": {"notes.txt": notes_content, "todo.txt": todo_content},
            "head_branch": head_branch,
            "status_porcelain": status_porcelain,
            "commits": {"A": commit_a, "B": commit_b, "C": commit_c},
            "index_stage": index_stage.splitlines(),
            "log_oneline": log_oneline.splitlines(),
            "request_pull_output": req_pull,
        }


def verify_docs():
    tips_path = REPO_ROOT / "tips.json"
    readme_path = REPO_ROOT / "README.md"

    tips = json.loads(tips_path.read_text(encoding="utf-8"))
    matches = [t for t in tips if t.get("title") == "Generates a summary of pending changes"]
    assert len(matches) == 1, f"Expected 1 matching tip, found {len(matches)}"
    tip = matches[0]
    assert tip["tip"] == "git request-pull v1.0 https://git.ko.xz/project master:for-linus"
    assert tip.get("alternatives"), "Expected alternatives with reproducible example"

    readme = readme_path.read_text(encoding="utf-8")
    assert "* [Generates a summary of pending changes](#generates-a-summary-of-pending-changes)" in readme
    assert "### Generates a summary of pending changes" in readme
    assert "git request-pull v1.0 https://git.ko.xz/project master:for-linus" in readme
    assert "git request-pull topic \"file://$TMP_DIR/remote.git\" main" in readme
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

    run_1 = run_reproducible_example()
    run_2 = run_reproducible_example()

    # Verify reproducibility across two independent temporary directories
    assert run_1["files"] == run_2["files"], "File contents differ across runs"
    assert run_1["head_branch"] == run_2["head_branch"], "HEAD branch differs across runs"
    assert run_1["status_porcelain"] == run_2["status_porcelain"], "Status differs across runs"
    assert run_1["index_stage"] == run_2["index_stage"], "Index blob hashes/modes differ across runs"

    docs_check = verify_docs()

    evidence = {
        "task": "R11-T001",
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
            "remote_type": "local bare repository via file:// URL",
        },
        "expected": {
            "files": {"notes.txt": "alpha\nbeta\n", "todo.txt": "one\n"},
            "head_branch": "main",
            "working_tree_clean": True,
            "request_pull_summary_author": "Course Student (1):",
            "request_pull_summary_commit": "C: add todo.txt",
            "request_pull_diffstat": "todo.txt | 1 +",
        },
        "actual": {
            "run_1": run_1,
            "run_2": run_2,
            "docs_check": docs_check,
        },
        "status": "PASS",
    }

    out_file = WORK_DIR / "results.json"
    out_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("All R11-T001 checks passed.")


if __name__ == "__main__":
    main()
