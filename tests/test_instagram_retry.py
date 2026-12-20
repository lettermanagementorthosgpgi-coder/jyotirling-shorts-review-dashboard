import ast
from pathlib import Path


def _retry_helpers():
    tree = ast.parse(Path("instagram_reels_scheduler.py").read_text())
    wanted = {"container_failure_code", "is_safe_retry_candidate"}
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
    namespace = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<retry-helpers>", "exec"), namespace)
    return namespace


def test_only_terminal_upload_failures_are_retryable():
    helpers = _retry_helpers()
    candidate = {
        "status": "error",
        "retry_count": 0,
        "upload_diagnostics": {
            "stage": "resumable_video_transfer",
            "container_status_after_failure": {"status_code": "ERROR"},
        },
    }
    assert helpers["is_safe_retry_candidate"](candidate)


def test_ambiguous_upload_state_is_not_retried():
    helpers = _retry_helpers()
    candidate = {
        "status": "error",
        "retry_count": 0,
        "upload_diagnostics": {
            "stage": "resumable_video_transfer",
            "container_status_after_failure": {"status_code": "IN_PROGRESS"},
        },
    }
    assert not helpers["is_safe_retry_candidate"](candidate)


def test_publish_stage_and_retry_limit_are_not_retried():
    helpers = _retry_helpers()
    publish_stage = {
        "status": "error",
        "retry_count": 0,
        "upload_diagnostics": {
            "stage": "media_publish",
            "container_status_after_failure": {"status_code": "ERROR"},
        },
    }
    exhausted = {
        "status": "error",
        "retry_count": 2,
        "upload_diagnostics": {
            "stage": "resumable_video_transfer",
            "container_status_after_failure": {"status_code": "EXPIRED"},
        },
    }
    assert not helpers["is_safe_retry_candidate"](publish_stage)
    assert not helpers["is_safe_retry_candidate"](exhausted)


def test_instagram_scheduler_parses():
    ast.parse(Path("instagram_reels_scheduler.py").read_text())
