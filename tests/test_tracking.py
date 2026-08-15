import hashlib

from gesture_command.tracking import ModelManager


def test_model_manager_validates_size_and_checksum(tmp_path) -> None:
    model_path = tmp_path / "model.task"
    content = b"m" * 1_000_000
    model_path.write_bytes(content)
    manager = ModelManager(
        model_path,
        url="https://example.invalid/model.task",
        sha256=hashlib.sha256(content).hexdigest(),
    )
    assert manager.valid(model_path)
    model_path.write_bytes(b"n" * 1_000_000)
    assert not manager.valid(model_path)
