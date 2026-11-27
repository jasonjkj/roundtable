import os

from rt.session import Session, STAGE_ORDER


def test_stage_order():
    assert STAGE_ORDER[0] == "context" and STAGE_ORDER[-1] == "summary"


def test_save_and_read_stage(tmp_path):
    s = Session.open_session(str(tmp_path), session_id="s1")
    s.save_input(topic="话题", goal="目标", constraints=[], criteria=None)
    s.save_stage("context", "已知：...")
    assert "已知" in s.read_stage("context")
    assert s.state["stages"]["context"]["status"] == "done"


def test_rerun_invalidates_downstream(tmp_path):
    s = Session.open_session(str(tmp_path), session_id="s2")
    for st in STAGE_ORDER:
        s.save_stage(st, f"{st} 内容")
    s.save_stage("brainstorm", "brainstorm 新内容")   # 重跑环节 3
    st = s.state["stages"]
    assert st["brainstorm"]["status"] == "done"
    for downstream in ["merge", "converge", "rank", "summary"]:
        assert st[downstream]["status"] == "invalidated"
    assert st["clarify"]["status"] == "done"          # 上游不受影响


def test_interrupt_flag(tmp_path):
    s = Session.open_session(str(tmp_path), session_id="s3")
    assert s.state["interrupt"] is False
    s.request_interrupt()
    assert s.state["interrupt"] is True
    s.clear_interrupt()
    assert s.state["interrupt"] is False


def test_materials_pool_singleton(tmp_path):
    """materials_pool 惰性单例：同一会话复用同一池实例（去重一致）。"""
    s = Session.open_session(str(tmp_path), session_id="s4")
    assert s.materials_pool() is s.materials_pool()
    s.materials_pool().add("fetch:https://e.com", "fetch", "https://e.com", "内容")
    assert s.materials_pool().has("fetch:https://e.com")


def test_prune_old_keeps_newest(tmp_path):
    """会话池化：超过 max_retain 删最旧（id 字典序=时间序），保留最近 N 个。"""
    for i in range(12):
        Session.open_session(str(tmp_path), session_id=f"20261001-1000{i:02d}-a1b2")
    Session.open_session(str(tmp_path), session_id="20261002-120000-c3d4",
                         max_retain=10)
    ids = sorted(os.listdir(os.path.join(str(tmp_path), "sessions")))
    assert len(ids) == 10
    assert "20261002-120000-c3d4" in ids          # 新会话保留
    assert "20261001-100000-a1b2" not in ids      # 最旧 3 个被删
    assert "20261001-100001-a1b2" not in ids
    assert "20261001-100002-a1b2" not in ids
    assert "20261001-100003-a1b2" in ids          # 第 4 旧起保留


def test_prune_old_disabled_when_zero(tmp_path):
    """max_retain<=0 不修剪（高阶直控/未启用池化）。"""
    for i in range(3):
        Session.open_session(str(tmp_path), session_id=f"20261001-20000{i:02d}-a1b2")
    Session.open_session(str(tmp_path), session_id="20261002-120000-c3d4",
                         max_retain=0)
    ids = os.listdir(os.path.join(str(tmp_path), "sessions"))
    assert len(ids) == 4


def test_prune_old_ignores_files(tmp_path):
    """修剪只删会话子目录，忽略 sessions/ 下的普通文件。"""
    sess_dir = os.path.join(str(tmp_path), "sessions")
    os.makedirs(sess_dir, exist_ok=True)
    with open(os.path.join(sess_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write("not a session")
    for i in range(11):
        Session.open_session(str(tmp_path), session_id=f"20261001-3000{i:02d}-a1b2")
    Session.open_session(str(tmp_path), session_id="20261002-120000-c3d4",
                         max_retain=10)
    assert os.path.exists(os.path.join(sess_dir, "README.md"))  # 文件不被删
    assert len(os.listdir(sess_dir)) == 11                       # 10 会话 + 1 文件


def test_open_session_auto_id_prunes(tmp_path):
    """自动生成 id（真实 bff start 路径：session_id=None + max_retain）同样触发修剪。"""
    for i in range(12):
        Session.open_session(str(tmp_path), session_id=f"20261001-4000{i:02d}-a1b2")
    s = Session.open_session(str(tmp_path), max_retain=10)  # 自动 id
    ids = sorted(os.listdir(os.path.join(str(tmp_path), "sessions")))
    assert len(ids) == 10
    assert s.id in ids           # 新会话（自动 id）必然保留
