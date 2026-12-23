import pytest

from app.core.config import Settings


def make(**values) -> Settings:
    return Settings(_env_file=None, **values)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgresql://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        (
            "postgres://u:p@host/db?sslmode=require",
            "postgresql+psycopg://u:p@host/db?sslmode=require",
        ),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("sqlite:///./local.db", "sqlite:///./local.db"),
    ],
)
def test_database_urls_use_the_installed_driver(given, expected):
    assert make(database_url=given).database_url == expected


@pytest.mark.parametrize("secret", ["s" * 31, "change-me-in-production"])
def test_weak_signing_secrets_are_rejected_without_being_printed(secret):
    with pytest.raises(ValueError, match="JWT_SECRET") as error:
        make(jwt_secret=secret)
    assert "s" * 31 not in str(error.value)


def test_a_32_byte_secret_is_kept():
    assert make(jwt_secret="s" * 32).jwt_secret.get_secret_value() == "s" * 32


def test_a_missing_secret_is_random_each_time():
    first, second = make().jwt_secret.get_secret_value(), make().jwt_secret.get_secret_value()
    assert len(first) >= 32
    assert first != second


def test_empty_variables_mean_the_default(monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.setenv(name.upper(), "")
    assert make().model_dump(exclude={"jwt_secret"}) == {
        name: field.default for name, field in Settings.model_fields.items() if name != "jwt_secret"
    }


def test_repr_hides_every_secret():
    shown = repr(
        make(
            jwt_secret="sentinel-jwt" * 3,
            gemini_api_key="sentinel-key",
            database_url="postgresql://u:sentinel-db@host/db",
        )
    )
    assert "sentinel" not in shown


@pytest.mark.parametrize("overlap", [51, 100, 101, -1])
def test_an_overlap_that_could_loop_forever_is_rejected(overlap):
    with pytest.raises(ValueError):
        make(chunk_size=100, chunk_overlap=overlap)
