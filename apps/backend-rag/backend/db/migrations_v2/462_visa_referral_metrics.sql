-- Count distinct steps in a referral journey. Only the replay guard is linkable;
-- it expires with the initial evaluation reservation. The report has no identifiers.
CREATE TABLE public.visa_referral_metric_buckets (
    bucket_start timestamptz NOT NULL,
    environment text NOT NULL CHECK (environment IN ('TEST', 'STAGING', 'PRODUCTION')),
    traffic_class text NOT NULL CHECK (traffic_class IN ('real', 'synthetic')),
    reason text NOT NULL CHECK (reason IN ('filing_channel', 'activity_boundary', 'human_review', 'other_no_path')),
    event text NOT NULL CHECK (event IN ('displayed', 'channel_corrected', 'supported', 'whatsapp_opened')),
    count bigint NOT NULL CHECK (count > 0),
    expires_at timestamptz GENERATED ALWAYS AS (
        (((bucket_start AT TIME ZONE 'UTC') + interval '365 days') AT TIME ZONE 'UTC')
    ) STORED,
    PRIMARY KEY (bucket_start, environment, traffic_class, reason, event),
    CHECK (bucket_start = date_trunc('day', bucket_start AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')
);
CREATE INDEX visa_referral_bucket_expiry ON public.visa_referral_metric_buckets (expires_at);

CREATE TABLE public.visa_referral_metric_dedup (
    evaluation_digest bytea NOT NULL CHECK (octet_length(evaluation_digest) = 32),
    event text NOT NULL CHECK (event IN ('displayed', 'channel_corrected', 'supported', 'whatsapp_opened')),
    reason text NOT NULL CHECK (reason IN ('filing_channel', 'activity_boundary', 'human_review', 'other_no_path')),
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (evaluation_digest, event)
);
CREATE INDEX visa_referral_dedup_expiry ON public.visa_referral_metric_dedup (expires_at);

CREATE FUNCTION public.record_visa_referral_metric(
    p_referral_key_sha bytea, p_outcome_key_sha bytea, p_event text, p_reason text
) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    referral record;
    cutoff timestamptz := statement_timestamp();
    bucket timestamptz := date_trunc('day', cutoff, 'UTC');
    replay_digest bytea;
    traffic text;
    step text;
    counted boolean := false;
BEGIN
    -- Fly's migration login cannot assume the policy owner. Leave collection dark
    -- until the operator assigns the functions and tables to that NOLOGIN role.
    IF current_user <> 'visa_ledger_owner' OR octet_length(p_referral_key_sha) IS DISTINCT FROM 32
       OR p_event IS NULL OR p_event NOT IN ('displayed', 'channel_corrected', 'supported', 'whatsapp_opened')
       OR p_reason IS NULL OR p_reason NOT IN ('filing_channel', 'activity_boundary', 'human_review', 'other_no_path')
       OR (p_event = 'channel_corrected' AND p_reason <> 'filing_channel')
       OR ((p_event = 'supported') <> (p_outcome_key_sha IS NOT NULL))
    THEN RETURN false; END IF;

    SELECT d.decision_id, d.environment, d.traffic_source, d.verdict, i.completed_at, i.expires_at
      INTO referral
      FROM public.visa_evaluate_idempotency AS i
      JOIN public.visa_decisions AS d
        ON d.decision_id = (i.response_body #>> '{decision,decision_id}')::uuid
       AND d.environment = i.environment
     WHERE i.key_sha256 = p_referral_key_sha AND i.completed_at IS NOT NULL AND i.expires_at > cutoff
       AND d.engine_surface = 'RECOMMEND' AND d.engine_mode = 'ENFORCE'
       AND d.traffic_source IN ('real', 'synthetic_gold', 'synthetic_driver');
    IF NOT FOUND OR referral.verdict <> (CASE WHEN p_reason = 'human_review'
                                           THEN 'HUMAN_REVIEW_REQUIRED' ELSE 'NO_SUPPORTED_PATH' END)
    THEN RETURN false; END IF;

    IF p_event = 'supported' AND NOT EXISTS (
        SELECT 1
          FROM public.visa_evaluate_idempotency AS i
          JOIN public.visa_decisions AS d
            ON d.decision_id = (i.response_body #>> '{decision,decision_id}')::uuid
           AND d.environment = i.environment
         WHERE i.key_sha256 = p_outcome_key_sha AND i.expires_at > cutoff
           AND i.completed_at > referral.completed_at AND d.decision_id <> referral.decision_id
           AND d.environment = referral.environment AND d.traffic_source = referral.traffic_source
           AND d.engine_surface = 'RECOMMEND' AND d.engine_mode = 'ENFORCE'
           AND d.verdict = 'SUPPORTED_CANDIDATES'
    ) THEN RETURN false; END IF;

    replay_digest := sha256(convert_to('visa-referral-metrics:v1:', 'UTF8') || p_referral_key_sha);
    traffic := CASE WHEN referral.traffic_source = 'real' THEN 'real' ELSE 'synthetic' END;
    -- Every subsequent action implies a display. The first insert is the shared
    -- serialization point even when the browser's requests arrive out of order.
    FOREACH step IN ARRAY CASE WHEN p_event = 'displayed' THEN ARRAY['displayed']
                               ELSE ARRAY['displayed', p_event] END
    LOOP
        INSERT INTO public.visa_referral_metric_dedup (evaluation_digest, event, reason, expires_at)
        VALUES (replay_digest, step, p_reason, referral.expires_at)
        ON CONFLICT (evaluation_digest, event) DO NOTHING;
        IF FOUND THEN
            INSERT INTO public.visa_referral_metric_buckets AS b
                (bucket_start, environment, traffic_class, reason, event, count)
            VALUES (bucket, referral.environment, traffic, p_reason, step, 1)
            ON CONFLICT (bucket_start, environment, traffic_class, reason, event)
            DO UPDATE SET count = b.count + 1;
            counted := true;
        ELSIF step = 'displayed' AND NOT EXISTS (
            SELECT 1 FROM public.visa_referral_metric_dedup
            WHERE evaluation_digest = replay_digest AND event = step AND reason = p_reason
        ) THEN RETURN false;
        END IF;
    END LOOP;
    RETURN counted;
END;
$$;

CREATE FUNCTION public.purge_visa_referral_metrics()
RETURNS TABLE(deleted_dedup bigint, deleted_buckets bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    cutoff timestamptz := statement_timestamp();
BEGIN
    IF current_user <> 'visa_ledger_owner' THEN
        RAISE EXCEPTION 'referral retention ownership is not provisioned' USING ERRCODE = '42501';
    END IF;
    WITH expired AS (
        SELECT ctid FROM public.visa_referral_metric_dedup WHERE expires_at <= cutoff
        ORDER BY expires_at LIMIT 1000 FOR UPDATE SKIP LOCKED
    )
    DELETE FROM public.visa_referral_metric_dedup WHERE ctid IN (SELECT ctid FROM expired);
    GET DIAGNOSTICS deleted_dedup = ROW_COUNT;
    WITH expired AS (
        SELECT ctid FROM public.visa_referral_metric_buckets WHERE expires_at <= cutoff
        ORDER BY expires_at LIMIT 1000 FOR UPDATE SKIP LOCKED
    )
    DELETE FROM public.visa_referral_metric_buckets WHERE ctid IN (SELECT ctid FROM expired);
    GET DIAGNOSTICS deleted_buckets = ROW_COUNT;
    RETURN NEXT;
END;
$$;

-- Strip inherited default ACLs on these new objects only (including reporting
-- roles). The short-lived replay guard is never an analytics reporting surface.
DO $$
DECLARE
    acl record;
BEGIN
    FOR acl IN
        SELECT DISTINCT c.relname, x.grantee::regrole::text AS grantee
        FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x
        WHERE c.oid IN ('public.visa_referral_metric_dedup'::regclass, 'public.visa_referral_metric_buckets'::regclass)
          AND x.grantee NOT IN (0, c.relowner)
    LOOP
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM %s', acl.relname, acl.grantee);
    END LOOP;
END;
$$;
REVOKE ALL ON public.visa_referral_metric_dedup, public.visa_referral_metric_buckets FROM PUBLIC;
REVOKE ALL ON FUNCTION public.record_visa_referral_metric(bytea, bytea, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.purge_visa_referral_metrics() FROM PUBLIC;
DO $$
BEGIN
    IF to_regrole('backend_rag_v2') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION public.record_visa_referral_metric(bytea, bytea, text, text) TO backend_rag_v2;
    END IF;
    IF to_regrole('visa_retention_executor') IS NOT NULL THEN
        GRANT EXECUTE ON FUNCTION public.purge_visa_referral_metrics() TO visa_retention_executor;
    END IF;
    IF to_regrole('nuzantara_readonly') IS NOT NULL THEN
        GRANT SELECT ON public.visa_referral_metric_buckets TO nuzantara_readonly;
    END IF;
END;
$$;

-- === ROLLBACK ===
DROP FUNCTION IF EXISTS public.record_visa_referral_metric(bytea, bytea, text, text);
DROP FUNCTION IF EXISTS public.purge_visa_referral_metrics();
DROP TABLE IF EXISTS public.visa_referral_metric_dedup, public.visa_referral_metric_buckets;
