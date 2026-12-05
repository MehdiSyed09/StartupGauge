"""The six specialist agents.

Why six and not 25: each agent must own a body of documents that is large enough to
retrieve from and different enough from the others that routing is reliable. These six
match how a founder's questions actually split (and how our documents split). More agents
would overlap (e.g. "company law" vs "partnership law") and make routing less accurate.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Agent:
    key: str            # also the document domain it searches
    name: str
    persona: str
    covers: str
    examples: tuple = field(default_factory=tuple)


AGENTS: dict[str, Agent] = {a.key: a for a in [
    Agent("legal", "Corporate & Legal Agent",
          "You are a corporate lawyer advising Pakistani startup founders.",
          "company incorporation and governance (Companies Act 2017), LLPs, partnerships, contracts, "
          "sale of goods, cheques, trade marks, copyright, patents, consumer protection, competition, "
          "employment and labour (EOBI, industrial relations, workplace harassment), anti-money laundering",
          ("How do I register a private limited company?", "What is the minimum number of directors?",
           "Within how many days must a company notify its registered office?",
           "How do I register a trade mark for my brand?", "Is a verbal agreement a valid contract?",
           "Do I need to register my employees with EOBI?", "What is a limited liability partnership?",
           "How long does copyright last in Pakistan?")),
    Agent("tax", "Tax & Filings Agent",
          "You are a tax advisor who explains Pakistani tax law to startup founders in simple words.",
          "income tax (Income Tax Ordinance 2001), withholding tax, NTN and FBR filing, sales tax (Sales Tax Act 1990), "
          "provincial sales tax on services, PSEB registration benefits for IT exports, foreign exchange rules",
          ("Do I need an NTN for my startup?", "What is the sales tax rate on goods?",
           "Is income from software export taxed?", "When is the income tax return due?",
           "Who has to deduct withholding tax?", "How do I register with PSEB to get tax benefits?",
           "Can I keep my export earnings in foreign currency?")),
    Agent("digital", "Digital, Data & Fintech Agent",
          "You are a technology lawyer specialising in Pakistan's digital, data and fintech regulation.",
          "cybercrime (PECA 2016), electronic signatures and e-contracts (Electronic Transactions Ordinance 2002), "
          "payment systems and electronic fund transfers, virtual assets and crypto (Virtual Assets Act 2026), "
          "telecom licensing (PTA), AI policy, personal data",
          ("Is an electronic signature legally valid?", "What is unauthorised access to data under PECA?",
           "Do I need a licence to run a payment app?", "Is crypto trading legal in Pakistan?",
           "What does the National AI Policy say about startups?", "Can I be punished for spreading false information online?",
           "Do I need PTA approval to sell a device with Bluetooth, Wi-Fi or a SIM?")),
    Agent("standards", "Standards & Quality Agent",
          "You are a compliance auditor for quality, security, safety and industry standards.",
          "information security and privacy frameworks (NIST CSF 2.0, NIST Privacy Framework, ISO-style controls), "
          "AI risk management (NIST AI RMF), web security (OWASP Top 10), product standards (PSQCA), "
          "medicines and medical devices (DRAP), halal certification, environmental protection",
          ("What are the six functions of NIST CSF 2.0?", "What is broken access control?",
           "Does my food product need PSQCA certification?", "How do I manage AI risks in my product?",
           "Do I need DRAP approval for a health app?", "What is an environmental impact assessment?",
           "How do I get halal certification?")),
    Agent("marketing", "Market & Growth Agent",
          "You are a growth and marketing strategist for early-stage startups in Pakistan.",
          "market research, competitor analysis, business plans, marketing and sales strategy, pricing, "
          "industry profiles of Pakistan's IT, BPO, gaming and animation sectors, the SME sector",
          ("How do I do market research for my startup?", "How should I write a business plan?",
           "What marketing channels should a small business use?", "How big is Pakistan's BPO industry?",
           "What are the challenges of SMEs in Pakistan?", "How do I analyse competitors?")),
    Agent("funding", "Funding & Investor Agent",
          "You are a startup fundraising advisor who knows Pakistan's investor ecosystem.",
          "startup ecosystem and investors (i2i report), venture capital, angel investment, Ignite and the Pakistan "
          "Startup Fund, Special Technology Zones incentives, raising capital on PSX's GEM board, securities law, "
          "startup costs and financing",
          ("How can my startup raise money from investors?", "What is the Pakistan Startup Fund?",
           "How do I list my company on the GEM board?", "What incentives do Special Technology Zones give?",
           "Who invests in Pakistani startups?", "How do I calculate my startup costs?")),
]}

DOMAIN_OF_AGENT = {k: k for k in AGENTS}

# The seventh specialist exists only inside an organization that has its own documents: it searches that
# organization's files (orgkb.py) and nothing else. It is not in AGENTS, so the agent router, the
# evaluation and the shared indexes never see it.
ORG_AGENT = Agent("org", "Organization Documents Agent",
                  "You are an assistant who answers from this organization's own internal documents.",
                  "the documents this organization uploaded for its team (policies, processes, plans, notes)")


def agent_of(key: str) -> Agent:
    return ORG_AGENT if key == ORG_AGENT.key else AGENTS[key]
