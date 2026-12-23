import json
import stat

from noesis.config import Settings
from noesis.providers import ModelInfo, ProviderConfig
from noesis.store import AppConfig, ConfigStore, ModelConfig, public_settings, seed_from_settings


def make_store(tmp_path, seed=None):
    return ConfigStore(tmp_path / "config.json", tmp_path / "models.json", seed=seed)


def test_first_load_writes_seed(tmp_path):
    store = make_store(tmp_path, seed=AppConfig(default_model="gpt-oss:120b"))
    config = store.load()

    assert config.default_model == "gpt-oss:120b"
    assert (tmp_path / "config.json").exists()


def test_seed_from_env_settings():
    seed = seed_from_settings(
        Settings(provider="ollama", model="qwen3:32b", api_key="k", base_url=None)
    )
    assert seed.default_model == "qwen3:32b"
    assert seed.providers["ollama"].api_key == "k"


def test_roundtrip_and_permissions(tmp_path):
    store = make_store(tmp_path)
    config = store.load()
    config.default_model = "qwen3:32b"
    config.providers["ollama"] = ProviderConfig(
        api_key="secret", base_url="http://localhost:11434"
    )
    config.models["qwen3:32b"] = ModelConfig(reasoning_effort="high")
    store.save(config)

    mode = stat.S_IMODE((tmp_path / "config.json").stat().st_mode)
    assert mode == 0o600

    reloaded = make_store(tmp_path).load()
    assert reloaded.default_model == "qwen3:32b"
    assert reloaded.providers["ollama"].api_key == "secret"
    assert reloaded.models["qwen3:32b"].reasoning_effort == "high"


def test_public_settings_hides_api_key(tmp_path):
    store = make_store(tmp_path)
    config = AppConfig(
        default_model="m",
        providers={"ollama": ProviderConfig(api_key="secret", base_url=None)},
        models={
            "m": ModelConfig(reasoning_effort="low"),
            "unset": ModelConfig(),
        },
    )
    store.save(config)

    public = public_settings(store.load())

    assert "secret" not in json.dumps(public)
    assert public["providers"]["ollama"]["has_api_key"] is True
    assert public["models"] == {"m": {"reasoning_effort": "low"}}


def test_corrupt_config_is_preserved(tmp_path):
    store = make_store(tmp_path, seed=AppConfig(default_model="fallback"))
    (tmp_path / "config.json").write_text("{not json", "utf-8")

    config = store.load()

    assert config.default_model == "fallback"
    assert (tmp_path / "config.invalid.json").exists()


def test_catalog_roundtrip(tmp_path):
    store = make_store(tmp_path)
    models = [
        ModelInfo(id="m", name="m", context_length=8192, reasoning_efforts=["low", "none"])
    ]
    store.save_models("ollama", models)

    catalog = store.load_catalog("ollama")
    assert catalog is not None
    assert catalog.models[0].context_length == 8192
    assert store.load_catalog("other") is None
