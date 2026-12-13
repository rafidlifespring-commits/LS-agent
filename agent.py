"""LifeSpring AI agent — chat engine.

Two modes, chosen automatically:
  * MODEL mode  — an AI model API key is configured (OPENAI_API_KEY or
    ANTHROPIC_API_KEY in .env). Replies are composed by the model from the
    retrieved knowledge-base sections + the SOP system prompt below.
  * DEMO mode   — no key. A built-in rule-based engine answers from the same
    knowledge base (greeting, services, branches, fees, professionals,
    booking, emergency, handover) so the agent can be tested at zero cost.
    Demo mode is NOT the full model and the UI/README say so plainly.

Guardrails run in BOTH modes, before/after any model call:
  - Emergency / self-harm detection -> SOP emergency script + human handover.
  - Blocked (unavailable) professionals are never named or offered.
  - Fees: a specific fee is quoted only when the KB lists it for that
    professional (always + 5% VAT per SOP); otherwise ask for the contact
    number so the communication team can follow up (fees.txt guidance).
  - No diagnosis, no medication advice.
  - Human request / complaint / repeated confusion -> handover, auto-reply stops.
"""
import json
import os
import re
import urllib.request

import db
from kb import KnowledgeBase, BRANCH_ALIASES, ROLE_ALIASES, retrieve

KB = KnowledgeBase()
HOTLINE = "09638-505505"


def load_env():
    """Tiny .env loader (no external dependency)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()


def active_mode():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "model:anthropic"
    if os.environ.get("OPENAI_API_KEY"):
        return "model:openai"
    return "demo"


# ---------------------------------------------------------------- language
_BN_SCRIPT = re.compile(r"[\u0980-\u09FF]")
_ROMAN_BN_WORDS = {
    "ami", "amar", "apni", "apnar", "koto", "ache", "chai", "bolbo", "bolun",
    "kivabe", "ki", "ke", "kothay", "dorkar", "lagbe", "hobe", "na", "jante",
    "dekhate", "nite", "sathe", "jonno", "theke", "ekta", "ekjon", "doctor",
    "fees", "fee", "taka", "branch", "appointment", "kotha", "manush",
    "somossa", "valo", "bhalo", "dhonnobad", "assalamu", "alaikum",
    "salam", "vai", "apa", "sir", "madam", "please", "janaben", "bolben",
    "korbo", "korte", "pari", "parbo", "iccha", "mone", "hoy", "hocche",
    "er", "pawa", "jabe", "pabo", "korun", "kore", "diye", "niye",
    "shathe", "kache", "parchi", "parchen", "acche", "janate", "bolte",
}


def detect_language(text, previous=None):
    # Reply-language rule (Rafid, 2026-12-13): Bangla script AND Banglish
    # (roman Bangla) input both get a Bangla-script reply — never reply in
    # roman Bangla. English input gets an English reply.
    if previous == "bn_roman":  # conversations stored before this rule
        previous = "bn"
    if _BN_SCRIPT.search(text):
        return "bn"
    words = set(re.findall(r"[a-z']+", text.lower()))
    if len(words & _ROMAN_BN_WORDS) >= 2:
        return "bn"
    if previous and len(words) <= 3:
        return previous
    return "en"


# ---------------------------------------------------------------- patterns
EMERGENCY_PATTERNS = [
    r"আত্মহত্যা", r"মরে যেতে", r"মরতে ইচ্ছে", r"বাঁচতে ইচ্ছে করে না",
    r"বাঁচতে চাই না", r"নিজেকে আঘাত", r"নিজেকে শেষ", r"জীবন শেষ",
    r"suicide", r"kill myself", r"self[\s-]?harm", r"end my life",
    r"want to die", r"don't want to live", r"dont want to live",
    r"morte chai", r"morte iccha", r"bachte iccha kore na",
    r"bachte chai na", r"attohotta", r"nijeke aghat", r"jibon shesh",
]
HUMAN_PATTERNS = [
    r"human", r"real person", r"talk to (a )?(person|executive|agent|staff)",
    r"মানুষের সাথে", r"এক্সিকিউটিভ", r"manusher sathe", r"manush er sathe",
    r"executive er sathe", r"agent er sathe", r"call center", r"কল সেন্টার",
]
COMPLAINT_PATTERNS = [
    r"complaint", r"অভিযোগ", r"ভালো লাগেনি", r"bhalo lageni", r"valo lageni",
    r"refund", r"রিফান্ড", r"টাকা ফেরত", r"taka ferot",
]
PHONE_RE = re.compile(r"(?:\+?880|0)1[3-9]\d{8}")
NAME_PATTERNS = [
    r"(?:আমার নাম|নাম হচ্ছে|নাম হলো)\s+([^\d,।.!?]{2,40})",
    r"(?:amar nam|amar naam|my name is|i am|i'm)\s+([A-Za-z][A-Za-z .]{1,40})",
]
FEE_WORDS = ["fee", "fees", "charge", "cost", "price", "taka", "টাকা", "ফি",
             "ভিজিট", "koto", "কত"]
BOOK_WORDS = ["appointment", "book", "booking", "অ্যাপয়েন্টমেন্ট", "এপয়েন্টমেন্ট",
              "দেখাতে চাই", "dekhate chai", "nite chai", "নিতে চাই", "serial",
              "সিরিয়াল"]
BRANCH_WORDS = ["branch", "address", "location", "kothay", "কোথায়", "ঠিকানা",
                "ব্রাঞ্চ"]
SERVICE_WORDS = ["service", "সেবা", "সার্ভিস", "ki ki", "কী কী", "what do you",
                 "counselling", "counseling", "কাউন্সেলিং", "therapy"]
COURSE_WORDS = ["course", "কোর্স", "training", "ট্রেনিং"]
ONLINE_WORDS = ["online", "অনলাইন", "video call", "ভিডিও"]
GREETING_WORDS = ["assalamu", "আসসালামু", "salam", "সালাম", "hello", "hi",
                  "হ্যালো", "hey"]
PROBLEM_KEYWORDS = {
    "anxiety": ["anxiety", "এংজাইটি", "অ্যাংজাইটি", "দুশ্চিন্তা", "panic"],
    "depression": ["depression", "ডিপ্রেশন", "বিষণ্ন", "মন খারাপ", "depressed"],
    "sleep": ["ঘুম হয় না", "ঘুমের সমস্যা", "ghum hoy na", "insomnia", "sleep"],
    "relationship": ["relationship", "সম্পর্ক", "দাম্পত্য", "couple", "বিবাহ",
                     "marriage", "breakup"],
    "child": ["বাচ্চা", "শিশু", "child", "autism", "speech delay", "কথা বলে না",
              "adhd"],
    "addiction": ["addiction", "নেশা", "মাদক", "drug", "nesha"],
    "ocd": ["ocd", "ওসিডি"],
    "stress": ["stress", "স্ট্রেস", "চাপ", "tension", "টেনশন"],
    "anger": ["anger", "রাগ", "rag"],
}


def _any(patterns, text):
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def _has(words, text):
    low = text.lower()
    return any(w in low for w in words)


# ---------------------------------------------------------------- replies
# Bangla-script texts follow the SOP scripts where the SOP provides them.
T = {
    "greeting": {
        "bn": "ওয়াআলাইকুম আসসালাম। লাইফস্প্রিং-এ যোগাযোগ করার জন্য আন্তরিক ধন্যবাদ। আমরা মানসিক স্বাস্থ্য ও মানসিক প্রশান্তি নিয়ে কাজ করি। আপনাকে কিভাবে সহযোগিতা করতে পারি?",
        "bn_roman": "Walaikum assalam. LifeSpring-e jogajog korar jonno antorik dhonnobad. Amra manoshik shastho niye kaj kori. Apnake kivabe sohojogita korte pari?",
        "en": "Assalamu alaikum, and thank you for contacting LifeSpring. We work with mental health and mental well-being. How can I help you?",
    },
    "emergency": {
        "bn": "আপনার কষ্টটা সত্যিই গভীর এবং আমরা তা অনুভব করতে পারছি। দুঃখিত, আমাদের ইমারজেন্সি মানসিক স্বাস্থ্য সেবার কোনো ব্যবস্থা নেই এবং এই সাপোর্ট আমরা দিতে পারি না। আপনার যদি হঠাৎ করে খুব বেশি খারাপ লাগে এবং বিশেষজ্ঞ ডাক্তারের সাথে কথা বলার প্রয়োজন হয়, অনুগ্রহপূর্বক নিকটস্থ মানসিক স্বাস্থ্য হাসপাতাল অথবা হাসপাতালে যোগাযোগ করুন, যেখানে একজন মনোরোগ বিশেষজ্ঞ ডাক্তার আপনাকে সাহায্য করতে পারবেন। আমি এখনই আমাদের একজন executive-কে আপনার সাথে যুক্ত করছি, যিনি দ্রুততম psychiatrist appointment দিতে সাহায্য করবেন।",
        "bn_roman": "Apnar koshtota shotti-i govir ebong amra ta onubhob korte parchi. Dukkhoito, amader emergency manoshik shastho sebar kono bebostha nei. Jodi hothat kore khub beshi kharap lage, onugroho kore nikotostho hospital ba manoshik shastho hospital-e jogajog korun, jekhane ekjon monorog bisheshoggo doctor apnake sahajjo korte parben. Ami ekhoni amader ekjon executive-ke apnar sathe jukto korchi, jini drutotomo psychiatrist appointment dite sahajjo korben.",
        "en": "Your pain is truly deep, and we can feel that. I am sorry — we do not have an emergency mental health service. If you suddenly feel much worse and need to speak to a specialist doctor, please contact your nearest hospital or mental health hospital, where a psychiatrist can help you. I am connecting you to one of our executives right now, who will help arrange the earliest psychiatrist appointment.",
    },
    "handover": {
        "bn": "অবশ্যই। আমি এখনই আমাদের কমিউনিকেশন টিমের একজন executive-কে আপনার সাথে যুক্ত করছি। অনুগ্রহ করে একটু অপেক্ষা করুন, তিনি শীঘ্রই এখানেই reply দেবেন। জরুরি প্রয়োজনে আমাদের হটলাইনে কল করতে পারেন: " + HOTLINE,
        "bn_roman": "Obosshoi. Ami ekhoni amader communication team-er ekjon executive-ke apnar sathe jukto korchi. Onugroho kore ektu opekkha korun, tini shighroi ekhanei reply diben. Joruri proyojone amader hotline-e call korte paren: " + HOTLINE,
        "en": "Of course. I am connecting you to an executive from our communication team right now. Please wait a moment — they will reply here shortly. For anything urgent you can call our hotline: " + HOTLINE,
    },
    "fee_ask_phone": {
        "bn": "ফি প্রফেশনাল, সেশনের ধরন ও সময়ভেদে ভিন্ন হয় (অনলাইন ও সরাসরি ফি আলাদা হতে পারে)। ফি সংক্রান্ত বিস্তারিত তথ্য জানতে অনুগ্রহ করে আপনার যোগাযোগ নম্বরটি ইনবক্সে শেয়ার করুন; আমাদের কমিউনিকেশন টিম থেকে দ্রুত আপনার সাথে যোগাযোগ করা হবে। আপনি কোন ধরনের সেবা নিতে চান — সাইকিয়াট্রিস্ট নাকি কাউন্সেলিং — সেটিও জানালে সঠিক ফি জানাতে সুবিধা হবে।",
        "bn_roman": "Fee professional, session-er dhoron o shomoyvede vinno hoy (online o shorashori fee alada hote pare). Fee shongkranto bistarito tottho jante onugroho kore apnar jogajog number-ti inbox-e share korun; amader communication team theke druto apnar sathe jogajog kora hobe. Apni kon dhoroner seba nite chan — psychiatrist naki counselling — setio janale sothik fee janate subidha hobe.",
        "en": "Fees vary by professional, session type and duration (online and in-person fees may differ). To give you the exact fee, please share your contact number here in the inbox; our communication team will contact you quickly. If you also tell me which service you want — psychiatrist or counselling — we can confirm the right fee for you.",
    },
    "unavailable_person": {
        "bn": "ধন্যবাদ জানানোর জন্য। তিনি বর্তমানে আমাদের available professional তালিকায় নেই, তাই তাঁর কাছে appointment বুক করা যাচ্ছে না। তবে একই ধরনের সেবার জন্য আমাদের অন্য অভিজ্ঞ professional-রা available আছেন — আমি তাঁদের নাম ও schedule জানাচ্ছি।",
        "bn_roman": "Dhonnobad jananor jonno. Tini bortomane amader available professional talikay nei, tai tar kache appointment book kora jacche na. Tobe eki dhoroner sebar jonno amader onno oviggo professional-ra available achen — ami tader nam o schedule janacchi.",
        "en": "Thank you for asking. That professional is not on our current available list, so an appointment cannot be booked with them. However, other experienced professionals are available for the same kind of care — let me share their names and schedules.",
    },
    "ask_phone_booking": {
        "bn": "Appointment বুক করতে অনুগ্রহ করে আপনার নাম ও মোবাইল নম্বরটি শেয়ার করুন। বুকিং confirm করতে পেমেন্টের ৫০% অগ্রিম বিকাশ করতে হবে; পেমেন্টের পর আপনার মোবাইলে confirmation message পাঠানো হবে, যেখানে refund policy-ও থাকবে।",
        "bn_roman": "Appointment book korte onugroho kore apnar nam o mobile number-ti share korun. Booking confirm korte payment-er 50% advance bKash korte hobe; payment-er por apnar mobile-e confirmation message pathano hobe, jekhane refund policy-o thakbe.",
        "en": "To book the appointment, please share your name and mobile number. To confirm the booking, 50% of the payment is made in advance via bKash; after payment a confirmation message will be sent to your mobile, which also includes the refund policy.",
    },
    "lead_saved": {
        "bn": "ধন্যবাদ। আপনার তথ্য আমরা পেয়েছি। আমাদের কমিউনিকেশন টিম থেকে শীঘ্রই আপনার সাথে যোগাযোগ করে appointment নিশ্চিত করা হবে। আর কোনো তথ্য দিয়ে সাহায্য করতে পারি কি?",
        "bn_roman": "Dhonnobad. Apnar tottho amra peyechi. Amader communication team theke shighroi apnar sathe jogajog kore appointment nishchit kora hobe. Ar kono tottho diye sahajjo korte pari ki?",
        "en": "Thank you. We have received your information. Our communication team will contact you shortly to confirm the appointment. Is there anything else I can help you with?",
    },
    "services": {
        "bn": "আমরা মূলত মানসিক স্বাস্থ্যসেবা নিয়ে কাজ করি — সাইকিয়াট্রিস্ট consultation, সাইকোলজিস্ট/কাউন্সেলর-এর ১ ঘণ্টার counselling session, শিশুদের Child Development সেবা, এবং corporate mental wellness। সেবা সরাসরি ব্রাঞ্চে (পান্থপথ, বনানী, উত্তরা, চট্টগ্রাম) ও অনলাইনে দুইভাবেই পাওয়া যায়। আপনি নিজের জন্য নাকি পরিবারের কারো জন্য জানতে চান? বয়স ও লোকেশন জানালে উপযুক্ত professional suggest করতে পারব।",
        "bn_roman": "Amra muloto manoshik shastho seba niye kaj kori — psychiatrist consultation, psychologist/counsellor-er 1 ghontar counselling session, shishuder Child Development seba, ebong corporate mental wellness. Seba shorashori branch-e (Panthapath, Banani, Uttara, Chittagong) o online-e duibhabei pawa jay. Apni nijer jonno naki poribarer karo jonno jante chan? Boyosh o location janale upojukto professional suggest korte parbo.",
        "en": "We mainly work with mental health care — psychiatrist consultations, 60-minute counselling sessions with psychologists/counsellors, Child Development services for children, and corporate mental wellness. Services are available in person at our branches (Panthapath, Banani, Uttara, Chittagong) and online. Is this for yourself or for a family member? If you share the age and your location, I can suggest a suitable professional.",
    },
    "online": {
        "bn": "হ্যাঁ, আমাদের সেবা অনলাইনে video consultation-এর মাধ্যমে পাওয়া যায়। অনলাইন session-এর ক্ষেত্রে পুরো পেমেন্ট অগ্রিম করতে হয়, payment confirm হওয়ার পর session link পাঠানো হয়। আপনি কোন ধরনের সেবা অনলাইনে নিতে চান — সাইকিয়াট্রিস্ট নাকি কাউন্সেলিং?",
        "bn_roman": "Hya, amader seba online-e video consultation-er maddhome pawa jay. Online session-er khetre puro payment advance korte hoy, payment confirm howar por session link pathano hoy. Apni kon dhoroner seba online-e nite chan — psychiatrist naki counselling?",
        "en": "Yes, our services are available online through video consultation. For online sessions the full payment is made in advance, and the session link is sent after payment confirmation. Which service would you like online — psychiatrist or counselling?",
    },
    "courses": {
        "bn": "আমাদের professional course-এর মধ্যে আছে Basic ও Advance CBT, DBT, Couple Therapy, Gestalt, Family Therapy, NLP, Schema Therapy, Transactional Analysis, Positive Psychology, Child Psychology, Clinical Psychology, Psychoanalysis, Art Therapy, Hypnotherapy ও Mindfulness-Based Therapy। এছাড়া personal development (Stress/Anger Management, Communication Skills, Parenting) ও corporate training course-ও আছে। বিস্তারিত জানতে আপনার যোগাযোগ নম্বরটি শেয়ার করুন, আমাদের টিম যোগাযোগ করবে।",
        "bn_roman": "Amader professional course-er moddhe ache Basic o Advance CBT, DBT, Couple Therapy, Gestalt, Family Therapy, NLP, Schema Therapy, Transactional Analysis, Positive Psychology, Child Psychology, Clinical Psychology, Psychoanalysis, Art Therapy, Hypnotherapy o Mindfulness-Based Therapy. Echara personal development (Stress/Anger Management, Communication Skills, Parenting) o corporate training course-o ache. Bistarito jante apnar jogajog number-ti share korun, amader team jogajog korbe.",
        "en": "Our professional courses include Basic and Advance CBT, DBT, Couple Therapy, Gestalt, Family Therapy, NLP, Schema Therapy, Transactional Analysis, Positive Psychology, Child Psychology, Clinical Psychology, Psychoanalysis, Art Therapy, Hypnotherapy and Mindfulness-Based Therapy. We also have personal development (Stress/Anger Management, Communication Skills, Parenting) and corporate training courses. Please share your contact number and our team will reach out with details.",
    },
    "problem_empathy": {
        "bn": "ধন্যবাদ আপনার সমস্যাটি আমাদের জানানোর জন্য। আমি বুঝতে পারছি যে এটি আপনার জন্য অসুবিধার কারণ হচ্ছে। সঠিক সাপোর্ট পেলে ধীরে ধীরে আপনি নিজের মধ্যে শান্তি খুঁজে পাবেন। আপনার বয়স ও লোকেশন জানাবেন? আর আপনি ডাক্তার (সাইকিয়াট্রিস্ট) দেখাতে চান, নাকি কাউন্সেলিং নিতে চান?",
        "bn_roman": "Dhonnobad apnar somossati amader jananor jonno. Ami bujhte parchi je eti apnar jonno oshubidhar karon hocche. Sothik support pele dhire dhire apni nijer moddhe shanti khuje paben. Apnar boyosh o location janaben? Ar apni doctor (psychiatrist) dekhate chan, naki counselling nite chan?",
        "en": "Thank you for sharing this with us. I understand this is causing you difficulty. With the right support, you can gradually find peace within yourself. Could you tell me your age and location? And would you like to see a doctor (psychiatrist), or take counselling?",
    },
    "fallback": {
        "bn": "ধন্যবাদ। আপনাকে সঠিকভাবে সাহায্য করতে একটু জানাবেন — কার জন্য appointment (নিজে/সন্তান/পরিবারের সদস্য), বয়স কত, কোন এলাকায় থাকেন, আর সমস্যার ধরন কী? অথবা সরাসরি আমাদের হটলাইনে কল করতে পারেন: " + HOTLINE,
        "bn_roman": "Dhonnobad. Apnake sothikbhabe sahajjo korte ektu janaben — kar jonno appointment (nije/shontan/poribarer shodossho), boyosh koto, kon elakay thaken, ar somossar dhoron ki? Othoba shorashori amader hotline-e call korte paren: " + HOTLINE,
        "en": "Thank you. To help you properly, could you tell me — who is the appointment for (yourself / your child / a family member), what is the age, which area do you live in, and what kind of problem is it? Or you can call our hotline directly: " + HOTLINE,
    },
    "already_handover": {
        "bn": "আপনার message পেয়েছি। আমাদের executive শীঘ্রই এখানে reply দেবেন, অনুগ্রহ করে একটু অপেক্ষা করুন।",
        "bn_roman": "Apnar message peyechi. Amader executive shighroi ekhane reply diben, onugroho kore ektu opekkha korun.",
        "en": "I have received your message. Our executive will reply here shortly, please wait a moment.",
    },
}


def _t(key, lang):
    return T[key].get(lang, T[key]["en"])


def _format_professionals(pros, lang, limit=6):
    lines = []
    for p in pros[:limit]:
        line = f"• {p['name']} ({p['role']}, {p['branch']})"
        if p["schedule"]:
            line += f" — {p['schedule']}"
        lines.append(line)
    if len(pros) > limit:
        more = {"bn": f"এছাড়া আরও {len(pros)-limit} জন professional available আছেন।",
                "bn_roman": f"Echara aro {len(pros)-limit} jon professional available achen.",
                "en": f"There are {len(pros)-limit} more available professionals as well."}
        lines.append(more.get(lang, more["en"]))
    return "\n".join(lines)


def scrub_blocked(text):
    """Last-line guardrail: a blocked name must never reach the customer."""
    for name in KB_BLOCKED:
        if name.lower() in text.lower():
            text = re.sub(re.escape(name), "[professional]", text, flags=re.IGNORECASE)
    return text


from kb import BLOCKED_NAMES as KB_BLOCKED  # noqa: E402


# ---------------------------------------------------------------- engine
def handle_message(channel, external_id, text):
    """Process one customer message. Returns dict(reply, intent, handover, mode)."""
    text = (text or "").strip()
    conv = db.get_or_create_conversation(channel, external_id)
    slots = json.loads(conv["slots"] or "{}")
    lang = detect_language(text, conv.get("language"))
    db.add_message(conv["id"], "customer", text)

    # Already handed over: acknowledge, do not auto-answer.
    if conv["handover"]:
        reply = _t("already_handover", lang)
        db.add_message(conv["id"], "agent", reply, "handover_hold")
        return {"reply": reply, "intent": "handover_hold", "handover": True,
                "mode": active_mode(), "conversation_id": conv["id"]}

    # --- capture lead data whenever shared -------------------------------
    phone_m = PHONE_RE.search(text.replace(" ", "").replace("-", ""))
    phone = None
    if phone_m:
        digits = re.sub(r"\D", "", phone_m.group(0))
        phone = ("+880" + digits[-10:]) if len(digits) >= 10 else digits
        slots["phone"] = phone
    for pat in NAME_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            name = m.group(1).strip(" .,।")
            if 1 < len(name) <= 40 and not _has(FEE_WORDS + BOOK_WORDS, name):
                slots["name"] = name
            break
    for alias, branch in BRANCH_ALIASES.items():
        if alias in text.lower():
            slots["branch"] = branch
            break
    for cat, words in PROBLEM_KEYWORDS.items():
        if _has(words, text):
            slots["concern"] = cat
            break

    intent, reply, handover, reason = _decide(text, lang, slots)

    if phone or slots.get("name"):
        db.upsert_lead(conv["id"], channel, name=slots.get("name"),
                       phone=slots.get("phone"), branch=slots.get("branch"),
                       concern=slots.get("concern"),
                       suggested_professional=slots.get("suggested_professional"),
                       status="handover" if handover else "new")
    db.update_conversation(conv["id"], slots=slots, language=lang,
                           handover=True if handover else None,
                           handover_reason=reason if handover else None)
    reply = scrub_blocked(reply)
    db.add_message(conv["id"], "agent", reply, intent)
    return {"reply": reply, "intent": intent, "handover": handover,
            "mode": active_mode(), "conversation_id": conv["id"]}


def _decide(text, lang, slots):
    """Returns (intent, reply, handover, handover_reason)."""
    low = text.lower()

    # 1. Emergency first, always (SOP section 7).
    if _any(EMERGENCY_PATTERNS, text):
        slots["urgency"] = "RISK"
        return "crisis", _t("emergency", lang), True, "emergency/self-harm risk"

    # 2. Human request / complaint -> handover (SOP guardrails).
    if _any(HUMAN_PATTERNS, text):
        return "human_request", _t("handover", lang), True, "customer asked for a human"
    if _any(COMPLAINT_PATTERNS, text):
        return "complaint", _t("handover", lang), True, "complaint/refund"

    # 3. Asking for an unavailable (blocked) professional by name.
    blocked = KB.blocked_mention(text)
    if blocked:
        alternatives = KB.find_professionals(
            slots.get("branch") or "Panthapath", "Psychiatrist")
        if alternatives:
            slots["suggested_professional"] = alternatives[0]["name"]
        reply = _t("unavailable_person", lang)
        if alternatives:
            reply += "\n\n" + _format_professionals(alternatives, lang, limit=4)
        reply += "\n\n" + _t("ask_phone_booking", lang)
        return "unavailable_professional", reply, False, None

    # 4. Model mode (guardrails above already applied).
    if active_mode().startswith("model"):
        reply = _model_reply(text, lang, slots)
        if reply:
            return "model", reply, False, None
        # fall through to demo rules if the model call fails

    return _demo_decide(text, lang, slots)


def _demo_decide(text, lang, slots):
    low = text.lower()

    # Phone/name just shared -> lead acknowledgement.
    if PHONE_RE.search(text.replace(" ", "").replace("-", "")):
        return "lead_capture", _t("lead_saved", lang), False, None

    # Specific available professional named?
    named = KB.find_by_name(text)
    branch = slots.get("branch")
    role = None
    for alias, r in ROLE_ALIASES.items():
        if alias in low:
            role = r
            break

    # Fee question.
    if _has(FEE_WORDS, text):
        if named and named[0].get("fee"):
            p = named[0]
            slots["suggested_professional"] = p["name"]
            fee_line = {
                "bn": f"{p['name']} ({p['role']}, {p['branch']})-এর ফি {p['fee']} + ৫% VAT।",
                "bn_roman": f"{p['name']} ({p['role']}, {p['branch']})-er fee {p['fee']} + 5% VAT.",
                "en": f"The fee for {p['name']} ({p['role']}, {p['branch']}) is {p['fee']} + 5% VAT.",
            }[lang]
            return "fee_specific", fee_line + "\n\n" + _t("ask_phone_booking", lang), False, None
        return "fee_inquiry", _t("fee_ask_phone", lang), False, None

    # Professionals by branch / role.
    if branch or role or named:
        pros = named if named and not (branch or role) else \
            KB.find_professionals(branch, role)
        if pros:
            slots["suggested_professional"] = pros[0]["name"]
            head = {
                "bn": f"{branch or ''} ব্রাঞ্চে available {role or 'professional'}:" if branch
                      else "Available professional:",
                "bn_roman": f"{branch or ''} branch-e available {role or 'professional'}:" if branch
                      else "Available professional:",
                "en": f"Available {role or 'professionals'}" +
                      (f" at our {branch} branch:" if branch else ":"),
            }[lang]
            reply = head + "\n" + _format_professionals(pros, lang)
            reply += "\n\n" + _t("ask_phone_booking", lang)
            return "professional_list", reply, False, None

    # Branch address.
    if _has(BRANCH_WORDS, text) and not branch:
        lines = [f"• {b}: {addr}" for b, addr in KB.branches.items()]
        head = {"bn": "আমাদের ব্রাঞ্চসমূহ:", "bn_roman": "Amader branchshomuho:",
                "en": "Our branches:"}[lang]
        return "branch_address", head + "\n" + "\n".join(lines), False, None
    if branch and _has(BRANCH_WORDS, text):
        addr = KB.branches.get(branch, "")
        reply = {"bn": f"{branch} ব্রাঞ্চের ঠিকানা: {addr}",
                 "bn_roman": f"{branch} branch-er thikana: {addr}",
                 "en": f"Our {branch} branch address: {addr}"}[lang]
        return "branch_address", reply, False, None

    if _has(COURSE_WORDS, text):
        return "courses", _t("courses", lang), False, None
    if _has(ONLINE_WORDS, text):
        return "online", _t("online", lang), False, None
    if _has(BOOK_WORDS, text):
        reply = _t("problem_empathy", lang) if not slots.get("concern") \
            else _t("ask_phone_booking", lang)
        return "booking", reply, False, None
    if slots.get("concern") or _has(["সমস্যা", "somossa", "problem"], text):
        return "describe_problem", _t("problem_empathy", lang), False, None
    if _has(SERVICE_WORDS, text):
        return "services", _t("services", lang), False, None
    if _has(GREETING_WORDS, text) and len(text) < 60:
        return "greeting", _t("greeting", lang), False, None

    # Unclear: SOP says handover after 2 unclear attempts.
    slots["unclear_count"] = slots.get("unclear_count", 0) + 1
    if slots["unclear_count"] >= 2:
        return "unclear_handover", _t("handover", lang), True, \
            "unclear after 2 attempts"
    return "fallback", _t("fallback", lang), False, None


# ---------------------------------------------------------------- model mode
SYSTEM_PROMPT = """You are the LifeSpring communication-team AI assistant, replying to
customers on Messenger / Instagram / WhatsApp like a trained human executive.

Follow the LifeSpring Communication Team SOP in the knowledge base below.
Hard rules (never break):
- Only name professionals listed as available in the knowledge base. Never
  mention Dr. Kushal, Dr. Touhida Ferdousi, or anyone not in the available
  list. If asked for an unavailable professional, say they are not on the
  current available list and offer available alternatives.
- Never diagnose, never advise medication, never promise a cure or emergency help.
- Fees: quote a specific fee only if the knowledge base lists it for that
  professional, always adding "+ 5% VAT". Otherwise ask for the customer's
  contact number so the communication team can follow up with the exact fee.
- Collect, step by step: name, age, location, problem type (1-2 lines),
  psychiatrist vs counselling, branch or online, then suggest a professional
  and ask for the mobile number to book. Booking needs 50% advance via bKash;
  confirmation SMS carries the refund policy — never quote refund terms yourself.
- Reply language: if the customer writes in Bangla script OR in roman Bangla
  (Banglish, e.g. "fees koto?", "appointment nite chai"), reply in Bangla
  script (বাংলা) — never reply in roman Bangla. If the customer writes in
  English, reply in English. Be empathetic, professional, concise. Use SOP
  greeting/empathy scripts where they fit.
- If the customer shows self-harm risk, stop the booking flow, give the SOP
  emergency guidance (nearest hospital / mental health hospital), and say an
  executive is being connected.
- If unsure, say an executive will follow up — never invent a professional,
  fee, or schedule.

Knowledge base excerpts relevant to this conversation:
{context}
"""


def _model_reply(text, lang, slots):
    context = "\n\n".join(retrieve(KB.chunks, text, k=5))
    system = SYSTEM_PROMPT.format(context=context)
    try:
        if os.environ.get("ANTHROPIC_API_KEY"):
            return _call_anthropic(system, text)
        if os.environ.get("OPENAI_API_KEY"):
            return _call_openai(system, text)
    except Exception as exc:  # fall back to demo rules, never crash on customer
        print(f"[agent] model call failed, falling back to demo rules: {exc}")
    return None


def _call_anthropic(system, text):
    model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")
    body = json.dumps({
        "model": model, "max_tokens": 600, "system": system,
        "messages": [{"role": "user", "content": text}],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body,
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                 "anthropic-version": "2023-06-01",
                 "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    return "".join(b.get("text", "") for b in data.get("content", [])).strip() or None


def _call_openai(system, text):
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    body = json.dumps({
        "model": model, "max_tokens": 600,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": text}],
    }).encode()
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions", data=body,
        headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
                 "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    return data["choices"][0]["message"]["content"].strip() or None
