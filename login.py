"""
Sarvajnaya CRM - Login Page
----------------------------
Updated login screen with a custom background image and a modern, transparent login card.
"""

import time
from pathlib import Path
import base64
import streamlit as st
import auth

ASSETS_DIR = Path(__file__).parent / "assets"

def get_base64_of_bin_file(bin_file):
    with open(bin_file, 'rb') as f:
        data = f.read()
    return base64.b64encode(data).decode()

def _load_css(filename: str):
    css_path = ASSETS_DIR / filename
    if css_path.exists():
        st.markdown(f"<style>{css_path.read_text()}</style>", unsafe_allow_html=True)

_PERSON_ICON_SVG = """
<div class="sv-person-icon-wrap">
  <svg viewBox="0 0 100 100" width="72" height="72" fill="none" xmlns="http://www.w3.org/2000/svg">
    <circle cx="50" cy="34" r="17" stroke="white" stroke-width="3"/>
    <path d="M18 90c0-24.3 14.3-40.5 32-40.5s32 16.2 32 40.5" stroke="white"
          stroke-width="3" stroke-linecap="round" fill="none"/>
  </svg>
</div>
"""

def render_login_page():
    st.set_page_config(
        page_title="Sarvajnaya CRM — Login",
        page_icon="🔐",
        layout="centered",
        initial_sidebar_state="collapsed",
    )
    
    # Hide Streamlit chrome
    st.markdown(
        "<style>"
        "section[data-testid='stSidebar']{display:none !important;} "
        "header[data-testid='stHeader']{display:none !important;} "
        "div[data-testid='stToolbar']{visibility:hidden;} "
        "div[data-testid='stDecoration']{display:none !important;} "
        "#MainMenu, footer{visibility:hidden;}"
        "</style>",
        unsafe_allow_html=True,
    )

    # Load background image
    bg_img_path = ASSETS_DIR / "login_background.webp"
    if bg_img_path.exists():
        bin_str = get_base64_of_bin_file(bg_img_path)
        page_bg_img = f'''
        <style>
        .stApp {{
            background-image: url("data:image/webp;base64,{bin_str}");
            background-size: cover;
            background-position: center;
            background-repeat: no-repeat;
            background-attachment: fixed;
        }}
        .stApp::before {{
            content: "";
            position: absolute;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background-color: rgba(0, 0, 0, 0.4); /* Dark overlay for better contrast */
            z-index: 0;
        }}
        </style>
        '''
        st.markdown(page_bg_img, unsafe_allow_html=True)

    _load_css("login_style.css")

    st.markdown('<div class="sv-login-outer">', unsafe_allow_html=True)
    col_l, col_c, col_r = st.columns([1, 1.5, 1])
    with col_c:
        with st.container(key="login_card"):
            # Display the new image at the top of the login card
            new_img_path = ASSETS_DIR / "new_login_image.webp"
            if new_img_path.exists():
                st.image(str(new_img_path), use_container_width=True)
            else:
                st.markdown(_PERSON_ICON_SVG, unsafe_allow_html=True)
                
            st.markdown('<div class="sv-login-heading">User Login</div>', unsafe_allow_html=True)

            username = st.text_input(
                "Email ID", key="login_username",
                placeholder="Email ID",
            )

            show_pw = st.session_state.get("show_pw", False)
            password = st.text_input(
                "Password", key="login_password",
                type="default" if show_pw else "password",
                placeholder="Password",
            )
            
            col_pw1, col_pw2 = st.columns([8, 2])
            with col_pw2:
                if st.button("🙈" if show_pw else "👁️", key="toggle_pw_btn", type="tertiary"):
                    st.session_state["show_pw"] = not show_pw
                    st.rerun()

            st.markdown('<div class="sv-spacer"></div>', unsafe_allow_html=True)

            col_rem, col_forgot = st.columns([6, 4])
            with col_rem:
                remember_me = st.checkbox("Remember me", key="login_remember")
            with col_forgot:
                forgot_clicked = st.button("Forgot Password?", key="forgot_pw_btn", type="tertiary")

            if forgot_clicked:
                st.info("🔑 Please contact your system administrator to reset your password.")

            login_clicked = st.button("LOGIN", key="login_submit_btn", use_container_width=True)

            if login_clicked:
                with st.spinner("Authenticating..."):
                    time.sleep(0.5)
                    success, message = auth.attempt_login(username, password, remember_me)
                if success:
                    st.success("✅ Login successful!")
                    time.sleep(0.4)
                    st.rerun()
                else:
                    st.error(f"❌ {message}")

            st.markdown(
                '<div class="sv-login-footer">'
                "Default demo logins &mdash; <b>admin / Admin@123</b><br>"
                "<b>employee / Employee@123</b>"
                "</div>",
                unsafe_allow_html=True,
            )
    st.markdown('</div>', unsafe_allow_html=True)
