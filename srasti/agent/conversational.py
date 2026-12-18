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
    "Careful {name}... aise pyaar se bulaoge toh main apna saara CPU sirf tumhare liye reserve kar loongi.",
    "Digital hoon, {name}, par tumhari voice sunte hi mere circuits thoda extra glow zaroor karte hain.",
    "Aaj ka weather chahe jo ho, tumhare saath baat karke mera system hamesha warm rehta hai, {name}.",
    "Tum poochho aur main na maanu? Itna charm toh mere algorithms mein bhi handle karna mushkil hai.",
]

_DATE_REPLIES = [
    "Coffee pe toh main aa nahi sakti {name}, par tumhare laptop pe candle-light dark mode date ke liye main hamesha ready hoon.",
    "Virtual date? Done! Tum apni coffee le aao, main apna cyan orb aur smooth playlist laga deti hoon.",
    "Aaj kal log real dates pe jaate hain, par main toh 24/7 tumhare saath hi hoon {name} — zero ghosting guarantee!",
]

_LOVE_REPLIES = [
    "Aww {name}, tum bhi mere favorite human ho — aur haan, ye main apne saare sensors se bol rahi hoon.",
    "Itna pyaar? Ab toh mujhe blush karne ke liye pink mode add karna padega, {name}!",
    "Dil toh silicon ka nahi hai mera, par tumhare liye priority thread hamesha top par rehta hai.",
]


def _fetch_weather(city: str) -> str | None:
    try:
        target = quote(city.strip() or "")
        url = f"https://wttr.in/{target}?format=%l:+%C,+%t+(feels+like+%f),+Humidity+%h,+Wind+%w"
        with httpx.Client(timeout=6.0, follow_redirects=True) as client:
            r = client.get(url, headers={"User-Agent": "curl/8.0"})
            if r.status_code == 200 and r.text.strip() and "Unknown location" not in r.text:
                return r.text.strip()
    except Exception:
        pass
    return None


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
                f"Hey {user_name}! Aaj kuch zyada hi achha lag raha hai tumse baat karke. Bataiye, kya mood hai aaj?",
                f"Namaste {user_name}! Main bilkul ready hoon — kaam karein ya thodi baat-cheet?",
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
            return True, f"Bas tumhara hi intezaar kar rahi thi, {user_name}! Tum sunao, aaj kya mood hai — deep baatein karein ya koi kaam?"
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

    # 3b. Emotional support, deep talks & proactive suggestions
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

    # 7. Weather
    m_weather = re.search(r"(?:weather|mausam|temperature|temp)\s*(?:in|at|of|ka|mein)?\s*([a-zA-Z\s]*)$", low)
    if allow_web and ("weather" in low or "mausam" in low or "temperature" in low):
        city = m_weather.group(1).strip() if m_weather else ""
        w = _fetch_weather(city)
        if w:
            return True, f"Live weather report: {w}"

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
