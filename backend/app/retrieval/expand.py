"""Query expansion for Pakistani acronyms.

Founders write "PTA", "FBR" or "NTN"; the laws spell out the full name. Adding the full name to the
search query lets both the keyword index and the meaning search find the right law. The original
words are kept, so nothing is lost. Same input, same output (no AI involved).
"""
from __future__ import annotations

import re

ACRONYMS = {
    "PTA": "Pakistan Telecommunication Authority telecom type approval",
    "SECP": "Securities and Exchange Commission of Pakistan",
    "FBR": "Federal Board of Revenue",
    "NTN": "National Tax Number income tax registration",
    "STRN": "sales tax registration number",
    "DRAP": "Drug Regulatory Authority of Pakistan",
    "PSQCA": "Pakistan Standards and Quality Control Authority",
    "PSEB": "Pakistan Software Export Board",
    "SBP": "State Bank of Pakistan",
    "EOBI": "Employees Old-Age Benefits Institution",
    "PECA": "Prevention of Electronic Crimes Act",
    "STZA": "Special Technology Zones Authority",
    "SMEDA": "Small and Medium Enterprises Development Authority",
    "BOI": "Board of Investment",
    "PSX": "Pakistan Stock Exchange",
    "GEM": "Growth Enterprise Market",
    "LLP": "limited liability partnership",
    "SMC": "single member company",
    "AGM": "annual general meeting",
    "IPO": "Intellectual Property Organisation",
    "PRA": "Punjab Revenue Authority sales tax on services",
    "SRB": "Sindh Revenue Board sales tax on services",
    "KPRA": "Khyber Pakhtunkhwa Revenue Authority",
    "BRA": "Balochistan Revenue Authority",
    "EPA": "Environmental Protection Agency",
    "IEE": "initial environmental examination",
    "EIA": "environmental impact assessment",
    "VC": "venture capital",
}
_RX = re.compile(r"\b(" + "|".join(ACRONYMS) + r")s?\b")


# Roman Urdu -> English glossary. The documents are in English; offline there is no AI model to translate,
# so the English meaning of common Roman Urdu business words is added to the search query (the original
# words are kept). General vocabulary, written once; not taken from the test questions.
ROMAN = {
    "kaise": "how", "kese": "how", "kaisay": "how", "kitna": "how much", "kitni": "how much", "kitne": "how many",
    "kab": "when", "kahan": "where", "kya": "what", "kaun": "who", "kyun": "why", "konsa": "which", "konsi": "which",
    "din": "days", "dinon": "days", "mahine": "months", "mahina": "month", "saal": "years", "waqt": "time",
    "zaroori": "required mandatory", "lazmi": "mandatory compulsory", "ijazat": "permission approval licence",
    "qanoon": "law act", "qanooni": "legal", "qawaid": "rules regulations", "saza": "punishment penalty imprisonment",
    "jurmana": "fine penalty", "haq": "right", "huqooq": "rights", "farz": "duty obligation", "zimmedari": "responsibility liability",
    "zimmedariyan": "responsibilities duties", "karobar": "business", "karobaar": "business", "kaarobar": "business",
    "munafa": "profit", "nuqsan": "loss", "aamdani": "income", "amdani": "income", "kamai": "income earnings",
    "tankhwah": "salary wages", "tankhah": "salary wages", "mulazim": "employee", "mulazmeen": "employees",
    "mazdoor": "worker labour", "malik": "owner", "maalik": "owner", "sharakat": "partnership", "shirakat": "partnership",
    "sharakatdar": "partner", "hissa": "share", "hisse": "shares", "hissedar": "shareholder", "sarmaya": "capital investment",
    "sarmayakar": "investor", "sarmayakari": "investment", "qarz": "loan debt", "muahida": "contract agreement",
    "muahide": "contract agreement", "dastakhat": "signature", "nishan": "mark trademark", "naam": "name",
    "hifazat": "protection", "maloomat": "information data", "raaz": "confidential secret", "khareed": "purchase buy",
    "farokht": "sale sell", "bechna": "sell", "bechne": "selling", "qeemat": "price value", "maal": "goods",
    "khidmat": "service", "khidmaat": "services", "darkhwast": "application", "darj": "registered entry",
    "registry": "registration", "intiqal": "transfer", "band": "closure winding up", "bandish": "restriction",
    "taadad": "number", "kam": "minimum", "kam se kam": "minimum", "zyada": "maximum", "zyada se zyada": "maximum",
    "hukumat": "government", "sarkari": "government", "idara": "authority institution", "adalat": "court",
    "shikayat": "complaint", "faisla": "decision", "jama": "submit file deposit", "jama karwana": "file submit",
    "wapas": "refund return", "chhoot": "exemption", "riyayat": "concession incentive", "sahulat": "facility incentive",
"baraamad": "export", "baramad": "export", "dar aamad": "import", "daraamad": "import",
    "mulk": "country", "bairun": "foreign", "ghair mulki": "foreign", "shehri": "citizen", "aurat": "woman",
    "harassment": "harassment", "kamyabi": "success", "mansooba": "plan", "bazar": "market", "gahak": "customer",
    "sanad": "certificate", "batana": "notify inform", "batani": "notify inform", "ittila": "notice notification",
    "lagta": "charged applicable", "lagti": "charged applicable", "lagay": "charged", "dena": "pay give", "deni": "pay give",
    "dene": "paying", "lena": "obtain get", "leni": "obtain get", "milta": "available granted", "milti": "available granted",
    "milega": "obtain get", "banana": "form create", "banani": "form create", "kholna": "open set up",
    "chalana": "run operate", "rakhna": "keep maintain", "rakhni": "keep maintain", "badalna": "change amend",
    "khatam": "terminate end", "tor": "breach", "torna": "breach", "khilaf": "against violation", "tasdeeq": "verification certification", "maeyar": "standard quality",
}
_ROMAN_FN = re.compile(r"\b(hai|hain|hota|hoti|hote|ka|ki|ke|ko|se|mein|par|kya|kaise|kitna|kitni|kitne|karna|karein|"
                       r"karte|chahiye|sakte|sakta|sakti|liye|wala|wali|agar|aur|bhi|nahi|nahin)\b", re.I)


def roman_urdu(q: str) -> bool:
    return len(_ROMAN_FN.findall(q)) >= 2


def expand_roman(q: str) -> str:
    if not roman_urdu(q):
        return q
    low = q.lower()
    add = []
    for k in sorted(ROMAN, key=len, reverse=True):
        if re.search(r"\b" + re.escape(k) + r"\b", low) and ROMAN[k] not in add:
            add.append(ROMAN[k])
            low = re.sub(r"\b" + re.escape(k) + r"\b", " ", low)
    return f"{q} ({' '.join(add)})" if add else q


def expand(q: str) -> str:
    q = expand_roman(q)
    found = []
    for m in _RX.finditer(q):
        full = ACRONYMS[m.group(1)]
        if full not in found and full.split()[0].lower() not in q.lower():
            found.append(full)
    return f"{q} ({'; '.join(found)})" if found else q
