"""Knowledge base ingestion for the LifeSpring AI agent.

Parses knowledge_base.md (the corrected LifeSpring knowledge base: 8 Shrobon
sections with the updated 9 Dec 2026 professionals list, red-marked /
unavailable professionals excluded, plus the Communication Team SOP as
section 9) into:
  - sections   : the 9 top-level sections
  - chunks     : heading-level chunks for retrieval (model mode context)
  - professionals : structured directory parsed from section 5
  - branches   : branch addresses from section 7

Hard rule: only professionals parsed from section 5 may ever be named.
BLOCKED_NAMES are people who must never appear in any reply.
"""
import os
import re

KB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge_base.md")

# People who are NOT available and must never be offered or named in a reply.
# (Red-marked in the source PDF, plus everyone removed in the cross-check of
# the knowledge base against the available list, 13 Dec 2026.)
BLOCKED_NAMES = [
    "Kushal", "Sayedul Ashraf", "Touhida Ferdousi", "Touhida",
    "Zakia Ahmed", "Naima Zannat", "Sanjida Alam", "Shahpaar Khalid",
    "Kishwar Shafi", "Zakaria Amin", "Emran Amin", "Tumpa Indrani",
    "Sonia Hasan", "Munira Afroz", "Nigar Sultana", "Taslima Rahman",
    "Shahana Tripty", "Sahana Tripty", "Afifa Jahan", "Avijit Brata",
    "Shahinur Rahman", "Tasfia Ejaj", "Umme Salma", "Fahmida Tajrin",
    "Shafikuzzaman Sajib", "Showkat Hossain", "Toufiqur Rahman",
    "Muhammad Shohel Rana", "Shohel Rana", "Rumana Sharmeen",
    "Md. Imran Khan",
]

BRANCHES = ["Panthapath", "Banani", "Uttara", "Chittagong"]
BRANCH_ALIASES = {
    "panthapath": "Panthapath", "panthpath": "Panthapath",
    "banani": "Banani",
    "uttara": "Uttara",
    "chittagong": "Chittagong", "chattogram": "Chittagong",
    "chattagram": "Chittagong", "ctg": "Chittagong",
    "পান্থপথ": "Panthapath", "বনানী": "Banani",
    "উত্তরা": "Uttara", "চট্টগ্রাম": "Chittagong", "চট্টগ্রামে": "Chittagong",
}

ROLE_ALIASES = {
    "psychiatrist": "Psychiatrist", "সাইকিয়াট্রিস্ট": "Psychiatrist",
    "psychologist": "Psychologist", "সাইকোলজিস্ট": "Psychologist",
    "counsellor": "Counselor", "counselor": "Counselor",
    "কাউন্সেলর": "Counselor", "কাউন্সিলর": "Counselor",
    "clinical psychologist": "Clinical Psychologist",
    "child": "Child", "শিশু": "Child", "বাচ্চা": "Child",
}


def load_kb(path=KB_PATH):
    with open(path, encoding="utf-8") as f:
        return f.read()


def split_sections(text):
    """Split into the 9 top-level '# N. ...' sections."""
    parts = re.split(r"(?m)^# (\d+)\. ", text)
    sections = []
    # parts: [preamble, num, body, num, body, ...]
    for i in range(1, len(parts), 2):
        num = int(parts[i])
        body = parts[i + 1]
        title = body.split("\n", 1)[0].strip()
        sections.append({"num": num, "title": title, "body": body})
    return sections


def chunk_kb(text):
    """Heading-level chunks for retrieval."""
    chunks = []
    current_title = "Introduction"
    current = []
    for line in text.splitlines():
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m and len(current) > 0:
            body = "\n".join(current).strip()
            if len(body) > 40:
                chunks.append({"title": current_title, "body": body})
            current_title = m.group(2).strip()
            current = [line]
        else:
            current.append(line)
    body = "\n".join(current).strip()
    if len(body) > 40:
        chunks.append({"title": current_title, "body": body})
    return chunks


_TOKEN_RE = re.compile(r"[\w\u0980-\u09FF]+", re.UNICODE)


def _tokens(s):
    return set(t.lower() for t in _TOKEN_RE.findall(s) if len(t) > 2)


def retrieve(chunks, query, k=5, max_chars=6000):
    """Simple keyword-overlap retrieval over KB chunks."""
    q = _tokens(query)
    if not q:
        return []
    scored = []
    for c in chunks:
        title_tokens = _tokens(c["title"])
        body_tokens = _tokens(c["body"])
        score = 3 * len(q & title_tokens) + len(q & body_tokens)
        if score > 0:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    out, total = [], 0
    for _, c in scored[:k]:
        piece = f"### {c['title']}\n{c['body']}"
        if total + len(piece) > max_chars:
            piece = piece[: max_chars - total]
        out.append(piece)
        total += len(piece)
        if total >= max_chars:
            break
    return out


_FEE_RE = re.compile(r"\(([^)]*(?:BDT|Taka|tk|টাকা)[^)]*)\)", re.IGNORECASE)


def parse_professionals(section5_body):
    """Parse section 5 into structured professional entries.

    Format in the KB:
        ## Panthapath Branch
        ### Psychiatrists (10 mins Psychiatric Assessment)

        Dr. Golam Mostofa Milon (1800 BDT) - Pan: Sat,Sun,Tues & Wed, 4:30 - 10 PM
        MBBS, ...
        Consultant Psychiatrist & Sexual Health Specialist, LifeSpring
    """
    professionals = []
    branch = None
    role = None
    block = []

    def flush():
        if not block or not branch:
            return
        first = block[0].strip()
        if not first or first.startswith("Source:"):
            return
        fee_match = _FEE_RE.search(first)
        fee = fee_match.group(1).strip() if fee_match else None
        # Name = text before the fee parenthesis or the schedule dash.
        name = re.split(r"\s*\(|\s+-\s+", first)[0].strip().rstrip(",")
        schedule = ""
        if " - " in first:
            schedule = first.split(" - ", 1)[1].strip()
            # Schedule sometimes wraps onto the next line ("Saturday, Monday,")
            if schedule.endswith(",") and len(block) > 1:
                schedule += " " + block[1].strip()
        # A real entry's first line is a person's name, not a sentence.
        if len(name.split()) > 6 or len(name) < 3:
            return
        professionals.append({
            "name": name,
            "branch": branch,
            "role": role or "",
            "fee": fee,
            "schedule": schedule,
            "details": "\n".join(block).strip(),
        })

    for line in section5_body.splitlines():
        m_branch = re.match(r"^## (.+?) Branch\s*$", line)
        m_online = re.match(r"^## (Online.*)$", line)
        m_role = re.match(r"^### (.+)$", line)
        if m_branch or m_online:
            flush(); block = []
            branch = (m_branch.group(1).strip() if m_branch else "Online")
            if branch.lower().startswith("chatt"):
                branch = "Chittagong"
            role = None
        elif m_role:
            flush(); block = []
            role = re.sub(r"\s*\(.*\)\s*$", "", m_role.group(1)).strip()
            # Normalise plural headings ("Psychiatrists" -> "Psychiatrist")
            role = re.sub(r"(Psychiatrist|Psychologist|Counselor|Counsellor)s$",
                          r"\1", role)
        elif line.strip() == "":
            flush(); block = []
        elif line.startswith("#"):
            flush(); block = []
        else:
            block.append(line)
    flush()
    # Safety: never let a blocked name into the directory.
    professionals = [p for p in professionals
                     if not any(b.lower() in p["name"].lower() for b in BLOCKED_NAMES)]
    return professionals


def parse_branches(section7_body):
    branches = {}
    for line in section7_body.splitlines():
        m = re.match(r"^(Main|Banani|Uttara|Chittagong) Branch:\s*(.+)$", line.strip())
        if m:
            name = "Panthapath" if m.group(1) == "Main" else m.group(1)
            branches[name] = m.group(2).strip()
    return branches


class KnowledgeBase:
    def __init__(self, path=KB_PATH):
        self.text = load_kb(path)
        self.sections = split_sections(self.text)
        self.chunks = chunk_kb(self.text)
        by_num = {s["num"]: s for s in self.sections}
        self.professionals = parse_professionals(by_num[5]["body"]) if 5 in by_num else []
        self.branches = parse_branches(by_num[7]["body"]) if 7 in by_num else {}

    def find_professionals(self, branch=None, role=None):
        out = self.professionals
        if branch:
            out = [p for p in out if p["branch"] == branch]
        if role:
            r = role.lower()
            out = [p for p in out if r in p["role"].lower()
                   or (r == "psychologist" and "psychologist" in p["role"].lower())]
        return out

    def find_by_name(self, query):
        q = query.lower()
        hits = []
        for p in self.professionals:
            # Whole-word match on distinctive name tokens only — substring
            # matching false-fires ("assalamu" contains "alam").
            tokens = [t.strip(".,").lower() for t in p["name"].split()
                      if len(t.strip(".,")) >= 4 and t.lower() not in ("dr.", "dr")]
            if tokens and any(re.search(rf"\b{re.escape(t)}\b", q) for t in tokens):
                hits.append(p)
        return hits

    def blocked_mention(self, text):
        low = text.lower()
        for b in BLOCKED_NAMES:
            if b.lower() in low:
                return b
        return None


if __name__ == "__main__":
    kb = KnowledgeBase()
    print(f"sections: {len(kb.sections)}  chunks: {len(kb.chunks)}")
    print(f"professionals parsed: {len(kb.professionals)}")
    for b in BRANCHES + ["Online"]:
        names = [p["name"] for p in kb.professionals if p["branch"] == b]
        print(f"  {b}: {len(names)}")
    print("branches:", kb.branches)
    print("Panthapath psychiatrists:",
          [p["name"] for p in kb.find_professionals("Panthapath", "Psychiatrist")])
