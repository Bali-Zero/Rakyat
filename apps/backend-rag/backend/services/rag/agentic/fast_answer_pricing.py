"""Select a price-list category without expanding the query sent to retrieval."""

from __future__ import annotations

import re

from backend.services.misc.pricing_intent import has_pricing_intent

_SERVICE = {
    "kitas": re.compile(r"\b(?:kitas|kitap|itas|itap)\b", re.I),
    "business_setup": re.compile(r"\b(?:pt\s*pma|company|società|perusahaan)\b", re.I),
    "visa": re.compile(r"\b(?:visas?|visti|visto)\b", re.I),
}
_FOLLOWUP = re.compile(
    r"(?:(?:e|and|dan) )?(?:quanto(?: (?:viene|costa))?|(?:il )?prezzo|"
    r"(?:what about )?(?:the )?(?:prices?|costs?|fees?)(?: for (?:it|that|this))?|"
    r"what does (?:it|that|this) cost|"
    r"how much(?: (?:is (?:it|that|this)|does (?:it|that|this) cost|would (?:it|that|this) be))?|"
    r"what(?:'s| is) (?:its|the) (?:price|cost|fee)|"
    r"berapa(?: (?:harga|biaya)(?:nya)?)?|(?:harga|biaya)nya(?: berapa)?)"
    r"(?: (?:con|with|di) bali zero)?(?: (?:in tutto|in total|total))?"
)
# A reference to the previous service needs a separate price cue. Never give the
# prior topic to retrieval or carry it across a reset, public fee or new ask.
_SERVICE_REFERENCE = re.compile(
    r"\b(?:"
    r"(?:costs?|charge|fees?|price|how much) (?:\w+ ){0,6}(?:this|that) (?:same |bali zero )?service|"
    r"(?:what|how much) (?:would|does) (?:that|this)(?: service)? cost|"
    r"(?:charge|fee) (?:\w+ ){0,3}(?:for|to handle) (?:handling |just )?(?:that|this)"
    r"(?=$| (?:for|at|with|through|please)\b)|"
    r"quanto (?:\w+ ){1,6}(?:quel|questo|il|questa|la|della) (?:(?:tuo|vostro) )?(?:servizio|pratica)|"
    r"quanto (?:mi|ci) (?:verrebbe a costare|costa|costerebbe)"
    r"(?: in tutto| indicativamente| quindi| se .{1,60})?$|"
    r"(?:(?:how much|what) (?:that would cost|would it cost to (?:go through you|"
    r"(?:get|have) (?:you )?(?:handle )?(?:that|the application)(?: sorted| set up)?)|"
    r"would it cost if you handled that for me)|"
    r"(?:charge|cost) to (?:set that up|help with that|sort that out|handle (?:that|the) application)|"
    r"your help with that would cost)$|"
    r"(?:preventivo|quanto prendete|che cifra) (?:\w+ ){0,6}(?:questa|la) pratica|"
    r"quanto (?:mi chiederesti per occupartene|spenderei)$|"
    r"(?:urus|ngurus|pengurusan|jasa|pengurusannya) (?:\w+ ){0,5}(?:kena|habis) berapa|"
    r"(?:kena|habis) berapa (?:\w+ ){0,4}(?:ngurus|pengurusannya|urus)\b|"
    r"(?:layanan|jasa|pengurusan|urus)(?:nya| (?:itu|ini|tadi|yang tadi|pengurusannya))|"
    r"(?:berapa|total) (?:biayanya|harganya)|(?:biaya|harga|ongkos)(?: jasa)? pengurusannya|"
    r"biayanya (?:\w+ ){0,6}berapa|berapa biaya jasa untuk (?:\w+ ){0,6}tadi"
    r")\b"
)
_SERVICE_PRICE = re.compile(
    r"\b(?:quanto (?:(?:mi|ci) )?(?:chiede(?:te|reste|resti)?|verrebbe a costare|costerebbe|pagherei|spenderei|prendete)|"
    r"berapa (?:ongkos|biayanya)|(?:biaya|harga|ongkos)nya berapa|(?:kena|habis) berapa|che cifra)\b",
    re.I,
)
# An accounting question can contain a currency symbol or a reference to
# payments without requesting a quote. Preserve independent price words.
_BOOKKEEPING = re.compile(
    r"\b(?:record|book|ledger|budget|split|deposit|euro amount|accounting|"
    r"registrare|contabilizzare|mencatat|pembukuan)\b",
    re.I,
)
_AMOUNT = re.compile(r"(?:(?:[$€]|\b(?:eur|usd))\s*\d|\d\s*(?:euros?|eur|usd|dollars?)\b)", re.I)
_EXTRA_PRICE_TERMS = re.compile(
    r"[$€]|\b(?:juta|cicil|bayar|pay|payments?|biayanya|harganya|preventiv[oi]|"
    r"prices|charges|costing|costano|costare|coster(?:à|ebbe|anno|ebbero)|"
    r"quanto (?:mi |ti |ci |vi |le )?(?:costa|viene)|quanto si spende)\b",
    re.I,
)
# Strip only the public tariff phrase. An independent service price request in
# the same question must still get the official all-inclusive catalogue.
_PUBLIC_FEE = re.compile(
    r"\b(?:(?:how much (?:is|are)|quanto costa|cost of|biaya|tarif) )?"
    r"(?:(?:the|il|la) )?(?:government (?:pnbp )?(?:fees?|charges?|levy|tariffs?)|"
    r"(?:pnbp|retribusi|levy)(?: fees?| rates?| tariffs?)?|"
    r"(?:tax|exchange|interest) rates?|tarif pajak)\b",
    re.I,
)
_NON_QUOTE = re.compile(
    r"\b(?:berapa|in charge|(?:approval|rejection|success|growth|conversion|failure|"
    r"acceptance|unemployment|inflation) rates?|pay (?:my )?taxes?)\b",
    re.I,
)
_NEGATED = re.compile(
    r"\b(?:forget|ignore|instead|discard|cancel|annulla|ignora|dimentica|"
    r"new topic|cambio argomento|ganti topik|(?:not|don't|never) (?:want|need)|"
    r"abaikan|lupakan|bukan|tidak mau|non (?:voglio|uso|serve|mi serve|più)|"
    r"(?:non|not|no|tidak)(?: (?:a|an|the|il|un|quel|that|this))? "
    r"(?:kitas|kitap|pt|visa|visto|company))\b",
    re.I,
)


# The employer can be part of an explicit request for a single permit.
# Only disambiguate when the speaker expressly rules out other services.
_ONLY_PERMIT = re.compile(
    r"\b(?:only (?:need|want)|(?:cuma|hanya) (?:mau|perlu)) (?:an? |mengurus )?"
    r"(?:investor )?kitas(?: investor)? (?:while|for|untuk)\b",
    re.I,
)
_MULTIPLE = re.compile(r"\b(?:pt\s*pma|and|or|dan|atau|also|plus|another|new topic)\b|[;/&+]", re.I)


# Positive formation context. A verb anywhere in a sentence about an
# employer is not enough. Bind the action to the company it describes.
_FORMATION = re.compile(
    r"\b(?:pt\s*pma|company (?:formation|setup|set up|registration|incorporation)|"
    r"(?:incorporat(?:e|ing)|form(?:ing)?|set(?:ting)? up|start(?:ing)?|register(?:ing)?|"
    r"establish(?:ing)?|founding|creat(?:e|ing)|launch(?:ing)?|open(?:ing)?(?: up)?|"
    r"need|want|(?:formation|registration|incorporation) of) "
    r"(?:(?:a|an|my|our|the|new|own|foreign|indonesian|local|private|limited) ){0,5}company"
    r"(?=\s*(?:$|[?.!,;:]|(?:in|for|with|as|to|here|there|on|at)\b))|"
    r"(?:apri\w*|avvi\w*|costitu\w*|creare|fondare|costa|prezzo di|costo di|voglio|serve|"
    r"(?:costituzione|apertura|registrazione) (?:di|della)) "
    r"(?:(?:una|la|mia|nostra|nuova) ){0,3}società(?=\s*(?:$|[?.!,;:]|(?:in|a|per|con)\b))|"
    r"(?:pendirian|(?:men)?dirikan|(?:mem)?buka|bikin|(?:mem)?buat|membangun|butuh|perlu|mau) "
    r"(?:sebuah )?perusahaan(?=\s*(?:$|[?.!,;:]|(?:di|buat|untuk|baru)\b)))\b",
    re.I,
)


def _prior_category(history: list[dict] | None, *, concrete: bool = False) -> str | None:
    """Only the last visible user turn may select a previous service."""
    visible = [m for m in history or [] if m.get("role") in ("user", "assistant")][-6:]
    last = next((str(m.get("content", "")) for m in reversed(visible) if m["role"] == "user"), "")
    if len(last) >= 600 or _NEGATED.search(last.casefold().replace("’", "'")):
        return None
    if concrete and re.search(
        r"\b(?:translate|tradurr\w*|terjemahkan) (?:\w+ ){0,3}(?:documents?|documenti|dokumen)\b|"
        r"\b(?:translation|traduzione|penerjemahan) (?:\w+ ){0,3}(?:documents?|documenti|dokumen)\b",
        last,
        re.I,
    ):
        return None
    services = [key for key, matcher in _SERVICE.items() if matcher.search(last)]
    if len(services) == 1:
        # Generic company references and the Italian past participle "visto"
        # are too weak to carry an indirect budget request by themselves.
        if concrete and services[0] == "business_setup" and not _FORMATION.search(last):
            return None
        if (
            concrete
            and services[0] == "visa"
            and re.search(r"\b(?:ho|hai|ha|abbiamo|avete|hanno|già) visto\b", last, re.I)
        ):
            return None
        return services[0]
    if (
        set(services) == {"kitas", "business_setup"}
        and _ONLY_PERMIT.search(last)
        and not _MULTIPLE.search(last)
    ):
        return "kitas"
    return None


# Indirect requests are narrower than general pricing intent. Require a
# reference or an elliptical question with no new object, then resolve it
# against a unique service in the last visible user turn. Never append that
# turn to the retrieval text or let an assistant suggestion supply the topic.
_INDIRECT_COST = re.compile(
    r"\b(?:"
    r"what (?:that|it) (?:would|will|might|could) (?:set (?:me|us) back|cost)|"
    r"what (?:would|will|might|could) (?:that|it) set (?:me|us) back|"
    r"(?:what should (?:i|we) budget|what kind of (?:cost|budget) should (?:i|we) "
    r"(?:budget|set aside)) (?:for (?:getting )?that(?: setup| set up)?|to get that set up)|"
    r"(?:looking at cost wise|(?:it|that|getting that set up) (?:would|might) cost|"
    r"it would cost to get that set up|how much (?:it costs|would that come to(?: for us)?))"
    r"(?: for that)?|"
    r"(?:fee|charge) for (?:handling that application|the service we just discussed)|"
    r"how much would it cost to (?:arrange|handle|organize) (?:that|it)|"
    r"quanto (?:mi |ci )?verrebbe(?: a costar(?:e|mi|ci))?|"
    r"(?:a quanto ammonterebbe (?:la spesa|il costo)|(?:(?:il|del) (?:prezzo|costo)|la tariffa)"
    r"(?: prevista)?(?: (?:del|di questo) servizio(?: di cui (?:parlavamo|abbiamo parlato))?)?|"
    r"(?:che|quale) (?:cifra|spesa) (?:dovrei|dovremmo) (?:mettere in conto|prevedere|preventivare)|"
    r"su che cifra siamo|idea della spesa)(?: per (?:procedere|questa pratica|(?:questo|quel) servizio|la pratica di cui parlavamo))?|"
    r"quanto (?:mi )?verrebbe a costarci questa pratica|"
    r"(?:siapin|siapkan|menyiapkan) (?:anggaran|dana|budget|bujet) berapa(?: ya)?|"
    r"(?:biaya|tarif) (?:(?:jasa|layanan) )?(?:untuk |buat )?(?:(?:ngurus |urus )?yang tadi|"
    r"(?:layanan|pengurusan|jasa) yang (?:\w+ ){0,5}(?:tadi|sebutkan|bahas))"
    r"(?: berapa)?|untuk (?:layanan|jasa) (?:tersebut|tadi) berapa biaya yang perlu (?:saya|kami) siapkan|"
    r"kisaran biayanya|(?:yang tadi|pengurusan tadi) (?:kira kira )?habis berapa"
    r")(?: please| per (?:favore|cortesia)| più o meno| in tutto)?$"
)
_ACCOUNTING_ENTRY = re.compile(
    r"\b(?:account for|record|post|reconcile|book(?! (?:a |the )?payments? "
    r"(?:plans?|down|towards?|instal+ments?)\b))\b[^.?!;]{0,60}?\bpayments?\b"
    r"(?=[^.?!;]{0,45}\breceipts?\b)",
    re.I,
)
_QUOTE_REQUEST = re.compile(
    r"\b(?:what(?:'s| is| would be) (?:your|the|a) service quote for|"
    r"(?:what(?:'s| is| would be) (?:your|the|a|bali zero's) (?:service )?quote for|"
    r"(?:(?:could|would|can|will) you (?:please )?|please |(?:can|could) (?:i|we) )"
    r"(?:(?:send(?: over)?|give|provide|prepare|get)(?: us| me)? (?:a |your )?(?:service )?quote|"
    r"quote(?: us| me)?) (?:for|to)) (?:\w+ ){0,8}(?:pt ?pma|kitas|kitap|visa|"
    r"company (?:formation|incorporation|registration|setup)|"
    r"(?:setting up|incorporating|forming) (?:a |my |our )?company(?=$| (?:in|for|please)\b))|"
    r"minta penawaran jasa|quanto (?:mi |ci )?(?:preventivate|quotate))\b"
)


# A budget is not necessarily a service price. Only use these patterns
# with a referent in this turn and a concrete service in the preceding one.
_SET_ASIDE = re.compile(
    r"\b(?:"
    r"(?:what(?: (?:sort|kind) of budget)?|how much) (?:(?:should|would|do) (?:i|we)|(?:i|we) (?:should|would|need to|ought to)) "
    r"(?:need to )?(?:put|set) aside (?:to get |for )(?:all |the whole )?"
    r"(?:that|this|it|thing|the paperwork)(?: all)?(?: sorted| done| handled| set up)?|"
    r"(?:quanto|che (?:cifra|budget)) (?:(?:mi|ci) (?:conviene|consigliate di)|"
    r"dovrei|dovremmo|devo|dobbiamo) mettere (?:da parte|a budget|in conto)"
    r"(?: per (?:sistemare|sbrigare|concludere|chiudere|portare a (?:termine|casa)|"
    r"arrivare (?:fino )?in fondo)(?: (?:la|il|tutt[oa]|quest[ao]|quell[ao]|a|con)){0,4}"
    r"(?: (?:cosa|pratica|faccenda|risultato|tutto)(?: di cui parlavamo)?)?)?|"
    r"(?:quanto|che cifra) (?:\w+ ){0,4}(?:costare|costerebbe|viene|verrebbe) "
    r"(?:tutto )?(?:quello|quella pratica|il servizio) (?:di cui (?:parlavamo|abbiamo (?:appena )?parlato)|che abbiamo (?:appena )?discusso)(?: prima)?|"
    r"(?:what(?: would| will) (?:it|that)|what (?:it|that)'ll|how much would that) "
    r"(?:run (?:me|us)|come to)(?: all in| all told)?"
    r")(?: please| roughly| in tutto| più o meno)?$"
)
_DISCUSSION = re.compile(
    r"\b(?:what (?:we |i |you )(?:just )?(?:discussed|talked about)|"
    r"(?:option|service|help|application|bit) (?:we|i) (?:just )?(?:discussed|talked about)|"
    r"(?:for |handle |care of |get )(?:that|it)(?: for me| handled| sorted| done)?|"
    r"the whole thing set (?:me|us) back)(?: please| all told)?$"
)
_COST_CUE = re.compile(
    r"\b(?:charge|cost(?:s| wise)?|price|fees?|"
    r"set (?:me|us) back|run (?:me|us))\b"
)
_ID_COST = re.compile(
    r"\b(?:(?:kena|habis(?:nya)?|ongkosnya|biayanya|jatuhnya|bayar|nyisihin)"
    r"(?: kira kira)? berapa(?:an)?|"
    r"(?:dana|duit|biaya|anggaran|budget|bujet) (?:yang perlu (?:kami |saya )?siapkan )?(?:berapa|segede apa)|"
    r"berapa (?:dana|duit|biaya|anggaran|budget|bujet) yang perlu (?:kami |saya )?(?:di)?siapkan)"
    r"(?: (?:biar|sampai|buat) (?:urusan tadi beres|beres|kelar|beresin yang tadi))?"
    r"(?: (?:ya|nih|sih|kak|mbak|dong|kira kira)){0,3}$"
)
_ID_REFERENCE = re.compile(
    r"\b(?:(?:yang|urusan|proses|layanan|jasa) (?:kita |kami )?(?:obrolin |bahas )?"
    r"(?:tadi|barusan)|(?:urusan|proses|sampai) (?:tadi )?(?:kelar|beres|tuntas))\b"
)
_COURTESY = re.compile(
    r"(?:[.!?,]\s*|\s+)(?:thanks(?: a (?:lot|bunch))?|thank you(?: very much)?|cheers|"
    r"grazie(?: mille| di cuore| ancora| in anticipo)?|(?:makasih|terima kasih)(?:,? ya| sebelumnya| banyak)?)(?:[.!,\s]*)$",
    re.I,
)


def _budget_continuation(text: str) -> bool:
    """Do not treat time or count units as an indirect service estimate."""
    if re.search(
        r"\b(?:days?|hours?|weeks?|minutes?|months?|years?|seconds?|tempo|giorn[oi]|mes[ei]|"
        r"ann[oi]|or[ae]|minut[oi]|settiman[ae]|trimestr[ei]|detik|menit|hari|jam|minggu|pekan|bulan|bln|tahun|thn|orang|kali|lama(?:nya)?)\b",
        text,
    ):
        return False
    # Do not carry the earlier service across a new topic in the same turn.
    if re.search(
        r"\b(?:when|planning|buy(?:ing)?|rent(?:ing)?|holiday|vacation|flight|hotel|"
        r"vacanza|viaggio|liburan|instead|switching|different topic)\b",
        text,
    ):
        return False
    return bool(
        _SET_ASIDE.search(text)
        or (
            re.search(r"\b(?:what|how much)\b", text)
            and not re.search(
                r"\b(?:in charge|what if|employer|sponsor|paying|already paid)\b", text
            )
            and _COST_CUE.search(text)
            and _DISCUSSION.search(text)
        )
        or (_ID_COST.search(text) and _ID_REFERENCE.search(text))
    )


def price_category(query: str, history: list[dict] | None) -> str | None:
    """Use explicit categories first and inherit only on a short price continuation."""
    continuation = _COURTESY.sub("", query.strip()) if len(query) <= 256 else query
    normalized = " ".join(re.findall(r"[\w']+", continuation.casefold().replace("’", "'")))
    followup = _FOLLOWUP.fullmatch(normalized)
    # Price cues introduced here must not turn a duration or count into
    # a quote. Preserve any independent price question in the same turn.
    reference_terms = re.sub(
        r"\bberapa (?:lama|detik|menit|jam|hari|minggu|bulan|tahun|orang|kali)\b", " ", normalized
    )
    can_refer = (
        len(normalized) <= 140
        and not re.search(r"[?!;.]\s*\w", re.sub(r"^thanks[.!]\s*", "", continuation, flags=re.I))
        and not _NEGATED.search(normalized)
        and not _PUBLIC_FEE.search(normalized)
        and not re.search(
            r"\b(?:durare|durata|tempo|quanto ci vuole|how long|berapa lama)\b", normalized
        )
        and not re.search(
            r"\b(?:instead|rather than|not that|not this|non quel|bukan yang)\b", normalized
        )
    )
    referring = can_refer and _SERVICE_REFERENCE.search(normalized)
    indirect = (
        can_refer
        and not re.search(
            r"\b(?:quanto (?:mi |ci )?vuole|how (?:long|soon)|berapa (?:lama|hari)|"
            r"not asking|don't need|don't want|non chiedo|bukan)\b",
            normalized,
        )
        and (_INDIRECT_COST.search(reference_terms) or _budget_continuation(normalized))
    )
    terms = _NON_QUOTE.sub(" ", _PUBLIC_FEE.sub(" ", " ".join(query.split())))
    if (
        _BOOKKEEPING.search(query)
        and (
            not _SERVICE["business_setup"].search(query)
            or re.search(r"\b(?:record|ledger|bookkeeping|registrare|mencatat)\b", query, re.I)
        )
        and _AMOUNT.search(query)
        and not re.search(
            r"\b(?:visa|kitas|kitap|pt\s*pma|instalments?|installments?)\b", query, re.I
        )
    ):
        terms = re.sub(r"[$€]|\bpayments?\b", " ", terms, flags=re.I)
    terms = _ACCOUNTING_ENTRY.sub(lambda m: re.sub(r"payments?$", " ", m[0], flags=re.I), terms)
    # "Log in" and "enter Indonesia" do not imply a ledger entry. A
    # payment explicitly attached to a receipt can be booked in a ledger.
    if re.search(r"\bledger\b", terms, re.I):
        terms = re.sub(
            r"\bpayments?(?= (?:on|for|from|with|shown on|documented (?:by|on)) "
            r"(?:(?:a|the) )?receipt\b)",
            " ",
            terms,
            flags=re.I,
        )
    explicit = next((k for k, matcher in _SERVICE.items() if matcher.search(query)), None)
    if indirect and not explicit:
        prior = _prior_category(history, concrete=True)
        if prior:
            return prior
    if not (
        followup
        or (explicit and not _NEGATED.search(normalized) and _QUOTE_REQUEST.search(normalized))
        or has_pricing_intent(terms)
        or _EXTRA_PRICE_TERMS.search(terms)
        or (referring and _SERVICE_PRICE.search(reference_terms))
        or re.search(r"\b(?:commercial quote|penawaran (?:komersial|resmi))\b", terms, re.I)
        or (
            re.search(
                r"\bquanto (?:mi |ci )?chied(?:i|e|ete|esti|eresti|erete|erebbe|ereste) per\b",
                reference_terms,
            )
            and any(matcher.search(query) for matcher in _SERVICE.values())
        )
    ):
        return None
    if explicit:
        return explicit
    if followup or referring:
        return _prior_category(history) or "all"
    return "all"
