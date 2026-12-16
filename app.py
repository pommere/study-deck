import os
import re
import glob
import base64
import random
import streamlit as st

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DECKS_DIR = os.path.join(BASE_DIR, "decks")
LOGO_PATH = os.path.join(BASE_DIR, "cofo-logo.jpg")

st.set_page_config(
    page_title="Lexicon Study Quiz",
    page_icon=LOGO_PATH if os.path.exists(LOGO_PATH) else "⚛️",
    layout="centered",
    initial_sidebar_state="collapsed",
)


# ---------------------------------------------------------------------------
# 1. Agnostic Deck Discovery & Parser (decks/*.txt + root fallback)
# ---------------------------------------------------------------------------
def extract_deck_metadata(text: str, fallback_title: str) -> dict:
    meta = {
        "title": fallback_title,
        "course": "Course Study Deck",
        "institution": "",
    }
    for raw_line in text.splitlines()[:25]:
        m = re.match(r"^#\s*(Title|Course|Institution)\s*:\s*(.+)$", raw_line.strip(), re.IGNORECASE)
        if m:
            meta[m.group(1).lower()] = m.group(2).strip()
    return meta


def discover_decks() -> dict:
    """Return {display_label: file_path} for valid decks in decks/ (or root fallback)."""
    candidates = []
    if os.path.isdir(DECKS_DIR):
        candidates.extend(sorted(glob.glob(os.path.join(DECKS_DIR, "*.txt"))))
    for p in sorted(glob.glob(os.path.join(BASE_DIR, "*.txt"))):
        if os.path.basename(p).lower() not in {"requirements.txt", "packages.txt"}:
            candidates.append(p)

    decks = {}
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                sample = f.read(4000)
            if "===" in sample and "|" in sample:
                stem_name = (
                    os.path.splitext(os.path.basename(path))[0]
                    .replace("_", " ")
                    .replace("-", " ")
                    .title()
                )
                meta = extract_deck_metadata(sample, stem_name)
                label = meta["title"]
                if label in decks:
                    label = f"{label} ({os.path.basename(path)})"
                decks[label] = path
        except OSError:
            pass
    return decks


@st.cache_data
def parse_deck_txt(text: str):
    entries = []
    current_unit = "General"
    current_topic = ""
    skip_continuations = False

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(("#", "%")):
            if not raw_line.startswith((" ", "\t")) and "|" in stripped:
                skip_continuations = True
            continue

        if stripped.startswith("===") and stripped.endswith("==="):
            current_unit = stripped.strip("=").strip()
            skip_continuations = False
        elif stripped.startswith("---") and stripped.endswith("---"):
            current_topic = stripped.strip("-").strip()
            skip_continuations = False
        elif raw_line.startswith((" ", "\t")):
            if skip_continuations or not entries:
                continue
            prev_def = entries[-1]["definition"]
            entries[-1]["definition"] = f"{prev_def}\n{stripped}" if prev_def else stripped
        elif "|" in stripped:
            skip_continuations = False
            term, definition = stripped.split("|", 1)
            term, definition = term.strip(), definition.strip()
            if term and definition:
                entries.append(
                    {
                        "unit": current_unit,
                        "topic": current_topic,
                        "term": term,
                        "definition": definition,
                    }
                )
    return entries


# ---------------------------------------------------------------------------
# 2. Subject-Agnostic Phrasing & Distractor Engine
# ---------------------------------------------------------------------------
LEADING_TAG_RE = re.compile(r"^\s*(?:\[([^\]]+)\]\s*:?|\(([^)]+)\)\s*:?)\s*")

GENERIC_WORDS = {
    "force", "energy", "motion", "unit", "number", "numbers", "law", "laws",
    "principle", "theory", "model", "method", "system", "state", "mass", "wave",
    "field", "charge", "bond", "group", "rule", "rules", "effect", "process",
    "point", "value", "scale", "constant", "matter", "light", "order", "event",
}


def split_symbol_tag(definition: str):
    m = LEADING_TAG_RE.match(definition)
    if not m:
        return "", definition.strip()
    tag = (m.group(1) or m.group(2) or "").strip()
    return tag, definition[m.end():].strip()


def format_term_with_tag(term: str, tag: str, include_tag: bool) -> str:
    if not include_tag or not tag:
        return term
    if "=" in tag or len(tag) > 16 or "measured in" in tag.lower():
        return term
    return f"{term} [{tag}]"


def is_likely_plural(term: str) -> bool:
    last = term.strip().split()[-1].lower()
    if last.endswith(("ss", "us", "is", "sis", "ics", "tus", "gas")):
        return False
    return last.endswith("s")


def stem_leaks_term(term: str, stem: str) -> bool:
    stem_low = stem.lower()
    term_low = term.lower()
    if term_low in stem_low:
        return True
    for word in re.findall(r"[a-z]{5,}", term_low):
        if word not in GENERIC_WORDS and re.search(rf"\b{re.escape(word)}\b", stem_low):
            return True
    return False


def smart_def_to_stem(term: str, clean_def: str) -> str:
    body = clean_def.strip()
    body_no_dot = body[:-1] if body.endswith(".") else body
    verb = "are" if is_likely_plural(term) else "is"

    m_si = re.match(r"^The SI base unit (?:of|for)\s+([^;]+);\s*(.+)$", body_no_dot, re.IGNORECASE)
    if m_si:
        qty, rest = m_si.group(1).strip(), m_si.group(2).strip()
        return f"Which SI base unit is used for {qty} and {rest[0].lower() + rest[1:]}?"

    m_pref = re.match(r"^A metric prefix (?:meaning|representing)\s+(.+)$", body_no_dot, re.IGNORECASE)
    if m_pref:
        return f"Which metric prefix represents {m_pref.group(1).strip()}?"

    m_rule = re.match(
        r"^The\s+(?:[A-Za-z-]+\s+){0,3}(law|principle|rule|theory|model|theorem|doctrine|treaty)\s+"
        r"(?:stating|saying|defining|that)\s+(?:that\s+)?(.+)$",
        body_no_dot,
        re.IGNORECASE,
    )
    if m_rule:
        noun, rest = m_rule.group(1).lower(), m_rule.group(2).strip()
        return f"Which {noun} states that {rest[0].lower() + rest[1:]}?"

    m_named = re.match(r"^The (Law of [^:]+):\s*(.+)$", body_no_dot)
    if m_named:
        rest = m_named.group(2).strip()
        return f"Which law states that {rest[0].lower() + rest[1:]}?"

    if re.match(r"^How\s+", body_no_dot, re.IGNORECASE):
        return f"{body_no_dot} is the definition of:"

    if re.match(r"^(A|An|The|Values|Zeros|Atoms|Electrons|Energy|Motion)\s+", body_no_dot):
        return random.choice([f"{body_no_dot} {verb} known as:", f"{body_no_dot} {verb} referred to as:"])

    starts_upper = body_no_dot.startswith(("SI ", "DNA", "RNA", "$"))
    lowered = body_no_dot if starts_upper else (body_no_dot[0].lower() + body_no_dot[1:])
    return f"Which key term is best defined as: {lowered}?"


def smart_term_to_stem(term_display: str) -> str:
    return random.choice(
        [
            f"Which of the following best describes **{term_display}**?",
            f"Which of the following is the correct definition of **{term_display}**?",
        ]
    )


def pick_distractors(card, pool_entries, n_distractors: int, difficulty: str, exclude_def: str = ""):
    current_key = card["term"].lower()
    current_unit = card["unit"]
    current_topic = card["topic"]
    word_count = len(card["term"].split())
    is_multi_word = word_count > 1

    candidates = {}
    seen_defs = {exclude_def.lower()} if exclude_def else set()

    for entry in pool_entries:
        t = entry["term"]
        k = t.lower()
        if k == current_key:
            continue
        tag, clean_def = split_symbol_tag(entry["definition"])
        if exclude_def and clean_def.lower() in seen_defs:
            continue
        same_unit = entry["unit"] == current_unit
        same_topic = same_unit and (entry["topic"] == current_topic)
        if k not in candidates:
            candidates[k] = {
                "term": t,
                "tag": tag,
                "clean_def": clean_def,
                "same_topic": same_topic,
                "same_unit": same_unit,
            }
            if exclude_def:
                seen_defs.add(clean_def.lower())
        else:
            candidates[k]["same_topic"] |= same_topic
            candidates[k]["same_unit"] |= same_unit

    all_cands = list(candidates.values())
    same_topic_list = [c for c in all_cands if c["same_topic"]]
    same_unit_list = [c for c in all_cands if c["same_unit"]]
    diff_unit_list = [c for c in all_cands if not c["same_unit"]]

    if difficulty == "Easy":
        active_pool = diff_unit_list if len(diff_unit_list) >= n_distractors else all_cands
    elif difficulty == "Hard":
        if len(same_topic_list) >= n_distractors:
            active_pool = same_topic_list
        elif len(same_unit_list) >= n_distractors:
            active_pool = same_unit_list
        else:
            active_pool = all_cands
    else:
        active_pool = same_unit_list if len(same_unit_list) >= n_distractors else all_cands

    scored = []
    for item in active_pool:
        t_words = len(item["term"].split())
        if difficulty == "Easy":
            w = 0.4 if item["same_topic"] else (0.8 if item["same_unit"] else 2.5)
        elif difficulty == "Hard":
            w = 10.0 if item["same_topic"] else (2.5 if item["same_unit"] else 0.2)
            if (t_words > 1) == is_multi_word:
                w *= 2.4
            if abs(t_words - word_count) <= 1:
                w *= 1.6
        else:
            w = 6.0 if item["same_topic"] else (2.0 if item["same_unit"] else 0.5)
            if (t_words > 1) == is_multi_word:
                w *= 1.8
            if abs(t_words - word_count) <= 1:
                w *= 1.3
        scored.append((random.random() ** (1.0 / w), item))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:n_distractors]]


def build_study_question(
    card,
    pool_entries,
    difficulty: str,
    q_style: str,
    n_choices: int,
    smart_phrasing: bool,
    avoid_pos=None,
):
    tag, clean_def = split_symbol_tag(card["definition"])

    if q_style == "Definition -> Term":
        fmt = "def_to_term"
    elif q_style == "Term -> Definition":
        fmt = "term_to_def"
    else:
        prob_t2d = 0.15 if difficulty == "Easy" else (0.25 if difficulty == "Medium" else 0.35)
        fmt = "term_to_def" if (stem_leaks_term(card["term"], clean_def) or random.random() < prob_t2d) else "def_to_term"

    if fmt == "def_to_term":
        distractors = pick_distractors(card, pool_entries, n_choices - 1, difficulty)
        include_symbol = difficulty != "Hard"
        stem_body = (
            f"[{tag}] {clean_def}"
            if (difficulty == "Easy" and tag and "=" not in tag and len(tag) <= 10)
            else clean_def
        )
        stem = smart_def_to_stem(card["term"], stem_body) if smart_phrasing else stem_body
        choice_items = [(format_term_with_tag(card["term"], tag, include_symbol), True)] + [
            (format_term_with_tag(d["term"], d["tag"], include_symbol), False) for d in distractors
        ]
        prompt_text = "Select the matching term:"
    else:
        distractors = pick_distractors(card, pool_entries, n_choices - 1, difficulty, exclude_def=clean_def)
        term_display = format_term_with_tag(card["term"], tag, include_tag=(difficulty != "Hard"))
        stem = (
            smart_term_to_stem(term_display)
            if smart_phrasing
            else f"Select the correct definition for **{term_display}**:"
        )
        choice_items = [(clean_def, True)] + [(d["clean_def"], False) for d in distractors]
        prompt_text = "Select the matching definition:"

    random.shuffle(choice_items)
    correct_idx = next(i for i, (_, ok) in enumerate(choice_items) if ok)

    # Avoid putting the correct answer on the exact same letter twice in a row
    if avoid_pos is not None and len(choice_items) > 1 and correct_idx == avoid_pos:
        swap_idx = random.choice([i for i in range(len(choice_items)) if i != avoid_pos])
        choice_items[correct_idx], choice_items[swap_idx] = choice_items[swap_idx], choice_items[correct_idx]
        correct_idx = swap_idx

    return {
        "format": fmt,
        "term": card["term"],
        "unit": card["unit"],
        "topic": card["topic"],
        "stem": stem,
        "prompt": prompt_text,
        "choices": [text for text, _ in choice_items],
        "correct_index": correct_idx,
        "answer_text": choice_items[correct_idx][0],
    }


# ---------------------------------------------------------------------------
# 3. Styling & Session State
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    .unit-badge {
        font-size: 0.80rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        opacity: 0.75;
        margin-bottom: 0.4rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def init_state():
    defaults = {
        "drawn_ids": [],
        "current_card_idx": None,
        "current_question": None,
        "last_correct_idx": None,
        "draw_count": 0,
        "answered": False,
        "selected_idx": None,
        "score": 0,
        "played": 0,
        "streak": 0,
        "history": [],
        "filter_key": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def reset_deck():
    st.session_state.drawn_ids = []
    st.session_state.current_card_idx = None
    st.session_state.current_question = None
    st.session_state.last_correct_idx = None
    st.session_state.answered = False
    st.session_state.selected_idx = None


init_state()


# ---------------------------------------------------------------------------
# 4. Deck Discovery & Header
# ---------------------------------------------------------------------------
decks = discover_decks()

with st.expander(
    "⚙️ Select Deck, Units / Topics & Quiz Settings",
    expanded=(st.session_state.current_card_idx is None),
):
    c_deck, c_upload = st.columns([3, 2])
    with c_upload:
        uploaded = st.file_uploader("Or upload custom deck (.txt)", type=["txt"])

    if uploaded is not None:
        deck_id = f"upload:{uploaded.name}"
        txt_content = uploaded.read().decode("utf-8")
        meta = extract_deck_metadata(txt_content, os.path.splitext(uploaded.name)[0].title())
        with c_deck:
            st.info(f"Using uploaded deck: **{meta['title']}**")
    elif decks:
        with c_deck:
            chosen_deck_name = st.selectbox("Course Deck", list(decks.keys()))
        deck_path = decks[chosen_deck_name]
        deck_id = f"file:{deck_path}"
        with open(deck_path, "r", encoding="utf-8") as f:
            txt_content = f.read()
        meta = extract_deck_metadata(txt_content, chosen_deck_name)
    else:
        st.info("Add `.txt` decks into `decks/` (or upload one on the right) to begin.")
        st.stop()

    all_entries = parse_deck_txt(txt_content)
    if not all_entries:
        st.error("Could not find any `Term | Definition` entries in this deck.")
        st.stop()

    unit_names = list(dict.fromkeys(e["unit"] for e in all_entries))
    topic_names = list(dict.fromkeys(e["topic"] for e in all_entries if e["topic"]))

    scope_options = ["All Units", "By Unit"]
    if topic_names:
        scope_options.append("By Topic / Day")

    mode = st.radio("Deck Scope", scope_options, horizontal=True)

    selected_units = unit_names
    selected_topics = set(topic_names)

    if mode == "By Unit":
        selected_units = st.multiselect(
            "Pick one or more units:",
            options=unit_names,
            default=[unit_names[0]],
        )
    elif mode == "By Topic / Day":
        single_topic = st.toggle("Single topic / day only", value=False)
        if single_topic or len(topic_names) == 1:
            picked_idx = 0
            if len(topic_names) > 1:
                picked_idx = st.select_slider(
                    "Slide to choose a topic:",
                    options=list(range(len(topic_names))),
                    value=0,
                    format_func=lambda i: topic_names[i].split(":")[0],
                    key="topic_single_slider",
                )
            selected_topics = {topic_names[picked_idx]}
            st.caption(f"📘 **{topic_names[picked_idx]}**")
        else:
            default_end = min(2, len(topic_names) - 1)
            start_idx, end_idx = st.select_slider(
                "Slide to choose a topic range:",
                options=list(range(len(topic_names))),
                value=(0, default_end),
                format_func=lambda i: topic_names[i].split(":")[0],
                key="topic_range_slider",
            )
            selected_topics = set(topic_names[start_idx : end_idx + 1])
            if start_idx == end_idx:
                st.caption(f"📘 **{topic_names[start_idx]}**")
            else:
                st.caption(
                    f"📘 **{topic_names[start_idx]}** → **{topic_names[end_idx]}** ({len(selected_topics)} topics)"
                )

    st.divider()
    s1, s2 = st.columns(2)
    with s1:
        difficulty = st.select_slider(
            "Distractor Difficulty",
            options=["Easy", "Medium", "Hard"],
            value="Medium",
        )
        n_choices = st.radio("Choices per question", [3, 4, 5], index=1, horizontal=True)
    with s2:
        q_style = st.selectbox(
            "Question Format",
            ["Definition -> Term", "Mixed", "Term -> Definition"],
        )
        smart_phrasing = st.toggle("Smart exam-style phrasing", value=True)

    dedup = st.checkbox(
        "Avoid duplicate term names across units/topics",
        value=True,
        help="Merges terms that appear in more than one topic.",
    )

# Branded Header (rendered dynamically from active deck metadata)
logo_html = ""
if os.path.exists(LOGO_PATH):
    with open(LOGO_PATH, "rb") as img_file:
        logo_b64 = base64.b64encode(img_file.read()).decode()
    logo_html = (
        f'<img src="data:image/jpeg;base64,{logo_b64}" '
        f'style="height: clamp(34px, 9vw, 48px); width: auto; border-radius: 8px; flex-shrink: 0;" />'
    )
else:
    logo_html = '<span style="font-size: clamp(1.6rem, 7vw, 2.4rem); line-height: 1;">⚛️</span>'

st.markdown(
    f"""
    <div style="display: flex; align-items: center; gap: clamp(10px, 2.5vw, 14px); margin-bottom: 0.25rem;">
        {logo_html}
        <h1 style="font-size: clamp(1.2rem, 5vw, 2.2rem); line-height: 1.15; margin: 0; padding: 0;">
            {meta['title']} — Study Quiz
        </h1>
    </div>
    """,
    unsafe_allow_html=True,
)
st.caption(f"📚 {meta['course']} · {len(all_entries)} terms · {len(unit_names)} units")


# ---------------------------------------------------------------------------
# 5. Build Filtered Deck & Draw Engine
# ---------------------------------------------------------------------------
if mode == "By Unit" and not selected_units:
    st.warning("Select at least one unit above to build your deck.")
    st.stop()

filtered_deck = []
seen_terms = set()
for entry in all_entries:
    if mode == "By Topic / Day":
        if entry["topic"] not in selected_topics:
            continue
    else:
        if entry["unit"] not in selected_units:
            continue

    key = entry["term"].lower()
    if dedup and key in seen_terms:
        continue
    seen_terms.add(key)
    filtered_deck.append(entry)

new_filter_key = (
    deck_id,
    mode,
    tuple(sorted(selected_topics)) if mode == "By Topic / Day" else tuple(selected_units),
    dedup,
)
if st.session_state.filter_key != new_filter_key:
    st.session_state.filter_key = new_filter_key
    reset_deck()

total_cards = len(filtered_deck)
remaining_indices = [i for i in range(total_cards) if i not in st.session_state.drawn_ids]


def draw_next_card():
    avail = [i for i in range(total_cards) if i not in st.session_state.drawn_ids]
    if not avail:
        st.session_state.current_card_idx = None
        st.session_state.current_question = None
        return
    chosen = random.choice(avail)
    card = filtered_deck[chosen]
    question = build_study_question(
        card,
        all_entries,
        difficulty=difficulty,
        q_style=q_style,
        n_choices=n_choices,
        smart_phrasing=smart_phrasing,
        avoid_pos=st.session_state.last_correct_idx,
    )
    st.session_state.drawn_ids.append(chosen)
    st.session_state.current_card_idx = chosen
    st.session_state.current_question = question
    st.session_state.last_correct_idx = question["correct_index"]
    st.session_state.draw_count += 1
    st.session_state.answered = False
    st.session_state.selected_idx = None


col_info, col_reset = st.columns([3, 1])
with col_info:
    st.markdown(f"**Deck:** `{len(remaining_indices)} / {total_cards}` cards remaining · `{difficulty}`")
with col_reset:
    if st.button("🔄 Reset", use_container_width=True):
        reset_deck()
        st.rerun()

if st.session_state.current_card_idx is None:
    if not remaining_indices:
        st.success("🎉 You completed every card in this deck! Tap **Reset** above to shuffle and play again.")
    else:
        if st.button("🎲 Draw First Card", type="primary", use_container_width=True):
            draw_next_card()
            st.rerun()


# ---------------------------------------------------------------------------
# 6. Active Question Card & Multiple Choice
# ---------------------------------------------------------------------------
if st.session_state.current_question is not None:
    q = st.session_state.current_question
    labels = ["A", "B", "C", "D", "E"]

    with st.container(border=True):
        badge_text = f"{q['unit']} · {q['topic']}" if q["topic"] else q["unit"]
        st.markdown(f'<div class="unit-badge">{badge_text}</div>', unsafe_allow_html=True)
        st.markdown(q["stem"])

    st.markdown(f"**{q['prompt']}**")

    for i, (lbl, choice) in enumerate(zip(labels, q["choices"])):
        btn_label = f"{lbl}.  {choice}"
        if st.session_state.answered:
            if i == q["correct_index"]:
                btn_label = f"✅ {btn_label}"
            elif i == st.session_state.selected_idx:
                btn_label = f"❌ {btn_label}"

        if st.button(
            btn_label,
            key=f"choice_{st.session_state.draw_count}_{lbl}",
            use_container_width=True,
            disabled=st.session_state.answered,
        ):
            st.session_state.answered = True
            st.session_state.selected_idx = i
            st.session_state.played += 1
            if i == q["correct_index"]:
                st.session_state.score += 1
                st.session_state.streak += 1
                st.session_state.history.append((q["term"], "✅"))
            else:
                st.session_state.streak = 0
                picked_text = q["choices"][i]
                st.session_state.history.append((q["term"], f"❌ (picked {picked_text})"))
            st.rerun()

    if st.session_state.answered:
        if st.session_state.selected_idx == q["correct_index"]:
            st.success(f"Correct! **{q['answer_text']}** (Streak: {st.session_state.streak} 🔥)")
        else:
            st.error(f"Not quite — the correct answer is **{q['answer_text']}**.")

        if remaining_indices:
            if st.button("🎲 Next Card", type="primary", use_container_width=True):
                draw_next_card()
                st.rerun()
        else:
            st.success("🎉 You've reached the end of the deck! Tap **Reset** to play again.")


# ---------------------------------------------------------------------------
# 7. Scoreboard & History
# ---------------------------------------------------------------------------
st.divider()
accuracy = (
    f"{round(100 * st.session_state.score / st.session_state.played)}%"
    if st.session_state.played > 0
    else "—"
)
m1, m2, m3 = st.columns(3)
m1.metric("Score", f"{st.session_state.score} / {st.session_state.played}")
m2.metric("Accuracy", accuracy)
m3.metric("Streak 🔥", st.session_state.streak)

if st.session_state.history:
    with st.expander(f"📜 Words Reviewed This Session ({len(st.session_state.history)})"):
        for term, status in reversed(st.session_state.history):
            st.write(f"{status} **{term}**")