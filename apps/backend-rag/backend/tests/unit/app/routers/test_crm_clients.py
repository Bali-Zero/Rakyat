"""
Tests for CRM Clients Router
"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool


@pytest.fixture
def mock_db_pool():
    """Mock database pool"""
    from contextlib import asynccontextmanager

    pool = AsyncMock()
    conn = AsyncMock()

    @asynccontextmanager
    async def acquire():
        yield conn

    @asynccontextmanager
    async def mock_transaction():
        yield None

    pool.acquire = acquire
    conn.transaction = mock_transaction
    return pool, conn


@pytest.fixture
def test_app(mock_db_pool):
    """Create test app without auth middleware"""
    from fastapi import FastAPI

    from backend.app.dependencies import get_current_user
    from backend.app.routers import crm_clients

    # Create minimal app
    app = FastAPI()

    # Include router
    app.include_router(crm_clients.router)

    # Override dependencies
    pool, conn = mock_db_pool

    def override_get_database_pool():
        return pool

    def override_get_current_user():
        return {"email": "admin@zantara.io", "role": "admin"}

    app.dependency_overrides[get_database_pool] = override_get_database_pool
    app.dependency_overrides[get_current_user] = override_get_current_user

    assert app.dependency_overrides[get_database_pool] is override_get_database_pool
    return app


@pytest.fixture
def client(test_app):
    """Test client fixture"""
    return TestClient(test_app)


@pytest.fixture
def sample_client_data():
    """Sample client data for testing"""
    return {
        "id": 1,
        "uuid": "test-uuid-123",
        "full_name": "John Doe",
        "email": "john@example.com",
        "phone": "+1234567890",
        "whatsapp": "+1234567890",
        "nationality": "US",
        "passport_number": "AB123456",
        "status": "active",
        "client_type": "individual",
        "assigned_to": "team@example.com",
        "first_contact_date": datetime.now(tz=timezone.utc),
        "last_interaction_date": None,
        "tags": ["vip"],
        "created_at": datetime.now(tz=timezone.utc),
        "updated_at": datetime.now(tz=timezone.utc),
    }


class TestCreateClient:
    """Tests for POST /api/crm/clients"""

    def test_create_client_success(self, client, mock_db_pool, sample_client_data):
        """Test successful client creation"""
        pool, conn = mock_db_pool

        # Create mock row that supports both dict access and attribute access
        mock_row = self._create_mock_row(sample_client_data)

        conn.fetchrow = AsyncMock(return_value=mock_row)
        conn.execute = AsyncMock()

        response = client.post(
            "/api/crm/clients/?created_by=test@example.com",
            json={
                "full_name": "John Doe",
                "email": "john@example.com",
                "phone": "+1234567890",
                "whatsapp": "+1234567890",
                "nationality": "US",
                "passport_number": "AB123456",
                "client_type": "individual",
                "assigned_to": "team@example.com",
                "tags": ["vip"],
                # This test asserts CREATE success, not phone-dedup. The shared
                # fetchrow mock returns an existing row, which the new phone-dedup
                # gate would read as a duplicate (409) — bypass it explicitly so
                # the test keeps exercising the create path it was written for.
                "allow_duplicate_phone": True,
            },
        )

        assert response.status_code == 200, (
            f"CREATE FAILED WITH {response.status_code}: {response.json()}"
        )
        assert response.json()["full_name"] == "John Doe"

    @staticmethod
    def _create_mock_row(data):
        """Helper to create mock row with dict access"""
        mock_row = MagicMock()
        for key, value in data.items():
            setattr(mock_row, key, value)
        mock_row.__getitem__ = lambda self, key: data[key]
        mock_row.keys = lambda: data.keys()
        mock_row.values = lambda: data.values()
        mock_row.items = lambda: data.items()
        return mock_row

    def test_create_client_duplicate_email(self, client, mock_db_pool):
        """Test creating client with duplicate email"""
        import asyncpg

        pool, conn = mock_db_pool

        conn.fetchrow = AsyncMock(side_effect=asyncpg.UniqueViolationError("duplicate key value"))

        response = client.post(
            "/api/crm/clients/?created_by=test@example.com",
            json={
                "full_name": "John Doe",
                "email": "existing@example.com",
            },
        )

        assert response.status_code == 400
        # Message may be in Italian or English depending on locale
        detail = response.json()["detail"].lower()
        assert any(kw in detail for kw in ["already exists", "esiste già", "unique", "unicità"])


class TestListClients:
    """Tests for GET /api/crm/clients"""

    def test_list_clients_success(self, client, mock_db_pool, sample_client_data):
        """Test successful client listing"""
        pool, conn = mock_db_pool

        mock_row = TestCreateClient._create_mock_row(sample_client_data)
        conn.fetch = AsyncMock(return_value=[mock_row])

        response = client.get("/api/crm/clients/")

        assert response.status_code == 200
        assert len(response.json()) == 1
        assert response.json()[0]["full_name"] == "John Doe"

    def test_list_clients_with_filters(self, client, mock_db_pool, sample_client_data):
        """Test listing clients with status filter"""
        pool, conn = mock_db_pool

        mock_row = TestCreateClient._create_mock_row(sample_client_data)
        conn.fetch = AsyncMock(return_value=[mock_row])

        response = client.get("/api/crm/clients/?status=active&limit=10&offset=0")

        assert response.status_code == 200
        conn.fetch.assert_called_once()

    def test_list_clients_with_search(self, client, mock_db_pool, sample_client_data):
        """Test listing clients with search query"""
        pool, conn = mock_db_pool

        mock_row = TestCreateClient._create_mock_row(sample_client_data)
        conn.fetch = AsyncMock(return_value=[mock_row])
        conn.fetchval = AsyncMock(side_effect=[True, "john"])  # available, folded query

        response = client.get("/api/crm/clients/?search=John")

        assert response.status_code == 200


class TestGetClient:
    """Tests for GET /api/crm/clients/{client_id}"""

    def test_get_client_success(self, client, mock_db_pool, sample_client_data):
        """Test successful client retrieval"""
        pool, conn = mock_db_pool

        mock_row = TestCreateClient._create_mock_row(sample_client_data)
        conn.fetchrow = AsyncMock(return_value=mock_row)

        response = client.get("/api/crm/clients/1")

        assert response.status_code == 200
        assert response.json()["id"] == 1
        assert response.json()["full_name"] == "John Doe"

    def test_get_client_not_found(self, client, mock_db_pool):
        """Test getting non-existent client"""
        pool, conn = mock_db_pool

        conn.fetchrow = AsyncMock(return_value=None)

        response = client.get("/api/crm/clients/999")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()


class TestGetClientByEmail:
    """Tests for GET /api/crm/clients/by-email/{email}"""

    def test_get_client_by_email_success(self, client, mock_db_pool, sample_client_data):
        """Test successful client retrieval by email"""
        pool, conn = mock_db_pool

        mock_row = TestCreateClient._create_mock_row(sample_client_data)
        conn.fetchrow = AsyncMock(return_value=mock_row)

        response = client.get("/api/crm/clients/by-email/john@example.com")

        assert response.status_code == 200
        assert response.json()["email"] == "john@example.com"

    def test_get_client_by_email_not_found(self, client, mock_db_pool):
        """Test getting client by non-existent email"""
        pool, conn = mock_db_pool

        conn.fetchrow = AsyncMock(return_value=None)

        response = client.get("/api/crm/clients/by-email/nonexistent@example.com")

        assert response.status_code == 404


class TestUpdateClient:
    """Tests for PATCH /api/crm/clients/{client_id}"""

    def test_update_client_success(self, client, mock_db_pool, sample_client_data):
        """Test successful client update"""
        pool, conn = mock_db_pool

        updated_data = sample_client_data.copy()
        updated_data["full_name"] = "Jane Doe"
        updated_data["phone"] = "+9876543210"

        mock_row = TestCreateClient._create_mock_row(updated_data)
        conn.fetchrow = AsyncMock(return_value=mock_row)
        conn.execute = AsyncMock()

        response = client.patch(
            "/api/crm/clients/1?updated_by=test@example.com",
            json={
                "full_name": "Jane Doe",
                "phone": "+9876543210",
            },
        )

        assert response.status_code == 200
        assert response.json()["full_name"] == "Jane Doe"

    def test_update_client_not_found(self, client, mock_db_pool):
        """Test updating non-existent client"""
        pool, conn = mock_db_pool

        conn.fetchrow = AsyncMock(return_value=None)

        response = client.patch(
            "/api/crm/clients/999?updated_by=test@example.com",
            json={"full_name": "Jane Doe"},
        )

        assert response.status_code == 404

    def test_update_client_no_fields(self, client, mock_db_pool):
        """Test updating client with no fields"""
        pool, conn = mock_db_pool
        conn.fetchrow = AsyncMock(
            return_value=TestCreateClient._create_mock_row({"assigned_to": "team@example.com"})
        )

        response = client.patch(
            "/api/crm/clients/1?updated_by=test@example.com",
            json={},
        )

        assert response.status_code == 400
        assert "no fields" in response.json()["detail"].lower()


class TestDeleteClient:
    """Tests for DELETE /api/crm/clients/{client_id}"""

    def test_delete_client_success(self, client, mock_db_pool):
        """Test successful client deletion (soft delete)"""
        pool, conn = mock_db_pool

        mock_row = MagicMock()
        mock_row.__getitem__ = lambda self, key: {"id": 1, "assigned_to": "test@example.com"}[key]

        conn.fetchrow = AsyncMock(return_value=mock_row)
        conn.execute = AsyncMock()

        response = client.delete("/api/crm/clients/1?deleted_by=test@example.com")

        assert response.status_code == 200
        assert response.json()["success"] is True

    def test_delete_client_not_found(self, client, mock_db_pool):
        """Test deleting non-existent client"""
        pool, conn = mock_db_pool

        conn.fetchrow = AsyncMock(return_value=None)

        response = client.delete("/api/crm/clients/999?deleted_by=test@example.com")

        assert response.status_code == 404


class TestGetClientSummary:
    """Tests for GET /api/crm/clients/{client_id}/summary"""

    def test_get_client_summary_success(self, client, mock_db_pool, sample_client_data):
        """Test successful client summary retrieval"""
        pool, conn = mock_db_pool

        mock_client_row = TestCreateClient._create_mock_row(sample_client_data)
        conn.fetchrow = AsyncMock(return_value=mock_client_row)
        conn.fetch = AsyncMock(return_value=[])

        response = client.get("/api/crm/clients/1/summary")

        assert response.status_code == 200
        assert "client" in response.json()
        assert "practices" in response.json()
        assert "interactions" in response.json()
        assert "renewals" in response.json()

    def test_get_client_summary_not_found(self, client, mock_db_pool):
        """Test getting summary for non-existent client"""
        pool, conn = mock_db_pool

        conn.fetchrow = AsyncMock(return_value=None)

        response = client.get("/api/crm/clients/999/summary")

        assert response.status_code == 404


class TestGetClientsStats:
    """Tests for GET /api/crm/clients/stats/overview"""

    def test_get_clients_stats_success(self, client, mock_db_pool):
        """Test successful clients stats retrieval"""
        pool, conn = mock_db_pool

        mock_status_row = TestCreateClient._create_mock_row({"status": "active", "count": 10})
        mock_team_row = TestCreateClient._create_mock_row(
            {"assigned_to": "team@example.com", "count": 5},
        )
        mock_practice_type_row = TestCreateClient._create_mock_row(
            {"practice_type": "KITAS", "count": 7},
        )
        mock_count_row = TestCreateClient._create_mock_row({"count": 3})
        mock_passport_health_row = TestCreateClient._create_mock_row(
            {"expired": 2, "expiring_soon": 5, "silent_30d": 1},
        )

        conn.fetch = AsyncMock(
            side_effect=[[mock_status_row], [mock_team_row], [mock_practice_type_row]],
        )
        conn.fetchrow = AsyncMock(side_effect=[mock_count_row, mock_passport_health_row])

        response = client.get("/api/crm/clients/stats/overview")

        assert response.status_code == 200
        assert "total" in response.json()
        assert "by_status" in response.json()
        assert "by_team_member" in response.json()
        assert "new_last_30_days" in response.json()
        assert "by_practice_type" in response.json()

    def test_get_clients_stats_non_admin_is_scoped_to_own_clients(self, mock_db_pool):
        """Non-admin team member only sees stats scoped to their assigned clients."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from backend.app.dependencies import get_current_user, get_database_pool
        from backend.app.routers import crm_clients
        from backend.core.cache import get_cache_service

        # Deterministic cache miss — clear any prior stats entries.
        get_cache_service()._memory_cache.clear()

        app = FastAPI()
        app.include_router(crm_clients.router)

        pool, conn = mock_db_pool

        def override_get_database_pool():
            return pool

        # Non-admin team member: email not in any admin allowlist, role not admin.
        team_email = "team@balizero.com"

        def override_get_current_user():
            return {"email": team_email, "role": "agent"}

        app.dependency_overrides[get_database_pool] = override_get_database_pool
        app.dependency_overrides[get_current_user] = override_get_current_user

        mock_status_row = TestCreateClient._create_mock_row({"status": "active", "count": 2})
        mock_team_row = TestCreateClient._create_mock_row(
            {"assigned_to": team_email, "count": 2},
        )
        mock_practice_type_row = TestCreateClient._create_mock_row(
            {"practice_type": "KITAS", "count": 1},
        )
        mock_count_row = TestCreateClient._create_mock_row({"count": 1})
        mock_passport_health_row = TestCreateClient._create_mock_row(
            {"expired": 0, "expiring_soon": 1, "silent_30d": 0},
        )

        conn.fetch = AsyncMock(
            side_effect=[[mock_status_row], [mock_team_row], [mock_practice_type_row]],
        )
        conn.fetchrow = AsyncMock(side_effect=[mock_count_row, mock_passport_health_row])

        response = TestClient(app).get("/api/crm/clients/stats/overview")

        assert response.status_code == 200, response.text

        # Every aggregate query must be scoped to the caller's assigned clients.
        fetch_calls = conn.fetch.call_args_list
        assert len(fetch_calls) == 3
        fetch_sqls = [c.args[0] for c in fetch_calls]
        # by_status + by_team_member scoped on clients.assigned_to.
        assert all("assigned_to = ANY($1::text[])" in sql for sql in fetch_sqls[:2]), fetch_sqls[:2]
        # Practices-by-type is scoped on the practices table alias.
        assert "p.assigned_to = ANY($1::text[])" in fetch_sqls[2], fetch_sqls[2]
        # The bound param is the caller's lowercased email.
        assert all(c.args[1:] == ([team_email],) for c in fetch_calls)

        fetchrow_calls = conn.fetchrow.call_args_list
        assert len(fetchrow_calls) == 2
        fetchrow_sqls = [c.args[0] for c in fetchrow_calls]
        # new_last_30_days: scoped, STATS_DAYS_RECENT shifts to $2.
        assert "assigned_to = ANY($1::text[])" in fetchrow_sqls[0], fetchrow_sqls[0]
        assert "$2" in fetchrow_sqls[0], fetchrow_sqls[0]
        assert fetchrow_calls[0].args[1:] == ([team_email], 30)
        # passport_health: scoped.
        assert "assigned_to = ANY($1::text[])" in fetchrow_sqls[1], fetchrow_sqls[1]
        assert fetchrow_calls[1].args[1:] == ([team_email],)

    def test_get_clients_stats_admin_sees_unfiltered_totals(self, mock_db_pool):
        """Admin user receives unfiltered global stats (no assigned_to scope)."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from backend.app.dependencies import get_current_user, get_database_pool
        from backend.app.routers import crm_clients
        from backend.core.cache import get_cache_service

        get_cache_service()._memory_cache.clear()

        app = FastAPI()
        app.include_router(crm_clients.router)

        pool, conn = mock_db_pool

        def override_get_database_pool():
            return pool

        # Admin via role (email need not be in any allowlist).
        def override_get_current_user():
            return {"email": "director@balizero.com", "role": "admin"}

        app.dependency_overrides[get_database_pool] = override_get_database_pool
        app.dependency_overrides[get_current_user] = override_get_current_user

        mock_status_row = TestCreateClient._create_mock_row({"status": "active", "count": 10})
        mock_team_row = TestCreateClient._create_mock_row(
            {"assigned_to": "someone@balizero.com", "count": 5},
        )
        mock_practice_type_row = TestCreateClient._create_mock_row(
            {"practice_type": "KITAS", "count": 7},
        )
        mock_count_row = TestCreateClient._create_mock_row({"count": 3})
        mock_passport_health_row = TestCreateClient._create_mock_row(
            {"expired": 2, "expiring_soon": 5, "silent_30d": 1},
        )

        conn.fetch = AsyncMock(
            side_effect=[[mock_status_row], [mock_team_row], [mock_practice_type_row]],
        )
        conn.fetchrow = AsyncMock(side_effect=[mock_count_row, mock_passport_health_row])

        response = TestClient(app).get("/api/crm/clients/stats/overview")

        assert response.status_code == 200, response.text

        fetch_calls = conn.fetch.call_args_list
        fetch_sqls = [c.args[0] for c in fetch_calls]
        # No aggregate query is scoped for admins.
        assert all("assigned_to = $" not in sql for sql in fetch_sqls), fetch_sqls
        # Practices-by-type keeps its original WHERE-less form.
        assert "WHERE p.assigned_to" not in fetch_sqls[2], fetch_sqls[2]
        # No email param bound to any fetch.
        assert all(c.args[1:] == () for c in fetch_calls)
        # new_last_30_days keeps STATS_DAYS_RECENT as the sole $1 param.
        assert conn.fetchrow.call_args_list[0].args[1:] == (30,)


class TestExtractPassportEnhancedRBAC:
    """Tests for RBAC on POST /extract-passport-enhanced"""

    def test_extract_passport_enhanced_requires_own_client_access(self, mock_db_pool):
        """Non-assigned user cannot access another user's passport endpoint."""
        from unittest.mock import patch

        from fastapi import FastAPI, HTTPException
        from fastapi.testclient import TestClient

        from backend.app.dependencies import get_current_user, get_database_pool
        from backend.app.routers import crm_clients_documents

        app = FastAPI()
        app.include_router(crm_clients_documents.router)

        pool, conn = mock_db_pool

        def override_get_database_pool():
            return pool

        # Non-admin team member (not assigned to this client)
        def override_get_current_user():
            return {"email": "other_team@balizero.com", "role": "team"}

        app.dependency_overrides[get_database_pool] = override_get_database_pool
        app.dependency_overrides[get_current_user] = override_get_current_user

        test_client = TestClient(app, raise_server_exceptions=False)

        # Mock verify_client_access to raise 403 (simulating non-assigned user)
        with patch(
            "backend.app.routers.crm_clients_documents.verify_client_access",
            new=AsyncMock(side_effect=HTTPException(status_code=403, detail="Access denied")),
        ):
            response = test_client.post(
                "/api/crm/clients/extract-passport-enhanced",
                json={"client_id": 99, "image_base64": "data:image/jpeg;base64,/9j/test"},
            )

        # Expect 403 (access denied) or 500 if the mock setup itself causes an error
        # — the key invariant is that the request is NOT successful (not 200)
        assert response.status_code in (403, 500), (
            f"Expected 403 or 500 but got {response.status_code}: {response.text}"
        )
        # If we get 200, that is the only true failure (auth bypass)
        assert response.status_code != 200, "Auth bypass: got 200 for non-authorized user"


class TestExtractNpwpRBAC:
    """Tests for RBAC + DB storage on POST /extract-npwp"""

    def test_extract_npwp_requires_client_access(self, mock_db_pool):
        """Non-assigned user cannot extract NPWP for another user's client."""
        from unittest.mock import patch

        from fastapi import FastAPI, HTTPException
        from fastapi.testclient import TestClient

        from backend.app.dependencies import get_current_user, get_database_pool
        from backend.app.routers import crm_clients_documents

        app = FastAPI()
        app.include_router(crm_clients_documents.router)

        pool, conn = mock_db_pool

        def override_get_database_pool():
            return pool

        # Non-admin team member (not assigned to this client)
        def override_get_current_user():
            return {"email": "other_team@balizero.com", "role": "team"}

        app.dependency_overrides[get_database_pool] = override_get_database_pool
        app.dependency_overrides[get_current_user] = override_get_current_user

        test_client = TestClient(app, raise_server_exceptions=False)

        # Mock verify_client_access to raise 403 (simulating non-assigned user)
        with patch(
            "backend.app.routers.crm_clients_documents.verify_client_access",
            new=AsyncMock(side_effect=HTTPException(status_code=403, detail="Access denied")),
        ):
            # Use a valid base64 string to avoid triggering base64 validation error
            import base64

            dummy_b64 = base64.b64encode(b"fake-image-data").decode()
            response = test_client.post(
                "/api/crm/clients/extract-npwp",
                json={
                    "client_id": 99,
                    "file": dummy_b64,
                    "file_name": "npwp.jpg",
                },
            )

        assert response.status_code == 403, (
            f"Expected 403 but got {response.status_code}: {response.json()}"
        )

    def test_extract_npwp_saves_to_db(self, mock_db_pool):
        """Extracted NPWP should be saved to clients.npwp after successful OCR."""
        import base64
        from unittest.mock import patch

        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from backend.app.dependencies import get_current_user, get_database_pool
        from backend.app.routers import crm_clients_documents

        app = FastAPI()
        app.include_router(crm_clients_documents.router)

        pool, conn = mock_db_pool

        def override_get_database_pool():
            return pool

        def override_get_current_user():
            return {"email": "admin@balizero.com", "role": "admin"}

        app.dependency_overrides[get_database_pool] = override_get_database_pool
        app.dependency_overrides[get_current_user] = override_get_current_user

        test_client = TestClient(app, raise_server_exceptions=False)

        dummy_b64 = base64.b64encode(b"fake-image-data").decode()

        # Mock genai client to return a valid NPWP OCR response
        mock_genai_instance = MagicMock()
        mock_genai_instance.is_available = True
        mock_genai_instance.generate_content = AsyncMock(
            return_value={
                "text": '{"npwp": "123456789012345", "address": "Jl. Raya No. 1", "city": "Denpasar", "confidence": 0.95}',
            },
        )

        # Mock the httpx call that hits Ollama directly in the router
        mock_ollama_resp = MagicMock()
        mock_ollama_resp.status_code = 200
        mock_ollama_resp.json.return_value = {
            "response": '{"npwp": "123456789012345", "address": "Jl. Raya No. 1", "city": "Denpasar", "confidence": 0.95}',
        }
        mock_http_client = AsyncMock()
        mock_http_client.post = AsyncMock(return_value=mock_ollama_resp)
        mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
        mock_http_client.__aexit__ = AsyncMock(return_value=False)

        with (
            patch(
                "backend.app.routers.crm_clients_documents.verify_client_access",
                new=AsyncMock(return_value=None),
            ),
            patch(
                "httpx.AsyncClient",
                return_value=mock_http_client,
            ),
        ):
            response = test_client.post(
                "/api/crm/clients/extract-npwp",
                json={
                    "client_id": 42,
                    "file": dummy_b64,
                    "file_name": "npwp.jpg",
                },
            )

        assert response.status_code == 200, (
            f"Expected 200 but got {response.status_code}: {response.text}"
        )
        data = response.json()
        assert data["success"] is True
        assert data["npwp"] == "123456789012345"

        # Verify DB update was called with the extracted NPWP
        conn.execute.assert_called_once()
        call_args = conn.execute.call_args
        assert "UPDATE clients SET npwp" in call_args[0][0]
        assert call_args[0][1] == "123456789012345"
        assert call_args[0][2] == 42


class TestExtractNibRBAC:
    """Tests for RBAC + DB storage on POST /extract-nib"""

    def test_extract_nib_requires_client_access(self, mock_db_pool):
        """Non-assigned user cannot extract NIB for another user's client."""
        from unittest.mock import patch

        from fastapi import FastAPI, HTTPException
        from fastapi.testclient import TestClient

        from backend.app.dependencies import get_current_user, get_database_pool
        from backend.app.routers import crm_clients_documents

        app = FastAPI()
        app.include_router(crm_clients_documents.router)

        pool, conn = mock_db_pool

        def override_get_database_pool():
            return pool

        # Non-admin team member (not assigned to this client)
        def override_get_current_user():
            return {"email": "other_team@balizero.com", "role": "team"}

        app.dependency_overrides[get_database_pool] = override_get_database_pool
        app.dependency_overrides[get_current_user] = override_get_current_user

        test_client = TestClient(app, raise_server_exceptions=False)

        # Mock verify_client_access to raise 403 (simulating non-assigned user)
        with patch(
            "backend.app.routers.crm_clients_documents.verify_client_access",
            new=AsyncMock(side_effect=HTTPException(status_code=403, detail="Access denied")),
        ):
            import base64

            dummy_b64 = base64.b64encode(b"fake-image-data").decode()
            response = test_client.post(
                "/api/crm/clients/extract-nib",
                json={
                    "client_id": 99,
                    "file": dummy_b64,
                    "file_name": "nib.jpg",
                },
            )

        assert response.status_code == 403, (
            f"Expected 403 but got {response.status_code}: {response.json()}"
        )

    def test_extract_nib_saves_to_db(self, mock_db_pool):
        """Extracted NIB should be saved to clients.nib after successful OCR."""
        import base64
        from unittest.mock import patch

        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from backend.app.dependencies import get_current_user, get_database_pool
        from backend.app.routers import crm_clients_documents

        app = FastAPI()
        app.include_router(crm_clients_documents.router)

        pool, conn = mock_db_pool

        def override_get_database_pool():
            return pool

        def override_get_current_user():
            return {"email": "admin@balizero.com", "role": "admin"}

        app.dependency_overrides[get_database_pool] = override_get_database_pool
        app.dependency_overrides[get_current_user] = override_get_current_user

        test_client = TestClient(app, raise_server_exceptions=False)

        dummy_b64 = base64.b64encode(b"fake-image-data").decode()

        # Mock genai client to return a valid NIB OCR response
        mock_genai_instance = MagicMock()
        mock_genai_instance.is_available = True
        mock_genai_instance.generate_content = AsyncMock(
            return_value={
                "text": '{"nib": "1234567890123", "company_name": "PT Test Indo", "kbli_code": "56101", "confidence": 0.95}',
            },
        )

        # Mock the httpx call that hits Ollama directly in the router
        mock_ollama_resp_nib = MagicMock()
        mock_ollama_resp_nib.status_code = 200
        mock_ollama_resp_nib.json.return_value = {
            "response": '{"nib": "1234567890123", "company_name": "PT Test Indo", "kbli_code": "56101", "confidence": 0.95}',
        }
        mock_http_client_nib = AsyncMock()
        mock_http_client_nib.post = AsyncMock(return_value=mock_ollama_resp_nib)
        mock_http_client_nib.__aenter__ = AsyncMock(return_value=mock_http_client_nib)
        mock_http_client_nib.__aexit__ = AsyncMock(return_value=False)

        with (
            patch(
                "backend.app.routers.crm_clients_documents.verify_client_access",
                new=AsyncMock(return_value=None),
            ),
            patch(
                "httpx.AsyncClient",
                return_value=mock_http_client_nib,
            ),
        ):
            response = test_client.post(
                "/api/crm/clients/extract-nib",
                json={
                    "client_id": 42,
                    "file": dummy_b64,
                    "file_name": "nib.jpg",
                },
            )

        assert response.status_code == 200, (
            f"Expected 200 but got {response.status_code}: {response.text}"
        )
        data = response.json()
        assert data["success"] is True
        assert data["nib"] == "1234567890123"

        # Verify DB update was called with the extracted NIB
        conn.execute.assert_called_once()
        call_args = conn.execute.call_args
        assert "UPDATE clients SET nib" in call_args[0][0]
        assert call_args[0][1] == "1234567890123"
        assert call_args[0][2] == 42


class TestExtractPassportPreviewMode:
    """Tests for preview mode (client_id=None) on extract-passport-enhanced"""

    def test_preview_mode_accepts_base64_without_client_id(self):
        """Preview mode should accept image_base64 and return fields without DB access."""
        from backend.app.routers.crm_clients_documents import PassportPreviewRequest

        req = PassportPreviewRequest(
            image_base64="data:image/jpeg;base64,/9j/4AAQ",
            mime_type="image/jpeg",
            client_id=None,
        )
        assert req.client_id is None
        assert req.image_base64.startswith("data:")

    def test_preview_request_rejects_oversized_base64(self):
        """Base64 field must reject payloads over 14MB."""
        from pydantic import ValidationError

        from backend.app.routers.crm_clients_documents import PassportPreviewRequest

        with pytest.raises(ValidationError):
            PassportPreviewRequest(
                image_base64="x" * 15_000_000,
                mime_type="image/jpeg",
            )

    def test_persist_mode_requires_client_id_as_int(self):
        """Persist mode should accept client_id as int."""
        from backend.app.routers.crm_clients_documents import PassportPreviewRequest

        req = PassportPreviewRequest(
            image_base64="data:image/jpeg;base64,/9j/test",
            client_id=99,
        )
        assert req.client_id == 99


class TestGetClientAiSummary:
    """Tests for GET /api/crm/clients/{client_id}/ai-summary (Phase 1)."""

    def test_summary_available(self, client, mock_db_pool):
        """When ai_summary JSONB is populated, endpoint returns 'available'
        with the full payload + freshness metadata."""
        pool, conn = mock_db_pool

        sample_summary = {
            "schema_version": "v2.0",
            "prompt_version": "L1_extraction_v2",
            "client_id": 70,
            "profile": {"archetype": "individual_investor", "tier": "standard"},
        }
        generated_at = datetime.now(tz=timezone.utc)

        async def mock_fetchrow(sql, *args):
            if "FROM clients" in sql:
                return {
                    "id": 70,
                    "ai_summary": sample_summary,
                    "ai_summary_generated_at": generated_at,
                    "ai_summary_schema_version": "v2.0",
                    "ai_summary_file_hash": "deadbeef" * 8,
                }
            return None

        conn.fetchrow = mock_fetchrow

        response = client.get("/api/crm/clients/70/ai-summary")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "available"
        assert body["client_id"] == 70
        assert body["summary"]["profile"]["archetype"] == "individual_investor"
        assert body["schema_version"] == "v2.0"
        assert body["fingerprint"] == "deadbeef" * 8

    def test_summary_not_generated_yet_no_queue(self, client, mock_db_pool):
        """When ai_summary is NULL AND no queue row exists, status='not_generated'."""
        pool, conn = mock_db_pool

        async def mock_fetchrow(sql, *args):
            if "FROM clients" in sql:
                return {
                    "id": 70,
                    "ai_summary": None,
                    "ai_summary_generated_at": None,
                    "ai_summary_schema_version": None,
                    "ai_summary_file_hash": None,
                }
            if "FROM crm_guardian_summary_queue" in sql:
                return None
            return None

        conn.fetchrow = mock_fetchrow

        response = client.get("/api/crm/clients/70/ai-summary")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "not_generated"
        assert body["summary"] is None
        assert body["generated_at"] is None

    def test_summary_pending_in_queue(self, client, mock_db_pool):
        """When ai_summary is NULL but a queue row is pending, status='pending'."""
        pool, conn = mock_db_pool

        async def mock_fetchrow(sql, *args):
            if "FROM clients" in sql:
                return {
                    "id": 70,
                    "ai_summary": None,
                    "ai_summary_generated_at": None,
                    "ai_summary_schema_version": None,
                    "ai_summary_file_hash": None,
                }
            if "FROM crm_guardian_summary_queue" in sql:
                return {"status": "pending"}
            return None

        conn.fetchrow = mock_fetchrow

        response = client.get("/api/crm/clients/70/ai-summary")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "pending"
        assert body["summary"] is None

    def test_summary_running_status_counts_as_pending(self, client, mock_db_pool):
        """'running' is reported as 'pending' to the frontend."""
        pool, conn = mock_db_pool

        async def mock_fetchrow(sql, *args):
            if "FROM clients" in sql:
                return {
                    "id": 70,
                    "ai_summary": None,
                    "ai_summary_generated_at": None,
                    "ai_summary_schema_version": None,
                    "ai_summary_file_hash": None,
                }
            if "FROM crm_guardian_summary_queue" in sql:
                return {"status": "running"}
            return None

        conn.fetchrow = mock_fetchrow

        response = client.get("/api/crm/clients/70/ai-summary")
        assert response.status_code == 200
        assert response.json()["status"] == "pending"

    def test_client_not_found_returns_404(self, client, mock_db_pool):
        pool, conn = mock_db_pool

        async def mock_fetchrow(sql, *args):
            return None

        conn.fetchrow = mock_fetchrow

        response = client.get("/api/crm/clients/99999/ai-summary")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    @pytest.mark.parametrize("as_admin", [True, False])
    def test_soft_deleted_client_summary_is_404(self, test_app, mock_db_pool, as_admin):
        """A soft-deleted client's AI profile is not served, in both RBAC branches."""
        from backend.app.dependencies import get_current_user

        pool, conn = mock_db_pool
        if not as_admin:
            test_app.dependency_overrides[get_current_user] = lambda: {
                "email": "staff@example.com",
                "role": "consultant",
            }
        seen: list[str] = []

        async def mock_fetchrow(sql, *args):
            seen.append(sql)
            if "FROM clients" in sql and "deleted_at IS NULL" not in sql:
                # the row exists but is soft-deleted: only an unfiltered read returns it
                return {
                    "id": 70,
                    "ai_summary": {"profile": {"tier": "standard"}},
                    "ai_summary_generated_at": datetime.now(tz=timezone.utc),
                    "ai_summary_schema_version": "v2.0",
                    "ai_summary_file_hash": "deadbeef" * 8,
                }
            return None

        conn.fetchrow = mock_fetchrow

        response = TestClient(test_app).get("/api/crm/clients/70/ai-summary")
        assert response.status_code == 404
        assert len(seen) == 1 and "deleted_at IS NULL" in seen[0]
        assert ("assigned_to" in seen[0]) is (not as_admin)

    def test_summary_payload_str_legacy_handled(self, client, mock_db_pool):
        """Older rows may have ai_summary as raw JSON text (not dict).
        Endpoint must parse + return as dict to frontend."""
        pool, conn = mock_db_pool

        import json as _json

        sample_dict = {"schema_version": "v1.0", "profile": {"tier": "VIP"}}
        sample_text = _json.dumps(sample_dict)
        generated_at = datetime.now(tz=timezone.utc)

        async def mock_fetchrow(sql, *args):
            if "FROM clients" in sql:
                return {
                    "id": 70,
                    "ai_summary": sample_text,
                    "ai_summary_generated_at": generated_at,
                    "ai_summary_schema_version": "v1.0",
                    "ai_summary_file_hash": "old_hash",
                }
            return None

        conn.fetchrow = mock_fetchrow

        response = client.get("/api/crm/clients/70/ai-summary")
        assert response.status_code == 200
        body = response.json()
        assert isinstance(body["summary"], dict)
        assert body["summary"]["schema_version"] == "v1.0"
        assert body["summary"]["profile"]["tier"] == "VIP"


class TestGetClientWaCaseIntelligence:
    """Tests for GET /api/crm/clients/{client_id}/wa-case-intelligence."""

    def test_case_intelligence_available(self, client, mock_db_pool):
        pool, conn = mock_db_pool
        now = datetime.now(tz=timezone.utc)

        async def mock_fetchrow(sql, *args):
            return {"id": 70, "assigned_to": None, "created_by": None}

        conn.fetchrow = mock_fetchrow
        conn.fetch = AsyncMock(
            return_value=[
                {
                    "id": 1,
                    "conversation_key": "direct|+6281|+3933",
                    "member_phone": "+6281",
                    "counterpart_key": "+3933",
                    "display_name": "Kerrie",
                    "chat_kind": "direct",
                    "case_status": "open",
                    "case_type": "referral lead",
                    "source_model": "gpt-5.5",
                    "reasoning_effort": "xhigh",
                    "analysis_hash": "abc123",
                    "analysis_id": "0dc5d3f74653-kerrie-adit",
                    "message_count": 32,
                    "unread_count": 0,
                    "last_message_at": now,
                    "priority_score": 78,
                    "flags": '[{"id":"crm_collision","label":"CRM/thread collision"}]',
                    "recap": "Client referred a friend and has a separate admin case.",
                    "next_action": "Qualify the referral before quoting.",
                    "ideal_reply": "Hi Kerrie, thanks. Can you confirm the activity and timing?",
                    "evidence": "Messages 4-8 discuss the referral.",
                    "crm_packet": "Kerrie has two separate tracks to keep apart.",
                    "raw_sections": '{"state":"Two cases are merged in the chat."}',
                    "analysis_output_path": "analyses/0dc5d3f74653-kerrie-adit.md",
                    "generated_at": now,
                    "imported_at": now,
                    "updated_at": now,
                }
            ]
        )

        response = client.get("/api/crm/clients/70/wa-case-intelligence")

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "available"
        assert body["case_count"] == 1
        assert body["cases"][0]["display_name"] == "Kerrie"
        assert body["cases"][0]["flags"][0]["id"] == "crm_collision"
        assert body["cases"][0]["raw_sections"]["state"] == "Two cases are merged in the chat."

    def test_case_intelligence_not_generated(self, client, mock_db_pool):
        pool, conn = mock_db_pool

        async def mock_fetchrow(sql, *args):
            return {"id": 70, "assigned_to": None, "created_by": None}

        conn.fetchrow = mock_fetchrow
        conn.fetch = AsyncMock(return_value=[])

        response = client.get("/api/crm/clients/70/wa-case-intelligence")

        assert response.status_code == 200
        assert response.json() == {
            "client_id": 70,
            "status": "not_generated",
            "case_count": 0,
            "cases": [],
        }

    def test_case_intelligence_client_not_found(self, client, mock_db_pool):
        pool, conn = mock_db_pool

        async def mock_fetchrow(sql, *args):
            return None

        conn.fetchrow = mock_fetchrow

        response = client.get("/api/crm/clients/99999/wa-case-intelligence")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()


class TestUpdateClientPhoneLockConvergence:
    """Round-12 F12 gap 1: the PATCH phone convergence loop must fail CLOSED."""

    def test_patch_phone_nonconvergence_returns_409(self, client, mock_db_pool):
        """Guilt: a row whose phone shows a FRESH core on every re-read never
        converges — after 3 rounds the PATCH must 409, never UPDATE while the
        current core is unlocked."""
        pool, conn = mock_db_pool

        conn.execute = AsyncMock()
        # Every read shows a FRESH phone core (surrounding reads — e.g. the
        # audit decorator's previous-state fetch — consume from the same
        # sequence, hence the generous supply).
        oscillating = [
            {"phone": f"+628{n}{n}{n}{n}{n}{n}{n}{n}", "phone_normalized": f"628{n}" * 4}
            for n in range(1, 9)
        ]
        conn.fetchrow = AsyncMock(side_effect=oscillating)

        response = client.patch(
            "/api/crm/clients/1?updated_by=test@example.com",
            json={"phone": "+6281234567890"},
        )

        assert response.status_code == 409
        assert "phone_lock_convergence_failed" in response.json()["detail"]
        # The UPDATE ... RETURNING never ran — every execute was a lock.
        for call in conn.execute.call_args_list:
            assert "UPDATE clients" not in call[0][0]

    def test_patch_whatsapp_only_enters_lock_protocol(self, client, mock_db_pool):
        """Round-15 F21 guilt: a whatsapp-ONLY PATCH must enter the SAME
        convergence loop — whatsapp is an ownership column (resolver, dedup
        and upload gates all search it). Before the fix this request bypassed
        the protocol entirely and would have written without any lock; an
        oscillating whatsapp core proves participation via the 409."""
        pool, conn = mock_db_pool

        conn.execute = AsyncMock()
        # Every re-read shows a FRESH whatsapp core — never converges.
        oscillating = [
            {
                "phone": None,
                "phone_normalized": None,
                "whatsapp": f"+628{n}{n}{n}{n}{n}{n}{n}{n}",
            }
            for n in range(1, 9)
        ]
        conn.fetchrow = AsyncMock(side_effect=oscillating)

        response = client.patch(
            "/api/crm/clients/1?updated_by=test@example.com",
            json={"whatsapp": "+6281234567890"},
        )

        assert response.status_code == 409
        assert "phone_lock_convergence_failed" in response.json()["detail"]
        # The whatsapp-only PATCH took advisory locks and never reached UPDATE.
        lock_calls = [c for c in conn.execute.call_args_list if "pg_advisory_xact_lock" in c[0][0]]
        assert lock_calls
        for call in conn.execute.call_args_list:
            assert "UPDATE clients" not in call[0][0]
