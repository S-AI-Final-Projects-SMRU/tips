#!/usr/bin/env python3
"""Reproducible branch and remote behavior check for R11-T004 (git clone --depth 1)."""

import json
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


def run_shallow_clone_check():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        remote_dir = tmp_path / "remote.git"
        src_dir = tmp_path / "src"
        shallow_dir = tmp_path / "shallow"

        run_git(["init", "--bare", "-b", "main", str(remote_dir)])
        run_git(["init", "-b", "main", str(src_dir)])
        run_git(["config", "user.name", "Course Student"], cwd=src_dir)
        run_git(["config", "user.email", "student@example.invalid"], cwd=src_dir)

        # Commit A
        notes_file = src_dir / "notes.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        run_git(["add", "notes.txt"], cwd=src_dir)
        run_git(["commit", "-m", "A: add notes.txt"], cwd=src_dir)

        # Commit B + topic branch
        with notes_file.open("a", encoding="utf-8") as f:
            f.write("beta\n")
        run_git(["add", "notes.txt"], cwd=src_dir)
        run_git(["commit", "-m", "B: append beta to notes.txt"], cwd=src_dir)
        run_git(["branch", "topic"], cwd=src_dir)
        commit_b = run_git(["rev-parse", "topic"], cwd=src_dir).stdout.strip()

        # Commit C
        todo_file = src_dir / "todo.txt"
        todo_file.write_text("one\n", encoding="utf-8")
        run_git(["add", "todo.txt"], cwd=src_dir)
        run_git(["commit", "-m", "C: add todo.txt"], cwd=src_dir)
        commit_c = run_git(["rev-parse", "main"], cwd=src_dir).stdout.strip()

        remote_url = f"file://{remote_dir}"
        run_git(["remote", "add", "origin", remote_url], cwd=src_dir)
        run_git(["push", "-u", "origin", "main", "topic"], cwd=src_dir)

        # Switch current branch in src to topic (B) while remote default branch is main (C)
        run_git(["checkout", "topic"], cwd=src_dir)
        src_refs_before = run_git(["show-ref"], cwd=src_dir).stdout.strip().splitlines()
        remote_refs_before = run_git(["show-ref"], cwd=remote_dir).stdout.strip().splitlines()

        # Execute the named operation
        run_git(["clone", remote_url, "--depth", "1", str(shallow_dir)])

        shallow_branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=shallow_dir).stdout.strip()
        shallow_head = run_git(["rev-parse", "HEAD"], cwd=shallow_dir).stdout.strip()
        is_shallow = run_git(["rev-parse", "--is-shallow-repository"], cwd=shallow_dir).stdout.strip()
        commit_count = run_git(["rev-list", "--count", "HEAD"], cwd=shallow_dir).stdout.strip()
        shallow_refs = run_git(["show-ref"], cwd=shallow_dir).stdout.strip().splitlines()
        shallow_status = run_git(["status", "--short"], cwd=shallow_dir).stdout

        src_head_after = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=src_dir).stdout.strip()
        src_refs_after = run_git(["show-ref"], cwd=src_dir).stdout.strip().splitlines()
        remote_refs_after = run_git(["show-ref"], cwd=remote_dir).stdout.strip().splitlines()

        # Assertions on shallow clone
        assert shallow_branch == "main", f"Expected shallow HEAD on main, got {shallow_branch!r}"
        assert shallow_head == commit_c, f"Expected shallow HEAD {commit_c}, got {shallow_head}"
        assert shallow_head != commit_b, "Shallow HEAD should not be on topic (B)"
        assert is_shallow == "true", f"Expected shallow repository, got {is_shallow!r}"
        assert commit_count == "1", f"Expected 1 commit in depth-1 clone, got {commit_count!r}"
        assert all("topic" not in r for r in shallow_refs), f"Unexpected topic ref in shallow clone: {shallow_refs}"
        assert shallow_status == "", f"Expected clean shallow working tree, got {shallow_status!r}"
        assert (shallow_dir / "notes.txt").read_text(encoding="utf-8") == "alpha\nbeta\n"
        assert (shallow_dir / "todo.txt").read_text(encoding="utf-8") == "one\n"

        # Assertions that source repo and remote refs stayed fixed
        assert src_head_after == "topic"
        assert src_refs_before == src_refs_after, "Source repo refs changed unexpectedly"
        assert remote_refs_before == remote_refs_after, "Remote repo refs changed unexpectedly"

        return {
            "src_head_branch": src_head_after,
            "commit_b": commit_b,
            "commit_c": commit_c,
            "shallow_branch": shallow_branch,
            "shallow_head": shallow_head,
            "is_shallow_repository": is_shallow,
            "shallow_commit_count": int(commit_count),
            "shallow_refs": shallow_refs,
            "remote_refs_unchanged": remote_refs_before == remote_refs_after,
        }


def verify_docs():
    tips_path = REPO_ROOT / "tips.json"
    readme_path = REPO_ROOT / "README.md"

    tips = json.loads(tips_path.read_text(encoding="utf-8"))
    matches = [t for t in tips if t.get("title") == "Clone a shallow copy of a repository"]
    assert len(matches) == 1, f"Expected 1 matching tip, found {len(matches)}"
    tip = matches[0]
    assert tip["tip"] == "git clone https://github.com/user/repo.git --depth 1"
    assert tip.get("alternatives"), "Expected alternatives explaining branch & remote behavior"

    readme = readme_path.read_text(encoding="utf-8")
    assert "* [Clone a shallow copy of a repository](#clone-a-shallow-copy-of-a-repository)" in readme
    assert "### Clone a shallow copy of a repository" in readme
    assert "git clone https://github.com/user/repo.git --depth 1" in readme
    assert 'git clone "file://$TMP_DIR/remote.git" --depth 1 "$TMP_DIR/shallow"' in readme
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

    clone_result = run_shallow_clone_check()
    docs_check = verify_docs()

    evidence = {
        "task": "R11-T004",
        "tool_versions": {
            "git": git_version,
            "python": python_version,
        },
        "inputs": {
            "src_current_branch": "topic",
            "remote_default_branch": "main",
            "author": "Course Student <student@example.invalid>",
            "commits": [
                {"id": "A", "file": "notes.txt", "content": "alpha\\n"},
                {"id": "B", "file": "notes.txt", "append": "beta\\n"},
                {"id": "C", "file": "todo.txt", "content": "one\\n"},
            ],
            "command": "git clone file://<remote.git> --depth 1 <shallow>",
        },
        "expected": {
            "shallow_branch": "main",
            "is_shallow_repository": "true",
            "shallow_commit_count": 1,
            "topic_absent_in_shallow": True,
            "remote_refs_unchanged": True,
        },
        "actual": {
            "clone_check": clone_result,
            "docs_check": docs_check,
        },
        "status": "PASS",
    }

    out_file = WORK_DIR / "results.json"
    out_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("All R11-T004 checks passed.")


if __name__ == "__main__":
    main()
