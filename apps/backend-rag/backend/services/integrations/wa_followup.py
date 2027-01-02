"""Staff-only, read-only WhatsApp delivery and follow-up desk.

The inbox is the durable queue. Reading a bell, opening a draft or sending a
second automatic reply does not constitute a confirmed human response.
Non-text turns expose only a request to review the conversation. This desk
never reads an attachment or its caption. Ignore only reactions and system events.
"""

from __future__ import annotations

import re
from typing import Any

from backend.services.communication import detect_language
from backend.services.misc.pricing_intent import has_pricing_intent

ACTIVE = """
SELECT count(*) = 1 FROM team_members
WHERE active AND lower(btrim(email))=$1 AND lower(btrim(role))=ANY($2::text[])
"""

# Match the handoff lookup's national digits. A shared number must never
# disclose another client's conversation to a guessed member of staff.
_TURNS = """
WITH numbers AS (
    SELECT id, lower(btrim(assigned_to)) AS assigned,
           nullif(regexp_replace(raw, '[^0-9]', '', 'g'), '') AS digits
    FROM clients CROSS JOIN LATERAL unnest(ARRAY[phone, whatsapp]) AS n(raw)
    WHERE deleted_at IS NULL
), threads AS (
    SELECT thread_id, last_customer_at,
           regexp_replace(regexp_replace(counterpart_phone,'[^0-9]','','g'), '^(62|0)', '') AS digits
    FROM meta_inbox_threads
), matches AS (
    SELECT t.thread_id, min(n.id) AS client_id, min(n.assigned) AS assigned
    FROM threads t
    CROSS JOIN LATERAL unnest(ARRAY[t.digits, '62'||t.digits, '0'||t.digits]) AS candidate(digit_key)
    JOIN numbers n ON n.digits=candidate.digit_key
    WHERE length(t.digits)>=7
    GROUP BY t.thread_id HAVING count(DISTINCT n.id)=1
), roster AS (
    SELECT lower(btrim(email)) AS assigned, min(nullif(btrim(name), '')) AS title
    FROM team_members WHERE active AND lower(btrim(role))=ANY($3::text[])
    GROUP BY lower(btrim(email)) HAVING count(*)=1
), scoped AS (
    SELECT t.thread_id, m.client_id, t.last_customer_at,
           CASE WHEN r.assigned=$1 THEN 'You'
                WHEN r.assigned IS NULL OR r.assigned=ANY($4::text[]) THEN 'Owner'
                ELSE coalesce(r.title, 'Assigned consultant') END AS owner_label
    FROM threads t LEFT JOIN matches m USING(thread_id)
    LEFT JOIN roster r USING(assigned)
    WHERE $2::boolean OR r.assigned=$1
), turns AS (
    SELECT s.thread_id, s.client_id, s.owner_label, i.id, i.created_at, i.media_type,
           i.created_at >= now() - interval '30 days' AS recent,
           coalesce(s.last_customer_at > now() - interval '24 hours', false) AS window_open,
           NOT handling.manual AS automatic,
           b.sent_at,
           CASE WHEN o.status='failed' THEN 'failed' ELSE b.status END AS delivery,
           CASE WHEN handling.manual THEN 'manual'
                WHEN o.served_by='scripted_human_handoff' THEN 'human'
                WHEN o.served_by='support_abstain' OR o.abstained_at IS NOT NULL THEN 'uncertain'
                WHEN o.status='failed' OR b.status='failed' THEN 'failed'
                WHEN o.served_by='scripted_media_ack' THEN 'manual'
                WHEN o.status IN ('claimed','pending','generating')
                     AND i.created_at < now() - interval '3 minutes' THEN 'delayed'
                WHEN b.status='sent' AND b.sent_at < now() - interval '15 minutes'
                     THEN 'unconfirmed' END AS cause
    FROM scoped s JOIN meta_inbox_messages i USING(thread_id)
    LEFT JOIN wa_outbox o ON o.thread_id=i.thread_id AND o.inbound_message_id=i.id
                           AND o.needs_generation
    LEFT JOIN meta_inbox_messages b ON b.thread_id=i.thread_id AND b.id=o.message_id
    -- A late generator may overwrite the outbox reason after takeover.
    -- The message error distinguishes a takeover from a discarded focus.
    CROSS JOIN LATERAL (
        SELECT o.id IS NULL OR CASE
            WHEN b.error='aborted_focus_drift' THEN false
            WHEN starts_with(b.error,'aborted_human_takeover') THEN true
            ELSE coalesce(o.generation_fall_off_reason,'') IN
                ('aborted_human_takeover', 'aborted_human_takeover_pre_send', 'stand_down_drift')
        END AS manual
    ) handling
    WHERE i.direction='inbound' AND i.sender_role='customer'
      AND coalesce(i.media_type, '') NOT IN ('reaction','system')
      AND (o.id IS NOT NULL OR i.created_at >= least(now() - interval '30 days',
           (SELECT min(created_at) FROM wa_outbox WHERE inbound_message_id IS NOT NULL)))
      AND coalesce(b.error,'') <> 'superseded_by_coalescing'
      AND coalesce(o.generation_fall_off_reason,'') <> 'superseded_by_coalescing'
), open_turns AS (
    -- Confirmations close only earlier questions. A staff send in
    -- flight belongs to the entire thread, even before the latest turn.
    SELECT t.*,
           CASE WHEN t.cause IS NOT NULL AND NOT EXISTS (
               SELECT 1 FROM meta_inbox_messages h
               WHERE h.thread_id=t.thread_id AND h.direction='outbound'
                 AND h.sender_role='human' AND h.status IN ('read','delivered')
                 AND (h.created_at,h.id) > (t.created_at,t.id)
           ) THEN t.cause END AS reason,
           EXISTS (
               SELECT 1 FROM meta_inbox_messages h
               WHERE h.thread_id=t.thread_id AND h.direction='outbound'
                 AND h.sender_role='human' AND h.status IN ('queued','sending','sent','generating')
                 -- Limit the warning to one reply window. A later confirmed
                 -- human message supersedes older missing receipts.
                 AND coalesce(h.sent_at,h.created_at) > now() - interval '24 hours'
                 AND NOT EXISTS (
                     SELECT 1 FROM meta_inbox_messages c
                     WHERE c.thread_id=h.thread_id AND c.direction='outbound'
                       AND c.sender_role='human' AND c.status IN ('read','delivered')
                       AND (c.created_at,c.id) > (h.created_at,h.id)
                 )
           ) AS staff_pending
    FROM turns t
)
"""

# The bell needs no conversation data or draft text.
BELL = (
    _TURNS
    + """
SELECT count(DISTINCT thread_id) AS pending, max(created_at) AS latest_at
FROM open_turns WHERE reason IS NOT NULL
"""
)

DESK = (
    _TURNS
    + """
SELECT o.*, CASE WHEN reason IS NOT NULL AND o.media_type='text' THEN left(i.body, 500) END AS question
FROM open_turns o JOIN meta_inbox_messages i USING(id)
WHERE o.recent OR o.reason IS NOT NULL
ORDER BY o.created_at DESC, o.id DESC
"""
)

# The staff member reviews this text in Kita. No customer text, quote,
# asserted deadline or provider output is interpolated into a draft.
_COPY = {
    "en": {
        "quote_time": "To check the total cost and processing time, could you confirm the service, duration and target date?",
        "visa": "To check the right visa options, could you confirm the purpose of the stay and whether you are already in Indonesia?",
        "status": "I’ll check the application. Could you confirm which stage you reached and the date of your last update?",
        "price": "To check the total price, could you confirm the service and duration you need?",
        "timing": "To check the timing, could you tell me which application this concerns and your target date?",
        "documents": "Which application and stage is this for? I can then check which documents are needed.",
        "human": "Thank you for reaching out. I’m taking over this conversation. What would you like me to check first?",
        "other": "I’m reviewing your question. Could you confirm which service and stage you’re asking about?",
    },
    "it": {
        "quote_time": "Per verificare costo totale e tempi, puoi confermarmi il servizio, la durata e la data prevista?",
        "visa": "Per verificare le opzioni di visto, puoi confermarmi lo scopo del soggiorno e se sei già in Indonesia?",
        "status": "Controllo la pratica. Mi confermi a che punto sei e quando hai ricevuto l’ultimo aggiornamento?",
        "price": "Per verificare il prezzo totale, puoi confermarmi il servizio e la durata che ti servono?",
        "timing": "Per controllare i tempi, puoi indicarmi la pratica e la data entro cui ti serve?",
        "documents": "Di quale pratica e di quale fase si tratta? Così posso verificare i documenti necessari.",
        "human": "Grazie per averci scritto. Seguo io la conversazione. Cosa vuoi che verifichi per prima cosa?",
        "other": "Sto verificando la tua domanda. Mi confermi di quale servizio e di quale fase si tratta?",
    },
    "id": {
        "quote_time": "Untuk mengecek total biaya dan waktu proses, boleh konfirmasi layanan, durasi, dan tanggal yang dituju?",
        "visa": "Untuk mengecek pilihan visa, boleh konfirmasi tujuan kunjungan dan apakah Anda sudah berada di Indonesia?",
        "status": "Saya akan cek permohonannya. Boleh konfirmasi tahap saat ini dan tanggal pembaruan terakhir?",
        "price": "Untuk mengecek biaya total, boleh konfirmasi layanan dan durasi yang dibutuhkan?",
        "timing": "Untuk mengecek waktunya, boleh informasikan jenis permohonan dan tanggal yang dituju?",
        "documents": "Ini untuk permohonan apa dan sudah di tahap mana? Saya bisa cek dokumen yang diperlukan.",
        "human": "Terima kasih sudah menghubungi kami. Saya yang akan membantu. Apa yang perlu saya cek terlebih dahulu?",
        "other": "Saya sedang meninjau pertanyaan Anda. Boleh konfirmasi layanan dan tahap prosesnya?",
    },
    "ru": {
        "price": "Уточните, пожалуйста, услугу и срок, чтобы я мог проверить полную стоимость.",
        "timing": "По какой заявке нужно проверить сроки и к какой дате нужен результат?",
        "quote_time": "Для расчёта стоимости и сроков уточните услугу, длительность и желаемую дату.",
        "documents": "Для какой заявки и на каком этапе нужно проверить список документов?",
        "visa": "Уточните цель поездки и находитесь ли вы уже в Индонезии.",
        "status": "На каком этапе ваша заявка и когда вы получили последнее обновление?",
        "human": "Спасибо за сообщение. Я продолжу этот разговор. Что проверить в первую очередь?",
        "other": "Уточните, пожалуйста, о какой услуге и каком этапе идёт речь.",
    },
    "uk": {
        "price": "Уточніть, будь ласка, послугу й термін, щоб перевірити повну вартість.",
        "timing": "Для якої заяви перевірити терміни й до якої дати потрібен результат?",
        "quote_time": "Для розрахунку вартості й термінів уточніть послугу, тривалість і бажану дату.",
        "documents": "Для якої заяви й на якому етапі потрібен перелік документів?",
        "visa": "Уточніть мету поїздки та чи ви вже в Індонезії.",
        "status": "На якому етапі ваша заява та коли ви отримали останнє оновлення?",
        "human": "Дякую за повідомлення. Я продовжу цю розмову. Що перевірити насамперед?",
        "other": "Уточніть, будь ласка, про яку послугу та який етап ідеться.",
    },
}

_TIMING = re.compile(
    r"how long|how many days|when |quanto tempo|tempi|quando |berapa (?:lama|hari)|kapan|срок|термін",
    re.I,
)
_DOCUMENTS = re.compile(r"document|dokumen|paperwork|checklist|syarat|документ", re.I)


def preview(question: str, reason: str) -> dict[str, str]:
    if not question.strip():
        return {
            "language": "auto",
            "topic": "media",
            "draft": "Could you add a short note about what you would like me to check?",
        }
    language = detect_language(question)
    price = has_pricing_intent(question) or re.search(
        r"стои[тм]|цена|вартість|ціна", question, re.I
    )
    if reason == "human":
        topic = "human"
    elif re.search(r"\b(ready|status|pronta|pronto|sudah jadi|статус)\b", question, re.I):
        topic = "status"
    elif re.search(
        r"\b(?:my|il mio|saya)\b.*\b(?:visa|kitas|visto)\b.*\b(?:send|kirim)\b|send me my",
        question,
        re.I,
    ):
        topic = "status"
    elif _TIMING.search(question):
        topic = "quote_time" if price else "timing"
    elif price:
        topic = "price"
    elif _DOCUMENTS.search(question):
        topic = "documents"
    elif re.search(r"\b(visas?|voa|vist[oi]|kitas|kitap|виз[ауы]|віз[ауи])\b", question, re.I):
        topic = "visa"
    else:
        topic = "other"
    return {"language": language, "topic": topic, "draft": _COPY.get(language, _COPY["en"])[topic]}


def overview(rows: list[Any], owner: bool) -> dict[str, Any]:
    counts = {"confirmed": 0, "sent": 0, "failed": 0, "waiting": 0}
    latest = None
    queue: dict[int, dict[str, Any]] = {}
    for row in rows:
        status = row["delivery"]
        if row["automatic"] and row["recent"]:
            bucket = {
                "read": "confirmed",
                "delivered": "confirmed",
                "sent": "sent",
                "failed": "failed",
            }
            counts[bucket.get(status, "waiting")] += 1
            if status in ("read", "delivered") and row["sent_at"]:
                latest = max(latest or row["sent_at"], row["sent_at"])
        if not row["reason"]:
            continue
        key = row["thread_id"]
        if key not in queue:
            queue[key] = {
                "thread_id": key,
                "client_id": row["client_id"],
                "assignee": row["owner_label"],
                "reason": row["reason"],
                "delivery": status if row["automatic"] else None,
                "staff_pending": row["staff_pending"],
                "window_open": row["window_open"],
                "questions": 0,
                "latest_at": row["created_at"],
                **preview(row["question"] or "", row["reason"]),
            }
        # An earlier staff reply can still be in flight when a new
        # message arrives. Do not invite a second send on that thread.
        queue[key]["staff_pending"] |= row["staff_pending"]
        if row["reason"] == "human":
            queue[key]["reason"] = "human"
        queue[key]["questions"] += 1
        queue[key]["since"] = row["created_at"]
    return {
        "scope": "all" if owner else "mine",
        "delivery": counts,
        "latest_confirmed_send_at": latest,
        "followups": sorted(queue.values(), key=lambda item: item["since"]),
    }
