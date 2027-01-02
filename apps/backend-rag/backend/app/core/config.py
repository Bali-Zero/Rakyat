"""
NUZANTARA PRIME - Centralized Configuration
All environment variables centralized using pydantic-settings
"""

import logging
import os
from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings from environment variables - Prime Standard"""

    # ========================================
    # PROJECT CONFIGURATION
    # ========================================
    PROJECT_NAME: str = "Nuzantara Prime"
    COMPANY_NAME: str = "Bali Zero"
    COMPANY_LOCATION: str = "Jalan Semer, Kerobokan, Bali"
    COMPANY_SERVICE_DOMAIN: str = "Visas, Business Setup, Tax, Legal matters in Indonesia"
    SUPPORT_EMAIL: str = "info@balizero.com"
    # Zantara/Bali Zero WhatsApp Business number (the bot's inbound identity), supplied
    # through the SUPPORT_WHATSAPP env var (Fly secret). Empty = not configured: the
    # display-number check in whatsapp_chat then never matches (fail closed).
    SUPPORT_WHATSAPP: str = ""
    # The number a CLIENT is invited to write to — NOT the same thing as
    # SUPPORT_WHATSAPP above, and the two must be free to differ.
    # SUPPORT_WHATSAPP is the bot's INBOUND identity: the line Meta delivers
    # webhooks for, which no human answers. This is the human support line, where a human
    # does. On 2026-08-31 a fix for a real defect (two halves of the price
    # list naming different numbers) resolved the tie toward SUPPORT_WHATSAPP
    # and shipped the bot's inbound number to clients; the owner reversed it
    # on 2026-09-01. AMENDED 2026-09-01: this comment used to end "It is NOT yet
    # used everywhere it should be: eleven other client-facing surfaces still
    # emit SUPPORT_WHATSAPP". That is no longer true, and leaving it would be
    # worse than saying nothing — the next maintainer reads an authoritative
    # comment and puts the bot's number back. Every client-facing emission in
    # backend/ now reads THIS field; SUPPORT_WHATSAPP is read by exactly one
    # module, whatsapp_chat.py, where it is inbound routing rather than an
    # invitation. Both halves are enforced:
    # test_no_backend_module_hands_a_client_the_bots_inbound_number (nobody
    # writes the digits) and
    # test_only_the_meta_webhook_router_reads_the_bots_inbound_number (nobody
    # reads the setting). Kept in sync with the price-list generator's
    # _CANONICAL_WHATSAPP_DIGITS (scripts/pricelist_2026/schema.py) by
    # test_client_contact_whatsapp_matches_the_price_list_generator.
    CLIENT_CONTACT_WHATSAPP: str = "+62 821 3454 721"
    API_V1_STR: str = "/api/v1"
    environment: str = "development"  # Set via ENVIRONMENT env var (production/development)

    # ========================================
    # EMBEDDINGS CONFIGURATION
    # ========================================
    embedding_provider: str = "openai"  # OpenAI for production (1536-dim)
    openai_api_key: str | None = Field(
        default=None,
        description="OpenAI API key - REQUIRED for embeddings. Set via OPENAI_API_KEY env var",
    )
    google_credentials_json: str | None = Field(
        default=None,
        description="Google Service Account JSON credentials. Set via GOOGLE_CREDENTIALS_JSON, GOOGLE_SERVICE_ACCOUNT_JSON, GOOGLE_SERVICE_ACCOUNT, or GEMINI_SA_TOKEN env var",
    )
    gemini_sa_token: str | None = None  # Alias for GEMINI_SA_TOKEN env var

    @field_validator("google_credentials_json", mode="before")
    @classmethod
    def resolve_google_credentials(cls, v: Any) -> Any:
        """Resolve Google credentials from multiple env vars."""
        import os

        if v:
            return v
        # Check alternative env var names (in priority order)
        google_sa_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
        if google_sa_json:
            return google_sa_json
        google_sa = os.environ.get("GOOGLE_SERVICE_ACCOUNT")
        if google_sa:
            return google_sa
        gemini_token = os.environ.get("GEMINI_SA_TOKEN")
        if gemini_token:
            return gemini_token
        return None

    # Team Drive router (/api/drive/status): root folder probed when the generic listing
    # fails (TEAM_DRIVE_ROOT_FOLDER_ID, unset = probe skipped, root_folder_id null) and
    # the quota label shown in the status body (TEAM_DRIVE_QUOTA_LABEL, names no mailbox).
    team_drive_root_folder_id: str | None = None
    team_drive_quota_label: str = "Workspace quota"
    stability_api_key: str | None = None  # Set via STABILITY_API_KEY env var (for Stability AI)
    brave_api_key: str | None = None  # Set via BRAVE_API_KEY env var (for Brave Web Search)
    tavily_api_key: str | None = (
        None  # Set via TAVILY_API_KEY env var (for Tavily AI Search - preferred)
    )
    embedding_model: str = "text-embedding-3-small"
    voyage_api_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    voyage_public_index_sha256: str | None = None
    voyage_shadow_observe: bool = False
    voyage_public_manifest: str | None = None
    voyage_public_manifest_sha256: str | None = None
    legal_lex_v1_mode: str = "off"  # off | founder | on (env LEGAL_LEX_V1_MODE)
    legal_lex_v1_supersedes: str | None = None  # path of the pinned supersedes JSON
    legal_lex_v1_supersedes_sha256: str | None = None
    legal_lex_v1_federated: str = "merge"  # merge | share (env LEGAL_LEX_V1_FEDERATED)
    legal_lex_v1_rerank: str = "off"  # off | merge | own | on (env LEGAL_LEX_V1_RERANK)
    # `own`: base URL and bearer token of our reranker (env LEGAL_LEX_V1_RERANK_URL and _TOKEN)
    legal_lex_v1_rerank_url: str | None = None
    legal_lex_v1_rerank_token: SecretStr | None = Field(default=None, exclude=True, repr=False)
    # 0..3 more lex hits after the legal positions of a `share` answer (env LEGAL_LEX_V1_SHARE_EXTRA)
    legal_lex_v1_share_extra: str = "0"
    embedding_dimensions: int = 1536  # Matches migrated collections

    @field_validator("openai_api_key", mode="before")
    @classmethod
    def validate_openai_api_key(cls, v: Any) -> Any:
        """Validate OpenAI API key - warn if missing in production"""
        env = os.getenv("ENVIRONMENT", "development")
        is_production = env.lower() == "production"

        if not v:
            if is_production:
                import warnings

                warnings.warn(
                    "OPENAI_API_KEY not set in production. Embeddings will fail.",
                    UserWarning,
                    stacklevel=2,
                )
            else:
                logger = logging.getLogger(__name__)
                logger.warning(
                    "⚠️ OPENAI_API_KEY not set - embeddings may fail. "
                    "Set OPENAI_API_KEY env var for production.",
                )
        elif v and not v.startswith("sk-"):
            logger = logging.getLogger(__name__)
            logger.warning("⚠️ OPENAI_API_KEY format may be invalid (should start with 'sk-')")

        return v

    @field_validator("embedding_dimensions", mode="before")
    @classmethod
    def set_dimensions_from_provider(cls, _v: Any, info: Any) -> Any:
        """Automatically set embedding dimensions based on provider"""
        provider = info.data.get("embedding_provider", "openai")
        if provider == "openai":
            return 1536  # OpenAI text-embedding-3-small
        return 384  # sentence-transformers fallback

    # ========================================
    # ZANTARA AI CONFIGURATION (PRIMARY)
    # ========================================
    zantara_ai_model: str = "claude-sonnet-5-6"  # Set via ZANTARA_AI_MODEL
    zantara_ai_cost_input: float = 0.00
    zantara_ai_cost_output: float = 0.00
    fast_answer_enabled: bool = Field(
        default=False,
        description="Enable the single-search Claude answer path",
    )
    fast_answer_model: str = Field(
        default="claude-sonnet-5-6",
        description="Claude model used by the fast answer path",
    )

    # Autonomous outbound WhatsApp to real clients (client_value_predictor
    # nurturing). Case OS R3: a machine talking to a client with no human in
    # the loop. Kept fail-closed so that provisioning the transport secrets
    # does NOT by itself arm the outbound — flipping this flag does, and that
    # is Zero's decision. Flip via CLIENT_NURTURING_OUTBOUND_ENABLED=true.
    client_nurturing_outbound_enabled: bool = False

    # Service cards feed the practice checklist (spec BLOCK-1-VISA). Empty = off: every
    # new practice is seeded from practice_types.required_documents as before.
    # Comma-separated practice type codes, or "*" for every active card.
    # Set via SERVICE_CARDS_SEEDING_CODES.
    service_cards_seeding_codes: str = ""

    # Reviewers of the service cards: each gets one email when a consultant asks a client for a
    # document outside the card (spec BLOCK-1-VISA, V2). Comma-separated `address` or
    # `address:lang`, lang `en` or `id` (default `id`). Empty = nobody is told; the request
    # still succeeds. A listed address may also decide the requests (list, add to the card,
    # keep for one case, reopen) when its login is a person on the team; with the setting empty
    # only CRM admins decide. Set via SERVICE_CARD_REVIEWER_EMAILS; never write an address in code.
    service_card_reviewer_emails: str = ""

    deepseek_api_key: str | None = Field(default=None, description="DeepSeek API Key")
    ollama_url: str = Field(
        default="http://localhost:11434",
        description="Ollama API URL - Set via OLLAMA_URL env var (default: localhost for local Ollama)",
    )
    ollama_model: str = Field(
        default="deepseek-r1",
        description="Ollama model name - Set via OLLAMA_MODEL env var (default: deepseek-r1)",
    )

    # ========================================
    # QDRANT VECTOR DATABASE
    # ========================================
    qdrant_url: str = Field(
        default="http://localhost:6333",
        description="Qdrant URL - Set via QDRANT_URL env var (default: localhost for development)",
    )

    @field_validator("qdrant_url")
    @classmethod
    def validate_qdrant_url(cls, v: Any) -> Any:
        """Validate Qdrant URL format - fail in production if invalid"""
        env = os.getenv("ENVIRONMENT", "development")
        is_production = env.lower() == "production"

        if not v:
            if is_production:
                raise ValueError(
                    "QDRANT_URL must be set in production. "
                    "Set QDRANT_URL env var to your Qdrant instance URL.",
                )
            logger = logging.getLogger(__name__)
            logger.warning(
                "⚠️ QDRANT_URL not set - using default localhost. "
                "Set QDRANT_URL env var for production.",
            )
            return "http://localhost:6333"

        if not v.startswith(("http://", "https://")):
            raise ValueError("QDRANT_URL must be a valid HTTP(S) URL")

        return v

    qdrant_api_key: str | None = None  # Set via QDRANT_API_KEY env var
    qdrant_collection_name: str = "knowledge_base"

    # ========================================
    # CHUNKING CONFIGURATION
    # ========================================
    chunk_size: int = 500
    chunk_overlap: int = 50
    max_chunks_per_book: int = 1000

    # ========================================
    # API CONFIGURATION
    # ========================================
    api_host: str = "::"
    api_port: int = 8080  # Use PORT env var (default 8080 for Fly.io)
    api_reload: bool = True

    # ========================================
    # TIMEOUT CONFIGURATION (Centralized)
    # ========================================
    timeout_default: float = 30.0  # Default timeout for API calls
    timeout_ai_response: float = 60.0  # AI response timeout
    timeout_rag_query: float = 10.0  # RAG query timeout
    timeout_tool_execution: float = 30.0  # Tool execution timeout
    timeout_streaming: float = 120.0  # Streaming timeout
    timeout_internal_api: float = 5.0  # Internal API calls timeout
    latency_alert_threshold_ms: float = (
        8000.0  # Alert if request takes longer than 8s (RAG target: <3s)
    )
    memory_alert_threshold_percent: float = 80.0  # Alert if memory usage exceeds 80% of available
    cpu_alert_threshold_percent: float = 90.0  # Alert if CPU exceeds 90% sustained

    # ========================================
    # VOICE CONCIERGE LOCAL AUDIO CONFIGURATION
    # ========================================
    voice_concierge_local_audio_enabled: bool = Field(
        default=False,
        description="Enable local-only voice concierge audio stack. Set via VOICE_CONCIERGE_LOCAL_AUDIO_ENABLED.",
    )
    voice_concierge_local_audio: bool = Field(
        default=False,
        description="Alias flag for local-only voice concierge audio. Set via VOICE_CONCIERGE_LOCAL_AUDIO.",
    )
    voice_concierge_whisper_binary: str | None = Field(
        default=None,
        description="Path to local whisper.cpp binary. Set via VOICE_CONCIERGE_WHISPER_BINARY.",
    )
    voice_concierge_whisper_model: str | None = Field(
        default=None,
        description="Path to local whisper.cpp model. Set via VOICE_CONCIERGE_WHISPER_MODEL.",
    )
    voice_concierge_whisper_timeout_seconds: float = Field(
        default=30.0,
        description="Local whisper.cpp transcription timeout in seconds.",
    )
    voice_concierge_audio_max_bytes: int = Field(
        default=10 * 1024 * 1024,
        description="Maximum local voice concierge upload size in bytes.",
    )
    voice_concierge_tts_max_chars: int = Field(
        default=1200,
        description="Maximum local voice concierge TTS input length in characters.",
    )
    voice_concierge_tts_audio_max_bytes: int = Field(
        default=10 * 1024 * 1024,
        description="Maximum local voice concierge TTS output size in bytes.",
    )
    voice_concierge_tts_profile: str = Field(
        default="high_quality_offline",
        description="Active voice concierge TTS profile: high_quality_offline or browser_realtime.",
    )
    voice_concierge_realtime_tts_provider: str = Field(
        default="browser-web-speech-local",
        description="Realtime voice concierge TTS provider. Browser profile requires a client-side localService voice.",
    )
    voice_concierge_chatterbox_module: str = Field(
        default="chatterbox",
        description="Python module marker for Chatterbox runtime availability.",
    )
    voice_concierge_chatterbox_model_path: str | None = Field(
        default=None,
        description="Optional local Chatterbox checkpoint directory. If unset, a local HuggingFace cache snapshot is discovered without downloading.",
    )
    voice_concierge_chatterbox_t3_model: str = Field(
        default="v3",
        description="Local Chatterbox multilingual T3 model selector.",
    )
    voice_concierge_chatterbox_language: str = Field(
        default="en",
        description="Default local Chatterbox language id for voice concierge TTS.",
    )
    voice_concierge_chatterbox_timeout_seconds: float = Field(
        default=60.0,
        description="Local Chatterbox synthesis timeout in seconds.",
    )
    voice_concierge_silero_module: str = Field(
        default="silero_vad",
        description="Python module marker for Silero VAD runtime availability.",
    )
    voice_concierge_silero_sampling_rate: int = Field(
        default=16000,
        description="Silero VAD audio sampling rate. Supported values: 8000 or 16000.",
    )
    voice_concierge_silero_threshold: float = Field(
        default=0.5,
        description="Silero VAD speech probability threshold.",
    )
    voice_concierge_silero_timeout_seconds: float = Field(
        default=15.0,
        description="Local Silero VAD timeout in seconds.",
    )
    voice_concierge_livekit_worker_health_url: str | None = Field(
        default=None,
        description="HTTP health URL for the local LiveKit voice worker. Required for deep production readiness.",
    )
    voice_concierge_livekit_worker_timeout_seconds: float = Field(
        default=3.0,
        description="Timeout in seconds for LiveKit worker health checks.",
    )

    # ========================================
    # RERANKER CONFIGURATION
    # ========================================
    reranker_backend: str = Field(
        default="cross-encoder",
        description="Reranker backend: 'cross-encoder' (local, free) (the external ZeroEntropy backend was removed). "
        "Set via RERANKER_BACKEND env var. Default: cross-encoder (MiniLM-L-6-v2, ~75MB).",
    )
    enable_reranker: bool = False  # DISABLED: Saves ~5GB Docker image size
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    reranker_top_k: int = 5
    reranker_latency_target_ms: float = 50.0
    reranker_cache_enabled: bool = True
    reranker_cache_size: int = 1000
    reranker_batch_enabled: bool = True
    reranker_audit_enabled: bool = True
    reranker_rate_limit_per_minute: int = 100
    reranker_rate_limit_per_hour: int = 1000
    reranker_overfetch_count: int = 20
    reranker_return_count: int = 5

    # ========================================
    # SEARCH CONFIGURATION
    # ========================================
    search_enable_filters: bool = Field(
        default=False,
        description="Enable tier/exclude_repealed filters in SearchService.search() by default. "
        "Set via SEARCH_ENABLE_FILTERS env var. When False (default), filters are disabled "
        "for backward compatibility with chat path. Individual calls can override via apply_filters parameter.",
    )

    # ========================================
    # BM25 HYBRID SEARCH CONFIGURATION
    # ========================================
    enable_hybrid_search: bool = Field(
        default=False,
        description="Enable hybrid search (BM25+dense+RRF+reranking) in the agentic VectorSearchTool pipeline. "
        "Set via ENABLE_HYBRID_SEARCH env var. When False, uses dense-only search with legacy reranker.",
    )
    enable_query_expansion: bool = Field(
        default=False,
        description="Enable LLM-based multi-query expansion for complex queries (>5 words). "
        "Uses Gemini Flash to generate 2-3 alternative queries, then RRF-fuses results. "
        "Set via ENABLE_QUERY_EXPANSION env var. Adds ~200ms latency but improves recall.",
    )
    enable_bm25: bool = Field(
        default=True,
        description="Enable BM25 sparse vectors for hybrid search. Set via ENABLE_BM25 env var.",
    )
    bm25_vocab_size: int = Field(
        default=30000,
        description="Hash space size for BM25 token IDs. Set via BM25_VOCAB_SIZE env var.",
    )
    bm25_k1: float = Field(
        default=1.5,
        description="BM25 term frequency saturation parameter. Set via BM25_K1 env var.",
    )
    bm25_b: float = Field(
        default=0.75,
        description="BM25 document length normalization parameter. Set via BM25_B env var.",
    )
    hybrid_dense_weight: float = Field(
        default=0.7,
        description="Weight for dense vectors in hybrid search (0-1). Set via HYBRID_DENSE_WEIGHT env var.",
    )
    hybrid_sparse_weight: float = Field(
        default=0.3,
        description="Weight for sparse vectors in hybrid search (0-1). Set via HYBRID_SPARSE_WEIGHT env var.",
    )

    # ========================================
    # QUERY EXPANSION CONFIGURATION
    # ========================================
    query_expansion_enabled: bool = Field(
        default=True,
        description="Enable multilingual query expansion for better RAG matching. Set via QUERY_EXPANSION_ENABLED env var.",
    )

    # ========================================
    # LOGGING CONFIGURATION
    # ========================================
    log_level: str = "INFO"
    debug_mode: bool = Field(
        default=False,
        description="Enable debug mode (set via DEBUG_MODE env var). Disables in production.",
    )

    @field_validator("debug_mode", mode="before")
    @classmethod
    def validate_debug_mode(cls, v: Any) -> Any:
        """Validate debug mode - disable in production"""
        env = os.getenv("ENVIRONMENT", "development")
        is_production = env.lower() == "production"

        if is_production and v:
            logger = logging.getLogger(__name__)
            logger.warning("⚠️ DEBUG_MODE cannot be enabled in production. Forcing to False.")
            return False

        return bool(v) if v is not None else False

    log_file: str = "./data/zantara_rag.log"

    # ========================================
    # OPENTELEMETRY / JAEGER TRACING
    # ========================================
    otel_enabled: bool = Field(
        default=False,
        description="Enable OpenTelemetry tracing. Set via OTEL_ENABLED env var.",
    )
    otel_exporter_endpoint: str = Field(
        default="http://localhost:4317",
        description=(
            "OTLP exporter endpoint for Jaeger. Set via OTEL_EXPORTER_ENDPOINT env var. "
            "Use http://localhost:4317 for local dev, http://jaeger:4317 for Docker."
        ),
    )
    otel_service_name: str = Field(
        default="nuzantara-backend",
        description="Service name for tracing. Set via OTEL_SERVICE_NAME env var.",
    )
    otel_exporter_headers: str | None = Field(
        default=None,
        description=(
            "OTLP exporter headers for authentication. Set via OTEL_EXPORTER_HEADERS env var. "
            "Format: 'Authorization=Basic <token>' for Grafana Cloud."
        ),
    )

    # ========================================
    # DATA DIRECTORIES
    # ========================================
    raw_books_dir: str = "./data/raw_books"
    processed_dir: str = "./data/processed"
    batch_size: int = 10

    # ========================================
    # TIER OVERRIDES (Optional)
    # ========================================
    tier_overrides: str | None = None

    # ========================================
    # DATABASE CONFIGURATION
    # ========================================
    database_url: str | None = None  # Set via DATABASE_URL env var

    # The DSN the MIGRATION RUNNER connects with, when it differs from the
    # runtime's. RULED 2026-09-11 (Zero, GARUDA VOA step 5, option D of
    # docs/plans/2026-08-24-garuda-voa-live/STEP5-PRIVILEGE-DECISION.md): a
    # dedicated LOGIN role `backend_rag_migrator` that is a member of BOTH
    # `backend_rag_v2` (the runtime role, owner of every table) and
    # `visa_ledger_owner` (owner of the SECURITY DEFINER retention binders).
    # The runner connects as the migrator and immediately `SET ROLE`s to the
    # runtime role, so ordinary DDL still produces objects owned exactly as
    # before; a migration that needs the ledger owner does `RESET ROLE` around
    # that one block. Unset (every environment but Fly, and Fly until the
    # secret is set) means: single DSN, exactly the pre-2026-09-11 behaviour.
    # Never the runtime's DSN: `backend.db.migration_base.assume_runtime_role`
    # refuses a superuser here on purpose.
    migration_database_url: str | None = None  # Set via MIGRATION_DATABASE_URL

    @field_validator("migration_database_url", mode="before")
    @classmethod
    def validate_migration_database_url(cls, v: Any) -> Any:
        """Same scheme normalisation as `database_url`; never warns (optional)."""
        if v and v.startswith("postgres://"):
            v = v.replace("postgres://", "postgresql://", 1)
        return v or None

    @field_validator("database_url", mode="before")
    @classmethod
    def validate_database_url(cls, v: Any) -> Any:
        """Validate database URL - warn if missing in production"""
        env = os.getenv("ENVIRONMENT", "development")
        is_production = env.lower() == "production"

        if not v and is_production:
            # In production, database is usually required but some services might work without it
            # So we warn but don't fail
            import warnings

            warnings.warn(
                "DATABASE_URL not set in production. Some features may be unavailable.",
                UserWarning,
                stacklevel=2,
            )

        # Fix for SQLAlchemy: replace postgres:// with postgresql://
        # Fly.io/Heroku often use postgres:// which is deprecated/unsupported in SQLAlchemy 1.4+
        if v and v.startswith("postgres://"):
            v = v.replace("postgres://", "postgresql://", 1)

        return v

    # ========================================
    # REDIS CONFIGURATION
    # ========================================
    redis_url: str | None = None  # Set via REDIS_URL env var

    # ========================================
    # AUTHENTICATION CONFIGURATION
    # ========================================
    jwt_secret_key: str | None = Field(
        default=None,
        description=(
            "JWT secret key - REQUIRED: Set via JWT_SECRET_KEY env var. "
            "SECURITY: Default dev key only allowed in development mode. "
            "Production will fail if not explicitly set."
        ),
    )
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_hours: int = 1  # S03: reduced from 24h to 1h
    # Emergency availability lever. Production keeps this enabled; disabling it
    # explicitly trades session revocation for authentication availability.
    enable_token_revocation: bool = True

    @field_validator("jwt_secret_key", mode="before")
    @classmethod
    def validate_jwt_secret(cls, v: Any) -> Any:
        """
        Validate JWT secret key.

        S03: Removed hardcoded dev default. All environments must set
        JWT_SECRET_KEY explicitly. Tests use conftest.py env setup.
        """
        if not v:
            env = os.getenv("ENVIRONMENT", "development")
            if env.lower() in ("test", "testing"):
                raise ValueError(
                    "JWT_SECRET_KEY not set. Ensure conftest.py sets it before import."
                )
            raise ValueError(
                "JWT_SECRET_KEY must be set. "
                "Export JWT_SECRET_KEY with a secure random string (min 32 chars)."
            )

        if len(v) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters")

        return v

    # ========================================
    # API KEY AUTHENTICATION CONFIGURATION
    # ========================================
    api_keys: str | None = Field(
        default=None,
        description=(
            "API keys - REQUIRED: Set via API_KEYS env var (comma-separated). "
            "SECURITY: Default dev key only allowed in development mode. "
            "Production will fail if not explicitly set."
        ),
    )
    intel_scraper_api_key: str = Field(
        default="",
        description="API key for internal scraper poller. Set via INTEL_SCRAPER_API_KEY env var.",
    )
    api_key_roles: str | None = Field(
        default=None,
        description=(
            "Explicit per-key role map, `key:role,key:role` (role in {admin,user}). "
            "Resolves an API key's role by IDENTITY, not by the spelling of the key. "
            "A key not listed here (and not a legacy-admin) defaults to `user` — "
            "adding a key never grants admin by accident. Set via API_KEY_ROLES."
        ),
    )

    @field_validator("api_keys", mode="before")
    @classmethod
    def validate_api_keys(cls, v: Any) -> Any:
        """
        Validate API keys.

        S03: Removed hardcoded dev default. All environments must set
        API_KEYS explicitly. Tests use conftest.py env setup.
        """
        if not v:
            env = os.getenv("ENVIRONMENT", "development")
            if env.lower() in ("test", "testing"):
                raise ValueError("API_KEYS not set. Ensure conftest.py sets it before import.")
            raise ValueError(
                "API_KEYS must be set. Export API_KEYS as a comma-separated list of secure keys."
            )

        return v

    api_auth_enabled: bool = True
    api_auth_bypass_db: bool = False  # Must be False to enable JWT auth

    # ========================================
    # COOKIE AUTHENTICATION CONFIGURATION
    # ========================================
    cookie_domain: str | None = Field(
        default=None,
        description=(
            "Cookie domain for cross-subdomain auth (e.g., '.balizero.com'). "
            "Set via COOKIE_DOMAIN env var. None for localhost."
        ),
    )
    cookie_secure: bool = Field(
        default=True,
        description="Use Secure flag for cookies (HTTPS only). Set via COOKIE_SECURE env var.",
    )
    csrf_enabled: bool = Field(
        default=True,
        description="Enable CSRF protection for state-changing requests. Set via CSRF_ENABLED env var.",
    )

    # ========================================
    # LEGACY REMOVED: TypeScript Backend Integration
    # All handlers migrated to Python services (GmailService, CalendarService, etc.)
    # ========================================

    # ========================================
    # CORS CONFIGURATION
    # ========================================
    zantara_allowed_origins: str | None = (
        None  # Comma-separated list, set via ZANTARA_ALLOWED_ORIGINS
    )

    # ========================================
    # GITHUB PUBLISHING CONFIGURATION
    # ========================================
    github_token: str | None = Field(
        default=None,
        description="GitHub Personal Access Token for publishing articles. Set via GITHUB_TOKEN env var.",
    )
    github_owner: str = Field(
        default="Bali-Zero",
        description="GitHub repository owner. Set via GITHUB_OWNER env var.",
    )
    github_repo: str = Field(
        default="Rakyat",
        description="GitHub repository name. Set via GITHUB_REPO env var.",
    )

    # ========================================
    # FEATURE FLAGS
    # ========================================
    enable_skill_detection: bool = False  # Set via ENABLE_SKILL_DETECTION env var
    enable_collective_memory: bool = False  # Set via ENABLE_COLLECTIVE_MEMORY env var
    enable_advanced_analytics: bool = False  # Set via ENABLE_ADVANCED_ANALYTICS env var
    enable_tool_execution: bool = False  # Set via ENABLE_TOOL_EXECUTION env var
    # GARUDA VOA owner-only archive and internal-support switch. The historical
    # API remains authenticated for owner audit access; the public funnel and
    # public result pages are retired.
    garuda_flow_enabled: bool = Field(
        default=True,
        description=(
            "Enable owner-only GARUDA VOA archive endpoints and internal support. "
            "Default True; set via GARUDA_FLOW_ENABLED env var."
        ),
    )

    # ========================================
    # NOTIFICATION SERVICES
    # ========================================
    sendgrid_api_key: str | None = None  # Set via SENDGRID_API_KEY env var
    # Owner page "agent margin": the marker an agent's clients carry in the weekly cash-out
    # (e.g. "(XYZ)") and the name to show. Plain config, not secrets; both unset = page off.
    owner_agent_cashout_marker: str | None = None  # Set via OWNER_AGENT_CASHOUT_MARKER env var
    owner_agent_label: str | None = None  # Set via OWNER_AGENT_LABEL env var
    # The agent's team for the accounting "agent channel": comma or space separated emails.
    owner_agent_team_emails: str | None = None  # Set via OWNER_AGENT_TEAM_EMAILS env var
    smtp_host: str | None = None  # Set via SMTP_HOST env var
    smtp_port: int = Field(default=587, description="SMTP port (default: 587)")
    smtp_user: str | None = None  # Set via SMTP_USER env var
    smtp_password: str | None = None  # Set via SMTP_PASSWORD env var
    smtp_use_tls: bool = Field(default=True, description="Use TLS for SMTP (default: True)")
    smtp_from: str | None = None  # Set via SMTP_FROM env var (sender email address)
    twilio_account_sid: str | None = None  # Set via TWILIO_ACCOUNT_SID env var
    twilio_auth_token: str | None = None  # Set via TWILIO_AUTH_TOKEN env var
    twilio_whatsapp_number: str | None = None  # Set via TWILIO_WHATSAPP_NUMBER env var
    twilio_phone_number: str | None = None  # Set via TWILIO_PHONE_NUMBER env var (for SMS)
    slack_webhook_url: str | None = None  # Set via SLACK_WEBHOOK_URL env var
    discord_webhook_url: str | None = None  # Set via DISCORD_WEBHOOK_URL env var

    # ========================================
    # META WHATSAPP CONFIGURATION
    # ========================================
    whatsapp_verify_token: str = Field(
        default="dev_whatsapp_token_for_testing",
        description=(
            "WhatsApp webhook verify token - Set via WHATSAPP_VERIFY_TOKEN env var "
            "(default: dev token for testing only)"
        ),
    )

    @field_validator("whatsapp_verify_token", mode="before")
    @classmethod
    def validate_whatsapp_token(cls, v: Any) -> Any:
        """Validate WhatsApp token - warn in production if using default"""
        env = os.getenv("ENVIRONMENT", "development")
        is_production = env.lower() == "production"

        if not v:
            if is_production:
                raise ValueError(
                    "WHATSAPP_VERIFY_TOKEN must be set in production. "
                    "Provide a secure random token.",
                )
            return "dev_whatsapp_token_for_testing"

        if is_production and v == "dev_whatsapp_token_for_testing":
            raise ValueError(
                "Cannot use default WhatsApp verify token in production. "
                "Set WHATSAPP_VERIFY_TOKEN to a secure random string.",
            )

        return v

    whatsapp_app_secret: str | None = Field(
        default=None,
        description="WhatsApp App Secret for HMAC-SHA256 webhook signature verification. Set via WHATSAPP_APP_SECRET env var.",
    )
    meta_webhook_require_signature: bool = Field(
        default=True,
        description=(
            "Shared WhatsApp + Instagram knob: when True (the default, since "
            "2026-08-26), webhook signature verification fails CLOSED "
            "(rejects the request) if no app secret is configured for that "
            "surface, instead of skipping verification. Safe as the default "
            "because both surfaces resolve an app secret today — WhatsApp "
            "from WHATSAPP_APP_SECRET, Instagram via "
            "Settings.effective_instagram_app_secret's fallback to the same "
            "value (same underlying Meta app). Set to False only to "
            "deliberately restore fail-open dev behavior. Set via "
            "META_WEBHOOK_REQUIRE_SIGNATURE env var."
        ),
    )
    whatsapp_api_token: str | None = Field(
        default=None,
        description="WhatsApp Cloud API access token from Meta Business. Set via WHATSAPP_API_TOKEN env var.",
    )
    whatsapp_phone_number_id: str | None = Field(
        default=None,
        description="WhatsApp Business Phone Number ID from Meta. Set via WHATSAPP_PHONE_NUMBER_ID env var.",
    )
    whatsapp_business_account_id: str | None = Field(
        default=None,
        description="WhatsApp Business Account ID from Meta. Set via WHATSAPP_BUSINESS_ACCOUNT_ID env var.",
    )
    wa_inbox_api_key: str | None = Field(
        default=None,
        description=(
            "Dedicated least-privilege API key for the WA Meta Inbox local console "
            "(/api/wa-inbox/*). Set via WA_INBOX_API_KEY env var. The router enforces "
            "that the X-API-Key header EQUALS this exact value (route-level scoping), "
            "so a generic admin key cannot read/write the Meta inbox. The key SHOULD "
            "still contain the substring 'secret' so the HybridAuthMiddleware grants it "
            "POST capability before the route-level dependency runs."
        ),
    )
    workspace_marketing_api_key: str | None = Field(
        default=None,
        repr=False,
        description=(
            "Dedicated least-privilege key for GET-only ChatGPT Business marketing "
            "projections under /api/workspace-marketing/news/*. Set via "
            "WORKSPACE_MARKETING_API_KEY. It is not part of API_KEYS and is accepted "
            "only by the route-level marketing dependency."
        ),
    )
    whatsapp_personal_contacts: str | None = Field(
        default=None,
        description=(
            "Comma-separated list of personal contact phone numbers (no + prefix). "
            "Messages from these numbers will always escalate to human. "
            "Set via WHATSAPP_PERSONAL_CONTACTS env var. "
            "Example: '6280000000001,6280000000002'"
        ),
    )
    whatsapp_allowed_numbers: str | None = Field(
        default=None,
        description=(
            "Comma-separated whitelist of phone numbers allowed to interact with WhatsApp bot (no + prefix). "
            "If set, messages from numbers NOT in this list are silently ignored (no response sent). "
            "Set via WHATSAPP_ALLOWED_NUMBERS env var. "
            "Example: '6282230102328' — leave empty to allow everyone."
        ),
    )
    whatsapp_team_allowlist: str = Field(
        default="",
        description=(
            "Comma-separated list of Bali Zero team/staff phone numbers allowed as "
            "outbound /api/whatsapp/send recipients WITHOUT a CRM client record. "
            "Entries are normalized to digits-only before comparison, so "
            "'+62 800-0000-0001', '6280000000001' and '+6280000000001' all match. "
            "Set via WHATSAPP_TEAM_ALLOWLIST env var. Leave empty to require CRM "
            "validation for every recipient (default)."
        ),
    )
    whatsapp_openclaw_model: str = Field(
        default="openai/gpt-5.5",
        description=(
            "OpenClaw model override for WhatsApp replies. Set via WHATSAPP_OPENCLAW_MODEL env var."
        ),
    )
    whatsapp_openclaw_thinking: str = Field(
        default="high",
        description=(
            "OpenClaw CLI thinking level for WhatsApp replies. "
            "Set via WHATSAPP_OPENCLAW_THINKING env var."
        ),
    )
    whatsapp_openclaw_persona: str = Field(
        default="zantara_whatsapp_v1",
        description=(
            "Persona contract sent to the OpenClaw WhatsApp bridge. "
            "Set via WHATSAPP_OPENCLAW_PERSONA env var."
        ),
    )
    whatsapp_openclaw_autonomy_mode: str = Field(
        default="supervised_autonomous",
        description=(
            "Autonomy mode sent to the OpenClaw WhatsApp bridge. "
            "Set via WHATSAPP_OPENCLAW_AUTONOMY_MODE env var."
        ),
    )
    openclaw_webhook_secret: str | None = Field(
        default=None,
        description=(
            "Shared secret for OpenClaw webhook/bridge traffic. "
            "Set via OPENCLAW_WEBHOOK_SECRET env var."
        ),
    )

    # ========================================
    # TELEGRAM BOT CONFIGURATION
    # ========================================
    telegram_bot_token: str | None = Field(
        default=None,
        description="Telegram bot token for sending notifications. Set via TELEGRAM_BOT_TOKEN env var.",
    )
    telegram_owner_chat_id: str | None = Field(
        default=None,
        description="Owner Telegram chat ID for operational alerts. Set via TELEGRAM_OWNER_CHAT_ID env var; unset = alerts are skipped.",
    )
    admin_telegram_chat_id: str | None = Field(
        default=None,
        description="Admin Telegram chat ID for WhatsApp escalation notifications. Set via ADMIN_TELEGRAM_CHAT_ID env var.",
    )

    # ========================================
    # META INSTAGRAM CONFIGURATION
    # ========================================
    instagram_verify_token: str = Field(
        default="dev_instagram_token_for_testing",
        description=(
            "Instagram webhook verify token - Set via INSTAGRAM_VERIFY_TOKEN env var "
            "(default: dev token for testing only)"
        ),
    )

    @field_validator("instagram_verify_token", mode="before")
    @classmethod
    def validate_instagram_token(cls, v: Any) -> Any:
        """Validate Instagram token - warn in production if using default"""
        env = os.getenv("ENVIRONMENT", "development")
        is_production = env.lower() == "production"

        if not v:
            if is_production:
                raise ValueError(
                    "INSTAGRAM_VERIFY_TOKEN must be set in production. "
                    "Provide a secure random token.",
                )
            return "dev_instagram_token_for_testing"

        if is_production and v == "dev_instagram_token_for_testing":
            raise ValueError(
                "Cannot use default Instagram verify token in production. "
                "Set INSTAGRAM_VERIFY_TOKEN to a secure random string.",
            )

        return v

    instagram_app_secret: str | None = Field(
        default=None,
        description="Instagram App Secret for HMAC-SHA256 webhook signature verification (Meta Graph API). Set via INSTAGRAM_APP_SECRET env var.",
    )
    instagram_access_token: str | None = None  # Set via INSTAGRAM_ACCESS_TOKEN env var
    instagram_account_id: str | None = None  # Set via INSTAGRAM_ACCOUNT_ID env var

    @property
    def effective_instagram_app_secret(self) -> str | None:
        """Instagram App Secret, falling back to the WhatsApp one.

        WhatsApp and Instagram webhooks share ONE Meta app (Zero's ruling,
        2026-08-26: "si stessa app"), so today the App Secret value IS the
        same for both surfaces. INSTAGRAM_APP_SECRET was never provisioned
        as its own Fly secret; without this fallback Instagram signature
        verification silently fail-opens even when WHATSAPP_APP_SECRET is
        live. The two settings fields stay separate on purpose: if the apps
        are ever split, setting INSTAGRAM_APP_SECRET explicitly overrides
        this fallback with no further code change.
        """
        return self.instagram_app_secret or self.whatsapp_app_secret

    # ========================================
    # X/TWITTER INTEGRATION
    # ========================================
    x_consumer_key: str | None = None  # Set via X_CONSUMER_KEY env var
    x_consumer_secret: str | None = None  # Set via X_CONSUMER_SECRET env var
    x_access_token: str | None = None  # Set via X_ACCESS_TOKEN env var
    x_access_token_secret: str | None = None  # Set via X_ACCESS_TOKEN_SECRET env var
    x_bearer_token: str | None = None  # Set via X_BEARER_TOKEN env var
    x_client_id: str | None = None  # Set via X_CLIENT_ID env var
    x_client_secret: str | None = None  # Set via X_CLIENT_SECRET env var
    x_webhook_secret: str | None = None  # Set via X_WEBHOOK_SECRET env var (CRC token)

    # ========================================
    # ZOHO EMAIL INTEGRATION
    # ========================================
    zoho_client_id: str | None = None  # Set via ZOHO_CLIENT_ID env var
    zoho_client_secret: str | None = None  # Set via ZOHO_CLIENT_SECRET env var
    # A second Zoho app, with a return address: colleagues connect their own mailbox through it.
    zoho_team_client_id: str | None = None  # Set via ZOHO_TEAM_CLIENT_ID env var
    zoho_team_client_secret: str | None = None  # Set via ZOHO_TEAM_CLIENT_SECRET env var
    zoho_redirect_uri: str = Field(
        default="https://nuzantara-rag.fly.dev/api/integrations/zoho/callback",
        description="Zoho OAuth redirect URI (set via ZOHO_REDIRECT_URI env var)",
    )
    frontend_url: str = Field(
        default="https://kita.balizero.com",
        description="Frontend URL for OAuth redirects (set via FRONTEND_URL env var)",
    )
    zoho_api_domain: str = Field(
        default="https://mail.zoho.com",
        description="Zoho Mail API domain - regional (set via ZOHO_API_DOMAIN env var)",
    )
    zoho_accounts_url: str = Field(
        default="https://accounts.zoho.com",
        description="Zoho Accounts URL for OAuth (set via ZOHO_ACCOUNTS_URL env var)",
    )

    # ========================================
    # ORACLE CONFIGURATION
    # ========================================
    zantara_oracle_url: str = Field(
        default="http://localhost:11434/api/generate",
        description="ZANTARA Oracle API URL (set via ZANTARA_ORACLE_URL env var)",
    )

    # Development origins (for local testing)
    dev_origins: str = Field(
        default=(
            "http://localhost:4173,http://127.0.0.1:4173,"
            "http://localhost:3000,http://127.0.0.1:3000"
        ),
        description=(
            "Comma-separated list of development origins for CORS (set via DEV_ORIGINS env var)"
        ),
    )
    oracle_api_key: str | None = None  # Set via ORACLE_API_KEY env var

    # ========================================
    # ADMIN CONFIGURATION
    # ========================================
    admin_api_key: str | None = Field(
        None,
        description="Admin API key for plugin reload and admin endpoints (set via ADMIN_API_KEY env var)",
    )
    autonomous_lab_enabled: bool = Field(
        default=False,
        description=(
            "Enable the internal autonomous lab draft API. Default False; set via "
            "AUTONOMOUS_LAB_ENABLED env var."
        ),
    )
    autonomous_lab_receipt_dir: str = Field(
        default="/tmp/autonomous_lab_receipts",
        description=(
            "Directory for optional autonomous lab receipt persistence. Set via "
            "AUTONOMOUS_LAB_RECEIPT_DIR env var."
        ),
    )
    autonomous_lab_persistence_enabled: bool = Field(
        default=False,
        description=(
            "Allow the internal autonomous lab API to persist receipts. Default False; set via "
            "AUTONOMOUS_LAB_PERSISTENCE_ENABLED env var."
        ),
    )
    autonomous_lab_execute_verification_enabled: bool = Field(
        default=False,
        description=(
            "Allow autonomous lab verification execution for allowlisted commands only. "
            "Default False; set via AUTONOMOUS_LAB_EXECUTE_VERIFICATION_ENABLED env var."
        ),
    )

    admin_emails: str | None = Field(
        default=None,
        description=(
            "Comma-separated allowlist of email addresses that act as admins across "
            "workspace/CRM/HR/portal RBAC checks. Set via ADMIN_EMAILS env var "
            "(e.g. 'zero@balizero.com,asya@balizero.com,antonellosiano@balizero.com'). "
            "HIGH-7 (audit 2026-04-18): replaces 8+ hardcoded sets scattered across routers "
            "that had drifted out of sync. When unset, falls back to the historical set "
            "{zero@, asya@, antonellosiano@balizero.com} — see admin_emails_set property."
        ),
    )

    member_obligations_supervisor_emails: str | None = Field(
        default=None,
        description=(
            "Additional read-only viewers of the team member-obligations overview. "
            "Grants no other CRM access. Unset or blank grants nobody."
        ),
    )

    privacy_requests_email: str = Field(
        default="zero@balizero.com",
        description=(
            "Who receives a person's request about their own data (PP 33/2026) when no active "
            "person of the team follows that client. Set via PRIVACY_REQUESTS_EMAIL env var."
        ),
    )

    developer_emails: str | None = Field(
        default=None,
        description=(
            "Comma-separated allowlist of developer addresses that may read the five "
            "read-only team-activity log endpoints under /api/admin/logs/* with their "
            "ordinary team JWT, through admin_logs.verify_log_read_access. Set via "
            "DEVELOPER_EMAILS env var. It grants NOTHING under /api/debug/* — that router "
            "keeps its admin-only gate because it holds POST /api/debug/postgres/query "
            "(caller-supplied SQL against production), DELETE /api/debug/traces and "
            "POST /api/debug/profile; granting log access through it would have handed a "
            "developer arbitrary SELECT over the client book. Deliberately SEPARATE from "
            "admin_emails for the same reason: reading logs is not administering the CRM "
            "book, and conflating them would force one to be widened to grant the other. "
            "Empty by default — an unset var grants nobody, and revoking is removing the "
            "address from the list."
        ),
    )

    notification_cc_emails: str | None = Field(
        default=None,
        description=(
            "Comma-separated list of email addresses CC'd on automatic notifications "
            "(visa expiry, practice state changes, etc.). Distinct from admin_emails — "
            "these are recipients, not RBAC principals. Set via NOTIFICATION_CC_EMAILS env var."
        ),
    )

    hr_notification_email: str = Field(
        default="asya@balizero.com",
        description=(
            "Primary recipient for HR notifications (bonus approvals, PPh21 reviews). "
            "Set via HR_NOTIFICATION_EMAIL env var. HIGH-7 (audit 2026-04-18): "
            "replaces hardcoded to='asya@balizero.com' in crm_practices.py."
        ),
    )

    admin_notification_email: str = Field(
        default="zero@balizero.com",
        description=(
            "Primary recipient for admin-level ops notifications (stale-practice "
            "digests, compliance alerts, welcome email BCC). Set via "
            "ADMIN_NOTIFICATION_EMAIL env var. HIGH-7 (audit 2026-04-18): "
            "replaces hardcoded 'zero@balizero.com' in CRM notifier services."
        ),
    )

    @field_validator("admin_notification_email", mode="before")
    @classmethod
    def blank_admin_notification_email_keeps_default(cls, v: Any) -> Any:
        """A blank `ADMIN_NOTIFICATION_EMAIL` (e.g. an empty Fly secret) would
        otherwise replace the default with "" and silently mute every consumer:
        the GARUDA alarms, the stale-practice digest and the welcome BCC."""
        if v is None or (isinstance(v, str) and not v.strip()):
            return cls.model_fields["admin_notification_email"].default
        return v.strip() if isinstance(v, str) else v

    # Historical default preserved when ADMIN_EMAILS is unset. The intent is that
    # ADMIN_EMAILS should always be set explicitly in production; this fallback
    # only matters for local dev where the routers still need to start.
    _ADMIN_EMAILS_FALLBACK: frozenset[str] = frozenset(
        {
            "zero@balizero.com",
            "asya@balizero.com",
            "antonellosiano@balizero.com",
        },
    )

    @property
    def admin_emails_set(self) -> frozenset[str]:
        """
        Canonical admin allowlist (lower-case, frozen). Consumers MUST use this
        property (not the raw `admin_emails` string) so that the comma-parsing,
        whitespace-trimming, and case-folding is centralised.
        """
        raw = self.admin_emails
        if not raw:
            return self._ADMIN_EMAILS_FALLBACK
        emails = {e.strip().lower() for e in raw.split(",") if e.strip()}
        if not emails:
            return self._ADMIN_EMAILS_FALLBACK
        return frozenset(emails)

    @property
    def member_obligations_supervisor_emails_set(self) -> frozenset[str]:
        """Explicit read-only overview grant; never inherit an admin fallback."""
        raw = self.member_obligations_supervisor_emails
        if not raw:
            return frozenset()
        return frozenset(e.strip().lower() for e in raw.split(",") if e.strip())

    @property
    def developer_emails_set(self) -> frozenset[str]:
        """Developer observability allowlist (lower-case, frozen).

        NO fallback, unlike :attr:`admin_emails_set`: an unset or blank
        DEVELOPER_EMAILS must grant NOBODY. A fallback here would mean a
        deployment that never configured the var silently hands log access to
        whoever the historical default named — the opposite of a grant that is
        meant to be explicit and revocable.
        """
        raw = self.developer_emails
        if not raw:
            return frozenset()
        return frozenset(e.strip().lower() for e in raw.split(",") if e.strip())

    @property
    def notification_cc_emails_list(self) -> tuple[str, ...]:
        """Parsed NOTIFICATION_CC_EMAILS as a tuple of lower-case addresses."""
        raw = self.notification_cc_emails
        if not raw:
            return ()
        return tuple(e.strip().lower() for e in raw.split(",") if e.strip())

    # ========================================
    # GOOGLE SERVICES CONFIGURATION
    # ========================================
    # google_api_key: str | None = None  # Already defined in EMBEDDINGS CONFIGURATION

    # ========================================
    # GOOGLE DRIVE OAUTH CONFIGURATION
    # ========================================
    google_drive_client_id: str | None = None  # Set via GOOGLE_DRIVE_CLIENT_ID env var
    google_drive_client_secret: str | None = None  # Set via GOOGLE_DRIVE_CLIENT_SECRET env var
    google_drive_redirect_uri: str = (
        "https://nuzantara-rag.fly.dev/api/integrations/google-drive/callback"
    )
    google_drive_root_folder_id: str | None = (
        None  # Set via GOOGLE_DRIVE_ROOT_FOLDER_ID env var (team root folder)
    )
    # Dedicated legal archive. This is intentionally distinct from the generic
    # Drive root because primary legal sources require controlled retention.
    legal_drive_root_folder_id: str | None = None  # LEGAL_DRIVE_ROOT_FOLDER_ID
    legal_drive_impersonate_user: str | None = None  # LEGAL_DRIVE_IMPERSONATE_USER
    gdrive_individuals_folder_id: str | None = (
        None  # Set via GDRIVE_INDIVIDUALS_FOLDER_ID env var (parent for individual clients)
    )
    gdrive_companies_folder_id: str | None = (
        None  # Set via GDRIVE_COMPANIES_FOLDER_ID env var (parent for company clients)
    )

    # HR document door (STAFF_CARD.md C13): the owner's private HR staff tree, where each member's
    # tagged person folder lives, and the Workspace user the service account impersonates to write
    # into it (the service account itself is only a reader there). Production sets
    # HR_DOCUMENTS_DRIVE_ROOT_ID to HR&FINANCE/HR/KARYAWAN. There is no default: unset or blank
    # (hr_documents.hr_root() strips it), the HR document door, the own reads and the tagging job
    # answer drive_unavailable and make no Drive call.
    hr_documents_drive_root_id: str = ""
    hr_documents_drive_subject: str = "zero@balizero.com"

    # Payment proofs ingest (accounting): the private Drive folder that holds the proof originals and the
    # Workspace user the service account impersonates there ("" = the Drive service's default delegated user). Unset or
    # blank: the signed ingest route still answers its 401/403/422 and answers 503 at the store step.
    accounting_proofs_drive_folder_id: str = ""
    accounting_proofs_drive_subject: str = ""

    # Shared secret used by Pro-side `wa-mirror-auto-promote-leads.py` (and similar
    # service-to-service scripts that bypass POST /api/crm/clients/) to call
    # POST /api/crm/clients/{id}/ensure-drive-folder. Auth dependency:
    # `get_current_user_or_internal` (crm_clients.py). Rotate via
    # `fly secrets set WA_MIRROR_INTERNAL_KEY=...`. Unset → endpoint requires JWT only.
    wa_mirror_internal_key: str | None = None

    # Scoped service key for WA Mirror CRM service writes:
    # - POST /api/crm/clients/upsert-by-phone
    # - POST /api/crm/internal/clients/{id}/documents/upload
    # DISTINCT from wa_mirror_internal_key by design; it is not full CRUD. Header:
    # X-CRM-Write-Key. Endpoints are hard-gated by wa_mirror_crm_write_enabled
    # (default False → 503), a kill-switch. Rotate via
    # `fly secrets set WA_MIRROR_CRM_WRITE_KEY=...`.
    wa_mirror_crm_write_key: str | None = None
    wa_mirror_crm_write_enabled: bool = False

    # Related-subject registry (slice 1): POST /api/crm/related-subjects/register, same scoped
    # X-CRM-Write-Key as above. Own kill switch, default off (503): the WA Mirror flag alone
    # never opens it.
    related_subject_registry_enabled: bool = False

    # Scoped service key EXCLUSIVE to wa_inbox_bot.py's own call to
    # POST /api/agentic-rag/query, used ONLY to gate WA sender-profile
    # resolution (owner/team persona override — P0-ID, hardened 2026-07-24).
    # DISTINCT from wa_mirror_internal_key BY DESIGN: that key is shared with
    # other Pro-side scripts (e.g. wa-mirror-auto-promote-leads), and an
    # earlier version of this fix gated profile resolution on
    # `role=="internal"` (granted to ANY holder of the shared key) plus a
    # phone parsed from the client-supplied `user_id` body field — closable
    # by any shared-key holder sending `user_id="whatsapp_<owner's PUBLIC
    # WA number>"` (the number is documented-public, see
    # whatsapp_identity.py). This key has no such gap: only a request
    # carrying THIS specific secret can trigger profile resolution at all.
    # Header: X-WA-Bot-Profile-Key. Unset → profile resolution silently
    # never fires (fail-safe: no persona override, not an open door).
    # Rotate via `fly secrets set WA_INBOX_BOT_PROFILE_KEY=...`.
    wa_inbox_bot_profile_key: str | None = None

    # Dedicated key for the Pro-side codex broker daemon (BOT-V4 S2,
    # /api/wa-broker/claim + /complete — routers/wa_broker.py). Same
    # least-privilege shape as wa_inbox_api_key: the route dependency
    # requires X-API-Key to EQUAL this value (constant-time), so a generic
    # admin key cannot claim or complete broker jobs. Unset → the two
    # endpoints answer 401 to everything (surface OFF, not open).
    # Rotate via `fly secrets set WA_BROKER_KEY=...`.
    wa_broker_key: str | None = None

    # The public visa chat answers through the same broker when every Console seat fails
    # (owner order 2026-12-24). VISA_CHAT_BROKER_FALLBACK=false closes that door alone.
    visa_chat_broker_fallback: bool = True

    # Scoped key of the measuring scripts that publish automatic My Impact observations
    # (POST /api/hr/impact/feed/publish, header X-Impact-Feed-Key). It opens that one route and
    # nothing else. Unset: the route answers 503 to everyone (surface OFF, not open).
    # Set via `fly secrets set HR_IMPACT_FEED_KEY=...`.
    hr_impact_feed_key: str | None = None

    # HMAC key for the per-sender pseudonymous long-term-memory subject
    # (`_memory_identity.derive_wa_memory_subject`, W-1 follow-up to P0-MEM
    # #3036). P0-MEM contained a cross-client bleed by disabling long-term
    # memory for the SHARED `wa-mirror-internal` identity — correct, but it
    # left every WhatsApp client amnesiac. This secret re-enables memory
    # keyed on the individual sender instead of the shared bucket.
    # A DEDICATED secret, deliberately not `wa_inbox_bot_profile_key`:
    #   - the digest must be unforgeable by anyone holding a shared key;
    #   - and rotating THIS value is a MEMORY WIPE, not a key rotation —
    #     every subject changes and every client silently starts from zero.
    #     Rotating the profile key must stay a consequence-free routine, so
    #     the two cannot share a value.
    # Unset → `derive_wa_memory_subject` returns None → today's containment
    # behaviour, unchanged (fail-closed: the feature never arms itself).
    # Set via `fly secrets set WA_MEMORY_SUBJECT_SALT=...` (≥32 random chars).
    wa_memory_subject_salt: str | None = None

    # T4 (spec `2026-07-24-zantara-bot-consultant-assistant-spec.md` §5):
    # unify the WhatsApp `_caller_profile` identity with the ReAct-loop
    # `agent_role` RBAC gate (`tool_authorizer.py`). When True, a server-
    # resolved WA sender profile (see `_resolve_trusted_wa_profile` —
    # itself gated on `wa_inbox_bot_profile_key` above, never a request
    # field) is mapped to the caller's `AgentRole` from
    # `team_agent_config.TEAM_AGENTS`, so a real team member texting the
    # bot gets their own scope instead of `agent_role=None` (which
    # hard-denies every `SENSITIVE_TOOLS` entry — the 2026-07-21
    # tourniquet). Default False: the derivation is dormant and every
    # WhatsApp query behaves byte-identical to today until this is armed.
    # Rotate/arm via `fly secrets set WA_BOT_AGENT_ROLE_ENABLED=true`.
    wa_bot_agent_role_enabled: bool = False

    hf_api_key: str | None = None  # Set via HF_API_KEY env var

    # ========================================
    # JAKSEL AI PERSONALITY SYSTEM
    # ========================================
    jaksel_oracle_url: str | None = None  # Set via JAKSEL_ORACLE_URL env var
    jaksel_tunnel_url: str | None = None  # Set via JAKSEL_TUNNEL_URL env var
    jaksel_enabled: bool = True  # Feature flag (set via JAKSEL_ENABLED env var)
    jaksel_local_url: str = "http://127.0.0.1:11434"  # Local development only

    # ========================================
    # JURNAL.ID INTEGRATION (LKPM)
    # ========================================
    jurnal_api_key: str | None = None  # Set via JURNAL_API_KEY env var
    jurnal_api_url: str = Field(
        default="https://api.jurnal.id/core/api/v1",
        description="Jurnal.id API base URL. Set via JURNAL_API_URL env var",
    )

    # ========================================
    # FLY.IO DEPLOYMENT
    # ========================================
    fly_app_name: str | None = None  # Set via FLY_APP_NAME env var
    fly_region: str | None = None  # Set via FLY_REGION env var
    hostname: str | None = None  # Set via HOSTNAME env var
    port: int = 8080  # Set via PORT env var (Fly.io default)

    # ========================================
    # SERVICE CONFIGURATION
    # ========================================
    service_name: str = "nuzantara-rag"  # Set via SERVICE_NAME env var

    # ========================================
    # EXTERNAL SERVICE URLS
    # ========================================
    google_indexing_api_url: str = Field(
        default="https://indexing.googleapis.com/v3/urlNotifications:publish",
        description="Google Indexing API URL for search console notifications. Set via GOOGLE_INDEXING_API_URL env var",
    )
    backend_url: str = Field(
        default="https://nuzantara-rag.fly.dev",
        description="Backend API base URL. Set via BACKEND_URL env var (default: production Fly.io URL)",
    )
    frontend_portal_url: str = Field(
        default="https://my.balizero.com",
        description=(
            "Base URL of the CLIENT PORTAL, prefixed to InviteService's "
            "`/portal/register?token=...` to build the link mailed in every portal "
            "invitation. Set via FRONTEND_PORTAL_URL env var. This default is load-"
            "bearing, not a local-dev fallback: when the env var is unset in "
            "production it IS the link the client clicks, so it must name the live "
            "portal domain and never a Vercel deployment alias (whose lifetime is a "
            "deploy's, not the product's) — see the PR that set it."
        ),
    )

    @field_validator("frontend_portal_url")
    @classmethod
    def _strip_portal_url_trailing_slash(cls, v: str) -> str:
        """Normalise HERE, not at each call site — there are two call sites.

        Consumers concatenate this base with a path that already starts with
        "/", so a trailing slash (a natural thing to type into an env var)
        yields "//portal/register?token=...". The first cure for this put an
        `rstrip` in the invite router only, and the independent Gear-3 gate
        pointed out that `garuda_orders/outbox_handlers.py` passes the same
        setting as `portal_base_url` and would still have mailed the doubled
        separator. A normalisation that has to be repeated by every consumer is
        one a new consumer will forget, so it belongs to the value itself.
        """
        return v.rstrip("/")

    balizero_website_url: str = Field(
        default="https://balizero.com",
        description="Bali Zero public website URL for article publishing. Set via BALIZERO_WEBSITE_URL env var",
    )
    cf_r2_access_key_id: SecretStr | None = Field(
        default=None,
        exclude=True,
        repr=False,
        description="Cloudflare R2 S3-compatible access key ID for private portal media signing",
    )
    cf_r2_secret_access_key: SecretStr | None = Field(
        default=None,
        exclude=True,
        repr=False,
        description="Cloudflare R2 S3-compatible secret access key for private portal media signing",
    )
    cf_r2_endpoint: SecretStr | None = Field(
        default=None,
        exclude=True,
        repr=False,
        description="Canonical Cloudflare R2 S3 endpoint URL (https://<account_id>.r2.cloudflarestorage.com)",
    )
    cf_r2_portal_bucket: str = Field(
        default="balizero-portal-media",
        description="Private Cloudflare R2 bucket name for client portal milestone explainers",
    )
    qdrant_default_url: str = Field(
        default="http://localhost:6333",
        description="Qdrant fallback URL when QDRANT_URL is not set. Set via QDRANT_DEFAULT_URL env var",
    )

    # ========================================
    # FILE SYSTEM PATHS
    # ========================================
    # Intel staging directories
    # In production (Fly.io), use /data/staging (mounted volume)
    # In local dev, use /tmp/staging
    intel_staging_base_dir: str | None = Field(
        default=None,
        description="Base directory for Intel staging files. Defaults to /data/staging in production, /tmp/staging locally. Set via INTEL_STAGING_BASE_DIR env var",
    )
    intel_pending_path: str | None = Field(
        default=None,
        description="Path for pending Intel approval storage. Defaults to /tmp/pending_intel. Set via INTEL_PENDING_PATH env var",
    )

    # Allowed directories for VisionTool file access (security sandbox)
    vision_allowed_dirs: str = Field(
        default="/app/uploads,/tmp,/app/data",
        description="Comma-separated list of directories the VisionTool may access. Set via VISION_ALLOWED_DIRS env var",
    )

    @property
    def get_vision_allowed_dirs(self) -> list[str]:
        """Get list of allowed directories for VisionTool file access."""
        return [d.strip() for d in self.vision_allowed_dirs.split(",") if d.strip()]

    @property
    def get_intel_staging_base_dir(self) -> str:
        """Get Intel staging base directory with fallback logic."""
        if self.intel_staging_base_dir:
            return self.intel_staging_base_dir
        # Check if /data exists (production Fly.io volume)
        from pathlib import Path

        if Path("/data").exists():
            return "/data/staging"
        return "/tmp/staging"

    @property
    def get_intel_pending_path(self) -> str:
        """Get Intel pending path with fallback logic."""
        if self.intel_pending_path:
            return self.intel_pending_path
        return "/tmp/pending_intel"

    # Load .env file for local development, but allow env vars to override
    # In production (Fly.io), use environment variables/secrets only
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",  # Ignore extra fields
    )


# Global settings instance
settings = Settings()
