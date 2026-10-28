from app.main import health_check


def test_health_check():
    """Unit test kiểm tra hàm health_check trả về trạng thái ok."""
    res = health_check()
    assert res["status"] == "ok"
    assert "Lost & Found" in res["message"]
