import io
import zipfile

import pytest

from app import builder


def test_plan_file_and_zip(monkeypatch):
    replies = iter(['{"name":"Demo App","files":[{"path":"main.py","purpose":"entry"}]}', "```python\nprint('hi')\n```"])
    monkeypatch.setattr(builder, "_ask", lambda prompt: next(replies))
    plan = builder.plan_project("a tiny demo application", "")
    assert [f["path"] for f in plan["files"]] == ["main.py", "README.md"]
    out = builder.generate_file("a tiny demo application", plan, "main.py", {})
    assert out["content"] == "print('hi')\n" and not out["warning"]
    data = builder.make_zip(plan["name"], {"main.py": out["content"]})
    assert zipfile.ZipFile(io.BytesIO(data)).namelist() == ["Demo-App/main.py"]


def test_rejects_path_escape():
    with pytest.raises(ValueError):
        builder.make_zip("x", {"../evil.py": ""})
