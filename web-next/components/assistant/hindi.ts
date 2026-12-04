/* Hindi for Saathi: what she says, and reading what people say (Devanagari or Hinglish). */

const DIGITS: Record<string, string> = { "०": "0", "१": "1", "२": "2", "३": "3", "४": "4", "५": "5", "६": "6", "७": "7", "८": "8", "९": "9" };
const WORDS: Record<string, number> = {
  // Hindi numbers 1 to 99, then other spellings and Latin forms.
  एक: 1, दो: 2, तीन: 3, चार: 4, पाँच: 5, छह: 6, सात: 7, आठ: 8, नौ: 9, दस: 10, ग्यारह: 11, बारह: 12, तेरह: 13, चौदह: 14, पंद्रह: 15, सोलह: 16, सत्रह: 17, अठारह: 18, उन्नीस: 19, बीस: 20, इक्कीस: 21, बाईस: 22, तेईस: 23, चौबीस: 24, पच्चीस: 25, छब्बीस: 26, सत्ताईस: 27, अट्ठाईस: 28, उनतीस: 29, तीस: 30, इकतीस: 31, बत्तीस: 32, तैंतीस: 33, चौंतीस: 34, पैंतीस: 35, छत्तीस: 36, सैंतीस: 37, अड़तीस: 38, उनतालीस: 39, चालीस: 40, इकतालीस: 41, बयालीस: 42, तैंतालीस: 43, चवालीस: 44, पैंतालीस: 45, छियालीस: 46, सैंतालीस: 47, अड़तालीस: 48, उनचास: 49, पचास: 50, इक्यावन: 51, बावन: 52, तिरपन: 53, चौवन: 54, पचपन: 55, छप्पन: 56, सत्तावन: 57, अट्ठावन: 58, उनसठ: 59, साठ: 60, इकसठ: 61, बासठ: 62, तिरसठ: 63, चौंसठ: 64, पैंसठ: 65, छियासठ: 66, सड़सठ: 67, अड़सठ: 68, उनहत्तर: 69, सत्तर: 70, इकहत्तर: 71, बहत्तर: 72, तिहत्तर: 73, चौहत्तर: 74, पचहत्तर: 75, छिहत्तर: 76, सतहत्तर: 77, अठहत्तर: 78, उन्यासी: 79, अस्सी: 80, इक्यासी: 81, बयासी: 82, तिरासी: 83, चौरासी: 84, पचासी: 85, छियासी: 86, सत्तासी: 87, अट्ठासी: 88, नवासी: 89, नब्बे: 90, इक्यानवे: 91, बानवे: 92, तिरानवे: 93, चौरानवे: 94, पचानवे: 95, छियानवे: 96, सत्तानवे: 97, अट्ठानवे: 98, निन्यानवे: 99,

  ek: 1, do: 2, teen: 3, char: 4, paanch: 5, panch: 5, chhe: 6, che: 6, saat: 7, aath: 8, nau: 9, das: 10,
  pandrah: 15, bees: 20, pachas: 50, पांच: 5, छः: 6,
  डेढ़: 1.5, dedh: 1.5, ढाई: 2.5, dhai: 2.5,
};
const SCALE: Record<string, number> = {
  लाख: 1e5, lakh: 1e5, lac: 1e5, करोड़: 1e7, करोड: 1e7, crore: 1e7, हज़ार: 1e3, हजार: 1e3, hazar: 1e3, hazaar: 1e3, thousand: 1e3,
};

/** Devanagari digits to Latin, and lower case. */
export function normal(text: string): string {
  return text.replace(/[०-९]/g, (d) => DIGITS[d]).toLowerCase().trim();
}

/** "छह लाख", "6 लाख", "डेढ़ लाख", "2.5 lakh", "75 हज़ार" → rupees, or null. */
export function amount(text: string): number | null {
  const t = normal(text).replace(/,/g, "");
  const tokens = t.split(/\s+/);
  let total = 0;
  let current: number | null = null;
  let loose: number | null = null; // a number with other words after it: "दो गाय"
  let seen = false;
  for (const tok of tokens) {
    const w = tok.replace(/[^\p{L}\p{M}\p{N}.]/gu, "");
    if (/^\d+(\.\d+)?$/.test(w)) { current = (current ?? 0) + Number(w); seen = true; }
    else if (w in WORDS) { current = (current ?? 0) + WORDS[w]; seen = true; }
    else if (w === "सौ" || w === "sau") { current = (current ?? 1) * 100; seen = true; }
    else if (w in SCALE) { total += (current ?? 1) * SCALE[w]; current = null; seen = true; }
    else if (w && current !== null) { loose = current; current = null; }
  }
  if (!seen) return null;
  // "दो गाय ... एक लाख" is one lakh: a count of something else is not part of the amount.
  total += total > 0 ? (current ?? 0) : (current ?? loose ?? 0);
  return total > 0 ? Math.round(total) : null;
}

/** Digits only, for a mobile number said aloud. */
export function digits(text: string): string {
  return normal(text).replace(/\D/g, "");
}

/** Whether any of the words was said. Short Latin words must be whole words ("ok" is not in "book"). */
export function has(text: string, ...words: string[]): boolean {
  const t = normal(text);
  const tokens = t.split(/[^\p{L}\p{M}\p{N}]+/u).filter(Boolean);
  return words.some((raw) => {
    const w = raw.toLowerCase().trim();
    if (!w) return false;
    if (/^[a-z0-9]+$/.test(w)) return w.length >= 5 ? t.includes(w) : tokens.includes(w);
    return t.includes(w);
  });
}

export const YES = ["हाँ", "हां", "जी हाँ", "ठीक है", "सही", "बिल्कुल", "सहमत", "yes", "haan", "han", "ha", "ji", "ok", "okay", "theek", "sahi", "kar do", "कर दो", "कर दीजिए"];
export const NO = ["नहीं", "नही", "मत करो", "no", "nahi", "nahin", "cancel", "रुको", "रुकिए"];

/** The applicant's line of work, from what they say. */
export function sector(text: string): string | null {
  if (has(text, "ट्रैक्टर", "tractor", "खेती", "फसल", "बीज", "खाद", "किसान", "kheti", "fasal", "beej", "khad", "kisan", "गेहूं", "धान", "wheat", "paddy", "crop", "farm")) return "crop_farming";
  if (has(text, "गाय", "भैंस", "दूध", "डेयरी", "मुर्गी", "पशु", "gaay", "gai", "bhains", "doodh", "dairy", "murgi", "poultry", "cow", "buffalo", "chara", "चारा")) return "dairy_poultry";
  if (has(text, "किराना", "दुकान", "kirana", "dukaan", "dukan", "shop", "store")) return "kirana";
  if (has(text, "फैक्ट्री", "कारखाना", "जीएसटी", "कंपनी", "factory", "gst", "company", "manufactur", "trading", "व्यापार", "बिज़नेस", "बिजनेस", "business")) return "sme";
  if (has(text, "सिलाई", "दर्जी", "ब्यूटी", "पार्लर", "ठेला", "रिपेयर", "मुद्रा", "silai", "tailor", "parlour", "parlor", "repair", "mudra", "stall", "छोटा काम")) return "micro_enterprise";
  return null;
}

/** What Saathi asks for each question of the application, in Hindi. */
export const ASK: Record<string, string> = {
  dob: "आपकी जन्मतिथि बताइए: दिन, महीना और साल। जैसे, बारह मार्च उन्नीस सौ पचासी, या 12/03/1985 टाइप कीजिए।",
  gender: "आप महिला हैं, पुरुष, या अन्य?",
  sector: "अब लोन के बारे में: आप क्या काम करते हैं? खेती, डेयरी या मुर्गी पालन, दुकान, रजिस्टर्ड बिज़नेस, या कोई छोटा काम?",
  purpose: "पैसे किस काम के लिए चाहिए?",
  amount: "कितने रुपये चाहिए? जैसे, दो लाख।",
  name: "आपका पूरा नाम क्या है, जैसा पैन कार्ड पर लिखा है?",
  mobile: "आपका मोबाइल नंबर बताइए। डेमो में कोई भी दस अंकों का नंबर चलेगा।",
  email: "आपका ईमेल पता बताइए, या नीचे टाइप कर दीजिए। लोन के दस्तावेज़ वहीं भेजे जाएँगे।",
  pan: "आपका पैन नंबर बताइए, या नीचे टाइप कर दीजिए।",
  district: "आप किस ज़िले में रहते हैं?",
  crop: "आप कौन सी फसल बो रहे हैं?",
  acres: "आपके पास कितने एकड़ ज़मीन है?",
  season: "कौन सा मौसम? रबी या खरीफ़?",
  asset_model: "कौन सा ट्रैक्टर ले रहे हैं? कंपनी और मॉडल बताइए।",
  asset_price: "डीलर के कोटेशन पर कीमत कितनी है?",
  unit_kind: "आपके पास कौन से पशु या पक्षी हैं? गाय, भैंस, या मुर्गियाँ?",
  units: "कितने हैं?",
  business_name: "आपके काम या दुकान का नाम क्या है?",
  business_activity: "आपका काम क्या है, थोड़े शब्दों में बताइए।",
  annual_turnover: "पिछले बारह महीनों में बिज़नेस का टर्नओवर कितना रहा?",
  monthly_income: "महीने में लगभग कितनी कमाई होती है?",
  monthly_sales: "दुकान में महीने की बिक्री लगभग कितनी है?",
  documents: "अब दस्तावेज़ लगाइए। असली नहीं हैं तो 'डमी' बोलिए, मैं नमूने वाले दस्तावेज़ लगा दूँगी। फिर 'आगे' बोलिए।",
  consent: "बैंक आपके रिकॉर्ड, सिर्फ़ इस आवेदन के लिए, पढ़ सकता है? सहमत हैं तो 'हाँ' बोलिए।",
};

/** Spoken units the backend reads: "दो लाख" → "200000", "पांच एकड़" → "5". */
export function forField(key: string, text: string): string {
  if (["amount", "asset_price", "annual_turnover", "monthly_income", "monthly_sales"].includes(key)) {
    const n = amount(text);
    return n ? String(n) : text;
  }
  if (["acres", "units"].includes(key)) {
    const n = amount(text);
    return n ? String(n) : text;
  }
  if (key === "mobile") return digits(text) || text;
  if (key === "email") {
    // Said aloud: "ravi dot gupta at the rate gmail dot com".
    const spoken = text
      .toLowerCase()
      .replace(/\s*(at the rate( of)?|एट द रेट|ऐट द रेट|एट)\s*/g, "@")
      .replace(/\s*(dot|डॉट)\s*/g, ".")
      .replace(/\s+/g, "");
    return spoken.includes("@") ? spoken : text;
  }
  if (["name", "business_name", "asset_model", "business_activity"].includes(key)) return latin(text);
  if (key === "pan") return normal(text).replace(/[^a-z0-9]/g, "").toUpperCase() || text;
  if (key === "gender") {
    if (has(text, "महिला", "औरत", "स्त्री", "female", "woman", "mahila", "lady")) return "female";
    if (has(text, "पुरुष", "आदमी", "male", "man", "purush", "mard")) return "male";
    if (has(text, "अन्य", "other", "anya", "ट्रांस", "trans")) return "other";
    return text;
  }
  if (key === "dob") return spokenDate(text);
  if (key === "unit_kind") {
    if (has(text, "भैंस", "bhains", "buffalo")) return "buffaloes";
    if (has(text, "गाय", "gaay", "gai", "cow")) return "cows";
    if (has(text, "अंडा", "अंडे", "layer", "egg")) return "layer birds";
    if (has(text, "मुर्गी", "murgi", "broiler", "chicken")) return "broiler birds";
  }
  if (key === "crop") {
    const crops: [string[], string][] = [[["गेहूं", "गेहूँ", "gehu", "wheat"], "wheat"], [["धान", "चावल", "dhan", "paddy", "rice"], "paddy"],
      [["सोयाबीन", "soybean", "soya"], "soybean"], [["चना", "chana", "gram"], "gram"], [["प्याज़", "प्याज", "pyaz", "onion"], "onion"],
      [["कपास", "kapas", "cotton"], "cotton"], [["सरसों", "sarson", "mustard"], "mustard"], [["मक्का", "makka", "maize"], "maize"]];
    for (const [words, crop] of crops) if (has(text, ...words)) return crop;
  }
  return text;
}

export const STEP_SAYS: Record<string, string> = {
  working: "आपका आवेदन जाँचा जा रहा है: केवाईसी, क्रेडिट रिपोर्ट, बैंक खाता और दस्तावेज़। कृपया थोड़ा इंतज़ार कीजिए।",
  officer: "आपका लोन अनुरोध प्रोसेस हो रहा है। एक लोन अधिकारी इसे देख रहे हैं। आप साइन आउट कर सकते हैं, बाद में लॉग इन करके स्टेटस देख लीजिए।",
  documents: "बैंक को एक और दस्तावेज़ चाहिए। 'डमी' बोलिए तो मैं नमूना लगा दूँगी, या 'मेरे पास नहीं है' बोलिए।",
  failed: "कुछ रुक गया है। 'फिर से' बोलिए, मैं दोबारा कोशिश करूँगी।",
  done: "आपका आवेदन पूरा हो गया है।",
};

/* Devanagari to Latin, for names said aloud: "रवि गुप्ता" → "Ravi Gupta". */
const CONS: Record<string, string> = {
  क: "k", ख: "kh", ग: "g", घ: "gh", ङ: "n", च: "ch", छ: "chh", ज: "j", झ: "jh", ञ: "n", ट: "t", ठ: "th", ड: "d", ढ: "dh", ण: "n",
  त: "t", थ: "th", द: "d", ध: "dh", न: "n", प: "p", फ: "ph", ब: "b", भ: "bh", म: "m", य: "y", र: "r", ल: "l", व: "v", श: "sh",
  ष: "sh", स: "s", ह: "h", ळ: "l", क़: "q", ख़: "kh", ग़: "gh", ज़: "z", ड़: "r", ढ़: "rh", फ़: "f",
};
const VOWEL: Record<string, string> = { अ: "a", आ: "a", इ: "i", ई: "i", उ: "u", ऊ: "u", ऋ: "ri", ए: "e", ऐ: "ai", ओ: "o", औ: "au" };
const SIGN: Record<string, string> = { "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au" };

export function latin(text: string): string {
  if (!/[ऀ-ॿ]/.test(text)) return text;
  const words = text.normalize("NFC").split(/\s+/).map((word) => {
    let out = "";
    const chars = [...word];
    for (let i = 0; i < chars.length; i++) {
      const c = chars[i];
      const next = chars[i + 1];
      if (c in CONS) {
        out += CONS[c];
        if (next === "्") { i++; continue; }
        if (next && next in SIGN) { out += SIGN[next]; i++; continue; }
        if (next === "़") { i++; }
        // The inherent "a", dropped at the end of a word.
        if (i + 1 < chars.length && !["ं", "ँ", "ः"].includes(chars[i + 1])) out += "a";
        else if (i + 1 < chars.length) out += "a";
      } else if (c in VOWEL) out += VOWEL[c];
      else if (c === "ं" || c === "ँ") out += "n";
      else if (c === "ः") out += "h";
      else if (!/[ऀ-ॿ]/.test(c)) out += c;
    }
    return out ? out[0].toUpperCase() + out.slice(1) : out;
  });
  return words.join(" ");
}

function bigrams(s: string): string[] {
  const t = s.toLowerCase().replace(/[^a-z]/g, "");
  return t.length < 2 ? [t] : Array.from({ length: t.length - 1 }, (_, i) => t.slice(i, i + 2));
}

/** The option closest to what was said (after transliteration), if it is close enough. */
export function closest(text: string, options: [string, string][]): string | null {
  const said = bigrams(latin(text));
  let best: [number, string] | null = null;
  for (const [value, label] of options) {
    for (const cand of [label, value]) {
      const b = bigrams(cand);
      const hits = said.filter((g) => b.includes(g)).length;
      const score = (2 * hits) / (said.length + b.length || 1);
      if (!best || score > best[0]) best = [score, value];
    }
  }
  return best && best[0] >= 0.4 ? best[1] : null;
}

/** An amount only when one is clearly said: digits of 1,000 or more, or a lakh, crore or thousand. */
export function clearAmount(text: string): number | null {
  const n = amount(text);
  if (n === null) return null;
  return n >= 1000 ? n : null;
}

const MONTHS_HI: Record<string, number> = {
  जनवरी: 1, फरवरी: 2, फ़रवरी: 2, मार्च: 3, अप्रैल: 4, मई: 5, जून: 6, जुलाई: 7, अगस्त: 8,
  सितंबर: 9, सितम्बर: 9, अक्टूबर: 10, अक्तूबर: 10, नवंबर: 11, नवम्बर: 11, दिसंबर: 12, दिसम्बर: 12,
  january: 1, february: 2, march: 3, april: 4, may: 5, june: 6, july: 7, august: 8,
  september: 9, october: 10, november: 11, december: 12,
};

/** A date said aloud ("बारह मार्च उन्नीस सौ पचासी", "12 March 1985") as dd/mm/yyyy. */
export function spokenDate(text: string): string {
  if (/\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}/.test(text)) return text.replace(/\s+/g, "");
  const t = normal(text).replace(/,/g, " ");
  const words = t.split(/\s+/).filter(Boolean);
  const at = words.findIndex((w) => w in MONTHS_HI);
  if (at < 0) return text;
  const day = amount(words.slice(0, at).join(" "));
  // "उन्नीस सौ पचासी" is 19 hundred and 85; "दो हज़ार दो" is 2002.
  const rest = words.slice(at + 1);
  let year: number | null = null;
  const sau = rest.findIndex((w) => w === "सौ" || w === "sau");
  if (sau > 0) {
    const hi = amount(rest.slice(0, sau).join(" "));
    const lo = amount(rest.slice(sau + 1).join(" ")) ?? 0;
    if (hi) year = hi * 100 + lo;
  } else {
    year = amount(rest.join(" "));
  }
  if (!day || !year) return text;
  return `${day}/${MONTHS_HI[words[at]]}/${year}`;
}
