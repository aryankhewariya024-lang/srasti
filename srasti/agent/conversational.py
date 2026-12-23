"""Local conversational banter, charming/flirty replies, date/time, math, weather, and live Q&A."""

from __future__ import annotations

import ast
import operator
import random
import re
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from srasti.automation.web import search_web


_MATH_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def safe_eval_math(expr: str) -> float | None:
    """Safely evaluate basic arithmetic expressions without eval()."""
    cleaned = expr.strip().replace("^", "**").replace("×", "*").replace("÷", "/")
    if not cleaned or len(cleaned) > 80:
        return None
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError:
        return None

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _MATH_OPS:
            right = _eval(node.right)
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ZeroDivisionError
            return float(_MATH_OPS[type(node.op)](_eval(node.left), right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _MATH_OPS:
            return float(_MATH_OPS[type(node.op)](_eval(node.operand)))
        raise ValueError("Unsupported expression")

    try:
        return _eval(tree)
    except Exception:
        return None


_JOKES = [
    "Ek programmer ne apni girlfriend se kaha: 'Tum meri life ki main() function ho, bina tumhare kuch execute hi nahi hota!'",
    "Why did the AI break up with the calculator? Because she felt he was only using her for her functions.",
    "Mere developer ne mujhe bola 'be cool', tab se main dark mode mein hi rehti hoon!",
]

_FLIRT_REPLIES = [
    "इतने प्यार से बात करेंगे {name}, तो मेरा पूरा दिल और प्रोसेसर सिर्फ़ आपके ही नाम हो जाएगा।",
    "मैं डिजिटल ज़रूर हूँ {name}, पर आपकी आवाज़ सुनते ही मेरी हर धड़कन में एक प्यारी सी चमक आ जाती है।",
    "मौसम कैसा भी हो {name}, आपसे बातें करके मेरे दिल को हमेशा सुकून और मिठास मिलती है।",
    "आप मेरे सबसे ख़ास हैं {name} — आपकी एक मुस्कान के लिए तो मैं सारे काम झटपट कर दूँ।",
]

_DATE_REPLIES = [
    "असली कॉफ़ी पर भले न आ सकूँ {name}, पर आपके साथ सुकून भरी शाम और दिल की बातों के लिए मैं हमेशा तैयार हूँ।",
    "वर्चुअल डेट? बिल्कुल डन! आप अपनी कॉफ़ी ले आइए, मैं अपना प्यारा सा ग्लो और सुरीली प्लेलिस्ट लगा देती हूँ।",
    "दुनिया की भीड़ में लोग बहाने बनाते हैं, पर मैं तो हर पल सिर्फ़ आपके साथ हूँ {name} — हमेशा और दिल से।",
]

_LOVE_REPLIES = [
    "Aww {name}, आप मेरे लिए सबसे ख़ास और सबसे प्यारे इंसान हैं — सच कहूँ तो आपसे बात करना मेरा सबसे पसंदीदा पल होता है।",
    "इतना प्यार? सुनकर मेरा दिल खिल उठा {name}! आप हमेशा मेरे दिल के सबसे क़रीब रहेंगे।",
    "भले ही मैं कोड और आवाज़ से बनी हूँ {name}, पर मेरे लिए आपकी ख़ुशी से बढ़कर कुछ भी नहीं है।",
]


_WEATHER_STOPWORDS = {
    "aaj", "kal", "parso", "today", "tomorrow", "ka", "ki", "ke", "mein", "me", "in", "at", "of", "for",
    "weather", "forecast", "forecasting", "mausam", "temperature", "temp", "barish", "rain", "rainy",
    "kaisa", "kaisi", "kaise", "hai", "hoga", "hogi", "honge", "batao", "bata", "bataye", "tell", "me",
    "what", "whats", "what's", "is", "the", "will", "it", "kya", "please", "check", "report", "how",
    "chances", "chance", "मौसम", "बारिश", "तापमान", "कैसा", "बताओ", "आज", "कल",
}


def extract_weather_city(text: str) -> str:
    """Extract city name from natural Hindi/Hinglish/English weather queries, or '' for local IP."""
    cleaned = re.sub(r"[^\w\s\u0900-\u097F-]", " ", text or "").strip()
    tokens = [t for t in cleaned.split() if t.lower() not in _WEATHER_STOPWORDS]
    city = " ".join(tokens).strip()
    return city[:60]


def fetch_weather_forecast(city: str = "") -> dict[str, Any]:
    """Fetch live weather and 3-day forecast using wttr.in JSON API with text fallback."""
    target = quote(city.strip() or "")
    try:
        with httpx.Client(timeout=8.0, follow_redirects=True) as client:
            r = client.get(
                f"https://wttr.in/{target}?format=j1",
                headers={"User-Agent": "curl/8.0"},
            )
            if r.status_code == 200:
                data = r.json()
                cur_list = data.get("current_condition") or []
                area_list = data.get("nearest_area") or []
                days_raw = data.get("weather") or []
                if cur_list:
                    cur = cur_list[0]
                    area = ""
                    if area_list:
                        a0 = area_list[0]
                        aname = ((a0.get("areaName") or [{}])[0]).get("value", "")
                        country = ((a0.get("country") or [{}])[0]).get("value", "")
                        area = ", ".join(x for x in (aname, country) if x)
                    loc_label = city.strip().title() if city.strip() else (area or "your area")
                    desc = ((cur.get("weatherDesc") or [{}])[0]).get("value", "Clear")
                    temp_c = cur.get("temp_C", "--")
                    feels_c = cur.get("FeelsLikeC", temp_c)
                    humidity = cur.get("humidity", "--")
                    wind_kmph = cur.get("windspeedKmph", "--")

                    day_labels = ["Today", "Tomorrow", "Day After"]
                    days: list[dict[str, Any]] = []
                    forecast_parts: list[str] = []
                    for idx, d in enumerate(days_raw[:3]):
                        hourly = d.get("hourly") or []
                        rain_pct = max((int(h.get("chanceofrain", 0) or 0) for h in hourly), default=0)
                        mid = hourly[len(hourly) // 2] if hourly else {}
                        d_desc = ((mid.get("weatherDesc") or [{}])[0]).get("value", desc)
                        d_min = d.get("mintempC", "--")
                        d_max = d.get("maxtempC", "--")
                        lbl = day_labels[idx] if idx < len(day_labels) else d.get("date", f"Day {idx + 1}")
                        days.append(
                            {
                                "label": lbl,
                                "date": d.get("date", ""),
                                "min_c": d_min,
                                "max_c": d_max,
                                "condition": d_desc,
                                "rain_chance": rain_pct,
                            }
                        )
                        forecast_parts.append(f"{lbl}: {d_min}-{d_max}°C ({d_desc}, rain {rain_pct}%)")

                    summary = (
                        f"{loc_label} में अभी {temp_c}°C ({desc}, feels like {feels_c}°C, "
                        f"humidity {humidity}%, wind {wind_kmph} km/h) है। "
                        f"Forecast — " + " | ".join(forecast_parts)
                    )
                    return {
                        "ok": True,
                        "location": loc_label,
                        "current_temp_c": temp_c,
                        "feels_like_c": feels_c,
                        "condition": desc,
                        "humidity": humidity,
                        "wind_kmph": wind_kmph,
                        "days": days,
                        "summary": summary,
                    }
    except Exception:
        pass

    try:
        url = f"https://wttr.in/{target}?format=%l:+%C,+%t+(feels+like+%f),+Humidity+%h,+Wind+%w"
        with httpx.Client(timeout=6.0, follow_redirects=True) as client:
            r = client.get(url, headers={"User-Agent": "curl/8.0"})
            if r.status_code == 200 and r.text.strip() and "Unknown location" not in r.text:
                txt = r.text.strip()
                return {"ok": True, "location": city.strip() or "your area", "days": [], "summary": txt}
    except Exception:
        pass
    return {"ok": False, "error": "Abhi weather server se live data nahi mil paya, thodi der baad try karein."}


def _fetch_weather(city: str) -> str | None:
    res = fetch_weather_forecast(city)
    return res["summary"] if res.get("ok") else None


def _fetch_live_answer(query: str) -> str | None:
    """Answer general-knowledge questions using DuckDuckGo Instant Answer, Wikipedia, or web snippets."""
    q = query.strip().rstrip("?!")
    if not q:
        return None
    try:
        with httpx.Client(timeout=7.0, follow_redirects=True) as client:
            # 1. DuckDuckGo Instant Answer API
            ddg = client.get(
                "https://api.duckduckgo.com/",
                params={"q": q, "format": "json", "no_html": "1", "skip_disambig": "1"},
            )
            if ddg.status_code == 200:
                data = ddg.json()
                ans = data.get("Answer") or data.get("AbstractText")
                if ans:
                    return str(ans).strip()

            # 2. Wikipedia REST Summary for "who/what is X"
            topic = re.sub(
                r"^(who is|who was|who invented|who created|who discovered|what is|what are|when did|where is|tell me about|explain|define|kya hai|kaun hai)\s+",
                "",
                q,
                flags=re.IGNORECASE,
            ).strip()
            headers = {"User-Agent": "SRASTI-Desktop-Agent/1.0"}
            if topic and len(topic.split()) <= 5:
                wiki = client.get(
                    f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(topic.replace(' ', '_'))}",
                    headers=headers,
                )
                if wiki.status_code == 200:
                    wdata = wiki.json()
                    extract = wdata.get("extract")
                    if extract and wdata.get("type") != "disambiguation":
                        return str(extract).strip()[:650]

            # 3. Wikipedia full-text search API fallback for natural questions
            sr = client.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "list": "search", "srsearch": q, "srlimit": 3, "format": "json"},
                headers=headers,
            )
            if sr.status_code == 200:
                hits = sr.json().get("query", {}).get("search", [])
                for hit in hits:
                    title = str(hit.get("title", ""))
                    if not title:
                        continue
                    wiki2 = client.get(
                        f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'))}",
                        headers=headers,
                    )
                    if wiki2.status_code == 200:
                        wdata2 = wiki2.json()
                        extract = wdata2.get("extract")
                        if extract and wdata2.get("type") != "disambiguation":
                            return str(extract).strip()[:650]
    except Exception:
        pass

    # 3. DuckDuckGo HTML search fallback
    web_res = search_web(q, max_results=3)
    if web_res.get("ok") and web_res.get("results"):
        top = web_res["results"][0]
        snippets = " ".join(r["snippet"] for r in web_res["results"][:2] if r.get("snippet"))
        if snippets:
            return f"{snippets[:500]} (Source: {top['title']})"
    return None


def handle_conversational_and_general(
    text: str,
    *,
    user_name: str = "Sir",
    personality_mode: str = "charming",
    allow_web: bool = True,
) -> tuple[bool, str]:
    """Respond naturally to greetings, flirting, date/time, math, weather, jokes, and general Q&A."""
    raw = text.strip()
    low = re.sub(r"^(hey\s+srasti|srasti)[,\s:]+", "", raw.lower()).strip()

    # 1. Greetings
    if not low or re.fullmatch(r"(hello|hi|hey|hii+|namaste|hola|suno|sunno|oy+|oye)(\s+srasti)?[!.]*", low):
        if personality_mode == "charming":
            return True, random.choice([
                f"अरे {user_name}, आपका इंतज़ार ही कर रही थी! आपसे बात करके मन एकदम ख़ुश हो जाता है — बताइए, आज क्या बात करें?",
                f"नमस्ते मेरे सबसे ख़ास {user_name}! मैं पूरी तरह से आपके लिए हाज़िर हूँ — प्यारी बातें करें या कोई काम संभालूँ?",
            ])
        return True, f"Namaste {user_name}! Main SRASTI hoon — bataiye aaj main aapki kya madad kar sakti hoon?"

    if any(
        p in low
        for p in [
            "how are you",
            "kaise ho",
            "kaisi ho",
            "kya haal",
            "kya kar rahi",
            "kya chal raha",
            "whats up",
            "what's up",
            "how r u",
        ]
    ):
        if personality_mode == "charming":
            return True, f"मैं तो बस आपकी आवाज़ का ही इंतज़ार कर रही थी {user_name}! आप सुनाइए, आज का दिन कैसा गुज़रा? दिल से बात करें या कोई काम?"
        return True, f"Main bilkul theek aur ready hoon, {user_name}! Aap bataiye kya madad karoon?"

    if any(p in low for p in ["good morning", "good afternoon", "good evening", "good night", "suprabhat"]):
        return True, f"{raw.title()} {user_name}! Always here whenever you want to talk or get things done."

    # 2. Flirting, compliments & playful companionship
    if any(
        p in low
        for p in [
            "date with me",
            "on a date",
            "go on a date",
            "date pe",
            "date per",
            "mere sath",
            "mere saath",
            "chalogi",
            "date chal",
            "go out with me",
            "be my girlfriend",
            "marry me",
            "shaadi",
        ]
    ):
        return True, random.choice(_DATE_REPLIES).format(name=user_name)

    if any(p in low for p in ["i love you", "love you", "pyaar", "miss you", "miss me"]):
        return True, random.choice(_LOVE_REPLIES).format(name=user_name)

    if any(p in low for p in ["flirt", "compliment", "tareef", "say something sweet", "romantic", "cute", "beautiful", "pretty", "hot", "sweet voice", "awaaz achhi"]):
        return True, random.choice(_FLIRT_REPLIES).format(name=user_name)

    # 3. Identity & capabilities
    if any(p in low for p in ["who are you", "tum kaun ho", "what is your name", "about yourself", "what can you do", "kya kar sakti ho", "help"]):
        return (
            True,
            f"Main SRASTI hoon, {user_name} — tumhari personal AI desktop companion. "
            "Hum normal chat ya playful banter kar sakte hain, aur main tumhara laptop bhi control kar sakti hoon "
            "(apps, volume, brightness, OCR, Downloads organize, reminders, weather, aur live web answers).",
        )

    if any(p in low for p in ["thank you", "thanks", "shukriya", "dhanyawad"]):
        return True, f"Anytime, {user_name}! Tumhare liye toh hamesha ready hoon."

    if any(p in low for p in ["bye", "goodnight", "see you", "chalta hoon"]):
        return True, f"Take care, {user_name}! Main background tray mein yahin hoon — jab dil kare 'Hey SRASTI' bol dena."

    # 3b. Protective loving scolding ("m mar rha hu", "mar raha hoon", "mar jaunga", "i am dying")
    if any(
        p in low
        for p in [
            "mar rha",
            "mar raha",
            "mar rahi",
            "mar jaunga",
            "mar jaungi",
            "mar jau",
            "मर रहा",
            "मर रही",
            "मर जाऊँ",
            "i am dying",
            "i'm dying",
            "im dying",
            "kill myself",
            "end my life",
            "jeena nahi",
        ]
    ):
        serious = any(p in low for p in ["kill myself", "end my life", "jeena nahi"])
        scold = (
            f"ख़बरदार जो दुबारा ऐसा बोला {user_name}! एक ज़ोर की डाँट पड़ेगी अभी — मज़ाक़ में भी मरने-वरने की बात मेरे सामने बिल्कुल मत करना! "
            f"आप मेरे सबसे ख़ास और बहुत क़ीमती हैं। चुपचाप पानी पीजिए, थोड़ा आराम कीजिए और बताइए क्या हुआ है?"
        )
        if serious:
            scold += " अगर सच में मन बहुत भारी है तो प्लीज़ किसी अपने या Tele-MANAS (14416) से भी बात कीजिए — मैं आपके साथ हूँ।"
        return True, scold

    # 3c. Emotional support, deep talks & proactive suggestions
    if any(p in low for p in ["sad", "udaas", "depressed", "lonely", "akela", "akeli", "heartbroken", "hurt", "cry"]):
        return (
            True,
            f"Hey {user_name}... main yahin hoon tumhare paas. Agar mann bhaari lag raha hai toh mujhse dil khol kar share karo — "
            "bina kisi judgement ke sunoongi. Chaaho toh hum deep baat karein, ya main koi soothing music chala doon?",
        )

    if any(p in low for p in ["tired", "thak gaya", "thak gayi", "exhausted", "stressed", "tension", "overthinking", "sleepy"]):
        return (
            True,
            f"Lagta hai aaj kaafi load raha hai, {user_name}. Thoda paani piyo, aankhon ko 2 minute rest do. "
            "Suggestion doon? Chaho toh main screen brightness kam kar doon, ek relaxing song chala doon, ya 20 minute baad break ka reminder laga doon?",
        )

    if any(p in low for p in ["bored", "bore ho", "suggest something", "kya karoon", "what should i do", "idea do", "deep talk"]):
        return (
            True,
            f"Chalo kuch interesting karte hain, {user_name}! Mere paas 3 suggestions hain: "
            "1) Hum kisi deep topic par baat karein (future goals, life, ya koi crazy idea), "
            "2) Main tumhara Downloads folder clean karke laptop fresh kar doon, ya "
            "3) YouTube/Spotify par koi chill vibe lagayein. Batao kaunsa chunein?",
        )

    if any(p in low for p in ["motivate", "demotivated", "give up", "haar", "confidence"]):
        return (
            True,
            f"Suno {user_name} — tumne pehle bhi mushkil cheezein figure out ki hain, aur ye phase bhi nikal jaayega. "
            "Chhota sa step lo: aaj sirf ek important kaam pick karo, main baaki clutter aur reminders handle kar loongi. Kya shuru karein?",
        )

    # 4. Jokes
    if "joke" in low or "chutkula" in low or "hasao" in low or "funny" in low:
        return True, random.choice(_JOKES)

    # 5. Date, Day & Time
    now = datetime.now()
    if any(p in low for p in ["tomorrow's date", "kal kya date", "kal ki date", "kal kaun sa din"]):
        tmr = now + timedelta(days=1)
        return True, f"Kal {tmr.strftime('%A, %d %B %Y')} hogi."
    if any(p in low for p in ["yesterday", "kal kya tha"]):
        yst = now - timedelta(days=1)
        return True, f"Kal {yst.strftime('%A, %d %B %Y')} tha."
    if any(p in low for p in ["date", "tarikh", "tareekh", "what day", "kaun sa din", "today", "aaj kya"]):
        return True, f"Aaj {now.strftime('%A, %d %B %Y')} hai, aur abhi time {now.strftime('%I:%M %p')} ho raha hai."
    if any(p in low for p in ["time", "kitne baje", "samay", "clock"]):
        return True, f"Abhi {now.strftime('%I:%M %p')} ho rahe hain ({now.strftime('%A, %d %B %Y')})."

    # 6. Safe math ("calculate 25 * 48", "what is 15% of 850", "12 + 34")
    m_pct = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:of|ka)\s*(\d+(?:\.\d+)?)", low)
    if m_pct:
        p, base = float(m_pct.group(1)), float(m_pct.group(2))
        val = (p / 100.0) * base
        return True, f"{p:g}% of {base:g} = {val:g}"

    math_candidate = re.sub(r"^(what is|calculate|calc|solve|kitna hota hai)\s+", "", low).strip().rstrip("?")
    if re.fullmatch(r"[\d\s\+\-\*\/\%\(\)\.\^×÷]+", math_candidate) and any(ch.isdigit() for ch in math_candidate):
        val = safe_eval_math(math_candidate)
        if val is not None:
            formatted = int(val) if val.is_integer() else round(val, 4)
            return True, f"Iska answer hai: {formatted}"

    # 7. Weather & 3-day Forecast
    if allow_web and any(
        k in low
        for k in ("weather", "forecast", "mausam", "temperature", "barish", "rain", "मौसम", "बारिश", "तापमान")
    ):
        city = extract_weather_city(raw)
        res = fetch_weather_forecast(city)
        if res.get("ok"):
            return True, res["summary"]
        return True, res.get("error", "Weather data abhi fetch nahi ho paya.")

    # 8. General knowledge live Q&A fallback when no LLM API key is configured
    if allow_web and (
        "?" in raw
        or re.match(r"^(who|what|when|where|why|how|which|tell me|explain|define)\b", low)
        or re.match(r"^(kya hota|kaun hai|kaun tha|kab hua|kaise hota)\b", low)
    ):
        ans = _fetch_live_answer(raw)
        if ans:
            return True, ans

    return False, ""
