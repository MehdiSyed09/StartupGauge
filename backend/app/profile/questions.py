"""The onboarding questions a founder answers once, when they sign up.

Why these ten: each answer changes what StartupGauge tells the founder.
  sector + description  -> which specialist agents and documents matter
  stage + funding       -> funding advice, investor rules, pitch-deck help
  legal form            -> company law duties (directors, filings) or how to register
  location              -> provincial rules (consumer protection, sales tax on services)
  team size             -> labour and social security duties
  customers             -> consumer protection, exports, foreign exchange
  activities            -> data protection, payments, product standards, DRAP, PTA, customs
  goals                 -> what we suggest first and which questions we recommend
Every option has a short machine key; the backend matches the keys against its rules table.
"""
from __future__ import annotations

SECTORS = {
    "software": "Software, apps or IT services",
    "saas": "Software as a service (SaaS)",
    "ecommerce": "Online store or marketplace",
    "fintech": "Payments, lending or other financial services",
    "health": "Health, fitness or medical",
    "hardware": "Electronics or smart devices (for example wearables)",
    "food": "Food, drinks or restaurants",
    "education": "Education or training",
    "manufacturing": "Manufacturing or industrial products",
    "agriculture": "Agriculture or livestock",
    "logistics": "Transport, delivery or logistics",
    "media": "Media, gaming or entertainment",
    "services": "Professional services or consulting",
    "other": "Something else",
    "not_sure": "Not sure",
}

STAGES = {
    "idea": "Idea stage",
    "building": "Building the first version",
    "launched": "Launched, with first customers",
    "growing": "Growing revenue",
    "scaling": "Scaling up or expanding abroad",
    "not_sure": "Not sure",
}

FUNDING_NOW = {
    "self": "Our own money",
    "friends_family": "Friends and family",
    "revenue": "Our own revenue",
    "grant": "A grant, competition or incubator",
    "angel": "Angel investors",
    "vc": "Venture capital",
    "loan": "A bank or microfinance loan",
    "not_sure": "Not sure",
}

RAISE_PLAN = {
    "no": "Not planning to raise",
    "6m": "Yes, in the next 6 months",
    "12m": "Yes, in the next 12 months",
    "loan": "Planning to take a loan",
    "not_sure": "Not sure",
}

LEGAL_FORMS = {
    "not_registered": "Not registered yet",
    "sole_proprietor": "Sole proprietor (just me)",
    "partnership": "Partnership",
    "llp": "Limited liability partnership (LLP)",
    "smc": "Single member company",
    "private_limited": "Private limited company",
    "public_company": "Public company",
    "not_sure": "Not sure",
}

PROVINCES = {
    "punjab": "Punjab", "sindh": "Sindh", "kp": "Khyber Pakhtunkhwa", "balochistan": "Balochistan",
    "ict": "Islamabad Capital Territory", "gb": "Gilgit-Baltistan", "ajk": "Azad Jammu and Kashmir",
    "not_sure": "Not sure",
}

TEAM_SIZES = {"1": "Only me", "2_4": "2 to 4 people", "5_9": "5 to 9 people", "10_49": "10 to 49 people",
              "50_plus": "50 or more", "not_sure": "Not sure"}

CUSTOMERS = {
    "consumers": "People in Pakistan",
    "businesses": "Businesses in Pakistan",
    "government": "Government departments",
    "abroad": "Customers outside Pakistan",
    "not_sure": "Not sure",
}

ACTIVITIES = {
    "personal_data": "Collects customers' personal information (names, phone numbers, addresses)",
    "health_data": "Collects health or fitness data",
    "online_payments": "Takes payments online or holds customers' money",
    "online_platform": "Runs a website or app that the public uses",
    "physical_products": "Sells physical products",
    "imports": "Imports goods or parts",
    "manufactures": "Makes or assembles products",
    "wireless": "Sells devices with Bluetooth, Wi-Fi or a SIM",
    "food_medicine": "Sells food, medicine, supplements or cosmetics",
    "uses_ai": "Uses AI in the product",
    "employees": "Has employees or plans to hire soon",
    "exports_services": "Sells software or services to clients abroad",
    "not_sure": "Not sure",
}

GOALS = {
    "register": "Registering the business correctly",
    "tax": "Understanding tax",
    "compliance": "Laws, licences and standards for my product",
    "investors": "Finding investors",
    "pitch": "Building a pitch deck",
    "market": "Market research and growth",
    "not_sure": "Not sure yet",
}

QUESTIONS = [
    {"id": "startup_name", "type": "text", "title": "What is your startup called?",
     "help": "Leave it blank if you have not picked a name yet.", "required": False, "max": 80},
    {"id": "sector", "type": "single", "title": "Which area does your startup work in?",
     "help": "Pick the closest match. You can describe it in your own words next.", "options": SECTORS, "required": True},
    {"id": "description", "type": "textarea", "title": "In one or two sentences, what do you sell and to whom?",
     "help": "Example: We sell a fitness band that tracks heart rate and sleep, with a mobile app, to young professionals in Lahore.",
     "required": True, "max": 400},
    {"id": "stage", "type": "stage", "title": "Where is your startup today, and how is it funded?",
     "help": "This tells us whether to focus on getting started, on growth, or on raising money.",
     "options": STAGES, "funding_options": FUNDING_NOW, "raise_options": RAISE_PLAN, "required": True},
    {"id": "legal_form", "type": "single", "title": "How is your business set up legally right now?",
     "help": "Choose \"Not sure\" if you have not decided. We will explain the options.", "options": LEGAL_FORMS, "required": True},
    {"id": "location", "type": "location", "title": "Where is your business based?",
     "help": "Some rules, like sales tax on services and consumer protection, depend on the province.",
     "options": PROVINCES, "required": True},
    {"id": "team_size", "type": "single", "title": "How many people work in the startup, including founders?",
     "help": "Labour and social security rules depend on the number of workers.", "options": TEAM_SIZES, "required": True},
    {"id": "customers", "type": "multi", "title": "Who are your customers?", "help": "Tick all that apply.",
     "options": CUSTOMERS, "required": True},
    {"id": "activities", "type": "multi", "title": "Which of these does your business do?",
     "help": "Tick all that apply. These decide which laws and standards you need to check.", "options": ACTIVITIES,
     "required": False},
    {"id": "goals", "type": "multi", "title": "What do you want help with first?", "help": "Pick up to three.",
     "options": GOALS, "required": True, "max_choices": 3},
]


# ------------------------------------------------------------------ Module 1: the 4-step form (+ investors)
# The ten questions above stay exactly as they are (the rules table reads them). Module 1 groups them into
# the guide's 4 steps and adds the guide's extra fields. Every choice list has "Not sure".
YES_NO = {"yes": "Yes", "no": "No", "not_sure": "Not sure"}
CUSTOMER_LOCATIONS = {"pakistan": "Pakistan", "eu": "European Union", "uk": "United Kingdom", "us": "United States",
                      "gulf": "Gulf countries", "other": "Other countries", "not_sure": "Not sure"}
DATA_COLLECTED = {"none": "No personal data", "contact": "Contact details (name, phone, email, address)",
                  "cnic": "CNIC or other ID numbers", "payment": "Payment details", "health": "Health data",
                  "children": "Children's data", "location": "Location", "not_sure": "Not sure"}
DATA_STORAGE = {"pakistan": "On servers in Pakistan", "cloud_abroad": "Cloud servers abroad (for example AWS, Google, Azure)",
                "both": "Both", "not_sure": "Not sure"}
MARKETING_BUDGET = {"none": "Nothing yet", "under_25k": "Under PKR 25,000 a month", "25k_100k": "PKR 25,000 to 100,000 a month",
                    "100k_500k": "PKR 100,000 to 500,000 a month", "over_500k": "Over PKR 500,000 a month", "not_sure": "Not sure"}
TOP_NEEDS = {"legal": "Legal", "research": "Research", "marketing": "Marketing", "investors": "Investors", "not_sure": "Not sure"}
INVESTOR_TYPES = {"angel": "Angel investor", "vc": "Venture capital (VC)", "accelerator": "Accelerator or incubator",
                  "not_sure": "Not sure"}
INVESTOR_WANTS = {"money": "Money only", "mentoring": "Mentoring", "network": "Network and introductions",
                  "follow_on": "Follow-on funding", "not_sure": "Not sure"}
EQUITY_RANGES = {"under_5": "Under 5%", "5_10": "5% to 10%", "10_20": "10% to 20%", "over_20": "Over 20%", "not_sure": "Not sure"}
INVESTOR_ORIGIN = {"local": "Local (Pakistan)", "foreign": "Foreign", "either": "Either", "not_sure": "Not sure"}

NEW_QUESTIONS = [
    {"id": "secp_incorporated", "type": "single", "title": "Is the business incorporated with the SECP?", "options": YES_NO,
     "required": True, "help": "SECP (Securities and Exchange Commission of Pakistan) registers companies. Sole proprietors and most partnerships are not incorporated."},
    {"id": "has_ntn", "type": "single", "title": "Does the business have an NTN?", "options": YES_NO, "required": True,
     "help": "NTN is the National Tax Number from the FBR. You get it by registering on the FBR's IRIS portal."},
    {"id": "pseb_registered", "type": "single", "title": "Is the business registered with PSEB?", "options": YES_NO, "required": True,
     "help": "PSEB (Pakistan Software Export Board) registers IT and software companies, which can then get lower tax on IT exports."},
    {"id": "sells_abroad", "type": "single", "title": "Do you sell services to clients outside Pakistan?", "options": YES_NO,
     "required": True, "help": "For example software work for a client in the UK, paid into a Pakistani bank."},
    {"id": "customer_locations", "type": "multi", "title": "Where are your customers?", "options": CUSTOMER_LOCATIONS,
     "required": True, "help": "Tick all that apply. Customers in the EU or UK can bring in GDPR."},
    {"id": "data_collected", "type": "multi", "title": "Which personal data do you collect?", "options": DATA_COLLECTED,
     "required": True, "help": "Tick all that apply. This decides which data protection rules matter for you."},
    {"id": "data_storage", "type": "single", "title": "Where is that data stored?", "options": DATA_STORAGE, "required": True,
     "help": "Storing data abroad can bring extra rules on moving data out of Pakistan."},
    {"id": "online_payments", "type": "single", "title": "Do you take payments online?", "options": YES_NO, "required": True,
     "help": "Cards, JazzCash, Easypaisa, Raast or a payment gateway on your website or app."},
    {"id": "has_privacy_policy", "type": "single", "title": "Do you have a privacy policy?", "options": YES_NO, "required": True,
     "help": "A page that tells customers what data you collect and why."},
    {"id": "has_terms", "type": "single", "title": "Do you have terms of service?", "options": YES_NO, "required": True,
     "help": "The rules customers agree to when they use your product."},
    {"id": "raising_money", "type": "single", "title": "Are you raising money now?", "options": YES_NO, "required": True,
     "help": "If yes, tell us how much and by when."},
    {"id": "amount_needed", "type": "number", "title": "How much do you want to raise (PKR)?", "required": True,
     "show_if": {"raising_money": "yes"}, "help": "A number, for example 5000000 for 50 lakh."},
    {"id": "raise_by", "type": "date", "title": "By when?", "required": True, "show_if": {"raising_money": "yes"},
     "help": "A date in the future."},
    {"id": "marketing_budget_band", "type": "single", "title": "What is your monthly marketing budget?",
     "options": MARKETING_BUDGET, "required": True, "help": "A rough band is enough."},
]
INVESTOR_QUESTIONS = [
    {"id": "inv_amount_needed", "type": "number", "title": "How much funding do you need (PKR)?", "required": False,
     "help": "A number. Leave it blank if you are not sure."},
    {"id": "inv_stage", "type": "single", "title": "Which stage are you raising for?", "options": STAGES, "required": False,
     "help": "Usually the stage you are at now."},
    {"id": "investor_type", "type": "multi", "title": "Which kind of investor do you prefer?", "options": INVESTOR_TYPES,
     "required": False, "help": "Angels invest their own money early; VCs invest larger amounts later; accelerators give a small amount with training."},
    {"id": "wants_from_investor", "type": "multi", "title": "What do you want from an investor?", "options": INVESTOR_WANTS,
     "required": False, "help": "Tick all that apply."},
    {"id": "equity_range", "type": "single", "title": "How much of the company would you give for this round?",
     "options": EQUITY_RANGES, "required": False, "help": "Equity is the share of the company the investor gets."},
    {"id": "local_or_foreign", "type": "single", "title": "Local or foreign investor?", "options": INVESTOR_ORIGIN,
     "required": False, "help": "Foreign investment has extra State Bank of Pakistan steps."},
]
STEPS = [
    {"n": 1, "key": "business", "title": "Business",
     "fields": ["startup_name", "description", "sector", "stage", "location", "team_size"]},
    {"n": 2, "key": "registration", "title": "Registration",
     "fields": ["legal_form", "secp_incorporated", "has_ntn", "pseb_registered", "sells_abroad"]},
    {"n": 3, "key": "customers", "title": "Customers and data",
     "fields": ["customers", "customer_locations", "data_collected", "data_storage", "online_payments",
                "has_privacy_policy", "has_terms", "activities"]},
    {"n": 4, "key": "goals", "title": "Goals",
     "fields": ["goals", "raising_money", "amount_needed", "raise_by", "marketing_budget_band"]},
    {"n": 5, "key": "investors", "title": "Investors (optional)", "optional": True,
     "fields": [q["id"] for q in INVESTOR_QUESTIONS]},
]


def label(field: str, key: str) -> str:
    table = {"sector": SECTORS, "stage": STAGES, "funding_now": FUNDING_NOW, "raise_plan": RAISE_PLAN,
             "legal_form": LEGAL_FORMS, "province": PROVINCES, "team_size": TEAM_SIZES, "customers": CUSTOMERS,
             "activities": ACTIVITIES, "goals": GOALS, "customer_locations": CUSTOMER_LOCATIONS,
             "data_collected": DATA_COLLECTED, "data_storage": DATA_STORAGE, "marketing_budget_band": MARKETING_BUDGET,
             "top_needs": TOP_NEEDS, "investor_type": INVESTOR_TYPES, "wants_from_investor": INVESTOR_WANTS,
             "equity_range": EQUITY_RANGES, "local_or_foreign": INVESTOR_ORIGIN, "inv_stage": STAGES,
             **{k: YES_NO for k in ("secp_incorporated", "has_ntn", "pseb_registered", "sells_abroad", "online_payments",
                                    "has_privacy_policy", "has_terms", "raising_money")}}.get(field, {})
    return table.get(key, key)
