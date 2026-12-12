import os
import re
import glob
import random
import streamlit as st

st.set_page_config(
    page_title="Physics Lexicon Draw",
    page_icon="⚛️",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# ---------------------------------------------------------------------------
# 1. Clue Options (1 of 4) with Examples
# ---------------------------------------------------------------------------
CLUE_OPTIONS = [
    {
        "id": "one_word",
        "icon": "🎯",
        "title": "Option 1: One-Word Clue",
        "rule": "Write or say **exactly ONE single word** (no words or roots from the term itself!).",
        "examples": [
            "**Phosphorescence** → `glowstick`",
            "**Friction** → `sandpaper`",
            "**Isotope** → `twin`",
            "**Amplitude** → `height`",
        ],
        "spark_template": "Think of an everyday object, place, or feeling connected to: **{keywords}**.",
    },
    {
        "id": "eli5",
        "icon": "💡",
        "title": "Option 2: ELI5 Analogy",
        "rule": "Write a **2–5 word everyday comparison** using **zero science jargon**.",
        "examples": [
            "**Covalent Bond** → `two kids sharing a toy`",
            "**Inertia** → `stubborn couch potato`",
            "**Entropy** → `messy bedroom over time`",
            "**Resonance** → `pushing a swing on beat`",
        ],
        "spark_template": "Finish this everyday thought: *'It's basically like when...'* using ideas like **{keywords}**.",
    },
    {
        "id": "sketch",
        "icon": "✏️",
        "title": "Option 3: Sketch / Symbol Only",
        "rule": "Draw a **quick doodle, arrow diagram, or math/unit symbol** — **no English words!**",
        "examples": [
            "**Net Force** → `➡️ + ⬅️ = 0`",
            "**Doppler Shift** → `🚑💨  ~~~  →  ~`",
            "**Electron Orbital** → `fuzzy dot-cloud around a center`",
            "**Conservation of Energy** → `🔋 ➔ 🔥 + 🏃`",
        ],
        "spark_template": "Draw the **shape**, **before & after**, or **arrows** showing: **{keywords}**.",
    },
    {
        "id": "vibe",
        "icon": "🎭",
        "title": "Option 4: Weird / Dramatic Vibe",
        "rule": "Describe what it does as **dramatically or weirdly** as possible without textbook words!",
        "examples": [
            "**Betelgeuse** → `angry red space grandpa`",
            "**Neutrino** → `tiny ghost zooming through walls`",
            "**Catalyst** → `friend who speeds up chores`",
            "**Iron Bottleneck** → `final boss that breaks stars`",
        ],
        "spark_template": "Personify it! If **{keywords}** were a dramatic movie character or mood, what would it do?",
    },
]

FUN_MISS_PROMPTS = [
    "No stress! Give a **10-second courtroom defense** of your clue — why did it totally make sense in your head?",
    "Trigger **Movie-Trailer Voice**: read the real definition aloud as dramatically as possible!",
    "Group Poll: what is the **funniest wrong guess** someone wrote down?",
    "Quick 5-second doodle: everyone draw what you *thought* that word meant!",
]

STOPWORDS = {
    "about", "above", "across", "after", "against", "almost", "along", "also",
    "always", "among", "another", "around", "because", "been", "before", "being",
    "between", "both", "called", "cannot", "causes", "change", "changes",
    "could", "defined", "describes", "different", "direct", "directly", "does",
    "during", "each", "either", "equal", "even", "every", "exact", "exactly",
    "example", "first", "form", "found", "from", "given", "greater", "have",
    "higher", "inside", "instead", "into", "just", "known", "large", "larger",
    "like", "lower", "made", "make", "makes", "means", "measure", "measured",
    "measures", "more", "most", "multiple", "number", "numbers", "object",
    "objects", "occurs", "occurring", "only", "other", "others", "outside",
    "over", "particular", "physical", "point", "process", "property", "quantity",
    "rather", "relative", "remains", "represents", "resulting", "single",
    "small", "smaller", "some", "specific", "state", "states", "such", "system",
    "systems", "than", "that", "their", "then", "there", "these", "they",
    "thing", "things", "this", "those", "through", "total", "toward", "under",
    "used", "uses", "using", "value", "values", "very", "what", "when", "where",
    "which", "while", "will", "with", "within", "without", "would", "your",
}

# ---------------------------------------------------------------------------
# 2. LaTeX Lexicon Parser
# ---------------------------------------------------------------------------
def strip_tex_comments(raw_lines):
    clean_lines = []
    for line in raw_lines:
        i = 0
        out = []
        while i < len(line):
            if line[i] == "\\" and i + 1 < len(line):
                out.append(line[i : i + 2])
                i += 2
            elif line[i] == "%":
                out.append("\n")
                break
            else:
                out.append(line[i])
                i += 1
        clean_lines.append("".join(out))
    return "".join(clean_lines)


def clean_latex_to_md(s):
    s = re.sub(r"\\\[\s*\\vcenter\{\\hbox\{\\chemfig.*?\}\}\s*.*?\\\]", "", s, flags=re.DOTALL)
    s = re.sub(
        r"\\ce\{([^}]+)\}",
        lambda m: f"`{m.group(1).replace(r'\cdot', '·')}`",
        s,
    )
    s = s.replace(r"\text{\AA}", "Å").replace(r"\text{ \AA}", " Å")
    s = s.replace(r"\text{SE}", "SE")
    s = s.replace("``", '"').replace("''", '"').replace("---", "—").replace("--", "–")
    s = s.replace(r"\&", "&").replace(r"\%", "%")
    for _ in range(3):
        s = re.sub(r"\\textbf\{([^{}]*)\}", r"**\1**", s)
        s = re.sub(r"\\(?:emph|textit)\{([^{}]*)\}", r"*\1*", s)
    s = re.sub(r"\\\[(.*?)\\\]", lambda m: f"\n$$\n{m.group(1).strip()}\n$$\n", s, flags=re.DOTALL)
    s = s.replace(r"\begin{itemize}", "").replace(r"\end{itemize}", "")
    s = re.sub(r"\n\s*\\item\s+", "\n- ", s)
    s = s.replace(r"\ldots", "...")
    s = re.sub(r"\\phantom\{[^}]*\}", "", s)
    lines = [ln.strip() for ln in s.splitlines()]
    s = "\n".join(lines)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


@st.cache_data
def parse_vocab_tex(tex_text):
    clean_text = strip_tex_comments(tex_text.splitlines(keepends=True))
    unit_splits = re.split(r"\\sectionwithcount\{([^}]+)\}\{([^}]+)\}", clean_text)
    units = [
        (unit_splits[i], unit_splits[i + 1], unit_splits[i + 2])
        for i in range(1, len(unit_splits), 3)
    ]

    entries = []
    for uid, uname, ucontent in units:
        uname_clean = uname.replace(r"\&", "&").strip()
        day_splits = re.split(r"\\subsection\{([^}]+)\}", ucontent)
        for j in range(1, len(day_splits), 2):
            day_title = day_splits[j].strip().replace(r"\&", "&").replace("---", "—")
            day_body = day_splits[j + 1]
            enum_blocks = re.findall(
                r"\\begin\{enumerate\}(?:\[resume\])?(.*?)\\end\{enumerate\}",
                day_body,
                flags=re.DOTALL,
            )
            for block in enum_blocks:
                if r"\term{" not in block:
                    continue
                parts = re.split(r"(?=\\item\s+\\term\{)", block)
                for p in parts:
                    p = p.strip()
                    if not p.startswith(r"\item"):
                        continue
                    if r"\term{Sine} \& \term{Cosine}" in p:
                        term_name = "Sine & Cosine"
                        rest = p.split(r"\term{Cosine}", 1)[1].strip()
                    else:
                        m = re.match(r"^\\item\s+\\term\{([^}]+)\}(.*)$", p, flags=re.DOTALL)
                        if not m:
                            continue
                        term_name = m.group(1).strip().rstrip(":")
                        rest = m.group(2).strip()
                    rest = re.sub(r"^:\s*", "", rest)
                    entries.append(
                        {
                            "uid": uid,
                            "unit": uname_clean,
                            "day": day_title,
                            "term": clean_latex_to_md(term_name),
                            "definition": clean_latex_to_md(rest),
                        }
                    )
    return entries


def find_local_vocab_file():
    preferred = ["vocab.tex", "lexicon.tex", "input_file_0.txt"]
    for name in preferred:
        if os.path.exists(name):
            return name
    for path in sorted(glob.glob("*.tex") + glob.glob("*.txt")):
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                sample = f.read(8000)
            if r"\sectionwithcount" in sample and r"\term{" in sample:
                return path
        except OSError:
            pass
    return None


# ---------------------------------------------------------------------------
# 3. Hint & Partial-Definition Helpers
# ---------------------------------------------------------------------------
def make_multiple_choice_options(current_card, pool_entries, seed=42):
    """Return 4 shuffled choices prioritizing the same day & unit, then same unit."""
    rng = random.Random(seed)
    current_term = current_card["term"]
    current_key = current_term.lower()
    current_unit = current_card["unit"]
    current_day = current_card["day"]
    is_multi_word = len(current_term.split()) > 1

    same_day_pool = []
    same_unit_pool = []
    other_pool = []
    seen = {current_key}

    for entry in pool_entries:
        t = entry["term"]
        k = t.lower()
        if k in seen:
            continue
        seen.add(k)

        if entry["unit"] == current_unit and entry["day"] == current_day:
            same_day_pool.append(t)
        elif entry["unit"] == current_unit:
            same_unit_pool.append(t)
        else:
            other_pool.append(t)

    def pick_from(candidates, needed):
        if needed <= 0 or not candidates:
            return []
        # Prefer matching whether the term is single-word or multi-word when possible
        matching_style = [c for c in candidates if (len(c.split()) > 1) == is_multi_word]
        other_style = [c for c in candidates if (len(c.split()) > 1) != is_multi_word]
        rng.shuffle(matching_style)
        rng.shuffle(other_style)
        ordered = matching_style + other_style
        return ordered[:needed]

    distractors = []
    for tier in (same_day_pool, same_unit_pool, other_pool):
        if len(distractors) >= 3:
            break
        needed = 3 - len(distractors)
        picks = pick_from(tier, needed)
        # Avoid re-picking anything already added
        picks = [p for p in picks if p.lower() not in {d.lower() for d in distractors}]
        distractors.extend(picks)

    choices = [current_term] + distractors[:3]
    rng.shuffle(choices)
    return choices


# ---------------------------------------------------------------------------
# 4. Styling & Session State
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    .vocab-card {
        border: 2px solid rgba(128, 128, 128, 0.3);
        border-radius: 16px;
        padding: 1.15rem 1.25rem;
        margin-top: 0.5rem;
        margin-bottom: 0.75rem;
        background: rgba(128, 128, 128, 0.05);
    }
    .unit-badge {
        font-size: 0.80rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        opacity: 0.75;
        margin-bottom: 0.25rem;
    }
    .term-title {
        font-size: 1.9rem;
        font-weight: 800;
        line-height: 1.15;
        margin: 0.2rem 0 0.65rem 0;
    }
    .clue-box {
        border-left: 5px solid #ff4b4b;
        border-radius: 10px;
        padding: 0.85rem 1rem;
        background: rgba(255, 75, 75, 0.08);
        margin: 0.75rem 0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

def init_state():
    defaults = {
        "drawn_ids": [],
        "current_card_idx": None,
        "current_option_idx": 0,
        "score": 0,
        "played": 0,
        "streak": 0,
        "history": [],
        "last_feedback": None,
        "filter_key": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


init_state()

# ---------------------------------------------------------------------------
# 5. Load Vocab Deck
# ---------------------------------------------------------------------------
st.title("⚛️ Physics Lexicon Draw")
st.caption("Draw a card on your phone, give your clue, and let your group guess & write it down!")

local_file = find_local_vocab_file()
tex_content = None

if local_file:
    with open(local_file, "r", encoding="utf-8") as f:
        tex_content = f.read()
else:
    uploaded = st.file_uploader("Upload your `vocab.tex` file to load the deck", type=["tex", "txt"])
    if uploaded is not None:
        tex_content = uploaded.read().decode("utf-8")

if not tex_content:
    st.info("Place `vocab.tex` in the same folder as `app.py` (or upload it above) to begin.")
    st.stop()

all_entries = parse_vocab_tex(tex_content)
if not all_entries:
    st.error("Could not find any `\\term{...}` entries in the file.")
    st.stop()

# Ordered unique unit names
unit_names = []
for e in all_entries:
    if e["unit"] not in unit_names:
        unit_names.append(e["unit"])

# ---------------------------------------------------------------------------
# 6. Unit Selector & Deck Controls
# ---------------------------------------------------------------------------
with st.expander("⚙️ Select Units & Deck Settings", expanded=(st.session_state.current_card_idx is None)):
    mode = st.radio(
        "Deck Scope",
        ["Comprehensive (All Units 1–5)", "Choose Specific Units (1–5)"],
        horizontal=True,
    )
    if mode == "Comprehensive (All Units 1–5)":
        selected_units = unit_names
    else:
        selected_units = st.multiselect(
            "Pick one or more units:",
            options=unit_names,
            default=[unit_names[0]],
        )

    dedup = st.checkbox(
        "Avoid duplicate term names across units",
        value=True,
        help="Merges the ~17 terms that appear in more than one day (e.g., Photon, Mole, Work).",
    )

if not selected_units:
    st.warning("Select at least one unit above to build your draw pile.")
    st.stop()

# Build active deck indices
filtered_deck = []
seen_terms = set()
for entry in all_entries:
    if entry["unit"] not in selected_units:
        continue
    key = entry["term"].lower()
    if dedup and key in seen_terms:
        continue
    seen_terms.add(key)
    filtered_deck.append(entry)

# Reset draw pile automatically if unit selection changes
new_filter_key = (tuple(selected_units), dedup)
if st.session_state.filter_key != new_filter_key:
    st.session_state.filter_key = new_filter_key
    st.session_state.drawn_ids = []
    st.session_state.current_card_idx = None
    st.session_state.last_feedback = None

total_cards = len(filtered_deck)
remaining_indices = [i for i in range(total_cards) if i not in st.session_state.drawn_ids]


def draw_next_card():
    avail = [i for i in range(total_cards) if i not in st.session_state.drawn_ids]
    if not avail:
        return
    chosen = random.choice(avail)
    st.session_state.drawn_ids.append(chosen)
    st.session_state.current_card_idx = chosen
    st.session_state.current_option_idx = random.randrange(len(CLUE_OPTIONS))
    st.session_state.last_feedback = None

def extract_spark_keywords(term, definition):
    no_math = re.sub(r"\$\$[\s\S]*?\$\$|\$[^$]+\$|`[^`]+`", " ", definition)
    no_md = no_math.replace("**", "").replace("*", "")
    term_words = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", term)}
    words = []
    seen = set()
    for w in re.findall(r"\b[A-Za-z]{4,}\b", no_md):
        wl = w.lower()
        if wl not in STOPWORDS and wl not in term_words and wl not in seen:
            seen.add(wl)
            words.append(wl)
    return words[:4]

# Top bar: remaining count + reset + Draw button
col_info, col_reset = st.columns([3, 1])
with col_info:
    st.markdown(f"**Deck:** `{len(remaining_indices)} / {total_cards}` cards remaining")
with col_reset:
    if st.button("🔄 Reset", use_container_width=True):
        st.session_state.drawn_ids = []
        st.session_state.current_card_idx = None
        st.session_state.last_feedback = None
        st.rerun()

if not remaining_indices and st.session_state.current_card_idx is None:
    st.success("🎉 You drew every card in this deck! Tap **Reset** above to shuffle and play again.")
else:
    btn_label = "🎲 Draw First Card" if st.session_state.current_card_idx is None else "🎲 Draw Next Card"
    if st.button(btn_label, type="primary", use_container_width=True, disabled=(len(remaining_indices) == 0)):
        draw_next_card()
        st.rerun()

if st.session_state.last_feedback:
    kind, msg = st.session_state.last_feedback
    if kind == "success":
        st.success(msg)
    else:
        st.info(msg)

# ---------------------------------------------------------------------------
# 7. Active Card Display
# ---------------------------------------------------------------------------
if st.session_state.current_card_idx is not None:
    card = filtered_deck[st.session_state.current_card_idx]
    opt = CLUE_OPTIONS[st.session_state.current_option_idx]

    st.markdown(
        f"""
        <div class="vocab-card">
            <div class="unit-badge">{card["unit"]} · {card["day"]}</div>
            <div class="term-title">{card["term"]}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Definition (always visible by default so nobody freezes, with privacy toggle)
    hide_def = st.toggle("🙈 Hide definition (if someone is peeking)", value=False)
    if not hide_def:
        with st.container(border=True):
            st.markdown("**Definition (for your eyes only):**")
            st.markdown(card["definition"])

    # Assigned 1-of-4 Clue Option + Examples
    st.markdown(
        f"""
        <div class="clue-box">
            <strong>{opt["icon"]} {opt["title"]}</strong><br/>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(opt["rule"])
    st.markdown("**Examples (if you're stuck on how this style works):**")
    st.markdown("\n".join(f"- {ex}" for ex in opt["examples"]))

    col_swap, col_spark = st.columns([1, 2])
    with col_swap:
        if st.button("🔀 Switch Style", use_container_width=True):
            other_choices = [i for i in range(len(CLUE_OPTIONS)) if i != st.session_state.current_option_idx]
            st.session_state.current_option_idx = random.choice(other_choices)
            st.rerun()
    with col_spark:
        st.caption("Keep your phone hidden while your group guesses & writes down their answer!")

    # Card-specific idea spark
    with st.expander("💡 Still stuck? Tap for an idea spark for THIS card"):
        kws = extract_spark_keywords(card["term"], card["definition"])
        kw_str = ", ".join(kws) if kws else "the core concept"
        st.markdown(opt["spark_template"].format(keywords=kw_str))

    # Partial Definition Puzzle Lifeline
    # Multiple-Choice Lifeline ("Group totally stumped?")
    with st.expander("🧩 Group totally stumped? Read 4 choices aloud (+1 pt)"):
        choices = make_multiple_choice_options(
            card,
            all_entries,
            seed=st.session_state.current_card_idx,
        )
        labels = ["A", "B", "C", "D"]
        st.caption("Read these 4 terms out loud as multiple-choice options (correct answer is shown below for you):")
        for lbl, choice in zip(labels, choices):
            marker = " ✅" if choice == card["term"] else ""
            st.markdown(f"- **{lbl}. {choice}{marker}")

        if st.button("🙌 Got It From Choices! (+1 pt)", use_container_width=True, key="mc_win_btn"):
            st.session_state.score += 1
            st.session_state.played += 1
            st.session_state.streak += 1
            st.session_state.history.append((card["term"], "✅ MC (+1)", opt["icon"]))
            if remaining_indices:
                draw_next_card()
                suffix = " — Here's your next card!"
            else:
                st.session_state.current_card_idx = None
                suffix = " — Deck complete!"
            st.session_state.last_feedback = (
                "success",
                f"Nice teamwork on ! (+1 pt · Streak: {st.session_state.streak} 🔥){suffix}",
            )
            st.rerun()

    # Quick Table Score Buttons
    st.divider()
    c_win, c_miss = st.columns(2)
    with c_win:
        if st.button("✅ Guessed It! (+2 pts)", use_container_width=True):
            st.session_state.score += 2
            st.session_state.played += 1
            st.session_state.streak += 1
            st.session_state.history.append((card["term"], "✅ Guessed (+2)", opt["icon"]))
            if remaining_indices:
                draw_next_card()
                suffix = " — Here's your next card!"
            else:
                st.session_state.current_card_idx = None
                suffix = " — Deck complete!"
            st.session_state.last_feedback = (
                "success",
                f"Nice!  solved! (+2 pts · Streak: {st.session_state.streak} 🔥){suffix}",
            )
            st.rerun()
    with c_miss:
        if st.button("😅 Missed / Learned It", use_container_width=True):
            st.session_state.played += 1
            st.session_state.streak = 0
            st.session_state.history.append((card["term"], "😅 Missed", opt["icon"]))
            prompt = random.choice(FUN_MISS_PROMPTS)
            if remaining_indices:
                draw_next_card()
            else:
                st.session_state.current_card_idx = None
            st.session_state.last_feedback = (
                "info",
                f"** logged! {prompt}",
            )
            st.rerun()

# ---------------------------------------------------------------------------
# 8. Compact Scoreboard & History
# ---------------------------------------------------------------------------
st.divider()
m1, m2, m3 = st.columns(3)
m1.metric("Score", st.session_state.score)
m2.metric("Cards Played", st.session_state.played)
m3.metric("Streak 🔥", st.session_state.streak)

if st.session_state.history:
    with st.expander(f"📜 Words Reviewed This Session ({len(st.session_state.history)})"):
        for term, status, icon in reversed(st.session_state.history):
            st.write(f"{status} · {icon} **{term}**")