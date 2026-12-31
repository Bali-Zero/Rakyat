"""
Unit tests for system observability router
Target: >95% coverage
"""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

backend_path = Path(__file__).parent.parent.parent.parent.parent / "backend"
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

from backend.app.routers.system_observability import router
from backend.app.routers.team_activity import get_admin_user
from backend.services.monitoring.unified_health_service import get_unified_health_service


@pytest.fixture
def mock_unified_health_service():
    """Mock UnifiedHealthService"""
    service = MagicMock()
    service.http_client = None
    service.initialize = AsyncMock()
    service.run_all_checks = AsyncMock(return_value={"status": "healthy"})
    return service


@pytest.fixture
def app(mock_unified_health_service):
    """Create FastAPI app with router and dependency overrides"""
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_admin_user] = lambda: {
        "email": "zero@balizero.com",
        "role": "admin",
    }
    app.dependency_overrides[get_unified_health_service] = lambda: mock_unified_health_service
    return app


@pytest.fixture
def client(app):
    """Create test client"""
    return TestClient(app)


class TestSystemObservabilityRouter:
    """Tests for system observability router"""

    def test_get_system_health(self, app, client, mock_unified_health_service):
        """Test getting system health"""
        response = client.get("/api/admin/system-health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data

    def test_get_system_health_initializes_service(self, app, client, mock_unified_health_service):
        """Test system health initializes service if needed"""
        mock_unified_health_service.http_client = None
        response = client.get("/api/admin/system-health")
        assert response.status_code == 200
        mock_unified_health_service.initialize.assert_called_once()

    def test_get_system_health_error(self, app, client, mock_unified_health_service):
        """Test system health with error"""
        mock_unified_health_service.run_all_checks = AsyncMock(
            side_effect=Exception("Service error"),
        )
        app.dependency_overrides[get_unified_health_service] = lambda: mock_unified_health_service

        response = client.get("/api/admin/system-health")
        assert response.status_code == 500

    @patch("backend.app.core.config.settings")
    @patch("asyncpg.connect")
    def test_get_postgres_tables(self, mock_connect, mock_settings, app, client):
        """Test getting PostgreSQL tables"""
        mock_settings.database_url = "postgresql://test"
        mock_conn = AsyncMock()
        mock_row = MagicMock()
        mock_row.__getitem__ = lambda self, key: {"table_name": "test_table"}.get(key)
        mock_conn.fetch = AsyncMock(return_value=[mock_row])
        mock_conn.close = AsyncMock()
        mock_connect.return_value = mock_conn

        response = client.get("/api/admin/postgres/tables")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)

    @patch("backend.app.core.config.settings")
    @patch("asyncpg.connect")
    def test_get_postgres_tables_error(self, mock_connect, mock_settings, app, client):
        """Test getting PostgreSQL tables with error"""
        mock_settings.database_url = "postgresql://test"
        mock_connect.side_effect = Exception("Connection error")

        response = client.get("/api/admin/postgres/tables")
        assert response.status_code == 500

    @patch("backend.app.core.config.settings")
    @patch("asyncpg.connect")
    def test_get_table_data(self, mock_connect, mock_settings, app, client):
        """Test getting table data"""
        mock_settings.database_url = "postgresql://test"
        mock_conn = AsyncMock()
        mock_row = MagicMock()
        mock_row.__getitem__ = lambda self, key: {"column1": "value1"}.get(key)
        mock_conn.fetch = AsyncMock(return_value=[mock_row])
        mock_conn.fetchval = AsyncMock(return_value=1)
        mock_conn.close = AsyncMock()
        mock_connect.return_value = mock_conn

        response = client.get("/api/admin/postgres/data?table=test_table")
        assert response.status_code == 200
        data = response.json()
        assert "table" in data
        assert "rows" in data or "data" in data

    def test_get_table_data_invalid_table_name(self):
        """Test getting table data with invalid table name"""
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_admin_user] = lambda: {
            "email": "zero@balizero.com",
            "role": "admin",
        }
        client = TestClient(app)

        response = client.get("/api/admin/postgres/data?table=test-table!")
        assert response.status_code == 400


    @pytest.mark.parametrize("email", ["admin@example.com", "asya@balizero.com", "", None])
    @patch("asyncpg.connect")
    def test_table_data_is_for_the_owner_not_for_every_admin(self, mock_connect, email):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_admin_user] = lambda: {"email": email, "role": "admin"}

        response = TestClient(app).get("/api/admin/postgres/data?table=clients")

        assert response.status_code == 403
        mock_connect.assert_not_called()


class TestQdrantPointsCollectionName:
    """`collection` goes into the path of the request to Qdrant."""

    @pytest.mark.parametrize(
        "bad",
        ["../cluster", "a/points/delete", "a?wait=true", "a#frag", "a%2Fpoints", "a.b", "a b", "a\n"],
    )
    def test_a_name_that_is_not_one_segment_is_refused_before_any_request(self, client, bad):
        with patch("httpx.AsyncClient") as mock_client:
            response = client.get("/api/admin/qdrant/points", params={"collection": bad})
        assert response.status_code == 400
        assert response.json()["detail"] == "Malformed collection name"
        mock_client.assert_not_called()

    def test_a_plain_name_reaches_qdrant_under_its_own_path(self, client):
        answer = MagicMock()
        answer.raise_for_status = MagicMock()
        answer.json.return_value = {"result": {"points": []}}
        http = AsyncMock()
        http.__aenter__ = AsyncMock(return_value=http)
        http.__aexit__ = AsyncMock(return_value=None)
        http.post = AsyncMock(return_value=answer)
        with patch("httpx.AsyncClient", return_value=http):
            response = client.get("/api/admin/qdrant/points", params={"collection": "legal_unified"})
        assert response.status_code == 200
        assert http.post.call_args.args[0].endswith("/collections/legal_unified/points/scroll")

    def test_the_address_is_built_from_the_checked_name(self):
        import inspect

        from backend.app.routers import system_observability

        assert "    collection = checked\n" in inspect.getsource(system_observability)
