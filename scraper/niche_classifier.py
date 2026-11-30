"""Normalize Chamber categories and business text into clean standardized niches."""

from __future__ import annotations

import re

NICHE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Restaurants & Dining", (
        r"\brestaurants?\b", r"\bdining\b", r"\bcafes?\b", r"\bcoffee\b", r"\bbaker(?:y|ies)\b",
        r"\bpizza\b", r"\bbistro\b", r"\bgrill\b", r"\btaverns?\b", r"\bpubs?\b",
        r"\bbrewer(?:y|ies)\b", r"\bwiner(?:y|ies)\b", r"\bdistiller(?:y|ies)\b",
        r"\bcatering\b", r"\bfood & beverage\b", r"\bfood service\b", r"\bsteakhouse\b",
        r"\bdiner\b", r"\bice cream\b",
    )),
    ("Healthcare & Medical", (
        r"\bhealth\b", r"\bhealthcare\b", r"\bmedical\b", r"\bhospitals?\b", r"\bclinics?\b",
        r"\bdental\b", r"\bdentists?\b", r"\borthodont\w*", r"\bchiropract\w*",
        r"\boptometr\w*", r"\bpharmac(?:y|ies)\b", r"\bphysicians?\b", r"\bdoctors?\b",
        r"\burgent care\b", r"\btherap(?:y|ies)\b", r"\bphysical therapy\b",
        r"\bbehavioral health\b", r"\bnursing\b", r"\bsenior care\b", r"\bhome care\b",
        r"\bhospice\b", r"\bveterinar\w*", r"\bvet\b", r"\banimal hospital\b",
    )),
    ("Home Services & Contractors", (
        r"\bcontractors?\b", r"\bconstruction\b", r"\bplumbing\b", r"\bplumbers?\b",
        r"\bhvac\b", r"\bheating\b", r"\bcooling\b", r"\belectric(?:al|ian)?\b",
        r"\broofing\b", r"\broofers?\b", r"\blandscap\w*", r"\blawn\b", r"\bpainting\b",
        r"\bremodel\w*", r"\bexcavat\w*", r"\bpaving\b", r"\bflooring\b", r"\bcarpentry\b",
        r"\bfencing\b", r"\btree service\b", r"\bpest control\b", r"\bcleaning\b",
        r"\bjanitorial\b", r"\bhandyman\b", r"\bbuilding materials\b", r"\bseptic\b",
    )),
    ("Automotive & Transportation", (
        r"\bauto\b", r"\bautomotive\b", r"\bcar wash\b", r"\bdetailing\b", r"\btires?\b",
        r"\bcollision\b", r"\bbody shop\b", r"\bmotors\b", r"\bdealerships?\b",
        r"\btrucking\b", r"\btowing\b", r"\blogistics\b", r"\btransport(?:ation)?\b",
        r"\bfreight\b", r"\bfleet\b",
    )),
    ("Real Estate & Property", (
        r"\breal estate\b", r"\brealtors?\b", r"\brealty\b", r"\bproperty management\b",
        r"\bapartments?\b", r"\bhousing\b", r"\btitle\b", r"\bmortgage\b",
        r"\bapprais\w*", r"\bself storage\b", r"\bstorage\b",
    )),
    ("Finance, Banking & Insurance", (
        r"\bbanks?\b", r"\bbanking\b", r"\bcredit unions?\b", r"\bfinancial\b",
        r"\bwealth\b", r"\binvestments?\b", r"\baccounting\b", r"\baccountants?\b",
        r"\bcpa\b", r"\btax(?:es)?\b", r"\bbookkeep\w*", r"\binsurance\b",
        r"\bpayroll\b", r"\blending\b",
    )),
    ("Legal Services", (
        r"\battorneys?\b", r"\blawyers?\b", r"\blaw firms?\b", r"\blaw offices?\b",
        r"\blegal\b", r"\bnotary\b", r"\bmediation\b",
    )),
    ("Marketing, Media & IT", (
        r"\bmarketing\b", r"\badvertising\b", r"\bmedia\b", r"\bgraphic design\b",
        r"\bweb design\b", r"\bwebsite\b", r"\bsoftware\b", r"\bit\b",
        r"\binformation technology\b", r"\bcomputers?\b", r"\bcyber\w*",
        r"\btelecom\w*", r"\bprinting\b", r"\bsignage\b", r"\bsigns\b",
        r"\bpublishing\b", r"\bnewspapers?\b", r"\bradio\b", r"\btelevision\b",
        r"\bbroadcast\w*", r"\bphotography\b", r"\bvideo\b", r"\bpromotional\b",
        r"\bscreen printing\b", r"\bpublic relations\b",
    )),
    ("Retail & Shopping", (
        r"\bretail\b", r"\bshopping\b", r"\bboutiques?\b", r"\bstores?\b", r"\bshops?\b",
        r"\bjewelry\b", r"\bflorists?\b", r"\bflowers?\b", r"\bgifts?\b",
        r"\bfurniture\b", r"\bappliances?\b", r"\bhardware\b", r"\bclothing\b",
        r"\bapparel\b", r"\bsporting goods\b", r"\bantiques?\b",
    )),
    ("Hospitality, Travel & Recreation", (
        r"\bhotels?\b", r"\bmotels?\b", r"\binns?\b", r"\bbed & breakfast\b",
        r"\blodging\b", r"\bresorts?\b", r"\btourism\b", r"\btravel\b",
        r"\bcampgrounds?\b", r"\bgolf\b", r"\bentertainment\b", r"\brecreation\b",
        r"\bmuseums?\b", r"\btheaters?\b", r"\bfitness\b", r"\bgyms?\b", r"\bspas?\b",
        r"\bsalons?\b", r"\bbarber\b", r"\bbeauty\b", r"\bdance\b", r"\bvineyards?\b",
    )),
    ("Manufacturing, Energy & Industrial", (
        r"\bmanufactur\w*", r"\bindustrial\b", r"\benergy\b", r"\boil\b", r"\bgas\b",
        r"\bcoal\b", r"\bmining\b", r"\butilit(?:y|ies)\b", r"\bengineering\b",
        r"\bmachine\w*", r"\bsteel\b", r"\bmetal\b", r"\bchemical\w*",
        r"\bwarehouse\b", r"\bsupply chain\b", r"\bfabrication\b", r"\bmonuments?\b",
    )),
    ("Education & Training", (
        r"\bschools?\b", r"\buniversit(?:y|ies)\b", r"\bcolleges?\b", r"\bacadem(?:y|ies)\b",
        r"\beducation\b", r"\btraining\b", r"\bchildcare\b", r"\bdaycare\b",
        r"\bpreschool\b", r"\btutoring\b", r"\blibrar(?:y|ies)\b",
    )),
    ("Nonprofit, Civic & Associations", (
        r"\bnon[\s\-]?profits?\b", r"\bcharit(?:y|ies)\b", r"\bfoundations?\b",
        r"\bchurch(?:es)?\b", r"\bministr(?:y|ies)\b", r"\bcivic\b", r"\bcommunity\b",
        r"\bgovernment\b", r"\bmunicipalit(?:y|ies)\b", r"\bassociations?\b",
        r"\bunions?\b", r"\brotary\b", r"\bclubs?\b", r"\bchambers?\b",
        r"\beconomic development\b",
    )),
    ("Professional & Business Services", (
        r"\bconsulting\b", r"\bconsultants?\b", r"\bstaffing\b", r"\brecruiting\b",
        r"\bhr\b", r"\bhuman resources\b", r"\bsecurity\b", r"\bevents?\b",
        r"\bweddings?\b", r"\bfuneral\b", r"\bprofessional services?\b",
        r"\bbusiness services?\b", r"\bembroidery\b",
    )),
    ("Agriculture & Forestry", (
        r"\bfarms?\b", r"\bfarming\b", r"\bagricultur\w*", r"\bforestry\b",
        r"\btimber\b", r"\bnurser(?:y|ies)\b", r"\bgreenhouses?\b", r"\bequine\b",
    )),
]

_COMPILED_RULES: list[tuple[str, re.Pattern[str]]] = [
    (label, re.compile("|".join(patterns), re.IGNORECASE))
    for label, patterns in NICHE_RULES
]
_WS_RE = re.compile(r"\s+")


def normalize_niche(raw_categories: str = "", business_name: str = "", description: str = "") -> str:
    """Map raw chamber category/name/description into a clean niche label using word boundaries."""
    for source_text in (raw_categories, f"{business_name} {description}"):
        low = _WS_RE.sub(" ", (source_text or "")).strip()
        if not low:
            continue
        for label, rx in _COMPILED_RULES:
            if rx.search(low):
                return label

    if raw_categories:
        first_cat = raw_categories.split(",")[0].strip()
        if 3 <= len(first_cat) <= 48 and not first_cat.lower().startswith(("all", "member", "category")):
            return first_cat

    return "General Business"
