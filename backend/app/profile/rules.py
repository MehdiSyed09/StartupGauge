"""Rules table: which laws, registrations and standards to check, given a founder's profile.

Each rule says WHEN it applies (a test on the onboarding answers), WHICH agent's documents hold
the law, and WHAT to search for. The checklist never trusts the rule text alone: for every rule
it searches the knowledge base and shows the passage, section and page that back it up. If no
passage is found, the item is shown as "not found in our documents yet" instead of guessing.

kind:  "Required"    a legal duty for businesses like this one
       "Check"       may apply, depending on details the founder should confirm
       "Opportunity" a benefit or programme the founder may qualify for
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

TEAM_ORDER = ["1", "2_4", "5_9", "10_49", "50_plus"]


def team_at_least(p: dict, size: str) -> bool:
    t = p.get("team_size") or "1"
    return TEAM_ORDER.index(t) >= TEAM_ORDER.index(size) if t in TEAM_ORDER else False


def acts(p: dict) -> set:
    return set(p.get("activities") or [])


def custs(p: dict) -> set:
    return set(p.get("customers") or [])


def is_company(p: dict) -> bool:
    return p.get("legal_form") in ("smc", "private_limited", "public_company")


def raising(p: dict) -> bool:
    return p.get("raise_plan") in ("6m", "12m") or "investors" in (p.get("goals") or [])


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    why: str
    agent: str
    query: str
    kind: str
    when: Callable[[dict], bool]
    questions: tuple = field(default_factory=tuple)


RULES: list[Rule] = [
    # ---------------- setting up the business
    Rule("choose_structure", "Choose a legal structure and register the business",
         "A registered company or LLP can sign contracts, open a business bank account and take investment in its own name.",
         "legal", "incorporation of a company registration with the registrar memorandum and articles", "Check",
         lambda p: p.get("legal_form") in ("not_registered", "sole_proprietor", "not_sure", None, ""),
         ("Should my startup be a private limited company, a single member company or an LLP?",
          "What documents do I need to incorporate a company with SECP?")),
    Rule("registered_office", "Notify the registrar of your registered office",
         "Every company must have a registered office and tell the registrar where it is within a fixed time after incorporation.",
         "legal", "registered office of company notify the registrar within thirty days of incorporation", "Required",
         lambda p: is_company(p) or p.get("legal_form") in ("not_registered", "not_sure"),
         ("Within how many days must a company notify the registrar of its registered office?",)),
    Rule("directors", "Appoint the minimum number of directors",
         "Company law sets a minimum number of directors, and the number differs for single member and private companies.",
         "legal", "minimum number of directors of a company single member private", "Required",
         lambda p: is_company(p), ("How many directors does my company need?",)),
    Rule("agm_returns", "Hold the annual general meeting and file annual returns",
         "Companies must hold an annual general meeting and file returns with the registrar on time, or face penalties.",
         "legal", "annual general meeting within sixteen months of incorporation annual return", "Required",
         lambda p: p.get("legal_form") in ("private_limited", "public_company"),
         ("When must my company hold its first annual general meeting?",)),
    Rule("llp_duties", "Register and run the LLP correctly",
         "An LLP must be registered and keep its partners' agreement and filings up to date under the LLP Act.",
         "legal", "limited liability partnership incorporation document partners", "Required",
         lambda p: p.get("legal_form") == "llp", ("What are the main duties of an LLP in Pakistan?",)),
    Rule("partnership_registration", "Register the partnership firm",
         "Registering a partnership firm protects the partners' right to enforce contracts in court.",
         "legal", "registration of firms partnership effect of non-registration", "Check",
         lambda p: p.get("legal_form") == "partnership", ("What happens if my partnership firm is not registered?",)),
    # ---------------- tax
    Rule("ntn_income_tax", "Register for income tax (NTN) and file returns",
         "Businesses and their owners must register with FBR and file income tax returns every tax year.",
         "tax", "persons required to furnish a return of income tax year registration national tax number", "Required",
         lambda p: True, ("Does my startup need an NTN, and when is the income tax return due?",)),
    Rule("withholding", "Deduct withholding tax when you pay salaries and suppliers",
         "Employers and many businesses must deduct tax at source from salaries and some payments and deposit it with FBR.",
         "tax", "deduction of tax from salary employer withholding agent", "Check",
         lambda p: team_at_least(p, "2_4") or "employees" in acts(p),
         ("When do I have to deduct withholding tax from salaries?",)),
    Rule("sales_tax_goods", "Check sales tax registration for goods",
         "Businesses that make, import or supply taxable goods may need to register for sales tax.",
         "tax", "registration for sales tax manufacturer importer taxable supplies", "Check",
         lambda p: bool(acts(p) & {"physical_products", "imports", "manufactures", "food_medicine"})
         or p.get("sector") in ("hardware", "manufacturing", "food", "ecommerce"),
         ("Do I need to register for sales tax if I sell physical products?",)),
    Rule("sales_tax_services", "Check provincial sales tax on services",
         "Services are taxed by the provinces, so the revenue authority of your province decides whether you must register.",
         "tax", "sales tax on services registration provincial revenue authority", "Check",
         lambda p: p.get("sector") in ("software", "services", "education", "media", "logistics", "fintech", "ecommerce"),
         ("Do I have to pay sales tax on services in my province?",)),
    Rule("pseb", "Register with PSEB for IT export benefits",
         "IT and IT-enabled companies registered with the Pakistan Software Export Board can get tax and export benefits.",
         "tax", "PSEB registration benefits IT companies startups", "Opportunity",
         lambda p: p.get("sector") in ("software", "media") or "exports_services" in acts(p),
         ("How do I register my startup with PSEB, and what benefits do I get?",)),
    Rule("foreign_exchange", "Bring export earnings into Pakistan through banking channels",
         "Foreign exchange rules control how payments from customers abroad are received and kept.",
         "tax", "foreign exchange export proceeds repatriation State Bank", "Check",
         lambda p: "abroad" in custs(p) or "exports_services" in acts(p),
         ("How must I receive payments from clients outside Pakistan?",)),
    # ---------------- people
    Rule("eobi", "Register workers for old-age benefits (EOBI)",
         "Employers above the threshold in the EOBI Act must register and pay contributions for their workers.",
         "legal", "employer contributions insured person old-age benefits registration establishment", "Check",
         lambda p: team_at_least(p, "5_9") or "employees" in acts(p),
         ("Do I have to register my employees with EOBI, and how much do I contribute?",)),
    Rule("wages", "Pay wages on time and at least the minimum wage",
         "Wage laws set when wages must be paid, what can be deducted, and the minimum wage.",
         "legal", "payment of wages time of payment deductions minimum wages", "Required",
         lambda p: team_at_least(p, "2_4") or "employees" in acts(p),
         ("What are the rules on paying salaries on time and deductions?",)),
    Rule("harassment_code", "Adopt a workplace harassment code and inquiry committee",
         "Employers must display a code of conduct against harassment and set up an inquiry committee.",
         "legal", "code of conduct inquiry committee harassment workplace employer", "Required",
         lambda p: team_at_least(p, "2_4") or "employees" in acts(p),
         ("What must an employer do under the workplace harassment law?",)),
    Rule("shops_establishments", "Follow working hours and leave rules for shops and offices",
         "Shops and commercial establishments have rules on opening hours, working hours, holidays and leave.",
         "legal", "shops and establishments working hours holidays leave commercial establishment", "Check",
         lambda p: team_at_least(p, "2_4") and p.get("sector") in ("ecommerce", "food", "services", "software", "health"),
         ("What working hours and leave rules apply to my office staff?",)),
    # ---------------- data, online and payments
    Rule("cybercrime_data", "Protect customer data and follow cybercrime law",
         "Unauthorised access, data misuse and some online content are offences; businesses holding personal data must protect it.",
         "digital", "unauthorized access to information system data offence prevention of electronic crimes", "Required",
         lambda p: bool(acts(p) & {"personal_data", "health_data", "online_platform", "online_payments"}),
         ("What does PECA say about protecting customer data?",)),
    Rule("data_governance", "Follow government data governance and cloud policies",
         "Federal policies set expectations on how data is classified, stored and shared, including use of cloud services.",
         "digital", "data classification storage sharing policy cloud", "Check",
         lambda p: bool(acts(p) & {"personal_data", "health_data"}) or "government" in custs(p),
         ("What do the national data governance and cloud policies expect from a startup?",)),
    Rule("e_contracts", "Make online contracts and e-signatures valid",
         "Electronic documents and signatures are legally recognised, which matters for online sign-ups and orders.",
         "digital", "electronic signature legal recognition electronic documents requirement", "Check",
         lambda p: bool(acts(p) & {"online_platform", "online_payments"}) or p.get("sector") in ("ecommerce", "fintech"),
         ("Are online agreements and electronic signatures valid in Pakistan?",)),
    Rule("payment_systems", "Use or obtain a licence for payment services",
         "Payment systems and electronic fund transfers are regulated by the State Bank; holding customers' money needs care.",
         "digital", "payment system operator licence State Bank electronic fund transfer", "Required",
         lambda p: "online_payments" in acts(p) or p.get("sector") == "fintech",
         ("Do I need a State Bank licence to take payments in my app?",)),
    Rule("ai_policy", "Check the national AI policy and AI risk practices",
         "Pakistan's AI policy and international AI risk frameworks describe responsible use of AI in products.",
         "standards", "artificial intelligence risk management governance responsible use", "Check",
         lambda p: "uses_ai" in acts(p), ("What should we do to use AI responsibly in our product?",)),
    Rule("cyber_security", "Secure your website or app",
         "Common web security risks and a basic cybersecurity framework help protect your product and users.",
         "standards", "web application security risks access control cybersecurity framework", "Check",
         lambda p: bool(acts(p) & {"online_platform", "online_payments", "personal_data"}) or p.get("sector") in ("software", "fintech"),
         ("What are the most common security risks for a web app?",)),
    # ---------------- products and standards
    Rule("consumer_protection", "Follow consumer protection rules",
         "Consumers have rights on product quality, refunds and honest information; provinces have their own laws.",
         "legal", "consumer rights defective product refund liability manufacturer", "Required",
         lambda p: "consumers" in custs(p),
         ("What are my duties to customers under consumer protection law?",)),
    Rule("product_standards", "Check PSQCA standards for your products",
         "Some products must meet Pakistan standards before they are sold, checked by PSQCA.",
         "standards", "Pakistan Standards and Quality Control Authority standards conformity mark", "Check",
         lambda p: bool(acts(p) & {"physical_products", "manufactures"}) or p.get("sector") in ("hardware", "manufacturing", "food"),
         ("Does my product need to meet PSQCA standards?",)),
    Rule("medical_devices", "Check whether DRAP treats your device as a medical device",
         "Devices that diagnose, monitor or treat health conditions may need DRAP registration; general fitness products may not.",
         "standards", "medical device registration establishment licence classification", "Check",
         lambda p: p.get("sector") == "health" or "health_data" in acts(p) and p.get("sector") == "hardware",
         ("Does a fitness band that measures heart rate count as a medical device under DRAP?",)),
    Rule("drug_food", "Check DRAP or Halal rules for food, medicine and cosmetics",
         "Medicines and some health products are regulated by DRAP, and Halal certification has its own authority.",
         "standards", "registration of drugs therapeutic goods halal certification", "Check",
         lambda p: "food_medicine" in acts(p) or p.get("sector") == "food",
         ("Do I need DRAP registration or Halal certification for my product?",)),
    Rule("telecom_devices", "Check telecom approval for wireless devices",
         "Devices that use radio, Bluetooth, Wi-Fi or SIMs fall under the telecom regulator's approval rules.",
         "digital", "telecommunication equipment approval Authority licence radio", "Check",
         lambda p: "wireless" in acts(p), ("Do Bluetooth or SIM devices need approval from PTA before sale?",)),
    Rule("customs_imports", "Pay customs duty and clear imported goods",
         "Imported goods and parts must be declared and duties paid at customs.",
         "tax", "goods imported customs duty declaration clearance", "Required",
         lambda p: "imports" in acts(p), ("What customs steps apply when I import parts for my product?",)),
    Rule("environment", "Check environmental approvals for manufacturing",
         "Projects that may affect the environment need an initial environmental examination or assessment.",
         "standards", "initial environmental examination environmental impact assessment project approval", "Check",
         lambda p: "manufactures" in acts(p) or p.get("sector") == "manufacturing",
         ("Does my manufacturing unit need an environmental approval?",)),
    # ---------------- brand and ideas
    Rule("trade_mark", "Register your brand name as a trade mark",
         "A registered trade mark gives you the right to stop others from using your brand name or logo.",
         "legal", "registration of trade mark application exclusive right", "Check", lambda p: True,
         ("How do I register a trade mark for my brand?",)),
    Rule("copyright_patents", "Protect your software, designs and inventions",
         "Copyright protects code and content automatically; patents and design registration protect inventions and designs.",
         "legal", "copyright in a computer programme or literary work and its term of protection", "Check",
         lambda p: p.get("sector") in ("software", "hardware", "media", "manufacturing", "health"),
         ("How long does copyright last, and should I patent my product?",)),
    # ---------------- funding
    Rule("raising_equity", "Follow securities rules when you raise money",
         "Offering shares to investors is regulated; private offers to a few investors are treated differently from public offers.",
         "funding", "offer of securities to the public prospectus private placement", "Check", raising,
         ("What rules apply when my startup sells shares to investors?",)),
    Rule("foreign_investors", "Check the rules for foreign investors",
         "Foreign investment is protected by law, and the Board of Investment helps foreign investors.",
         "funding", "foreign investment protection repatriation Board of Investment", "Check",
         lambda p: raising(p) and (p.get("stage") in ("growing", "scaling") or "abroad" in custs(p)),
         ("What protections do foreign investors get in Pakistan?",)),
    Rule("gem_board", "Consider the PSX GEM board when you grow",
         "The Growth Enterprise Market board lets growing companies raise money on the stock exchange with lighter rules.",
         "funding", "Growth Enterprise Market board listing requirements", "Opportunity",
         lambda p: p.get("stage") in ("growing", "scaling"), ("Can my startup list on the PSX GEM board?",)),
    Rule("startup_fund", "Apply to startup funds and programmes",
         "Government-backed programmes such as Ignite's Pakistan Startup Fund support early-stage startups.",
         "funding", "Pakistan Startup Fund equity free funding startups", "Opportunity",
         lambda p: p.get("stage") in ("idea", "building", "launched") or raising(p),
         ("How much funding can the Pakistan Startup Fund provide?",)),
    Rule("tech_zones", "Look at special technology zones",
         "Special technology zones offer tax and other incentives to technology businesses that set up in them.",
         "funding", "special technology zone incentives developers enterprises", "Opportunity",
         lambda p: p.get("sector") in ("software", "hardware", "media", "fintech"),
         ("What incentives do special technology zones give to tech startups?",)),
]

RULES_BY_ID = {r.id: r for r in RULES}


def match(profile: dict) -> list[Rule]:
    out = []
    for r in RULES:
        try:
            if r.when(profile):
                out.append(r)
        except Exception:  # noqa: BLE001  - a missing answer never breaks the checklist
            continue
    order = {"Required": 0, "Check": 1, "Opportunity": 2}
    return sorted(out, key=lambda r: order[r.kind])
