from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
DEPLOY_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "deploy.yml"
DEPLOY_SCRIPT_PATH = REPO_ROOT / "scripts" / "deploy_vps.sh"
SETUP_DOC_PATH = REPO_ROOT / "docs" / "CI_CD_SETUP.md"


def _workflow_on_block(parsed: dict) -> dict:
    # PyYAML parses unquoted YAML key `on:` as boolean True (YAML 1.1)
    if "on" in parsed:
        return parsed["on"]
    if True in parsed:
        return parsed[True]
    raise AssertionError("Workflow missing 'on' trigger definition")


def test_ci_workflow_is_valid_and_covers_all_gates():
    assert CI_WORKFLOW_PATH.is_file()
    data = yaml.safe_load(CI_WORKFLOW_PATH.read_text(encoding="utf-8"))
    on_cfg = _workflow_on_block(data)
    assert "pull_request" in on_cfg
    assert "push" in on_cfg
    assert data["concurrency"]["cancel-in-progress"] is True

    jobs = data["jobs"]
    expected_jobs = {
        "backend-lint-and-unit",
        "backend-integration",
        "frontend-lint-and-build",
        "docker-compose-validate",
    }
    assert expected_jobs.issubset(jobs.keys())

    ci_raw = CI_WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "make lint" in ci_raw
    assert "make test" in ci_raw
    assert "make test-db-up" in ci_raw
    assert "make test-integration" in ci_raw
    assert "make test-db-down" in ci_raw
    assert "npm run lint" in ci_raw
    assert "npm run build" in ci_raw


def test_deploy_workflow_triggers_only_after_ci_success_and_serializes_deploys():
    assert DEPLOY_WORKFLOW_PATH.is_file()
    data = yaml.safe_load(DEPLOY_WORKFLOW_PATH.read_text(encoding="utf-8"))
    on_cfg = _workflow_on_block(data)
    assert "workflow_run" in on_cfg
    assert "CI" in on_cfg["workflow_run"]["workflows"]
    assert "main" in on_cfg["workflow_run"]["branches"]
    assert "workflow_dispatch" in on_cfg
    assert data["concurrency"]["cancel-in-progress"] is False

    deploy_job = data["jobs"]["deploy"]
    assert "conclusion == 'success'" in str(deploy_job["if"])

    raw = DEPLOY_WORKFLOW_PATH.read_text(encoding="utf-8")
    for secret_name in ("VPS_HOST", "VPS_USER", "VPS_SSH_KEY"):
        assert secret_name in raw
    assert "scripts/deploy_vps.sh" in raw


def test_deploy_vps_script_syntax_and_safety_invariants():
    assert DEPLOY_SCRIPT_PATH.is_file()
    bash_bin = shutil.which("bash")
    if bash_bin is None:
        pytest.skip("bash not available")

    check = subprocess.run(
        [bash_bin, "-n", str(DEPLOY_SCRIPT_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert check.returncode == 0, check.stderr

    script = DEPLOY_SCRIPT_PATH.read_text(encoding="utf-8")
    assert "set -euo pipefail" in script
    assert "backend/.env" in script
    assert "FRONTEND_PORT:-8080" in script
    assert "alembic upgrade head" in script
    assert "https://timlai.io.vn/api/categories" in script
    assert "docker image prune -f" in script
    assert "git clean" not in script


def test_ci_cd_setup_doc_exists():
    assert SETUP_DOC_PATH.is_file()
    doc = SETUP_DOC_PATH.read_text(encoding="utf-8")
    assert "VPS_SSH_KEY" in doc
    assert "VPS_HOST" in doc
    assert "VPS_USER" in doc
