import os
import sys

# Ensure the backend directory is on the path so "app.core.config" resolves
backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.core.config import load_settings  # noqa: E402


def test_load_settings_happy_path():
    # Set all required environment variables
    os.environ["NEO4J_URI"] = "bolt://localhost:7687"
    os.environ["NEO4J_USERNAME"] = "neo4j"
    os.environ["NEO4J_PASSWORD"] = "test-password"
    os.environ["OPENAI_API_KEY"] = "sk-test1234567890"

    try:
        settings = load_settings()

        # Required fields
        assert settings.neo4j_uri == "bolt://localhost:7687"
        assert settings.neo4j_username == "neo4j"
        assert settings.neo4j_password == "test-password"
        assert settings.openai_api_key == "sk-test1234567890"

        # Optional fields with defaults
        assert settings.neo4j_database == "neo4j"
        assert settings.openai_model == "gpt-4o-mini"
        assert settings.openai_embedding_model == "text-embedding-3-small"
        assert settings.app_debug is False
        assert settings.app_secret_key == ""
    finally:
        # Clean up environment variables we set
        for key in ["NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "OPENAI_API_KEY"]:
            os.environ.pop(key, None)


def test_load_settings_missing_required():
    # Set Neo4j vars but intentionally omit OPENAI_API_KEY
    os.environ["NEO4J_URI"] = "bolt://localhost:7687"
    os.environ["NEO4J_USERNAME"] = "neo4j"
    os.environ["NEO4J_PASSWORD"] = "test-password"

    try:
        load_settings()
        assert False, "Expected ValueError but none was raised"
    except ValueError:
        pass  # Expected failure mode
    finally:
        for key in ["NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD"]:
            os.environ.pop(key, None)


def test_get_neo4j_driver_import_error(monkeypatch):
    from app.core.config import Settings
    from app.core.database import get_neo4j_driver

    monkeypatch.setitem(sys.modules, "neo4j", None)

    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="password",
        openai_api_key="sk-test",
    )

    try:
        get_neo4j_driver(settings)
        assert False, "Expected ImportError but none was raised"
    except ImportError as exc:
        assert "neo4j" in str(exc).lower()
