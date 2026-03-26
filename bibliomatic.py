#!/usr/bin/env python3
"""
Bibliomatic (Playwright edition)

Automazione prenotazione Biblioteca Unimi usando browser headless reale:
- login CAS con sessione browser autenticata
- polling schedule via fetch nel contesto pagina (cookie + header browser)
- intercettazione token reCAPTCHA generato lato client
- POST /entry/store + /entry/confirm senza servizi captcha esterni
"""

import json
import os
import time
import builtins
from datetime import datetime
from functools import partial
from zoneinfo import ZoneInfo

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

print = partial(builtins.print, flush=True)

CAS_LOGIN_URL = (
    "https://cas.unimi.it/login?service="
    "https%3A%2F%2Fprenotabiblio.sba.unimi.it%2Fauth%2Fauth_planning.php"
)
PORTALE_BIBLIO_URL = "https://prenotabiblio.sba.unimi.it/portalePlanning/biblio"
BASE_API = "https://prenotabiblio.sba.unimi.it/portalePlanningAPI/api"
TZ = ZoneInfo("Europe/Rome")


def str_to_bool(value: str) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes")


def required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"Variabile ambiente mancante: {name}")
    print(f"[ENV] {name}=OK")
    return value


USERNAME = required_env("BIBLIO_USERNAME")
PASSWORD = required_env("BIBLIO_PASSWORD")
USER_CF = required_env("BIBLIO_CF")
USER_NAME = required_env("BIBLIO_NAME")

AREA_ID = int(os.getenv("BIBLIO_AREA", "25"))
SERVICE_ID = int(os.getenv("BIBLIO_SERVICE", "50"))
PREFERRED_SLOTS = [
    s.strip()
    for s in os.getenv("BIBLIO_SLOTS", "10:00-13:00").split(",")
    if s.strip()
]
RETRY_INTERVAL = int(os.getenv("BIBLIO_RETRY_INTERVAL", "30"))
MAX_RETRY_TIME = int(os.getenv("BIBLIO_MAX_RETRY_TIME", "900"))
TESTING = str_to_bool(os.getenv("BIBLIO_TESTING", "false"))
ENABLE = str_to_bool(os.getenv("BIBLIO_ENABLE", "true"))
HEADLESS = True


class BibliomaticPW:
    def __init__(self, page):
        self.page = page
        self.recaptcha_token = None

    def install_hooks(self):
        print("[HOOK] Installo hook JS per cattura token reCAPTCHA...")
        self.page.add_init_script(
            """
            (() => {
              window.__bibliomatic = window.__bibliomatic || { recaptchaToken: null };
              const capture = (token) => {
                if (typeof token === 'string' && token.length > 20) {
                  window.__bibliomatic.recaptchaToken = token;
                }
              };

              const patchGrecaptcha = () => {
                if (!window.grecaptcha || window.grecaptcha.__bibliomaticPatched) return;
                window.grecaptcha.__bibliomaticPatched = true;
                const originalExecute = window.grecaptcha.execute?.bind(window.grecaptcha);
                if (originalExecute) {
                  window.grecaptcha.execute = (...args) => {
                    const out = originalExecute(...args);
                    Promise.resolve(out).then(capture).catch(() => {});
                    return out;
                  };
                }
              };

              const patchFetch = () => {
                if (!window.fetch || window.fetch.__bibliomaticPatched) return;
                const originalFetch = window.fetch.bind(window);
                const wrapped = async (...args) => {
                  const req = args[1] || {};
                  const body = req.body;
                  if (typeof body === 'string' && body.includes('recaptchaToken')) {
                    try {
                      const parsed = JSON.parse(body);
                      capture(parsed.recaptchaToken);
                    } catch (_) {}
                  }
                  const resp = await originalFetch(...args);
                  return resp;
                };
                wrapped.__bibliomaticPatched = true;
                window.fetch = wrapped;
              };

              patchGrecaptcha();
              patchFetch();
              setInterval(() => {
                patchGrecaptcha();
                patchFetch();
              }, 500);
            })();
            """
        )

        def on_request(request):
            if "/entry/store" in request.url and request.method == "POST":
                print("[HOOK] Intercettata request POST /entry/store")
                data = request.post_data or ""
                if data:
                    try:
                        payload = json.loads(data)
                        token = payload.get("recaptchaToken")
                        if isinstance(token, str) and len(token) > 20:
                            self.recaptcha_token = token
                            print("[HOOK] Token reCAPTCHA catturato da request /entry/store")
                        else:
                            print("[HOOK] /entry/store senza token valido")
                    except Exception:
                        print("[HOOK] Impossibile parse request body /entry/store")

        self.page.on("request", on_request)

    def login(self):
        print("[1/6] Apro CAS login...")
        self.page.goto(CAS_LOGIN_URL, wait_until="domcontentloaded")
        print("[DBG] URL dopo goto CAS:", self.page.url)

        print("[2/6] Invio credenziali...")
        self.page.fill('input[name="username"]', USERNAME)
        self.page.fill('input[name="password"]', PASSWORD)
        print("[DBG] Cerco bottone submit con selettori multipli...")
        submitted = False
        submit_selectors = [
            "button[type='submit']",
            "input[type='submit']",
            "button[name='submit']",
            "#fm1 button",
        ]
        for selector in submit_selectors:
            try:
                count = self.page.locator(selector).count()
                print(f"[DBG] selector {selector} -> count={count}")
                if count > 0:
                    self.page.locator(selector).first.click(timeout=8000)
                    print(f"[DBG] Click submit riuscito con selector: {selector}")
                    submitted = True
                    break
            except Exception as exc:
                print(f"[DBG] Click fallito con {selector}: {exc}")

        if not submitted:
            print("[DBG] Nessun bottone submit cliccabile, provo ENTER su password")
            self.page.press('input[name="password"]', "Enter")
        print("[DBG] Submit inviato, attendo redirect su portalePlanning...")

        try:
            self.page.wait_for_url("**/portalePlanning/**", timeout=40000)
        except PlaywrightTimeoutError as exc:
            print("[ERR] Timeout login. URL corrente:", self.page.url)
            try:
                self.page.screenshot(path="cas_login_debug.png", full_page=True)
                with open("cas_login_debug.html", "w", encoding="utf-8") as handle:
                    handle.write(self.page.content())
                print("[ERR] Salvati cas_login_debug.png e cas_login_debug.html")
            except Exception as dump_exc:
                print(f"[ERR] Impossibile salvare artefatti debug login: {dump_exc}")
            raise SystemExit(
                "Login non completato: verifica credenziali/CAS MFA o cambiamenti della pagina"
            ) from exc

        print("[3/6] Sessione autenticata, apro pagina biblio...")
        self.page.goto(PORTALE_BIBLIO_URL, wait_until="networkidle")
        print("[DBG] URL pagina biblio:", self.page.url)

    def maybe_trigger_recaptcha(self):
        print("[DBG] Provo a recuperare token reCAPTCHA...")
        if self.recaptcha_token:
            print("[DBG] Token già in cache (hook request)")
            return self.recaptcha_token

        script = """
            async () => {
              const sleep = (ms) => new Promise(r => setTimeout(r, ms));

              const ensureApiLoaded = async () => {
                if (window.grecaptcha && typeof window.grecaptcha.execute === 'function') return true;
                const existing = document.querySelector('script[src*="recaptcha/api.js"]');
                if (!existing) {
                  const s = document.createElement('script');
                  s.src = 'https://www.google.com/recaptcha/api.js?render=explicit';
                  s.async = true;
                  s.defer = true;
                  document.head.appendChild(s);
                }
                for (let i = 0; i < 20; i++) {
                  if (window.grecaptcha && typeof window.grecaptcha.execute === 'function') return true;
                  await sleep(250);
                }
                return false;
              };

              const extractSiteKey = () => {
                const candidates = [];

                const fromAttr = document.querySelectorAll('[data-sitekey]');
                fromAttr.forEach(el => {
                  const k = el.getAttribute('data-sitekey');
                  if (k) candidates.push(k);
                });

                const html = document.documentElement.outerHTML || '';
                const re = /sitekey["'\\s:=]+([A-Za-z0-9_-]{20,})/g;
                let m;
                while ((m = re.exec(html)) !== null) {
                  candidates.push(m[1]);
                }

                const uniq = [...new Set(candidates.filter(Boolean))];
                return uniq.length ? uniq[0] : null;
              };

              const tokenFromWindow = window.__bibliomatic?.recaptchaToken;
              if (tokenFromWindow) return tokenFromWindow;

              const ready = await ensureApiLoaded();
              if (!ready) return null;

              const siteKey = extractSiteKey();
              if (!siteKey) return null;

              const actions = ['store', 'entry_store', 'booking', 'submit', 'homepage'];
              for (const action of actions) {
                try {
                  const token = await new Promise((resolve, reject) => {
                    window.grecaptcha.ready(() => {
                      window.grecaptcha.execute(siteKey, { action })
                        .then(resolve)
                        .catch(reject);
                    });
                  });

                  if (typeof token === 'string' && token.length > 20) {
                    window.__bibliomatic = window.__bibliomatic || {};
                    window.__bibliomatic.recaptchaToken = token;
                    window.__bibliomatic.recaptchaAction = action;
                    window.__bibliomatic.recaptchaSiteKey = siteKey;
                    return token;
                  }
                } catch (_) {}
              }

              return null;
            }
        """
        token = self.page.evaluate(script)
        if isinstance(token, str) and len(token) > 20:
            self.recaptcha_token = token
            action = self.page.evaluate("() => window.__bibliomatic?.recaptchaAction || null")
            sitekey = self.page.evaluate("() => window.__bibliomatic?.recaptchaSiteKey || null")
            print(f"[DBG] Token ottenuto via grecaptcha.execute (action={action}, sitekey={sitekey})")
            return token

        token = self.page.evaluate("() => window.__bibliomatic?.recaptchaToken || null")
        if isinstance(token, str) and len(token) > 20:
            self.recaptcha_token = token
            print("[DBG] Token recuperato da window.__bibliomatic")
            return token

        print("[DBG] Nessun token reCAPTCHA disponibile al momento")
        return None

    def fetch_schedule(self, date_str: str, duration: int):
        endpoint = (
            f"{BASE_API}/entry/{SERVICE_ID}/schedule/{date_str}/{AREA_ID}/{duration}"
            f"?user_primary={USER_CF}"
        )
        print(f"[DBG] GET schedule: {endpoint}")
        result = self.page.evaluate(
            """
            async (url) => {
              const response = await fetch(url, {
                method: 'GET',
                headers: {
                  'Accept': 'application/json, text/plain, */*',
                  'X-Requested-With': 'XMLHttpRequest'
                },
                credentials: 'include'
              });
              const text = await response.text();
              let data = null;
              try { data = JSON.parse(text); } catch (_) {}
              return { ok: response.ok, status: response.status, data, text };
            }
            """,
            endpoint,
        )
        print(
            f"[DBG] schedule esito: ok={result.get('ok')} status={result.get('status')}"
        )
        return result

    def slot_available(self, date_str: str, slot: str, duration: int) -> bool:
        print(f"[DBG] Verifico slot={slot} durata={duration}")
        schedule = self.fetch_schedule(date_str, duration)
        if not schedule.get("ok"):
            print(f"   schedule status non OK: {schedule.get('status')}")
            return False

        data = schedule.get("data")
        if not isinstance(data, dict):
            print("   schedule risposta non JSON valida")
            return False

        schedule_block = data.get("schedule", data)
        day_block = schedule_block.get(date_str) if isinstance(schedule_block, dict) else None
        if not isinstance(day_block, dict):
            return False

        info = day_block.get(slot)
        if not isinstance(info, dict):
            print(f"[DBG] Slot {slot} non presente nel day_block")
            return False

        reserved = bool(info.get("reserved", True))
        available = int(info.get("disponibili", 0))
        print(
            f"[DBG] Slot info reserved={reserved} disponibili={available}"
        )
        return (not reserved) and (available > 0)

    def to_epoch(self, date_str: str, hm: str) -> int:
        dt = datetime.fromisoformat(f"{date_str}T{hm}").replace(tzinfo=TZ)
        return int(dt.timestamp())

    def build_payload(self, date_str: str, slot: str, duration_seconds: int, token: str):
        start_h, _ = slot.split("-")
        start_epoch = self.to_epoch(date_str, start_h)
        end_epoch = start_epoch + duration_seconds

        payload = {
            "reservation_number": 0,
            "cliente": "biblio",
            "start_time": start_epoch,
            "end_time": end_epoch,
            "durata": str(duration_seconds),
            "entry_type": SERVICE_ID,
            "area": AREA_ID,
            "public_primary": USER_CF,
            "utente": {
                "codice_fiscale": USER_CF,
                "cognome_nome": USER_NAME,
                "email": USERNAME,
            },
            "servizio": {},
            "backoffice": {},
            "risorsa": None,
            "recaptchaToken": token,
            "timezone": "Europe/Rome",
        }
        print(
            "[DBG] Payload pronto: "
            f"start={payload['start_time']} end={payload['end_time']} "
            f"durata={payload['durata']} token_len={len(token)}"
        )
        return payload

    def store_and_confirm(self, payload):
        if TESTING:
            print("TESTING=True: simulo prenotazione senza POST finale")
            return "TEST_ENTRY"

        print("[DBG] POST /entry/store in corso...")
        store_response = self.page.evaluate(
            """
            async (baseApi, payload) => {
              const response = await fetch(`${baseApi}/entry/store`, {
                method: 'POST',
                credentials: 'include',
                headers: {
                  'Accept': 'application/json, text/plain, */*',
                  'Content-Type': 'application/json;charset=UTF-8',
                  'X-Requested-With': 'XMLHttpRequest'
                },
                body: JSON.stringify(payload)
              });
              const text = await response.text();
              let data = null;
              try { data = JSON.parse(text); } catch (_) {}
              return { ok: response.ok, status: response.status, data, text };
            }
            """,
            BASE_API,
            payload,
        )

        if not store_response.get("ok"):
            print("   Store fallita:", store_response.get("status"))
            print("   Body:", (store_response.get("text") or "")[:500])
            return None

        data = store_response.get("data") or {}
        print("[DBG] Store OK, risposta JSON:", data)
        entry_id = data.get("entry")
        if not entry_id:
            print("   Nessun entry nella risposta store:", data)
            return None

        print(f"[DBG] POST /entry/confirm/{entry_id} in corso...")
        confirm_response = self.page.evaluate(
            """
            async (baseApi, entryId) => {
              const response = await fetch(`${baseApi}/entry/confirm/${entryId}`, {
                method: 'POST',
                credentials: 'include',
                headers: {
                  'Accept': 'application/json, text/plain, */*',
                  'X-Requested-With': 'XMLHttpRequest'
                }
              });
              const text = await response.text();
              let data = null;
              try { data = JSON.parse(text); } catch (_) {}
              return { ok: response.ok, status: response.status, data, text };
            }
            """,
            BASE_API,
            entry_id,
        )

        if not confirm_response.get("ok"):
            print("   Conferma fallita:", confirm_response.get("status"))
            print("   Body:", (confirm_response.get("text") or "")[:500])
            return None

        print("[DBG] Confirm OK:", confirm_response.get("data"))

        return entry_id


def slot_duration_seconds(date_str: str, slot: str) -> int:
    start_s, end_s = slot.split("-")
    start_dt = datetime.fromisoformat(f"{date_str}T{start_s}")
    end_dt = datetime.fromisoformat(f"{date_str}T{end_s}")
    duration = int((end_dt - start_dt).total_seconds())
    if duration <= 0:
        raise ValueError(f"Slot non valido: {slot}")
    return duration


def maybe_wait_until_7am():
    now = datetime.now(TZ)
    target = now.replace(hour=7, minute=0, second=0, microsecond=0)
    if now < target:
        delta = int((target - now).total_seconds())
        print(f"[0/6] Attendo le 07:00 ({delta} secondi)")
        while True:
            now = datetime.now(TZ)
            if now >= target:
                print("[0/6] Attesa terminata, sono le", now.strftime("%H:%M:%S"))
                break
            remaining = int((target - now).total_seconds())
            print(f"[0/6] Countdown attesa: {remaining} secondi")
            time.sleep(min(30, max(1, remaining)))
    else:
        print("[0/6] Sono già oltre le 07:00, nessuna attesa")


def main():
    print("[STEP] entro in main()")
    print("=== BIBLIOMATIC (PLAYWRIGHT) START ===")
    print("ENABLE =", ENABLE)
    print("TESTING =", TESTING)
    print("HEADLESS =", HEADLESS)
    print("SLOTS =", PREFERRED_SLOTS)
    print("AREA =", AREA_ID)
    print("SERVICE_ID =", SERVICE_ID)
    print("RETRY_INTERVAL =", RETRY_INTERVAL)
    print("MAX_RETRY_TIME (minuti) =", MAX_RETRY_TIME // 60)
    print("Data/Ora locale =", datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S %Z"))
    print("======================================")

    if not ENABLE:
        print("BIBLIO_ENABLE=False. Lo script e' disattivato, esco.")
        return

    maybe_wait_until_7am()

    print("[STEP] prima di sync_playwright()")
    with sync_playwright() as p:
        print("[STEP] dentro sync_playwright()")
        print("[DBG] Avvio Chromium headless...")
        print("[STEP] prima di chromium.launch()")
        browser = p.chromium.launch(headless=HEADLESS, args=["--disable-dev-shm-usage"])
        print("[STEP] dopo chromium.launch()")
        context = browser.new_context(locale="it-IT", timezone_id="Europe/Rome")
        print("[STEP] dopo browser.new_context()")
        page = context.new_page()
        print("[DBG] Browser/context/page creati")

        bot = BibliomaticPW(page)
        bot.install_hooks()
        bot.login()

        today = datetime.now(TZ).date().isoformat()
        pending_slots = set(PREFERRED_SLOTS)

        started = time.time()
        attempt = 1

        while pending_slots:
            print(f"\n--- Tentativo #{attempt} ({datetime.now(TZ).strftime('%H:%M:%S')}) ---")
            print("Slot ancora da prenotare:", sorted(pending_slots))
            print(f"[DBG] Elapsed totale: {int(time.time() - started)} secondi")

            booked = set()

            for slot in sorted(pending_slots):
                print(f"[4/6] Controllo disponibilita slot {slot}...")
                try:
                    duration = slot_duration_seconds(today, slot)
                except ValueError as exc:
                    print("   ", exc)
                    booked.add(slot)
                    continue

                if not bot.slot_available(today, slot, duration):
                    print("   Slot non disponibile")
                    continue

                token = bot.maybe_trigger_recaptcha()
                if not token:
                    print("   Token reCAPTCHA non disponibile, skip giro")
                    continue
                print(f"[DBG] Token disponibile, lunghezza={len(token)}")

                payload = bot.build_payload(today, slot, duration, token)
                print("[5/6] Invio /entry/store con token reCAPTCHA...")
                entry_id = bot.store_and_confirm(payload)
                if entry_id:
                    print(f"[6/6] Prenotazione confermata per {slot}, entry={entry_id}")
                    booked.add(slot)
                else:
                    print("   Prenotazione fallita su questo tentativo")

            pending_slots -= booked
            if not pending_slots:
                print("TUTTI GLI SLOT PRENOTATI CON SUCCESSO")
                context.close()
                browser.close()
                return

            elapsed = time.time() - started
            if elapsed > MAX_RETRY_TIME:
                print("Tempo massimo superato. Slot non prenotati:", sorted(pending_slots))
                context.close()
                browser.close()
                return

            print(f"Riprovo tra {RETRY_INTERVAL} secondi...")
            time.sleep(RETRY_INTERVAL)
            attempt += 1

        context.close()
        browser.close()


if __name__ == "__main__":
    print("[BOOT] bibliomatic.py avviato")
    try:
        main()
    except Exception:
        import traceback
        print("[FATAL] Eccezione non gestita")
        traceback.print_exc()
        raise
