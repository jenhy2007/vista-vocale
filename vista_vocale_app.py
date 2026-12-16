import streamlit as st
import requests
import json
from io import BytesIO
from datetime import datetime
from gtts import gTTS
import google.generativeai as genai
from streamlit_mic_recorder import mic_recorder

# ==========================================
# 1. GLOBAL CONFIG & STYLING
# ==========================================
st.set_page_config(page_title="Vista Vocale Super App", layout="wide")

# API KEY SETUP
try:
    API_KEY = st.secrets["GEMINI_API_KEY"]
    genai.configure(api_key=API_KEY)
except:
    st.error("❌ API Key missing. Please check Secrets.")
    st.stop()

# GLOBAL CSS (Updated for High Contrast)
st.markdown("""
<style>
    html, body, [class*="css"] { font-size: 18px !important; }
    
    /* Big Buttons - HIGH CONTRAST (Dark Blue + White Text) */
    div.stButton > button {
        width: 100%; 
        height: 80px; 
        font-size: 20px; 
        font-weight: bold;
        border-radius: 15px; 
        margin-bottom: 10px; 
        background-color: #1565c0; /* Dark Blue */
        color: white !important;   /* White Text */
        border: none;
    }
    div.stButton > button:hover { 
        background-color: #0d47a1; /* Even Darker Blue on Hover */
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
    .success-box { padding: 10px; background-color: #e8f5e9; border-radius: 10px; color: #1b5e20; font-weight: bold;}
</style>
""", unsafe_allow_html=True)

# ==========================================
# 2. THE PROMPT TEMPLATE
# ==========================================
PROMPT_TEMPLATE = """
You are an expert TPRS LANGUAGE_TARGET teacher.
Analyze the image and create a lesson.
1. Select 5 High-Frequency Vocabulary words visible in the image.
2. Create a simple Conversation that uses ONLY these words and "Super 7" verbs: SUPER_7_VERBS.
3. Create a Story (5-6 sentences) that RECYCLES the vocab words.
4. Keep level A1 (Beginner).

CRITICAL FORMATTING:
- If CHINESE: You MUST provide Pinyin for the 'target_word' AND the 'target_sentence'.
- If ITALIAN/FRENCH: Leave pronunciation empty.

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
  "conversation": [{"speaker": "...", "target_text": "...", "pronunciation": "..."}],
  "story": [{"target_text": "...", "pronunciation": "..."}]
}
"""

# ==========================================
# 3. SHARED HELPER FUNCTIONS
# ==========================================
def get_audio_bytes(text, lang_code):
    try:
        fp = BytesIO()
        gTTS(text=text, lang=lang_code).write_to_fp(fp)
        fp.seek(0)
        return fp
    except: return None

def get_any(d, keys, default=""):
    for k in keys:
        if k in d and d[k]: return d[k]
        if k.lower() in d and d[k.lower()]: return d[k.lower()]
    return default

def create_lesson_file(data, lang_name):
    text = f"🌍 VISTA VOCALE - {lang_name.upper()} LESSON\n==========================================\n\n"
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
    return text

# ==========================================
# 4. APP A: VISTA VOCALE (Photo Lesson)
# ==========================================
def run_photo_app():
    c_head1, c_head2 = st.columns([1, 5])
    with c_head1:
        if st.button("⬅️ Home"):
            st.session_state.current_page = "home"
            st.rerun()
    with c_head2:
        st.title("📷 Photo Lesson")

    LANG_CONFIG = {
        "🇮🇹 Italian": { "code": "it", "name": "Italian", "super7": "essere, avere, volere, andare, piacere, c'è, potere" },
        "🇫🇷 French": { "code": "fr", "name": "French", "super7": "être, avoir, vouloir, aller, aimer, il y a, pouvoir" },
        "🇨🇳 Chinese": { "code": "zh-CN", "name": "Mandarin Chinese", "super7": "是 (shì), 有 (yǒu), 要 (yào), 去 (qù), 喜欢 (xǐhuān), 在 (zài), 能 (néng)" }
    }

    t_upload, t_gallery = st.tabs(["📷 Snap/Upload", "🖼️ Gallery"])
    final_image_bytes = None
    image_mime_type = "image/jpeg"

    with t_upload:
        st.info("Tip: Take photo first, then upload!")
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
            except: pass

    st.markdown("---")

    if final_image_bytes:
        c1, c2, c3 = st.columns([1, 2, 1]) 
        with c2:
            st.image(final_image_bytes, use_container_width=True)
            selected_lang_key = st.selectbox("Target Language:", list(LANG_CONFIG.keys()), index=0)
            current_lang = LANG_CONFIG[selected_lang_key]
            
            if st.button(f"Click to Generate {current_lang['name']} Lesson", type="primary"):
                with st.spinner("Analyzing image..."):
                    prompt_text = PROMPT_TEMPLATE.replace("LANGUAGE_TARGET", current_lang['name'])
                    prompt_text = prompt_text.replace("SUPER_7_VERBS", current_lang['super7'])
                    
                    try:
                        model_photo = genai.GenerativeModel("gemini-2.5-flash")
                        response = model_photo.generate_content(
                            [prompt_text, {"mime_type": image_mime_type, "data": final_image_bytes}],
                            generation_config={"response_mime_type": "application/json"}
                        )
                        raw_text = response.text
                        clean_json = json.loads(raw_text.replace('```json', '').replace('```', '').strip())
                        st.session_state['lesson_data'] = clean_json
                        st.session_state['current_lang_config'] = current_lang
                    except Exception as e:
                        st.error(f"Error: {e}")

    # DISPLAY LESSON
    if 'lesson_data' in st.session_state:
        data = st.session_state['lesson_data']
        lang = st.session_state['current_lang_config']
        
        t1, t2, t3, t4 = st.tabs(["📖 Vocab", "🗣️ Chat", "📜 Story", "💾 Save"])
        
        with t1: 
            for item in data.get('vocabulary', []):
                if isinstance(item, dict):
                    col_a, col_b = st.columns([3, 1])
                    with col_a:
                        word = get_any(item, ['target_word', 'word', 'term'])
                        pron = get_any(item, ['pronunciation', 'pinyin'])
                        sent = get_any(item, ['target_sentence', 'sentence', 'example'])
                        st.markdown(f"<div class='vocab-word'>{word}</div>", unsafe_allow_html=True)
                        if pron: st.markdown(f"<div class='pinyin'>{pron}</div>", unsafe_allow_html=True)
                        st.markdown(f"_{sent}_")
                    with col_b:
                        ab = get_audio_bytes(f"{word}... {sent}", lang['code'])
                        if ab: st.audio(ab, format='audio/mp3')
                    st.divider()
        
        with t2:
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
        
        with t3:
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

        with t4:
            st.header("💾 Save Notes")
            lesson_text = create_lesson_file(data, lang['name'])
            st.text_area("Copy text below:", value=lesson_text, height=300)
            st.download_button(label=f"📥 Download (.txt)", data=lesson_text, file_name=f"{lang['name']}_Lesson.txt", mime="text/plain")

# ==========================================
# 5. APP B: PARLA (Voice Chat)
# ==========================================
def run_parla_app():
    c_head1, c_head2 = st.columns([1, 5])
    with c_head1:
        if st.button("⬅️ Home"):
            st.session_state.current_page = "home"
            st.rerun()
    with c_head2:
        st.title("🗣️ Parla con Giulia")

    with st.sidebar:
        st.title("📚 Log")
        transcript = f"🇮🇹 Parla Log - {datetime.now().strftime('%Y-%m-%d')}\n\n"
        if "parla_history" in st.session_state:
            for msg in st.session_state.parla_history:
                role = "ME" if msg["role"] == "user" else "GIULIA"
                transcript += f"{role}: {msg['parts'][0]}\n\n"
        st.download_button("📥 Download Log", transcript, "log.txt")

    english_text = st.text_input("Helper (Type English + Enter):", placeholder="e.g. I am hungry")
    if english_text:
        model_h = genai.GenerativeModel("gemini-2.5-flash")
        trans = model_h.generate_content(f"Translate '{english_text}' to Italian. ONE best option.")
        st.markdown(f"<div class='success-box'>🇮🇹 {trans.text}</div>", unsafe_allow_html=True)

    if "parla_history" not in st.session_state:
        st.session_state.parla_history = [
            {"role": "user", "parts": ["Ciao!"]},
            {"role": "model", "parts": ["Ciao! Sono Giulia. Di cosa vuoi parlare?"]}
        ]

    for message in st.session_state.parla_history[-4:]: 
        role_class = "user-msg" if message["role"] == "user" else "ai-msg"
        prefix = "👤 Tu:" if message["role"] == "user" else "🇮🇹 Giulia:"
        st.markdown(f"<div class='chat-box {role_class}'><b>{prefix}</b> {message['parts'][0]}</div>", unsafe_allow_html=True)

    c1, c2, c3 = st.columns([1, 2, 1])
    with c2:
        audio = mic_recorder(start_prompt="🎤 Speak Italian", stop_prompt="⏹️ Send", just_once=True, key='parla_mic')

    if audio:
        with st.spinner("🎧 Ascoltando..."):
            try:
                model_listen = genai.GenerativeModel("gemini-2.5-flash")
                transcription = model_listen.generate_content(["Transcribe to Italian.", {"mime_type": "audio/wav", "data": audio['bytes']}])
                user_text = transcription.text
                st.session_state.parla_history.append({"role": "user", "parts": [user_text]})
                
                model_chat = genai.GenerativeModel("gemini-2.5-flash")
                chat = model_chat.start_chat(history=st.session_state.parla_history)
                response = chat.send_message("Reply in simple Italian (A1). Short answer.")
                ai_text = response.text
                st.session_state.parla_history.append({"role": "model", "parts": [ai_text]})
                
                tts = gTTS(text=ai_text, lang='it')
                audio_fp = BytesIO()
                tts.write_to_fp(audio_fp)
                audio_fp.seek(0)
                st.session_state['parla_audio'] = audio_fp
                st.session_state['parla_trigger'] = True
                st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")

    if 'parla_audio' in st.session_state:
        st.markdown("### 🔊 Replay:")
        should_auto = st.session_state.get('parla_trigger', False)
        st.audio(st.session_state['parla_audio'], format='audio/mp3', autoplay=should_auto)
        if should_auto: st.session_state['parla_trigger'] = False

# ==========================================
# 6. MAIN MENU ROUTER
# ==========================================
if 'current_page' not in st.session_state:
    st.session_state.current_page = "home"

if st.session_state.current_page == "home":
    st.title("📱 Vista Vocale Super App")
    st.markdown("### Choose your practice:")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("📷 Photo Lesson"):
            st.session_state.current_page = "photo"
            st.rerun()
    with col2:
        if st.button("🗣️ Parla (Chat)"):
            st.session_state.current_page = "parla"
            st.rerun()
elif st.session_state.current_page == "photo":
    run_photo_app()
elif st.session_state.current_page == "parla":
    run_parla_app()
