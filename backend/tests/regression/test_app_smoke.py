"""后端启动冒烟：应用可创建，健康检查与未登录契约可用（隔离数据目录）。"""

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import AppSettings
from app.main import create_app


def test_healthz(tmp_path: Path) -> None:
    settings = AppSettings(
        data_dir=tmp_path / "data",
        admin_password="smoke-test-password-1",
        start_scheduler=False,
        log_to_file=False,
        frontend_dist=tmp_path / "dist",
    )
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
    with TestClient(create_app(settings)) as client:
        response = client.get("/healthz")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["version"]
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json() == {"authenticated": False}


def test_module_level_app_importable() -> None:
    from app.main import app

    assert app is not None
