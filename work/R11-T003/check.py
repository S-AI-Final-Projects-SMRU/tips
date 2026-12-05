#!/usr/bin/env python3
"""Reproducible recovery check for R11-T003 (git gc --prune=now --aggressive)."""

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


def run_recovery_check():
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
        commit_b = run_git(["rev-parse", "topic"], cwd=repo_dir).stdout.strip()

        # Commit C
        todo_file = repo_dir / "todo.txt"
        todo_file.write_text("one\n", encoding="utf-8")
        run_git(["add", "todo.txt"], cwd=repo_dir)
        run_git(["commit", "-m", "C: add todo.txt"], cwd=repo_dir)

        commit_c = run_git(["rev-parse", "main"], cwd=repo_dir).stdout.strip()
        tree_c = run_git(["rev-parse", "main^{tree}"], cwd=repo_dir).stdout.strip()

        # Reversible mistake + aggressive gc
        run_git(["reset", "--hard", "topic"], cwd=repo_dir)
        run_git(["gc", "--prune=now", "--aggressive"], cwd=repo_dir)

        after_mistake_main = run_git(["rev-parse", "main"], cwd=repo_dir).stdout.strip()
        assert after_mistake_main == commit_b, "Expected main to be reset to topic (B)"
        assert not todo_file.exists(), "Expected todo.txt to be absent after reset to B"

        # Recover via reflog (gc preserves reflog-referenced objects)
        reflog_entries = run_git(["reflog", "-n", "3", "--oneline", "main"], cwd=repo_dir).stdout.strip().splitlines()
        run_git(["reset", "--hard", "main@{1}"], cwd=repo_dir)

        recovered_commit = run_git(["rev-parse", "main"], cwd=repo_dir).stdout.strip()
        recovered_tree = run_git(["rev-parse", "main^{tree}"], cwd=repo_dir).stdout.strip()
        status_after_recover = run_git(["status", "--short"], cwd=repo_dir).stdout

        assert recovered_commit == commit_c, f"Expected recovered commit {commit_c}, got {recovered_commit}"
        assert recovered_tree == tree_c, f"Expected recovered tree {tree_c}, got {recovered_tree}"
        assert notes_file.read_text(encoding="utf-8") == "alpha\nbeta\n"
        assert todo_file.read_text(encoding="utf-8") == "one\n"
        assert status_after_recover == "", f"Expected clean working tree, got {status_after_recover!r}"

        # Boundary: what CANNOT be recovered locally after reflog expire + gc --prune=now --aggressive
        run_git(["reset", "--hard", "topic"], cwd=repo_dir)
        run_git(["reflog", "expire", "--expire=now", "--all"], cwd=repo_dir)
        run_git(["gc", "--prune=now", "--aggressive"], cwd=repo_dir)
        cat_res = run_git(["cat-file", "-t", commit_c], cwd=repo_dir, check=False)
        assert cat_res.returncode != 0, "Expected commit C to be pruned once reflog expired"

        return {
            "saved_commit_c": commit_c,
            "saved_tree_c": tree_c,
            "after_mistake_main": after_mistake_main,
            "reflog_entries": reflog_entries,
            "recovered_commit": recovered_commit,
            "recovered_tree": recovered_tree,
            "recovered_files": {
                "notes.txt": notes_file.read_text(encoding="utf-8") if notes_file.exists() else None,
                "todo_txt_recovered_before_expire": True,
            },
            "pruned_after_reflog_expire_returncode": cat_res.returncode,
        }


def verify_docs():
    tips_path = REPO_ROOT / "tips.json"
    readme_path = REPO_ROOT / "README.md"

    tips = json.loads(tips_path.read_text(encoding="utf-8"))
    matches = [t for t in tips if t.get("title") == "Prune all unreachable objects from the object database."]
    assert len(matches) == 1, f"Expected 1 matching tip, found {len(matches)}"
    tip = matches[0]
    assert tip["tip"] == "git gc --prune=now --aggressive"
    assert tip.get("alternatives"), "Expected alternatives with recovery instructions"

    readme = readme_path.read_text(encoding="utf-8")
    assert "* [Prune all unreachable objects from the object database.](#prune-all-unreachable-objects-from-the-object-database)" in readme
    assert "### Prune all unreachable objects from the object database." in readme
    assert "git gc --prune=now --aggressive" in readme
    assert "What CANNOT be recovered by reflog/fsck" in readme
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

    recovery_result = run_recovery_check()
    docs_check = verify_docs()

    evidence = {
        "task": "R11-T003",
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
            "command": "git gc --prune=now --aggressive",
        },
        "expected": {
            "recovered_commit_matches_saved": True,
            "recovered_tree_matches_saved": True,
            "pruned_after_reflog_expire": True,
        },
        "actual": {
            "recovery_check": recovery_result,
            "docs_check": docs_check,
        },
        "status": "PASS",
    }

    out_file = WORK_DIR / "results.json"
    out_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("All R11-T003 checks passed.")


if __name__ == "__main__":
    main()
