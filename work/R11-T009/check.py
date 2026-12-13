#!/usr/bin/env python3
"""Reproducible prerequisite and state verification check for R11-T009 (git var -l | <variable>)."""

import json
import os
import pathlib
import subprocess
import sys
import tempfile


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORK_DIR = pathlib.Path(__file__).resolve().parent


def isolated_git_env():
    """Return an environment that leaves the user's global/system Git config untouched."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_SYSTEM"] = "/dev/null"
    return env


def run_git(args, cwd=None, check=True, env=None):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=check,
        env=env,
        text=True,
        capture_output=True,
    )


def get_tool_versions():
    versions = {}
    for name, cmd in [
        ("git", ["git", "--version"]),
        ("python3", [sys.executable, "--version"]),
        ("node", ["node", "--version"]),
    ]:
        res = subprocess.run(cmd, check=True, text=True, capture_output=True)
        versions[name] = res.stdout.strip()
    return versions


def verify_readme_and_tips():
    tips_path = REPO_ROOT / "tips.json"
    readme_path = REPO_ROOT / "README.md"

    tips_data = json.loads(tips_path.read_text(encoding="utf-8"))
    matching = [t for t in tips_data if t.get("title") == "Show a Git logical variable."]
    assert len(matching) == 1, f"Expected 1 tip entry, found {len(matching)}"
    tip_entry = matching[0]
    assert tip_entry.get("tip") == "git var -l | <variable>"
    alternatives = tip_entry.get("alternatives") or []
    assert any("Precondition checklist" in alt for alt in alternatives), (
        "Expected Precondition checklist in tips.json alternatives"
    )

    readme_text = readme_path.read_text(encoding="utf-8")
    assert "* [Show a Git logical variable.](#show-a-git-logical-variable)" in readme_text, (
        "Missing TOC link in README.md"
    )
    assert "### Show a Git logical variable." in readme_text, (
        "Missing section heading in README.md"
    )
    assert "git var -l | <variable>" in readme_text, (
        "Missing command anchor in README.md"
    )
    assert "# Precondition checklist:" in readme_text, (
        "Missing precondition checklist in README.md"
    )

    return {
        "tips_json_title": tip_entry["title"],
        "tips_json_anchor": tip_entry["tip"],
        "readme_toc_link_present": True,
        "readme_heading_present": True,
        "readme_checklist_present": True,
    }


def run_state_checks():
    env = isolated_git_env()

    with tempfile.TemporaryDirectory() as tmp:
        repo_dir = pathlib.Path(tmp) / "repo"
        run_git(["init", "-b", "main", str(repo_dir)], env=env)
        run_git(["config", "user.name", "Course Student"], cwd=repo_dir, env=env)
        run_git(["config", "user.email", "student@example.invalid"], cwd=repo_dir, env=env)

        # Commit A: create notes.txt with "alpha\n"
        notes_file = repo_dir / "notes.txt"
        notes_file.write_text("alpha\n", encoding="utf-8")
        run_git(["add", "notes.txt"], cwd=repo_dir, env=env)
        run_git(["commit", "-m", "A: create notes.txt"], cwd=repo_dir, env=env)
        commit_a = run_git(["rev-parse", "HEAD"], cwd=repo_dir, env=env).stdout.strip()

        # Commit B: append "beta\n" to notes.txt and create branch topic at B
        notes_file.write_text("alpha\nbeta\n", encoding="utf-8")
        run_git(["add", "notes.txt"], cwd=repo_dir, env=env)
        run_git(["commit", "-m", "B: append beta to notes.txt"], cwd=repo_dir, env=env)
        commit_b = run_git(["rev-parse", "HEAD"], cwd=repo_dir, env=env).stdout.strip()
        run_git(["branch", "topic"], cwd=repo_dir, env=env)

        # Commit C: add todo.txt with "one\n" on main
        todo_file = repo_dir / "todo.txt"
        todo_file.write_text("one\n", encoding="utf-8")
        run_git(["add", "todo.txt"], cwd=repo_dir, env=env)
        run_git(["commit", "-m", "C: add todo.txt"], cwd=repo_dir, env=env)
        commit_c = run_git(["rev-parse", "HEAD"], cwd=repo_dir, env=env).stdout.strip()

        # Fact 1: Repository branch and commit topology
        current_branch = run_git(["branch", "--show-current"], cwd=repo_dir, env=env).stdout.strip()
        topic_oid = run_git(["rev-parse", "topic"], cwd=repo_dir, env=env).stdout.strip()
        main_oid = run_git(["rev-parse", "main"], cwd=repo_dir, env=env).stdout.strip()
        assert current_branch == "main", f"Expected current branch 'main', got {current_branch!r}"
        assert topic_oid == commit_b, f"Expected topic at {commit_b}, got {topic_oid}"
        assert main_oid == commit_c, f"Expected main at {commit_c}, got {main_oid}"
        assert commit_a != commit_b != commit_c, "Expected three distinct commit IDs"

        # Fact 2: Clean working tree and no pending staged changes
        status_out = run_git(["status", "--porcelain"], cwd=repo_dir, env=env).stdout.strip()
        assert status_out == "", f"Expected clean working tree, got {status_out!r}"
        staged_diff = run_git(["diff", "--cached", "--quiet"], cwd=repo_dir, env=env, check=False)
        assert staged_diff.returncode == 0, "Expected no staged changes"

        # Fact 3: Local config and `git var -l` output
        var_list = run_git(["var", "-l"], cwd=repo_dir, env=env)
        var_lines = var_list.stdout.splitlines()
        assert "user.name=Course Student" in var_lines, "Missing local user.name in git var -l"
        assert "user.email=student@example.invalid" in var_lines, "Missing local user.email in git var -l"
        assert any(
            line.startswith("GIT_AUTHOR_IDENT=Course Student <student@example.invalid>")
            for line in var_lines
        ), "Expected GIT_AUTHOR_IDENT with local author in git var -l"
        assert any(
            line.startswith("GIT_COMMITTER_IDENT=Course Student <student@example.invalid>")
            for line in var_lines
        ), "Expected GIT_COMMITTER_IDENT with local committer in git var -l"

        # Fact 4: Single logical variable lookup (`git var <variable>`)
        author_ident = run_git(["var", "GIT_AUTHOR_IDENT"], cwd=repo_dir, env=env).stdout.strip()
        committer_ident = run_git(["var", "GIT_COMMITTER_IDENT"], cwd=repo_dir, env=env).stdout.strip()
        assert author_ident.startswith("Course Student <student@example.invalid>"), (
            f"Unexpected GIT_AUTHOR_IDENT: {author_ident!r}"
        )
        assert committer_ident.startswith("Course Student <student@example.invalid>"), (
            f"Unexpected GIT_COMMITTER_IDENT: {committer_ident!r}"
        )

        # Fact 5: Unknown logical variable exits non-zero
        bad_var = run_git(["var", "NONEXISTENT_GIT_VAR"], cwd=repo_dir, env=env, check=False)
        assert bad_var.returncode != 0, "Expected unknown logical variable to fail"

        return {
            "inputs": {
                "branch": "main",
                "secondary_branch": "topic",
                "author_name": "Course Student",
                "author_email": "student@example.invalid",
                "commits": {
                    "A": "notes.txt='alpha\\n'",
                    "B": "notes.txt='alpha\\nbeta\\n' (topic)",
                    "C": "todo.txt='one\\n'",
                },
            },
            "expected": {
                "current_branch": "main",
                "working_tree_clean": True,
                "staged_changes": False,
                "git_var_l_exit_code": 0,
                "author_ident_prefix": "Course Student <student@example.invalid>",
                "unknown_var_exit_nonzero": True,
            },
            "actual": {
                "current_branch": current_branch,
                "commit_a": commit_a,
                "commit_b": commit_b,
                "commit_c": commit_c,
                "topic_oid": topic_oid,
                "main_oid": main_oid,
                "working_tree_clean": status_out == "",
                "staged_changes": staged_diff.returncode != 0,
                "git_var_l_exit_code": var_list.returncode,
                "git_var_l_line_count": len(var_lines),
                "git_author_ident": author_ident,
                "git_committer_ident": committer_ident,
                "unknown_var_exit_code": bad_var.returncode,
            },
        }


def main():
    docs_result = verify_readme_and_tips()
    state_result = run_state_checks()
    results = {
        "task": "R11-T009",
        "guide": "Show a Git logical variable.",
        "anchor": "git var -l | <variable>",
        "tool_versions": get_tool_versions(),
        "docs_verification": docs_result,
        "state_verification": state_result,
        "passed": True,
    }
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    results_path = WORK_DIR / "results.json"
    results_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"R11-T009 checks passed! Results saved to {results_path}")


if __name__ == "__main__":
    main()
