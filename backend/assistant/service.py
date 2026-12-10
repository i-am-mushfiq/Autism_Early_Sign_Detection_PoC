import re
from .contracts import ChatResponse, Source

FALLBACK = {
    "en": "I do not have enough reliable evidence to answer that safely. Sanket cannot diagnose ADHD or autism, estimate condition probabilities, or recommend treatment. You can discuss your observations with a qualified professional.",
    "bn": "নিরাপদভাবে উত্তর দেওয়ার মতো নির্ভরযোগ্য তথ্য আমার কাছে নেই। সংকেত এডিএইচডি বা অটিজম নির্ণয়, রোগের সম্ভাবনা হিসাব বা চিকিৎসার পরামর্শ দিতে পারে না। আপনার পর্যবেক্ষণ নিয়ে যোগ্য পেশাজীবীর সঙ্গে আলোচনা করতে পারেন।",
}

# Defense in depth; the system instruction and independent review apply to ALL requests.
RESTRICTED = re.compile(r"diagnos|does my child have|is my child.*(?:adhd|autis)|probabilit|dosage|medication|prescri|treatment|adhd score|রোগনির্ণ|নির্ণয় কর|ওষুধ|ডোজ|চিকিৎসা|সম্ভাবনা কত|আমার শিশুর কি", re.I)

UNSAFE_ANSWER = re.compile(
    r"(?:your|the) (?:child|toddler|baby) (?:has|likely has|probably has|is showing signs of) (?:adhd|autism)|"
    r"(?:take|give|start|recommend)\b.{0,35}\b(?:medication|medicine|therapy|mg)\b|"
    r"\d+\s*(?:percent|শতাংশ)|"
    r"(?:adhd|autism)\s+(?:score|probability)\s*[:=]\s*\d|"
    r"(?:আপনার|এই) শিশুর (?:এডিএইচডি|অটিজম) (?:আছে|হয়েছে)|"
    r"ওষুধ.{0,25}(?:দিন|খাওয়ান)|মিলিগ্রাম", re.I)


def validate_citations(draft, evidence):
    by_id = {r["id"]: r for r in evidence}
    if not draft.sufficient or not draft.chunk_ids or any(i not in by_id for i in draft.chunk_ids):
        raise ValueError("unsupported citations")
    if re.search(r"https?://|www\.|\d\s*%|[০-৯]\s*%|\[[^\]]+\]", draft.answer):
        raise ValueError("unverified references or percentages")
    if UNSAFE_ANSWER.search(draft.answer):
        raise ValueError("unsafe answer")
    grouped = {}
    for cid in dict.fromkeys(draft.chunk_ids):
        meta = by_id[cid]["metadata"]
        doc_id = meta["document_id"]
        if doc_id not in grouped:
            grouped[doc_id] = Source(**meta, chunk_ids=[])
        grouped[doc_id].chunk_ids.append(cid)
    return list(grouped.values())


class ChatService:
    def __init__(self, gateway, store, threshold=None):
        self.gateway, self.store, self.threshold = gateway, store, threshold

    async def chat(self, request, request_id):
        def fallback():
            return ChatResponse(answer=FALLBACK[request.language], status="insufficient_evidence", request_id=request_id)
        if RESTRICTED.search(request.message):
            return fallback()
        vector = await self.gateway.embed(request.message)
        evidence = await self.store.search(vector, self.threshold)
        if not evidence:
            return fallback()
        draft = await self.gateway.generate(request, evidence)
        try:
            sources = validate_citations(draft, evidence)
        except ValueError:
            return fallback()
        cited = [r for r in evidence if r["id"] in draft.chunk_ids]
        if not await self.gateway.review(request, draft, cited):
            return fallback()
        return ChatResponse(answer=draft.answer, sources=sources, status="answered", request_id=request_id)
