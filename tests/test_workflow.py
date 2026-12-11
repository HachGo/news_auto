from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent.parent


def _workflow():
    return yaml.load(
        (ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )


def test_every_main_push_requests_a_forced_refresh():
    workflow = _workflow()
    push = workflow["on"]["push"]
    assert push["branches"] == ["main"]
    assert "paths-ignore" not in push

    steps = {step["name"]: step for step in workflow["jobs"]["build"]["steps"]}
    fetch = steps["Fetch and summarize news"]
    assert fetch["env"]["NEWS_FORCE_REFRESH"] == "${{ github.event_name == 'push' && '1' || '0' }}"
    assert "github.actor != 'github-actions[bot]'" in fetch["if"]


def test_daily_schedule_starts_after_six_am_beijing_with_fallbacks():
    """GitHub 定时触发常延迟或丢弃：首个时段在北京时间 06:00 后，避开整点，并有多个兜底时段。"""
    crons = [item["cron"] for item in _workflow()["on"]["schedule"]]
    assert crons[0] == "17 22 * * *" and len(crons) >= 3
    assert all(cron.split()[0] != "0" for cron in crons)


def test_scheduled_reruns_skip_when_today_already_published():
    workflow = _workflow()
    assert workflow["jobs"]["test"]["needs"] == "gate"
    assert workflow["jobs"]["test"]["if"] == "needs.gate.outputs.run == 'true'"
    gate = workflow["jobs"]["gate"]["steps"][-1]["run"]
    assert "TZ=Asia/Shanghai" in gate and "content/ai/" in gate and '"schedule"' in gate


def test_commit_step_rebases_before_push():
    steps = {step["name"]: step for step in _workflow()["jobs"]["build"]["steps"]}
    assert "git pull --rebase origin main" in steps["Commit new content"]["run"]


def test_bot_generated_push_does_not_create_a_refresh_loop():
    steps = {step["name"]: step for step in _workflow()["jobs"]["build"]["steps"]}
    assert "github.actor != 'github-actions[bot]'" in steps["Check API key"]["if"]
    assert "github.actor != 'github-actions[bot]'" in steps["Commit new content"]["if"]


def test_generated_commit_uses_beijing_calendar_date():
    steps = {step["name"]: step for step in _workflow()["jobs"]["build"]["steps"]}
    assert "TZ=Asia/Shanghai date +%Y-%m-%d" in steps["Commit new content"]["run"]


def test_commit_includes_radar_and_drops_method():
    steps = {step["name"]: step for step in _workflow()["jobs"]["build"]["steps"]}
    command = steps["Commit new content"]["run"]
    assert "data/radar" in command
    assert "data/ideas" in command
    assert "data/ledger" in command          # 台账结算结果必须提交，否则下一次运行会丢失
    assert "content/method.md" not in command


def test_fetch_step_passes_github_token_for_idea_search():
    steps = {step["name"]: step for step in _workflow()["jobs"]["build"]["steps"]}
    assert steps["Fetch and summarize news"]["env"]["GITHUB_TOKEN"] == "${{ secrets.GITHUB_TOKEN }}"


def test_deploy_requires_passing_tests():
    """测试不过就不该发布：build 依赖 test job，且 test job 真的跑 pytest。"""
    workflow = _workflow()
    assert workflow["jobs"]["build"]["needs"] == "test"

    steps = {step["name"]: step for step in workflow["jobs"]["test"]["steps"]}
    assert "pytest" in steps["Run tests"]["run"]
