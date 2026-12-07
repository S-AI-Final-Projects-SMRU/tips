#!/usr/bin/env python3
"""Reproducible path-quoting and -- disambiguation check for R11-T005 (git ls-remote)."""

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


def run_paths_check():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        remote_dir = tmp_path / "sample data" / "remote.git"
        remote_dir.parent.mkdir(parents=True)
        repo_dir = tmp_path / "repo"

        run_git(["init", "--bare", "-b", "main", str(remote_dir)])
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
        commit_b = run_git(["rev-parse", "topic"], cwd=repo_dir).stdout.strip()

        # Commit C with todo.txt and "sample data/release notes.txt"
        todo_file = repo_dir / "todo.txt"
        todo_file.write_text("one\n", encoding="utf-8")
        release_notes = repo_dir / "sample data" / "release notes.txt"
        release_notes.parent.mkdir(parents=True)
        release_notes.write_text("v1\n", encoding="utf-8")
        run_git(["add", "--", "todo.txt", "sample data/release notes.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "C: add todo.txt and release notes"], cwd=repo_dir)
        commit_c = run_git(["rev-parse", "main"], cwd=repo_dir).stdout.strip()

        remote_url = f"file://{remote_dir}"
        run_git(["remote", "add", "origin", remote_url], cwd=repo_dir)
        run_git(["push", "-u", "origin", "main", "topic"], cwd=repo_dir)

        # Quoted ls-remote with --
        ls_remote_out = run_git(
            ["ls-remote", "--", remote_url, "refs/heads/*"], cwd=repo_dir
        ).stdout.strip()
        lines = ls_remote_out.splitlines()

        assert f"{commit_c}\trefs/heads/main" in lines, f"Missing main ref in:\n{ls_remote_out}"
        assert f"{commit_b}\trefs/heads/topic" in lines, f"Missing topic ref in:\n{ls_remote_out}"

        # Verify tracked path with spaces and -- disambiguation in git log
        tracked_files = run_git(["ls-files", "-z"], cwd=repo_dir).stdout.split("\0")
        assert "sample data/release notes.txt" in tracked_files, f"Missing spaced path in index: {tracked_files}"
        log_out = run_git(
            ["log", "--oneline", "--", "sample data/release notes.txt"], cwd=repo_dir
        ).stdout.strip()
        assert log_out.startswith(commit_c[:7]), f"Unexpected log output: {log_out!r}"

        # Verify unquoted space-splitting in shell fails
        unquoted = subprocess.run(
            f"git ls-remote file://{remote_dir}",
            shell=True,
            text=True,
            capture_output=True,
        )
        assert unquoted.returncode != 0, "Expected unquoted file:// path with spaces to fail"

        return {
            "commit_b": commit_b,
            "commit_c": commit_c,
            "ls_remote_lines": lines,
            "spaced_file_log": log_out,
            "unquoted_shell_returncode": unquoted.returncode,
        }


def verify_docs():
    tips_path = REPO_ROOT / "tips.json"
    readme_path = REPO_ROOT / "README.md"

    tips = json.loads(tips_path.read_text(encoding="utf-8"))
    matches = [t for t in tips if t.get("title") == "List references in a remote repository"]
    assert len(matches) == 1, f"Expected 1 matching tip, found {len(matches)}"
    tip = matches[0]
    assert tip["tip"] == "git ls-remote git://git.kernel.org/pub/scm/git/git.git"
    assert tip.get("alternatives"), "Expected alternatives with spaced paths & quoting"

    readme = readme_path.read_text(encoding="utf-8")
    assert "* [List references in a remote repository](#list-references-in-a-remote-repository)" in readme
    assert "### List references in a remote repository" in readme
    assert "git ls-remote git://git.kernel.org/pub/scm/git/git.git" in readme
    assert '"sample data/release notes.txt"' in readme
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

    paths_result = run_paths_check()
    docs_check = verify_docs()

    evidence = {
        "task": "R11-T005",
        "tool_versions": {
            "git": git_version,
            "python": python_version,
        },
        "inputs": {
            "branch": "main",
            "topic_branch_at": "B",
            "author": "Course Student <student@example.invalid>",
            "spaced_directory": "sample data",
            "spaced_file": "sample data/release notes.txt",
            "command": 'git ls-remote -- "file://<TMP_DIR>/sample data/remote.git" "refs/heads/*"',
        },
        "expected": {
            "ls_remote_refs": ["refs/heads/main", "refs/heads/topic"],
            "spaced_file_tracked": True,
            "unquoted_space_fails": True,
        },
        "actual": {
            "paths_check": paths_result,
            "docs_check": docs_check,
        },
        "status": "PASS",
    }

    out_file = WORK_DIR / "results.json"
    out_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("All R11-T005 checks passed.")


if __name__ == "__main__":
    main()
