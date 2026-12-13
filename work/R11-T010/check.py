#!/usr/bin/env python3
"""Reproducible prediction-and-verification check for R11-T010 (git config --global --unset)."""

import json
import os
import pathlib
import subprocess
import sys
import tempfile


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORK_DIR = pathlib.Path(__file__).resolve().parent


def isolated_git_env(global_config_path):
    """Return an environment pointing GIT_CONFIG_GLOBAL to a temp file."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = str(global_config_path)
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
    matching = [t for t in tips_data if t.get("title") == "Remove entry in the global config."]
    assert len(matching) == 1, f"Expected 1 tip entry, found {len(matching)}"
    tip_entry = matching[0]
    assert tip_entry.get("tip") == "git config --global --unset <entry-name>"
    alternatives = tip_entry.get("alternatives") or []
    assert any("Worked exercise" in alt for alt in alternatives), (
        "Expected Worked exercise in tips.json alternatives"
    )

    readme_text = readme_path.read_text(encoding="utf-8")
    assert "* [Remove entry in the global config.](#remove-entry-in-the-global-config)" in readme_text, (
        "Missing TOC link in README.md"
    )
    assert "### Remove entry in the global config." in readme_text, (
        "Missing section heading in README.md"
    )
    assert "git config --global --unset <entry-name>" in readme_text, (
        "Missing command anchor in README.md"
    )
    assert "# Worked exercise (predict -> execute -> verify/explain):" in readme_text, (
        "Missing worked exercise in README.md"
    )

    return {
        "tips_json_title": tip_entry["title"],
        "tips_json_anchor": tip_entry["tip"],
        "readme_toc_link_present": True,
        "readme_heading_present": True,
        "readme_worked_exercise_present": True,
    }


def run_exercise_check():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        global_cfg = tmp_path / "gitconfig"
        repo_dir = tmp_path / "repo"
        env = isolated_git_env(global_cfg)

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

        # Populate isolated global config entries
        run_git(["config", "--global", "alias.st", "status -sb"], cwd=repo_dir, env=env)
        run_git(["config", "--global", "core.editor", "nano"], cwd=repo_dir, env=env)

        before_alias = run_git(["config", "--global", "--get", "alias.st"], cwd=repo_dir, env=env)
        assert before_alias.stdout.strip() == "status -sb"

        # Execute the named operation
        unset_res = run_git(["config", "--global", "--unset", "alias.st"], cwd=repo_dir, env=env)
        assert unset_res.returncode == 0

        # Fact 1: alias.st is removed from global config, while core.editor and local config remain
        after_alias = run_git(["config", "--global", "--get", "alias.st"], cwd=repo_dir, env=env, check=False)
        assert after_alias.returncode != 0, "Expected alias.st to be unset in global config"
        after_editor = run_git(["config", "--global", "--get", "core.editor"], cwd=repo_dir, env=env)
        assert after_editor.stdout.strip() == "nano", "Expected core.editor to remain intact"
        local_name = run_git(["config", "--local", "--get", "user.name"], cwd=repo_dir, env=env)
        assert local_name.stdout.strip() == "Course Student", "Expected local user.name to remain intact"

        # Fact 2: Refs main and topic are unchanged
        main_after = run_git(["rev-parse", "main"], cwd=repo_dir, env=env).stdout.strip()
        topic_after = run_git(["rev-parse", "topic"], cwd=repo_dir, env=env).stdout.strip()
        assert main_after == commit_c, f"Expected main to remain {commit_c}, got {main_after}"
        assert topic_after == commit_b, f"Expected topic to remain {commit_b}, got {topic_after}"

        # Fact 3: Index and worktree remain clean and file contents are untouched
        status_after = run_git(["status", "--porcelain"], cwd=repo_dir, env=env).stdout.strip()
        assert status_after == "", f"Expected clean worktree/index, got {status_after!r}"
        assert notes_file.read_text(encoding="utf-8") == "alpha\nbeta\n"
        assert todo_file.read_text(encoding="utf-8") == "one\n"

        # Fact 4: Unsetting an already-absent key exits non-zero
        unset_again = run_git(
            ["config", "--global", "--unset", "alias.st"],
            cwd=repo_dir,
            env=env,
            check=False,
        )
        assert unset_again.returncode != 0, "Expected unsetting missing key to exit non-zero"

        return {
            "inputs": {
                "branch": "main",
                "secondary_branch": "topic",
                "author_name": "Course Student",
                "author_email": "student@example.invalid",
                "global_entries_before": {
                    "alias.st": "status -sb",
                    "core.editor": "nano",
                },
                "operation": "git config --global --unset alias.st",
            },
            "expected": {
                "alias_st_present_after": False,
                "core_editor_after": "nano",
                "local_user_name_after": "Course Student",
                "main_unchanged": True,
                "topic_unchanged": True,
                "worktree_clean": True,
                "unset_missing_key_exit_nonzero": True,
            },
            "actual": {
                "commit_a": commit_a,
                "commit_b": commit_b,
                "commit_c": commit_c,
                "main_after": main_after,
                "topic_after": topic_after,
                "alias_st_get_exit_code": after_alias.returncode,
                "core_editor_after": after_editor.stdout.strip(),
                "local_user_name_after": local_name.stdout.strip(),
                "worktree_clean": status_after == "",
                "unset_missing_key_exit_code": unset_again.returncode,
            },
        }


def main():
    docs_result = verify_readme_and_tips()
    state_result = run_exercise_check()
    results = {
        "task": "R11-T010",
        "guide": "Remove entry in the global config.",
        "anchor": "git config --global --unset <entry-name>",
        "tool_versions": get_tool_versions(),
        "docs_verification": docs_result,
        "state_verification": state_result,
        "passed": True,
    }
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    results_path = WORK_DIR / "results.json"
    results_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"R11-T010 checks passed! Results saved to {results_path}")


if __name__ == "__main__":
    main()
