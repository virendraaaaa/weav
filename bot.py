"""Bot Connect Account - GenityBoost / Weavy.

Cara pakai:
1. Pastikan Chrome/Chromium terinstall via Playwright.
2. Buat venv:  python -m venv venv
3. Install:   .\venv\Scripts\pip install -r requirements.txt
4. Install browser: .\venv\Scripts\python -m playwright install chromium
5. Jalankan:  .\venv\Scripts\python bot.py
"""

import csv
import json
import logging
import os
import random
import sys
import time
from typing import Optional

import requests
from playwright.sync_api import (
    sync_playwright,
    Browser,
    BrowserContext,
    Page,
    TimeoutError as PlaywrightTimeoutError,
)

from config import (
    CONNECT_TOKEN,
    DEFAULT_PASSWORD,
    ENDPOINT,
    FIREBASE_API_KEY,
    INPUT_FILE,
    LOG_FILE,
    MAX_DELAY,
    MIN_DELAY,
    OUTPUT_FILE,
    PROGRESS_FILE,
    PROVIDER_URL,
    HEADLESS,
)
from parser import parse_emails

os.makedirs("logs", exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)


def human_delay(a: float = MIN_DELAY, b: float = MAX_DELAY) -> None:
    time.sleep(random.uniform(a, b))


def human_type(element, text: str) -> None:
    element.press_sequentially(text, delay=random.uniform(30, 120))


def manual_continue(message: str) -> None:
    input(f"\n[MANUAL] {message}\nTekan Enter di terminal untuk melanjutkan...")


def is_google_challenge(page: Page) -> bool:
    try:
        url = page.url or ""
    except Exception:
        url = ""
    if any(
        x in url
        for x in [
            "interstitials",
            "CheckCookie",
            "signin/rejected",
            "disabled",
        ]
    ):
        return True
    if "challenge" in url and "challenge/pwd" not in url:
        return True
    try:
        body_text = page.locator("body").inner_text().lower()
    except Exception:
        body_text = ""
    return any(
        t in body_text
        for t in [
            "confirm it's you",
            "2-step",
            "two-factor",
            "verifikasi 2 langkah",
            "verifikasi identitas",
            "verify it's you",
            "captcha",
            "tuliskan karakter yang anda lihat",
            "type the text you hear or see",
        ]
    )


def get_or_focus_email_input(page: Page):
    """Cari input email Google. Jika muncul pemilih akun, klik 'Use another account'."""
    try:
        page.wait_for_selector("//input[@type='email' or @id='identifierId']", state="visible", timeout=10000)
        return page.locator("//input[@type='email' or @id='identifierId']")
    except PlaywrightTimeoutError:
        pass

    other_account_texts = [
        "Use another account",
        "Add another account",
        "Tambahkan akun",
        "Gunakan akun lain",
        "Akun lain",
        "Add account",
    ]
    for text in other_account_texts:
        try:
            link = page.locator(f"//*[contains(text(), '{text}')]").first
            if link.is_visible():
                link.click()
                logger.info("Mengklik '%s' di pemilih akun Google", text)
                page.wait_for_selector("//input[@type='email' or @id='identifierId']", state="visible", timeout=15000)
                return page.locator("//input[@type='email' or @id='identifierId']")
        except Exception:
            continue

    raise PlaywrightTimeoutError("Tidak dapat menemukan input email Google")


def google_login(page: Page, email: str, password: str) -> None:
    """Login ke Google via accounts.google.com."""
    logger.info("Login Google sebagai %s", email)
    page.goto(
        "https://accounts.google.com/ServiceLogin?flowName=GlifWebSignIn&flowEntry=ServiceLogin"
    )

    # Email
    email_input = get_or_focus_email_input(page)
    email_input.clear()
    human_type(email_input, email)
    human_delay(0.5, 1.2)
    email_input.press("Enter")

    # Password
    password_entered = False
    for attempt in range(3):
        try:
            page.wait_for_selector(
                "//input[@type='password' or @name='Passwd' or @id='password' or @aria-label='Enter your password']",
                state="visible",
                timeout=25000,
            )
            password_input = page.locator(
                "//input[@type='password' or @name='Passwd' or @id='password' or @aria-label='Enter your password']"
            )
            password_input.clear()
            human_type(password_input, password)
            human_delay(0.5, 1.2)
            password_input.press("Enter")
            password_entered = True
            break
        except Exception as e:
            logger.warning("Error saat mencari/mengisi password, mencoba lagi...: %s", e)
            time.sleep(1)

    if not password_entered:
        raise PlaywrightTimeoutError("Gagal menginput password")

    time.sleep(5)

    if is_google_challenge(page):
        manual_continue(
            "Google meminta verifikasi (CAPTCHA/2FA/telepon). "
            "Selesaikan di browser, lalu tekan Enter."
        )

    # Tunggu login selesai (accounts.google.com hilang atau speedbump muncul)
    start_wait = time.time()
    while time.time() - start_wait < 60:
        try:
            url = page.url or ""
        except Exception:
            break

        if "accounts.google.com" not in url:
            break

        if is_google_challenge(page):
            manual_continue(
                "Google meminta verifikasi (CAPTCHA/2FA/telepon). "
                "Selesaikan di browser, lalu tekan Enter."
            )
            break

        page_source = page.content().lower() if page.content() else ""
        if "speedbump" in url or any(k in page_source for k in ["selamat datang", "welcome to your new account", "akun baru anda"]):
            scroll_and_click_mengerti(page, timeout=15)
            time.sleep(2)
            continue
        time.sleep(1)


def provider_google_signin(page: Page) -> bool:
    """Cari dan klik tombol Sign in with Google di provider."""
    human_delay(2, 4)

    xpaths = [
        "//button[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'google')][contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'sign')]",
        "//button[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'google')][contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'continue')]",
        "//button[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'google')][contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'masuk')]",
        "//button[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'sign in with google') or contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'continue with google') or contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'masuk dengan google') ]",
        "//a[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'google') and contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'sign')]",
        "//button[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'google')]",
        "//*[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'sign in')]",
    ]

    for xp in xpaths:
        try:
            btn = page.locator(xp).first
            if btn.is_visible() and btn.is_enabled():
                btn.click()
                return True
        except Exception:
            continue
    return False


def auto_select_google_account(page: Page, email: str, timeout: int = 15) -> bool:
    """Jika popup/tab Gmail menampilkan pemilihan akun, klik akun pertama lalu 'Lanjutkan'."""
    try:
        url = page.url or ""
    except Exception:
        return False

    if "accounts.google.com" not in url:
        return False

    logger.info("Mencoba auto-pilih akun untuk %s...", email)
    email_lower = email.lower().strip()
    username = email_lower.split("@")[0]

    email_xpath_variants = [
        f"//*[@data-email='{email_lower}']",
        f"//div[@jsname='bQIQze'][contains(translate(@data-email, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{email_lower}')]",
        f"//*[contains(translate(@data-email,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]",
        f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]/ancestor::div[@role='link']",
        f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]/ancestor::div[@jsname='WjP7fb']",
        f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]/ancestor::li",
        f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]",
        f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{username}')]",
    ]

    clicked = False
    combined_email_xpath = " | ".join(email_xpath_variants)
    try:
        elements = page.locator(combined_email_xpath)
        count = elements.count()
        for i in range(count):
            el = elements.nth(i)
            if el.is_visible() and el.is_enabled():
                try:
                    el.click()
                except Exception:
                    page.evaluate("arguments[0].click();", el.element_handle())
                logger.info("Elemen akun berhasil diklik")
                clicked = True
                human_delay(1.0, 2.0)
                break
    except Exception as e:
        logger.debug("Gagal mencari/mengklik akun: %s", e)

    # Cari tombol Lanjutkan / Continue / Allow / Confirm / Next
    btn_xpaths = [
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lanjutkan')]",
        "//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lanjutkan')]",
        "//div[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lanjutkan')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'continue')]",
        "//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'continue')]",
        "//div[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'continue')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'allow')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'izinkan')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'next')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'berikutnya')]",
    ]

    combined_btn_xpath = " | ".join(btn_xpaths)
    try:
        btn_continue = page.locator(combined_btn_xpath).first
        btn_continue.wait_for(state="visible", timeout=5000)
        try:
            btn_continue.click()
            logger.info("Tombol Lanjutkan/Continue/Next diklik via click standar")
        except Exception:
            page.evaluate("arguments[0].click();", btn_continue.element_handle())
            logger.info("Tombol Lanjutkan/Continue/Next diklik via JS")
        return True
    except Exception:
        pass

    return clicked


def scroll_and_click_mengerti(page: Page, timeout: int = 15) -> bool:
    """Scroll ke paling bawah halaman welcome lalu klik 'Saya mengerti'."""
    try:
        url = page.url or ""
        page_source = page.content().lower()
    except Exception:
        return False

    welcome_keywords = [
        "selamat datang di akun baru anda",
        "welcome to your new account",
        "selamat datang",
        "welcome to",
        "akun baru anda",
        "new account",
        "speedbump",
    ]
    if not any(k in page_source for k in welcome_keywords) and "welcome" not in url.lower() and "speedbump" not in url.lower():
        return False

    logger.info("Halaman Welcome terdeteksi, melakukan scroll ke bawah...")
    try:
        page.evaluate("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(0.5)
        page.keyboard.press("End")
        time.sleep(0.2)
        page.keyboard.press("End")
    except Exception:
        pass

    mengerti_xpaths = [
        "//input[@id='confirm']",
        "//input[@name='confirm' and @type='submit']",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'saya mengerti')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'i understand')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'accept')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'agree')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lanjutkan')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'continue')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'berikutnya')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'next')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'saya setuju')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'setuju')]",
        "//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'saya mengerti')]",
        "//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'i understand')]",
        "//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lanjutkan')]",
        "//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'continue')]",
        "//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'setuju')]",
        "//div[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'saya mengerti')]",
        "//div[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'i understand')]",
        "//div[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lanjutkan')]",
        "//div[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'continue')]",
        "//div[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'setuju')]",
    ]

    combined_xpath = " | ".join(mengerti_xpaths)
    try:
        elements = page.locator(combined_xpath)
        count = elements.count()
        for i in range(count):
            el = elements.nth(i)
            if el.is_visible() and el.is_enabled():
                try:
                    el.click(timeout=3000)
                    logger.info("Tombol 'Saya mengerti / I understand / Lanjutkan / Setuju' diklik via click standar")
                except Exception:
                    page.evaluate("arguments[0].click();", el.element_handle())
                    logger.info("Tombol 'Saya mengerti / I understand / Lanjutkan / Setuju' diklik via JS")
                
                try:
                    el.wait_for(state="detached", timeout=5000)
                except Exception:
                    pass
                return True
    except Exception as e:
        logger.warning("Gagal menemukan/mengklik tombol 'Saya mengerti' secara otomatis: %s", e)

    logger.warning("Tombol 'Saya mengerti' tidak ditemukan atau gagal diklik secara otomatis")
    manual_continue(
        "Halaman Google Welcome/Speedbump terdeteksi, tetapi bot tidak berhasil mengklik tombol secara otomatis.\n"
        "Silakan klik tombol 'Saya mengerti' / 'Lanjutkan' / 'Saya setuju' / 'Next' secara manual di browser, lalu tekan Enter di terminal."
    )
    return True


def handle_google_auth_tab(page: Page, email: str, password: str, timeout: int = 120) -> None:
    """Mengurus seluruh proses login Google & otorisasi OAuth di dalam tab Google Sign-In."""
    start_time = time.time()
    email_lower = email.lower().strip()
    username = email_lower.split("@")[0]
    
    email_entered = False
    password_entered = False
    
    while time.time() - start_time < timeout:
        if page.is_closed():
            break
            
        try:
            url = page.url or ""
            page_src = page.content().lower() if page.content() else ""
        except Exception:
            time.sleep(1.5)
            continue
            
        if "accounts.google.com" not in url:
            time.sleep(1.5)
            continue
            
        # 1. Deteksi Challenge Google
        if is_google_challenge(page):
            manual_continue(
                "Google meminta verifikasi (CAPTCHA/2FA/telepon) di tab login. "
                "Selesaikan di browser, lalu tekan Enter."
            )
            time.sleep(2)
            continue
            
        # 2. Input Email jika belum dimasukkan dan form email terlihat
        if not email_entered:
            try:
                email_input = page.locator("//input[@type='email' or @id='identifierId']")
                if email_input.is_visible() and email_input.is_enabled():
                    email_input.clear()
                    human_type(email_input, email)
                    human_delay(0.5, 1.2)
                    email_input.press("Enter")
                    email_entered = True
                    time.sleep(2)
                    continue
            except Exception:
                pass
                
        # 3. Input Password jika belum dimasukkan dan form password terlihat
        if email_entered and not password_entered:
            try:
                password_input = page.locator(
                    "//input[@type='password' or @name='Passwd' or @id='password' or @aria-label='Enter your password']"
                )
                if password_input.is_visible() and password_input.is_enabled():
                    password_input.clear()
                    human_type(password_input, password)
                    human_delay(0.5, 1.2)
                    password_input.press("Enter")
                    password_entered = True
                    time.sleep(2)
                    continue
            except Exception:
                pass
                
        # 4. Tangani "Pilih akun" (Account Chooser) jika Google menampilkan daftar akun
        if "accountchooser" in url or "chooseaccount" in url.lower() or "selectaccount" in url.lower() or "pilih akun" in page_src or "choose an account" in page_src:
            account_xpaths = [
                f"//*[@data-email='{email_lower}']",
                f"//div[@jsname='bQIQze'][contains(translate(@data-email, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{email_lower}')]",
                f"//*[contains(translate(@data-email,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]",
                f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]/ancestor::div[@role='link']",
                f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]/ancestor::div[@jsname='WjP7fb']",
                f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]/ancestor::li",
                f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{email_lower}')]",
                f"//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{username}')]",
            ]
            combined_acc_xpath = " | ".join(account_xpaths)
            try:
                elements = page.locator(combined_acc_xpath)
                count = elements.count()
                for i in range(count):
                    el = elements.nth(i)
                    if el.is_visible() and el.is_enabled():
                        try:
                            el.click()
                        except Exception:
                            page.evaluate("arguments[0].click();", el.element_handle())
                        logger.info("Akun %s diklik di pemilih akun.", email)
                        time.sleep(2)
                        break
            except Exception:
                pass
                
        # 5. Tangani OAuth Consent ("Lanjutkan" / "Continue" / "Allow")
        if "signin/oauth" in url or "consent" in url or "oauth" in url or "allow" in page_src or "lanjutkan" in page_src or "continue" in page_src:
            btn_xpaths = [
                "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lanjutkan')]",
                "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'continue')]",
                "//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lanjutkan')]",
                "//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'continue')]",
                "//div[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lanjutkan')]",
                "//div[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'continue')]",
                "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'allow')]",
                "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'izinkan')]",
                "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'next')]",
                "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'berikutnya')]",
            ]
            combined_btn_xpath = " | ".join(btn_xpaths)
            try:
                btn = page.locator(combined_btn_xpath).first
                btn.wait_for(state="visible", timeout=3000)
                try:
                    btn.click()
                    logger.info("Tombol Lanjutkan/Continue/Allow diklik.")
                except Exception:
                    page.evaluate("arguments[0].click();", btn.element_handle())
                    logger.info("Tombol Lanjutkan/Continue/Allow diklik via JS.")
                time.sleep(2)
            except Exception:
                pass
                
        # 6. Tangani Welcome / Speedbump (Saya mengerti)
        try:
            scroll_and_click_mengerti(page, timeout=3)
        except Exception:
            pass
            
        time.sleep(1.5)


def provider_is_logged_in(page: Page) -> bool:
    try:
        src = page.content().lower()
    except Exception:
        return False
    # jika masih ada tombol/kata login, dianggap belum masuk
    for needle in [
        "sign in",
        "log in",
        "login",
        "masuk",
        "sign up",
        "register",
    ]:
        if needle in src:
            return False
    return True


def auto_logout_weavy(page: Page) -> None:
    """Setelah sukses connect, logout dari weavy."""
    try:
        page.goto(PROVIDER_URL)
        human_delay(2, 4)
    except Exception:
        return

    logout_xpaths = [
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'log out')]",
        "//a[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'log out')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'logout')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'keluar')]",
        "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'sign out')]",
    ]
    for xp in logout_xpaths:
        try:
            btn = page.locator(xp).first
            if btn.is_visible():
                btn.click()
                logger.info("Logout dari Weavy berhasil")
                human_delay(1, 2)
                break
        except Exception:
            continue


def extract_firebase_tokens(page: Page) -> dict:
    """Baca token dari indexedDB Firebase di provider."""
    script = """
    () => new Promise((resolve) => {
        var rq = indexedDB.open("firebaseLocalStorageDb");
        rq.onerror = function() { resolve({error: "cannot open storage"}); };
        rq.onsuccess = function(e) {
            var db = e.target.result;
            try {
                var tx = db.transaction("firebaseLocalStorage", "readonly");
                var all = tx.objectStore("firebaseLocalStorage").getAll();
                all.onsuccess = function() {
                    var list = all.result || [];
                    var r = list.find(function(x) {
                        return x && x.value && x.value.stsTokenManager && x.value.stsTokenManager.accessToken;
                    });
                    if (r) {
                        var v = r.value;
                        resolve({
                            email: v.email || (v.providerData && v.providerData[0] && v.providerData[0].email) || "",
                            idToken: v.stsTokenManager.accessToken,
                            refreshToken: v.stsTokenManager.refreshToken
                        });
                    } else {
                        resolve({error: "token not found - login first"});
                    }
                };
                all.onerror = function() { resolve({error: "read failed"}); };
            } catch(err) { resolve({error: err.message}); }
        };
    })
    """
    result = page.evaluate(script)
    if not isinstance(result, dict):
        raise Exception("token extraction returned unexpected type")
    if "error" in result:
        raise Exception(result["error"])
    return result


def refresh_id_token(refresh_token: str) -> str:
    """Refresh idToken dari Firebase menggunakan refreshToken."""
    url = f"https://securetoken.googleapis.com/v1/token?key={FIREBASE_API_KEY}"
    data = f"grant_type=refresh_token&refresh_token={refresh_token}"
    r = requests.post(
        url,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data=data,
        timeout=30,
    )
    r.raise_for_status()
    j = r.json()
    id_token = j.get("id_token")
    if not id_token:
        raise Exception("id_token tidak ditemukan di response refresh")
    return id_token


def connect_account(email: str, id_token: str, refresh_token: str) -> Optional[int]:
    """Kirim token ke endpoint connect/account."""
    payload = {
        "provider": "weavy",
        "email": email,
        "idToken": id_token,
        "refreshToken": refresh_token,
        "connectToken": CONNECT_TOKEN,
    }
    r = requests.post(ENDPOINT, json=payload, timeout=30)
    try:
        out = r.json()
    except Exception:
        out = {}
    if r.ok:
        return out.get("credits")
    raise Exception(out.get("error") or f"HTTP {r.status_code}")


def write_result(email: str, status: str, credits: str, error: str) -> None:
    file_exists = os.path.exists(OUTPUT_FILE)
    with open(OUTPUT_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["email", "status", "credits", "error"])
        writer.writerow([email, status, credits, error])


def load_progress() -> dict:
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"done": []}


def save_progress(done: list) -> None:
    with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
        json.dump({"done": done}, f)


def main() -> None:
    # Clear terminal screen
    os.system('cls' if os.name == 'nt' else 'clear')

    emails = parse_emails(INPUT_FILE)
    logger.info("Ditemukan %d akun di %s", len(emails), INPUT_FILE)

    progress = load_progress()
    done_list = list(progress.get("done", []))
    done_set = set(done_list)

    with sync_playwright() as p:
        logger.info("Memulai Playwright Chromium...")
        browser = p.chromium.launch(
            headless=HEADLESS,
            channel="chrome",  # Fallback ke Chromium bawaan jika Chrome tidak ada
            args=[
                "--start-maximized",
                "--no-first-run",
                "--disable-fre",
                "--no-default-browser-check",
                "--disable-search-engine-choice-screen",
                "--disable-translate",
                "--disable-features=Translate",
                "--disable-sync",
                "--disable-signin"
            ]
        )

        try:
            for idx, email in enumerate(emails, start=1):
                if email in done_set:
                    logger.info("[%d/%d] Skip %s (sudah diproses)", idx, len(emails), email)
                    continue

                logger.info("=== [%d/%d] Memproses %s ===", idx, len(emails), email)
                
                # Setiap email dibuat context baru agar session data benar-benar bersih dan tidak tercampur
                context = browser.new_context(no_viewport=True)
                page = context.new_page()

                try:
                    human_delay(1, 2)

                    # 1. Buka Weavy sign-in langsung
                    page.goto("https://app.weavy.ai/signin")
                    human_delay(2, 4)

                    if provider_is_logged_in(page):
                        logger.info("Sudah otomatis login ke Weavy.")
                    else:
                        # 2. Klik Google sign-in di Weavy sign-in page
                        google_tab = None
                        try:
                            with context.expect_page(timeout=15000) as page_info:
                                clicked = provider_google_signin(page)
                                if not clicked:
                                    manual_continue(
                                        "Tombol Google sign-in tidak ditemukan otomatis. "
                                        "Klik tombol tersebut di browser, lalu tekan Enter."
                                    )
                            google_tab = page_info.value
                        except Exception:
                            # Fallback cari tab lain
                            for p_tab in context.pages:
                                if p_tab != page:
                                    google_tab = p_tab
                                    break
                            if not google_tab:
                                logger.warning("Tab baru Google Sign-In tidak terdeteksi otomatis, menggunakan tab utama...")
                                google_tab = page

                        # 4. Tangani autentikasi Google di dalam tab tersebut
                        handle_google_auth_tab(google_tab, email, DEFAULT_PASSWORD, timeout=120)

                        # Pastikan tab login Google ditutup jika terpisah
                        try:
                            if google_tab != page and not google_tab.is_closed():
                                google_tab.close()
                        except Exception:
                            pass

                    # 5. Tunggu dashboard Weavy/provider login selesai (tahap 1: cek 15 detik pertama)
                    start_login_wait = time.time()
                    logged_in = False
                    while time.time() - start_login_wait < 15:
                        if provider_is_logged_in(page):
                            logged_in = True
                            break
                        time.sleep(1)

                    # Jika belum login dan masih tertahan di sign-in page, klik kembali Google sign-in
                    if not logged_in:
                        logger.info("Login belum selesai, mendeteksi jika masih tertahan di halaman sign-in...")
                        try:
                            # Coba klik kembali tombol Google sign-in di halaman Weavy
                            if provider_google_signin(page):
                                logger.info("Halaman sign-in masih terbuka. Mengklik 'Log in with Google' kembali...")
                                google_tab = None
                                try:
                                    with context.expect_page(timeout=15000) as page_info:
                                        pass
                                    google_tab = page_info.value
                                except Exception:
                                    for p_tab in context.pages:
                                        if p_tab != page:
                                            google_tab = p_tab
                                            break
                                
                                if google_tab:
                                    logger.info("Tab Google Sign-In baru terdeteksi pada percobaan kedua.")
                                    handle_google_auth_tab(google_tab, email, DEFAULT_PASSWORD, timeout=60)
                                    try:
                                        if google_tab != page and not google_tab.is_closed():
                                            google_tab.close()
                                    except Exception:
                                        pass
                        except Exception as retry_err:
                            logger.warning("Gagal melakukan percobaan masuk kembali: %s", retry_err)

                    # Lanjutkan menunggu dashboard Weavy/provider login selesai (sisa waktu)
                    start_login_wait = time.time()
                    while time.time() - start_login_wait < 100:
                        if provider_is_logged_in(page):
                            break
                        time.sleep(1)
                    else:
                        manual_continue(
                            "Selesaikan login ke Weavy di browser secara manual, lalu tekan Enter."
                        )
                        # Berikan waktu 30 detik untuk mendeteksi login setelah manual continue
                        start_manual_wait = time.time()
                        while time.time() - start_manual_wait < 30:
                            if provider_is_logged_in(page):
                                break
                            time.sleep(1)

                    # 6. Ekstrak token dengan retry loop (untuk menunggu penulisan IndexedDB Firebase selesai)
                    tokens = None
                    last_err = ""
                    for attempt in range(15):
                        try:
                            tokens = extract_firebase_tokens(page)
                            if tokens and not tokens.get("error"):
                                break
                        except Exception as e:
                            last_err = str(e)
                        time.sleep(2)
                    
                    if not tokens:
                        raise Exception(f"Gagal mengekstrak token: {last_err or 'Token tidak ditemukan / login belum selesai'}")

                    extracted_email = tokens.get("email") or ""
                    extracted_email_lower = extracted_email.lower().strip()
                    expected_email_lower = email.lower().strip()
                    if extracted_email_lower != expected_email_lower:
                        raise Exception(
                            f"Mismatch email! Diharapkan: {expected_email_lower}, "
                            f"tetapi terdeteksi: {extracted_email_lower}. Sesi lama mungkin belum terhapus."
                        )

                    # 7. Refresh idToken
                    try:
                        id_token = refresh_id_token(tokens["refreshToken"])
                    except Exception as e:
                        logger.warning("Gagal me-refresh idToken, menggunakan token lama: %s", e)
                        id_token = tokens["idToken"]

                    # 8. Connect
                    credits = connect_account(extracted_email, id_token, tokens["refreshToken"])
                    logger.info("Success Claim : %s credits", credits)
                    write_result(extracted_email, "success", str(credits), "")

                    # 9. Logout Weavy setelah sukses
                    auto_logout_weavy(page)

                    done_set.add(email)
                    done_list.append(email)
                    save_progress(done_list)

                    human_delay(3, 6)
                except Exception as e:
                    logger.exception("Gagal memproses %s: %s", email, e)
                    write_result(email, "failed", "", str(e))
                    cont = input("Lanjut ke akun berikutnya? [y/n]: ").strip().lower()
                    if cont != "y":
                        break
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass
        finally:
            try:
                browser.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
