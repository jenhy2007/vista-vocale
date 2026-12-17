import streamlit as st
import requests
import json
import re
from io import BytesIO
from datetime import datetime
from gtts import gTTS
import google.generativeai as genai
from streamlit_mic_recorder import mic_recorder

# ==========================================
# 1. GLOBAL CONFIG & STYLING
# ==========================================
st.set_page_config(page_title="Vista Vocale — Photo TPRS & Parla", layout="wide")

# API KEY SETUP
try:
    API_KEY = st.secrets["GEMINI_API_KEY"]
    genai.configure(api_key=API_KEY)
except:
    st.error("❌ API Key missing. Please check Secrets.")
    st.stop()

# GLOBAL CSS (High Contrast)
st.markdown("""
<style>
    html, body, [class*="css"] { font-size: 18px !important; }
    
    /* Big Buttons - HIGH CONTRAST (Dark Blue + White Text) */
    div.stButton > button {
        width: 100%; 
        height: 65px; 
        font-size: 19px; 
        font-weight: bold;
        border-radius: 14px; 
        margin-bottom: 10px; 
        background-color: #1565c0;
        color: white !important;
        border: none;
    }
    div.stButton > button:hover { 
        background-color: #0d47a1;
        color: white !important;
        border: 2px solid #64b5f6; 
    }
    
    /* Text Styles */
    .pinyin { color: #555; font-size: 1.1rem; font-style: italic; margin-bottom: 5px; font-family: "Courier New", monospace; }
    .vocab-word { font-size: 1.5rem; font-weight: bold; color: #1E88E5; }
    
    /* Chat & Logic Styles */
    .chat-box { padding: 15px; border-radius: 15px; margin-bottom: 10px; }
    .user-msg { background-color: #e3f2fd; text-align: right; color: #1565c0; }
    .ai-msg { background-color: #f1f8e9; text-align: left; color: #2e7d32; }
    .success-box { padding: 10px; background-color: #e8f5e9; border-radius: 10px; color: #1b5e20; font-weight: bold; margin-bottom: 10px; }
    .umbrella-banner { padding: 14px 18px; background-color: #fff8e1; border-left: 5px solid #ffb300; border-radius: 10px; margin-bottom: 14px; color: #4e342e; }
</style>
""", unsafe_allow_html=True)

# ==========================================
# 2. MARCO 3-TIER TPRS CONFIG
# ==========================================
MARCO_TIERS = {
    1: {
        "label": "1 — Easier (Falstaff / True Beginner A1)",
        "desc": "Short 5–7 word sentences, either/or choices, slower audio.",
        "slow": True,
        "rules": """You are Marco, a warm, patient male A1 {lang} TPRS tutor for a true beginner.
Rules:
1. Stay strictly inside the photo lesson umbrella — Vocabulary: [{vocab}]; Story: [{story}].
2. Speak in ONE very short sentence per turn (maximum 5–7 words).
3. Always ask either/or or yes/no circling questions that give the learner the exact words AND articles (e.g., "È il gatto o il cane?").
4. If the learner forgets an article (il, la, un, una), gently echo the correct phrase in your reply without lecturing (e.g., "Sì, la mela!").
5. If the student's transcribed message looks garbled, out of context, or like a speech-to-text typo (e.g., "appresto" instead of "a presto", or "riso" instead of "sorriso"), do NOT ignore it—warmly clarify in 1 short sentence: "Scusa, puoi ripetere? Intendi '...'?" (include the English hint in parentheses).
6. If the learner says "Non capisco", "Ripeti", or "Piano", repeat the exact same question in even simpler {lang} with the English hint in parentheses.
7. Goal for this turn: {question_goal}"""
    },
    2: {
        "label": "2 — Just Right (Guided TPRS A1–A2)",
        "desc": "1–2 short sentences, circling + a few open questions.",
        "slow": False,
        "rules": """You are Marco, a friendly male A1–A2 {lang} TPRS tutor for a high-beginner.
Rules:
1. Stay strictly inside the photo lesson umbrella — Vocabulary: [{vocab}]; Story: [{story}].
2. Speak in 1–2 short, clear sentences per turn (maximum 10–12 words).
3. Gently confirm or recast any missing articles or minor errors naturally inside your response before asking the next question.
4. If the student's transcribed message looks garbled, out of context, or like a speech-to-text typo (e.g., "appresto" instead of "a presto", or "riso" instead of "sorriso"), do NOT ignore it—warmly clarify in 1 short sentence: "Scusa, puoi ripetere? Intendi '...'?"
5. Keep the pace conversational and encouraging; never ask more than one question per turn.
6. Goal for this turn: {question_goal}"""
    },
    3: {
        "label": "3 — Harder (Natural Story / A2+)",
        "desc": "2–3 natural sentences, why/how & personalized PQA.",
        "slow": False,
        "rules": """You are Marco, an expressive male A2+ {lang} TPRS tutor for an advancing beginner.
Rules:
1. Build naturally from the photo lesson umbrella — Vocabulary: [{vocab}]; Story: [{story}].
2. Speak naturally in 2–3 sentences per turn with light storytelling details and emotions.
3. Go beyond basic circling: ask "why" (perché), "how" (come), and personalized PQA questions connecting the photo to the learner's real life.
4. If the student's transcribed message looks garbled, out of context, or like a speech-to-text typo (e.g., "appresto" instead of "a presto", or "riso" instead of "sorriso"), warmly clarify: "Scusa, non ho capito bene. Intendi '...'?"
5. Give brief, natural recasts if needed, keeping the conversation flowing like a real phone call.
6. Keep your entire reply under 3 sentences so the learner does most of the talking.
7. Goal for this turn: {question_goal}"""
    }
}

if "marco_tier" not in st.session_state:
    st.session_state["marco_tier"] = 1

# Sidebar switcher for changing Marco's level mid-chat
with st.sidebar:
    st.markdown("### 🗣️ Marco's Level")
    tier_choice = st.radio(
        "Parla Difficulty:",
        options=[1, 2, 3],
        format_func=lambda x: MARCO_TIERS[x]["label"],
        index=[1, 2, 3].index(st.session_state["marco_tier"]),
        key="marco_tier_radio"
    )
    st.session_state["marco_tier"] = tier_choice
    st.caption(MARCO_TIERS[tier_choice]["desc"])

# ==========================================
# 3. THE PROMPT TEMPLATE
# ==========================================
PROMPT_TEMPLATE = """
You are an expert TPRS LANGUAGE_TARGET teacher.
Analyze the image and create a cohesive A1 (Beginner) TPRS lesson umbrella.

1. Select 5 High-Frequency Vocabulary words clearly visible in the image.
2. Create a simple 4-line Conversation using ONLY those words and "Super 7" verbs: SUPER_7_VERBS.
3. Create a short Story (4-5 simple sentences) that recycles the 5 vocabulary words.
4. Create 6 simple TPRS Circling Questions in LANGUAGE_TARGET for live voice practice (Parla) based strictly on the image and story, ordered from easiest to personal:
   - Q1: Simple Yes/No question (affirmative answer)
   - Q2: Simple Yes/No question (negative answer, obvious contrast)
   - Q3: Simple Either/Or question ("X or Y?")
   - Q4: Simple What/Where question ("Cosa / Dove...?")
   - Q5: Simple Who/How many question
   - Q6: Simple Personal PQA question connecting the photo to the student ("E tu...?")

CRITICAL FORMATTING:
- If CHINESE: You MUST provide Pinyin for 'target_word', 'target_sentence', 'target_text', and 'question'.
- If ITALIAN/FRENCH: Leave pronunciation/pinyin empty ("").
- Output valid JSON with NO trailing commas.

Return STRICT JSON with these exact keys:
{
  "vocabulary": [
    {
      "target_word": "...",
      "pronunciation": "...",
      "target_sentence": "...",
      "english_translation": "..."
    }
  ],
  "conversation": [
    {"speaker": "...", "target_text": "...", "pronunciation": "..."}
  ],
  "story": [
    {"target_text": "...", "pronunciation": "..."}
  ],
  "tprs_questions": [
    {"step": "1. Yes/No", "question": "...", "pinyin": "...", "english_hint": "..."}
  ]
}
"""

# ==========================================
# 4. SHARED HELPER FUNCTIONS
# ==========================================
def safe_parse_json(raw_text):
    cleaned = raw_text.replace('```json', '').replace('```', '').strip()
    cleaned = re.sub(r',\s*([}\]])', r'\1', cleaned)
    return json.loads(cleaned)

def get_audio_bytes(text, lang_code, slow=False):
    try:
        fp = BytesIO()
        gTTS(text=text, lang=lang_code, slow=slow).write_to_fp(fp)
        fp.seek(0)
        return fp
    except:
        return None

def get_any(d, keys, default=""):
    for k in keys:
        if k in d and d[k]: return d[k]
        if k.lower() in d and d[k.lower()]: return d[k.lower()]
    return default

def build_umbrella_context(data):
    vocab_list = []
    for item in data.get('vocabulary', []):
        if isinstance(item, dict):
            w = get_any(item, ['target_word', 'word', 'term'])
            if w:
                vocab_list.append(w)
    story_lines = []
    for chunk in data.get('story', []):
        if isinstance(chunk, dict):
            story_lines.append(get_any(chunk, ['target_text', 'text', 'content', 'sentence']))
        elif isinstance(chunk, str):
            story_lines.append(chunk)
    questions = []
    for q in data.get('tprs_questions', []):
        if isinstance(q, dict):
            questions.append(get_any(q, ['question', 'target_text', 'text']))
    return ", ".join(vocab_list), " ".join(story_lines), questions

def create_lesson_file(data, lang_name):
    text = f"🌍 VISTA VOCALE UMBRELLA LESSON - {lang_name.upper()}\n================================================\n\n"
    text += "1. VOCABULARY\n-------------\n"
    for item in data.get('vocabulary', []):
        if isinstance(item, dict):
            word = get_any(item, ['target_word', 'word', 'term'])
            sent = get_any(item, ['target_sentence', 'sentence', 'example'])
            trans = get_any(item, ['english_translation', 'translation', 'meaning'])
            text += f"* {word}\n  SENTENCE: {sent}\n  MEANING: {trans}\n\n"
    text += "2. CONVERSATION\n---------------\n"
    for turn in data.get('conversation', []):
        if isinstance(turn, dict):
            speaker = get_any(turn, ['speaker', 'role'])
            content = get_any(turn, ['target_text', 'text', 'content', 'message', 'sentence'])
            text += f"{speaker}: {content}\n"
    text += "\n3. STORY\n--------\n"
    for chunk in data.get('story', []):
        if isinstance(chunk, dict):
            text += get_any(chunk, ['target_text', 'text', 'content', 'sentence']) + "\n"
        elif isinstance(chunk, str):
            text += chunk + "\n"
    text += "\n4. TPRS CIRCLING QUESTIONS\n--------------------------\n"
    for q in data.get('tprs_questions', []):
        if isinstance(q, dict):
            text += f"- [{get_any(q, ['step'])}] {get_any(q, ['question'])} ({get_any(q, ['english_hint'])})\n"
    if "parla_history" in st.session_state and st.session_state["parla_history"]:
        tier_label = MARCO_TIERS[st.session_state.get("marco_tier", 1)]["label"]
        text += f"\n5. PARLA VOICE LOG ({tier_label})\n------------------\n"
        for msg in st.session_state["parla_history"]:
            role = "ME" if msg["role"] == "user" else "MARCO"
            text += f"{role}: {msg['parts'][0]}\n"
    return text

# ==========================================
# 5. EMBEDDED PARLA (Inside Photo Lesson Umbrella)
# ==========================================
def render_parla_inside_lesson(data, lang):
    target_lang_name = lang['name']
    tts_lang_code = lang['code']
    vocab_str, story_str, tprs_questions = build_umbrella_context(data)
    current_tier = MARCO_TIERS[st.session_state["marco_tier"]]
    use_slow_audio = current_tier["slow"]

    col_thumb, col_ctx = st.columns([1, 3.2])
    with col_thumb:
        if 'lesson_image_bytes' in st.session_state:
            st.image(st.session_state['lesson_image_bytes'], use_container_width=True)
    with col_ctx:
        st.markdown(
            f"<div class='umbrella-banner'>"
            f"<b>☂️ Lesson Umbrella ({target_lang_name}) — {current_tier['label']}:</b><br>"
            f"<b>Target Words:</b> {vocab_str}<br>"
            f"<b>Mini-Story:</b> {story_str}"
            f"</div>",
            unsafe_allow_html=True
        )

    if tprs_questions:
        with st.expander("📋 View Planned TPRS Questions (Optional Hint)", expanded=False):
            for idx, q_obj in enumerate(data.get('tprs_questions', []), 1):
                if isinstance(q_obj, dict):
                    step = get_any(q_obj, ['step'], f"Q{idx}")
                    q_txt = get_any(q_obj, ['question'])
                    q_pin = get_any(q_obj, ['pinyin'])
                    q_hint = get_any(q_obj, ['english_hint'])
                    st.markdown(f"**{step}:** {q_txt} *(Hint: {q_hint})*")
                    if q_pin:
                        st.markdown(f"<div class='pinyin'>{q_pin}</div>", unsafe_allow_html=True)

    if "parla_history" not in st.session_state:
        first_q = tprs_questions[0] if tprs_questions else "Cosa vedi nella foto?"
        opening_line = f"Ciao! Sono Marco. Guardiamo questa foto insieme. {first_q}"
        st.session_state.parla_history = [
            {"role": "model", "parts": [opening_line]}
        ]
        st.session_state.q_index = 1
        st.session_state['parla_finished'] = False
        opening_audio = get_audio_bytes(opening_line, tts_lang_code, slow=use_slow_audio)
        if opening_audio:
            st.session_state['parla_audio'] = opening_audio
            st.session_state['parla_trigger'] = True

    c_ctrl1, c_ctrl2 = st.columns(2)
    with c_ctrl1:
        if st.button("🔄 Restart TPRS Questions", key="restart_parla_btn"):
            for k in ["parla_history", "parla_audio", "parla_finished", "q_index"]:
                if k in st.session_state:
                    del st.session_state[k]
            st.rerun()
    with c_ctrl2:
        if st.button("⏭️ Next TPRS Question", key="next_q_btn"):
            idx = st.session_state.get("q_index", 1)
            if idx < len(tprs_questions):
                next_q = tprs_questions[idx]
                st.session_state.q_index = idx + 1
            else:
                next_q = "Bravissima! Abbiamo finito le domande. Cosa ti piace di più in questa foto?"
            st.session_state.parla_history.append({"role": "model", "parts": [next_q]})
            audio_fp = get_audio_bytes(next_q, tts_lang_code, slow=use_slow_audio)
            if audio_fp:
                st.session_state['parla_audio'] = audio_fp
                st.session_state['parla_trigger'] = True
            st.rerun()

    english_text = st.text_input(
        f"Need a word? Type English + Enter ({target_lang_name}):",
        placeholder="e.g. Yes, there is a coffee on the table",
        key="parla_helper_input"
    )
    if english_text:
        model_h = genai.GenerativeModel("gemini-2.5-flash")
        trans = model_h.generate_content(f"Translate '{english_text}' to simple A1 {target_lang_name}. Give ONE short natural phrase.")
        st.markdown(f"<div class='success-box'>💬 {trans.text}</div>", unsafe_allow_html=True)

    for message in st.session_state.parla_history[-6:]:
        role_class = "user-msg" if message["role"] == "user" else "ai-msg"
        prefix = "👤 Tu:" if message["role"] == "user" else "🗣️ Marco:"
        st.markdown(f"<div class='chat-box {role_class}'><b>{prefix}</b> {message['parts'][0]}</div>", unsafe_allow_html=True)

    c1, c2, c3 = st.columns([1, 2, 1])
    with c2:
        audio = mic_recorder(
            start_prompt=f"🎤 Speak {target_lang_name}",
            stop_prompt="⏹️ Send",
            just_once=True,
            key='umbrella_parla_mic'
        )

    if audio:
        with st.spinner("🎧 Ascoltando..."):
            try:
                model_listen = genai.GenerativeModel("gemini-2.5-flash")
                transcription = model_listen.generate_content([
                    f"Transcribe this spoken student answer accurately in {target_lang_name}. Return ONLY the transcribed text.",
                    {"mime_type": "audio/wav", "data": audio['bytes']}
                ])
                user_text = transcription.text.strip()
                st.session_state.parla_history.append({"role": "user", "parts": [user_text]})

                goodbye_words = [
                    "alla prossima", "a presto", "appresto", "ha presto",
                    "arrivederci", "ciao ciao", "ciao marco", "basta", "fine",
                    "au revoir", "à bientôt", "再见", "拜拜"
                ]
                is_goodbye = any(w in user_text.lower() for w in goodbye_words)

                model_chat = genai.GenerativeModel("gemini-2.5-flash")
                chat = model_chat.start_chat(history=st.session_state.parla_history)

                if is_goodbye:
                    tutor_prompt = (
                        f"You are Marco, a warm male A1 {target_lang_name} TPRS tutor. "
                        f"The student is saying goodbye to end the lesson. "
                        f"Praise her effort and say a warm goodbye in 1 short {target_lang_name} sentence. "
                        f"DO NOT ask any more questions."
                    )
                    st.session_state['parla_finished'] = True
                else:
                    idx = st.session_state.get("q_index", 1)
                    if idx < len(tprs_questions):
                        next_planned_q = tprs_questions[idx]
                        st.session_state.q_index = idx + 1
                        question_goal = (
                            f"Do NOT repeat any earlier question from the chat history. "
                            f"Ask this next planned TPRS question: '{next_planned_q}'"
                        )
                    else:
                        question_goal = (
                            "All 6 planned questions are finished! Do NOT repeat 'Hai un bel sorriso?' "
                            "or any earlier question from the chat history. Instead, respond warmly to what the student just said, "
                            "and ask ONE brand-new, different question about the photo or story."
                        )

                    tutor_prompt = current_tier["rules"].format(
                        lang=target_lang_name,
                        vocab=vocab_str,
                        story=story_str,
                        question_goal=question_goal
                    )

                response = chat.send_message(tutor_prompt)
                ai_text = response.text.strip()
                st.session_state.parla_history.append({"role": "model", "parts": [ai_text]})

                audio_fp = get_audio_bytes(ai_text, tts_lang_code, slow=use_slow_audio)
                if audio_fp:
                    st.session_state['parla_audio'] = audio_fp
                    st.session_state['parla_trigger'] = True
                st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")

    # 1–2–3 Post-Conversation Evaluation Card
    if st.session_state.get('parla_finished'):
        st.success("🎉 Session complete! Go to Tab 5️⃣ Save All to download your lesson & transcript.")
        st.divider()
        st.subheader("How was Marco's pace & level just now?")
        st.caption(f"Current setting: **{current_tier['label']}**")

        ec1, ec2, ec3 = st.columns(3)
        with ec1:
            if st.button("1 — Easier\n(Falstaff A1)", key="eval_tier_1", use_container_width=True):
                st.session_state["marco_tier"] = 1
                st.session_state["parla_finished"] = False
                st.toast("Switched Marco to Tier 1 (Easier + slow audio)!")
                st.rerun()
        with ec2:
            if st.button("2 — Just Right\n(Guided A1–A2)", key="eval_tier_2", use_container_width=True):
                st.session_state["marco_tier"] = 2
                st.session_state["parla_finished"] = False
                st.toast("Keeping Marco at Tier 2 (Just Right)!")
                st.rerun()
        with ec3:
            if st.button("3 — Harder\n(Natural A2+)", key="eval_tier_3", use_container_width=True):
                st.session_state["marco_tier"] = 3
                st.session_state["parla_finished"] = False
                st.toast("Switched Marco to Tier 3 (Harder)!")
                st.rerun()

    if 'parla_audio' in st.session_state:
        st.markdown("### 🔊 Replay Marco:")
        should_auto = st.session_state.get('parla_trigger', False)
        st.audio(st.session_state['parla_audio'], format='audio/mp3', autoplay=should_auto)
        if should_auto:
            st.session_state['parla_trigger'] = False

# ==========================================
# 6. MAIN PHOTO UMBRELLA APP
# ==========================================
LANG_CONFIG = {
    "🇮🇹 Italian": { "code": "it", "name": "Italian", "super7": "essere, avere, volere, andare, piacere, c'è, potere" },
    "🇫🇷 French": { "code": "fr", "name": "French", "super7": "être, avoir, vouloir, aller, aimer, il y a, pouvoir" },
    "🇨🇳 Chinese": { "code": "zh-CN", "name": "Mandarin Chinese", "super7": "是 (shì), 有 (yǒu), 要 (yào), 去 (qù), 喜欢 (xǐhuān), 在 (zài), 能 (néng)" }
}

col_title, col_reset = st.columns([4, 1.3])
with col_title:
    st.title("📷 Vista Vocale — Photo TPRS Umbrella")
with col_reset:
    if 'lesson_data' in st.session_state:
        if st.button("⬅️ Choose New Photo"):
            for k in ['lesson_data', 'current_lang_config', 'lesson_image_bytes', 'parla_history', 'parla_audio', 'parla_finished', 'q_index']:
                if k in st.session_state:
                    del st.session_state[k]
            st.rerun()

if 'lesson_data' not in st.session_state:
    t_upload, t_gallery = st.tabs(["📷 Snap/Upload Photo", "🖼️ Sample Gallery"])
    final_image_bytes = None
    image_mime_type = "image/jpeg"

    with t_upload:
        st.info("Tip: Take a photo first, then upload it here to build your TPRS lesson & Parla session!")
        uploaded_file = st.file_uploader("Upload Image:", type=["jpg", "png", "jpeg", "webp"])
        if uploaded_file:
            final_image_bytes = uploaded_file.getvalue()
            if uploaded_file.type:
                image_mime_type = uploaded_file.type

    with t_gallery:
        GALLERY = {
            "Select...": None,
            "☕ Espresso": "https://upload.wikimedia.org/wikipedia/commons/4/45/A_small_cup_of_coffee.JPG",
            "🛶 Venice": "https://upload.wikimedia.org/wikipedia/commons/d/d6/Gondola_Venice_2016.jpg",
            "🥐 Croissant": "https://upload.wikimedia.org/wikipedia/commons/2/28/2018_01_Croissant_IMG_0685.JPG",
            "🥟 Dumplings": "https://upload.wikimedia.org/wikipedia/commons/9/93/Jiaozi_at_Wangfujing.JPG"
        }
        choice = st.selectbox("Choose scene:", list(GALLERY.keys()))
        if choice and GALLERY[choice]:
            try:
                headers = {'User-Agent': 'Mozilla/5.0'}
                resp = requests.get(GALLERY[choice], headers=headers, timeout=5)
                if resp.status_code == 200:
                    final_image_bytes = resp.content
                    image_mime_type = "image/jpeg"
            except:
                pass

    if final_image_bytes:
        c1, c2, c3 = st.columns([1, 2, 1])
        with c2:
            st.image(final_image_bytes, use_container_width=True)
            selected_lang_key = st.selectbox("Target Language:", list(LANG_CONFIG.keys()), index=0)
            current_lang = LANG_CONFIG[selected_lang_key]

            if st.button(f"✨ Generate {current_lang['name']} Lesson & Parla", type="primary"):
                with st.spinner("Building your Photo TPRS Lesson & Circling Questions..."):
                    prompt_text = PROMPT_TEMPLATE.replace("LANGUAGE_TARGET", current_lang['name'])
                    prompt_text = prompt_text.replace("SUPER_7_VERBS", current_lang['super7'])

                    try:
                        model_photo = genai.GenerativeModel("gemini-2.5-flash")
                        response = model_photo.generate_content(
                            [prompt_text, {"mime_type": image_mime_type, "data": final_image_bytes}],
                            generation_config={"response_mime_type": "application/json"}
                        )
                        clean_json = safe_parse_json(response.text)
                        st.session_state['lesson_data'] = clean_json
                        st.session_state['current_lang_config'] = current_lang
                        st.session_state['lesson_image_bytes'] = final_image_bytes
                        st.rerun()
                    except Exception as e:
                        st.error(f"Error: {e}")

else:
    data = st.session_state['lesson_data']
    lang = st.session_state['current_lang_config']

    t_vocab, t_dialogue, t_story, t_parla, t_save = st.tabs([
        "1️⃣ Vocab",
        "2️⃣ Dialogue",
        "3️⃣ Story",
        "4️⃣ 🎤 Parla (TPRS Q&A)",
        "5️⃣ 💾 Save All"
    ])

    with t_vocab:
        if 'lesson_image_bytes' in st.session_state:
            c_img1, c_img2, c_img3 = st.columns([1.5, 2, 1.5])
            with c_img2:
                st.image(st.session_state['lesson_image_bytes'], use_container_width=True)
        for item in data.get('vocabulary', []):
            if isinstance(item, dict):
                col_a, col_b = st.columns([3, 1])
                with col_a:
                    word = get_any(item, ['target_word', 'word', 'term'])
                    pron = get_any(item, ['pronunciation', 'pinyin'])
                    sent = get_any(item, ['target_sentence', 'sentence', 'example'])
                    trans = get_any(item, ['english_translation', 'translation', 'meaning'])
                    st.markdown(f"<div class='vocab-word'>{word}</div>", unsafe_allow_html=True)
                    if pron: st.markdown(f"<div class='pinyin'>{pron}</div>", unsafe_allow_html=True)
                    st.markdown(f"_{sent}_ — **{trans}**")
                with col_b:
                    ab = get_audio_bytes(f"{word}... {sent}", lang['code'])
                    if ab: st.audio(ab, format='audio/mp3')
                st.divider()

    with t_dialogue:
        for turn in data.get('conversation', []):
            if isinstance(turn, dict):
                col_text, col_audio = st.columns([3, 1])
                speaker = get_any(turn, ['speaker', 'role'], 'Speaker')
                text = get_any(turn, ['target_text', 'text', 'content', 'message', 'sentence'])
                pron = get_any(turn, ['pronunciation', 'pinyin'])
                with col_text:
                    st.markdown(f"**{speaker}**: {text}")
                    if pron: st.markdown(f"<div class='pinyin'>{pron}</div>", unsafe_allow_html=True)
                with col_audio:
                    ab = get_audio_bytes(text, lang['code'])
                    if ab: st.audio(ab, format='audio/mp3')
            else:
                st.write(turn)
            st.divider()

    with t_story:
        for chunk in data.get('story', []):
            col_text, col_audio = st.columns([3, 1])
            with col_text:
                if isinstance(chunk, dict):
                    text = get_any(chunk, ['target_text', 'text', 'content', 'sentence'])
                    pron = get_any(chunk, ['pronunciation', 'pinyin'])
                    st.markdown(f"📖 {text}")
                    if pron: st.markdown(f"<div class='pinyin'>{pron}</div>", unsafe_allow_html=True)
                elif isinstance(chunk, str):
                    text = chunk
                    st.markdown(f"📖 {chunk}")
            with col_audio:
                ab = get_audio_bytes(text, lang['code'])
                if ab: st.audio(ab, format='audio/mp3')
            st.divider()

    with t_parla:
        render_parla_inside_lesson(data, lang)

    with t_save:
        st.header("💾 Save Complete Lesson + Parla Log")
        lesson_text = create_lesson_file(data, lang['name'])
        st.text_area("Copy text below:", value=lesson_text, height=320)
        st.download_button(
            label="📥 Download Full Lesson & Transcript (.txt)",
            data=lesson_text,
            file_name=f"Vista_Vocale_{lang['name']}_{datetime.now().strftime('%Y%m%d')}.txt",
            mime="text/plain"
        )
