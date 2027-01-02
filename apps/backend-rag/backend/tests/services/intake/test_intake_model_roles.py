"""The model roles load from a checkout and from the image, where the tree is shorter."""

from pathlib import Path

from backend.services.intake import model_roles


def _loaded_as(path: str) -> dict:
    module = {"__name__": "model_roles_elsewhere", "__file__": path}
    exec(compile(Path(model_roles.__file__).read_text(encoding="utf-8"), path, "exec"), module)
    return module


def test_in_the_image_the_module_loads_and_answers_the_default():
    module = _loaded_as("/app/backend/services/intake/model_roles.py")
    assert module["resolve_model_role"]("no_such_role", "the-default") == "the-default"


def test_in_a_checkout_the_root_is_the_checkout():
    module = _loaded_as("/srv/repo/apps/backend-rag/backend/services/intake/model_roles.py")
    assert module["_DEFAULT_REPO_ROOT"] == Path("/srv/repo").resolve()
