"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import useSWR, { mutate as globalMutate } from "swr";
import { Mic, MicOff, Send, Volume2, VolumeX, X } from "lucide-react";
import { Avatar, type Gesture, type Mood } from "./avatar";
import { ASK, NO, STEP_SAYS, YES, amount, clearAmount, closest, forField, has, sector } from "./hindi";
import { fetcher, post } from "@/lib/api";
import { cn } from "@/lib/utils";

type Line = { who: "saathi" | "you"; text: string };
type Confirm = { ask: string; run: () => Promise<void>; intent: string };

const GREETING = {
  applicant: "नमस्ते! मैं साथी हूँ, बैंक की सहायक। आपको क्या चाहिए? जैसे, 'ट्रैक्टर के लिए छह लाख का लोन चाहिए'।",
  underwriter: "नमस्ते! मैं साथी हूँ। आज क्या करना है? पेंडिंग केस देखें, अगला केस खोलें, कारण सुनें, या मंज़ूरी दें?",
};

/** Rupees as Hindi speech: 350000 → "3 लाख 50 हज़ार रुपये". */
function rupeesSpoken(n: number | null | undefined): string {
  if (!n) return "";
  const lakh = Math.floor(n / 1e5);
  const thousand = Math.round((n % 1e5) / 1e3);
  return `${lakh ? `${lakh} लाख ` : ""}${thousand ? `${thousand} हज़ार ` : ""}रुपये`.trim();
}

function speechRecognition(): any {
  if (typeof window === "undefined") return null;
  return (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition || null;
}

/**
 * Saathi: a Hindi-speaking assistant for people who find the site hard to move
 * through. She asks what they need, listens (browser speech recognition, hi-IN),
 * speaks (browser speech synthesis, hi-IN), and does it for them: starts and fills
 * an application for an applicant; for an underwriter, opens the queue, reads a
 * case's reasons and records an approval or a rejection after a spoken "yes".
 * Every line, both ways, is kept in the database.
 */
export function Saathi({ side }: { side: "applicant" | "underwriter" }) {
  const router = useRouter();
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const [mood, setMood] = useState<Mood>("idle");
  const [gesture, setGesture] = useState<Gesture>("none");
  const [beat, setBeat] = useState(0);
  const [lines, setLines] = useState<Line[]>([]);
  const [input, setInput] = useState("");
  const [voiceOn, setVoiceOn] = useState(true);
  const [listening, setListening] = useState(false);
  const confirm = useRef<Confirm | null>(null);
  const awaitingNote = useRef(false);
  const handsFree = useRef(false);
  const lastPrompt = useRef("");
  const recog = useRef<any>(null);
  const greeted = useRef(false);
  const busy = useRef(false);
  const speakRef = useRef<(t: string, o?: any) => void>(() => undefined);

  const caseId = path.match(/CASE-[0-9A-F]{8}/)?.[0] ?? null;
  const chatKey = side === "applicant" && caseId ? `/api/apply/${caseId}/live` : null;
  const caseKey = side === "underwriter" && caseId ? `/api/cases/${caseId}/live` : null;
  const { data: chat } = useSWR<any>(chatKey, fetcher);
  const { data: kase } = useSWR<any>(caseKey, fetcher);

  const log = useCallback(
    (speaker: "user" | "assistant", text: string, intent?: string, action?: string) => {
      const body: Record<string, string> = { speaker, text, path };
      if (intent) body.intent = intent;
      if (action) body.action = action;
      if (caseId) body.case_id = caseId;
      post("/api/assistant/log", body).catch(() => undefined);
    },
    [path, caseId],
  );

  const listen = useCallback(() => {
    const SR = speechRecognition();
    if (!SR) return;
    try {
      window.speechSynthesis?.cancel();
      const r = new SR();
      r.lang = "hi-IN";
      r.interimResults = false;
      r.maxAlternatives = 1;
      r.onstart = () => { setListening(true); setMood("listening"); };
      r.onend = () => { setListening(false); setMood((m) => (m === "listening" ? "idle" : m)); };
      r.onerror = () => { setListening(false); setMood("idle"); };
      r.onresult = (e: any) => {
        const said = e.results?.[0]?.[0]?.transcript ?? "";
        if (said.trim()) handleRef.current(said.trim());
      };
      recog.current = r;
      r.start();
    } catch {
      setListening(false);
    }
  }, []);

  const speak = useCallback(
    (text: string, opts: { gesture?: Gesture; intent?: string; action?: string; thenListen?: boolean } = {}) => {
      setLines((l) => [...l.slice(-40), { who: "saathi", text }]);
      log("assistant", text, opts.intent, opts.action);
      if (opts.gesture) {
        setGesture(opts.gesture);
        setTimeout(() => setGesture("none"), 2800);
      }
      const synth = typeof window !== "undefined" ? window.speechSynthesis : null;
      if (!voiceOn || !synth) {
        setMood("idle");
        if (opts.thenListen !== false && handsFree.current) setTimeout(listen, 300);
        return;
      }
      synth.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = "hi-IN";
      u.rate = 0.95;
      const voice = synth.getVoices().find((v) => v.lang?.toLowerCase().startsWith("hi"));
      if (voice) u.voice = voice;
      u.onstart = () => setMood("speaking");
      u.onboundary = () => setBeat((b) => b + 1);
      u.onend = () => {
        setMood("idle");
        if (opts.thenListen !== false && handsFree.current) setTimeout(listen, 250);
      };
      u.onerror = () => setMood("idle");
      synth.speak(u);
    },
    [voiceOn, log, listen],
  );

  // --- doing things for the applicant ---------------------------------------------
  const sayToChat = useCallback(
    async (text: string, label?: string) => {
      if (!caseId) return null;
      const body: Record<string, string> = { text };
      if (label) body.label = label;
      const next = await post(`/api/apply/${caseId}/say`, body);
      await globalMutate(`/api/apply/${caseId}/live`, next, { revalidate: false });
      if (next?.problem) {
        lastPrompt.current = "";
        speakRef.current(`यह जवाब नहीं चला: ${next.problem} कृपया फिर से बताइए।`, { intent: "answer_rejected" });
      }
      return next;
    },
    [caseId],
  );

  const attachDummies = useCallback(
    async (kinds: string[], onRequest: boolean) => {
      if (!caseId) return;
      const form = new FormData();
      for (const kind of kinds) {
        const blob = await fetch(`/api/apply/${caseId}/dummy/${kind}.pdf`).then((r) => r.blob());
        const file = new File([blob], `${kind}.pdf`, { type: "application/pdf" });
        if (onRequest) form.append(`file_${kind}`, file);
        else {
          const one = new FormData();
          one.append("file", file);
          const next = await post(`/api/apply/${caseId}/upload/${kind}`, one);
          await globalMutate(`/api/apply/${caseId}/live`, next, { revalidate: false });
        }
      }
      if (onRequest) {
        const next = await post(`/api/apply/${caseId}/documents`, form);
        await globalMutate(`/api/apply/${caseId}/live`, next, { revalidate: false });
      }
    },
    [caseId],
  );

  const applicant = useCallback(
    async (text: string) => {
      if (has(text, "स्टेटस", "status", "क्या हुआ", "मेरा आवेदन", "kya hua")) {
        const home = await fetcher("/api/apply");
        const latest = home?.mine?.[0];
        if (!latest) return speak("अभी आपका कोई आवेदन नहीं है। 'लोन चाहिए' बोलिए, मैं शुरू कर दूँगी।", { intent: "status" });
        return speak(`आपके आवेदन ${latest.case_id} का स्टेटस: ${latest.status_text}।`, { intent: "status" });
      }
      // Not in an application yet: start one, carrying what was said.
      if (!caseId || !chat) {
        const s = sector(text);
        if (s || has(text, "लोन", "loan", "आवेदन", "apply", "चाहिए", "chahiye", "कर्ज़", "कर्ज")) {
          speak("ठीक है, मैं आपका आवेदन शुरू कर रही हूँ।", { gesture: "point", intent: "start_application", action: "POST /api/apply/new", thenListen: false });
          // What was already said is kept on the server with the new application: it shows
          // in the form at once, and is not asked again. Personal details are asked first.
          const noted: Record<string, string> = { purpose: text };
          if (s) noted.sector = s;
          const n = amount(text);
          if (n) noted.amount = String(n);
          const res = await post("/api/apply/new", noted);
          const id = String(res.redirect ?? "").split("/").pop();
          if (!id) return;
          const page = await fetcher(`/api/apply/${id}/live`);
          await globalMutate(`/api/apply/${id}/live`, page, { revalidate: false });
          router.push(`/apply/${id}`);
          const kept = [s ? "आपका काम" : "", n ? `${rupeesSpoken(n)} की ज़रूरत` : ""].filter(Boolean).join(" और ");
          if (kept) speak(`${kept} मैंने याद रख लिया है। लोन सुझाने से पहले आपकी कुछ जानकारी चाहिए।`, { intent: "remembered", thenListen: false });
          return;
        }
        return speak("मैं लोन के आवेदन में मदद कर सकती हूँ, या आपके आवेदन का स्टेटस बता सकती हूँ। आपको क्या चाहिए?", { intent: "help" });
      }

      const step: string = chat.step;
      const q = chat.question;
      if (step === "intake" && q) {
        if (q.key === "product") {
          const recs: any[] = q.recommendations ?? [];
          const pick = recs.find((r) => has(text, ...String(r.name).toLowerCase().split(" ").filter((w: string) => w.length > 4))) ??
            (has(text, ...YES, "पहला", "first", "यही") ? recs[0] : null);
          if (pick) {
            await sayToChat(pick.product, pick.name);
            return;
          }
          return speak(`मेरा सुझाव है ${recs[0]?.name}। यही लेना है तो 'हाँ' बोलिए।`, { intent: "product" });
        }
        if (q.key === "documents") {
          if (has(text, "डमी", "dummy", "नमूना", "namuna", "sample")) {
            const missing = (q.documents ?? []).filter((d: any) => !d.doc_id).map((d: any) => d.key);
            speak("नमूने वाले दस्तावेज़ लगा रही हूँ।", { intent: "dummy_documents", action: `upload ${missing.join(", ")}`, thenListen: false });
            await attachDummies(missing, false);
            return speak("सारे दस्तावेज़ लग गए। 'आगे' बोलिए।", { intent: "dummy_documents" });
          }
          if (has(text, "आगे", "aage", "next", "हो गया", "ho gaya", "done", "continue", ...YES)) {
            await sayToChat("__done__");
            return;
          }
          return speak(ASK.documents, { intent: "documents" });
        }
        if (q.key === "consent") {
          if (has(text, ...YES)) {
            confirm.current = null;
            speak("धन्यवाद। आपका आवेदन भेज रही हूँ।", { intent: "consent", action: "POST submit", thenListen: false });
            const next = await post(`/api/apply/${caseId}/submit`, { agree: "1" });
            await globalMutate(`/api/apply/${caseId}/live`, next, { revalidate: false });
            return;
          }
          return speak("सहमति के बिना बैंक आवेदन नहीं जाँच सकता। सहमत हैं तो 'हाँ' बोलिए।", { intent: "consent" });
        }
        if (q.key === "sector") {
          const s = sector(text);
          if (s) {
            const n = amount(text);
            const said: Record<string, string> = { sector: s, purpose: text };
            if (n) said.amount = String(n);
            let page: any = chat;
            for (let i = 0; i < 3 && page?.question && said[page.question.key]; i++) {
              const key = page.question.key;
              page = await sayToChat(said[key]);
              delete said[key];
              if (!page || page.problem) break;
            }
            return;
          }
        }
        if (q.kind === "choice" && q.options?.length) {
          const value = closest(forField(q.key, text), q.options);
          if (value) {
            const label = q.options.find(([v]: [string, string]) => v === value)?.[1];
            await sayToChat(value, label);
            return;
          }
        }
        await sayToChat(forField(q.key, text), q.kind === "choice" ? undefined : text);
        return;
      }
      if (step === "offer") {
        if (has(text, "स्वीकार", "accept", "मंज़ूर", "मंजूर", "ले लूँगा", "ले लेंगे", ...YES)) {
          confirm.current = {
            intent: "accept_offer",
            ask: `पक्का? ${rupeesSpoken(chat.offer?.amount)} का ऑफ़र स्वीकार करूँ? 'हाँ' या 'नहीं' बोलिए।`,
            run: async () => {
              const next = await post(`/api/apply/${caseId}/offer`, { answer: "accept" });
              await globalMutate(`/api/apply/${caseId}/live`, next, { revalidate: false });
              speak("ऑफ़र स्वीकार हो गया। पैसे जल्द ही आपके खाते में आ जाएँगे।", { intent: "accept_offer", action: "POST offer accept" });
            },
          };
          return speak(confirm.current.ask, { intent: "confirm" });
        }
        if (has(text, ...NO, "decline", "नहीं चाहिए")) {
          confirm.current = {
            intent: "decline_offer",
            ask: "पक्का? ऑफ़र मना कर दूँ? 'हाँ' या 'नहीं' बोलिए।",
            run: async () => {
              const next = await post(`/api/apply/${caseId}/offer`, { answer: "decline" });
              await globalMutate(`/api/apply/${caseId}/live`, next, { revalidate: false });
              speak("ठीक है, ऑफ़र मना कर दिया गया।", { intent: "decline_offer", action: "POST offer decline" });
            },
          };
          return speak(confirm.current.ask, { intent: "confirm" });
        }
        return speak(`आपको ${rupeesSpoken(chat.offer?.amount)} का ऑफ़र मिला है, ${chat.offer?.annual_rate_pct} प्रतिशत सालाना। स्वीकार करना है तो 'स्वीकार' बोलिए।`, { intent: "offer" });
      }
      if (step === "documents") {
        const keys = (chat.requests ?? []).map((r: any) => r.key);
        if (has(text, "डमी", "dummy", "नमूना", "sample")) {
          speak("नमूने वाला दस्तावेज़ भेज रही हूँ।", { intent: "dummy_documents", action: `send ${keys.join(", ")}`, thenListen: false });
          await attachDummies(keys, true);
          return speak(STEP_SAYS.working, { intent: "documents_sent" });
        }
        if (has(text, "नहीं है", "nahi hai", "नहीं हैं", "don't have")) {
          const form = new FormData();
          form.append("none", "1");
          const next = await post(`/api/apply/${caseId}/documents`, form);
          await globalMutate(`/api/apply/${caseId}/live`, next, { revalidate: false });
          return speak("ठीक है, आपका आवेदन लोन अधिकारी के पास भेज दिया है।", { intent: "no_documents" });
        }
        return speak(STEP_SAYS.documents, { intent: "documents" });
      }
      if (step === "failed" && has(text, "फिर से", "दोबारा", "retry", "again", ...YES)) {
        const next = await post(`/api/apply/${caseId}/retry`);
        await globalMutate(`/api/apply/${caseId}/live`, next, { revalidate: false });
        return speak("फिर से कोशिश कर रही हूँ।", { intent: "retry" });
      }
      if (step !== "intake" && text.length > 6) {
        // A question about the loan: answered from the bank's policy, in the chat.
        const next = await post(`/api/apply/${caseId}/ask`, { question: text });
        await globalMutate(`/api/apply/${caseId}/live`, next, { revalidate: false });
        return speak("मैंने आपके सवाल का जवाब चैट में लिख दिया है।", { intent: "ask_policy" });
      }
      return speak(STEP_SAYS[step] ?? "आपको और क्या चाहिए?", { intent: step });
    },
    [caseId, chat, speak, sayToChat, attachDummies, router],
  );

  // --- doing things for the underwriter ---------------------------------------------
  const caseSummary = useCallback((d: any) => {
    const c = d.case;
    const reasons = (d.decision?.reasons ?? []).filter((r: any) => r.kind !== "info").map((r: any) => r.text);
    return `${c.customer_name}, ${d.product_name}, ${rupeesSpoken(c.requested_amount)}। स्कोर ${d.decision?.score ?? "अभी नहीं"}। ` +
      (reasons.length ? `यह इन कारणों से आपके पास आया है: ${reasons.join("। ")}।` : "इसमें कोई अपवाद नहीं है।");
  }, []);

  const underwriter = useCallback(
    async (text: string) => {
      const go = (to: string, said: string, intent: string) => {
        router.push(to);
        speak(said, { gesture: "point", intent, action: `open ${to}` });
      };
      if (awaitingNote.current && caseId) {
        awaitingNote.current = false;
        const note = text;
        confirm.current = {
          intent: "reject",
          ask: `यह कारण लिखकर केस अस्वीकार करूँ: "${note}"? 'हाँ' या 'नहीं' बोलिए।`,
          run: async () => {
            const next = await post(`/api/cases/${caseId}/review`, { action: "reject", amount: "", note: `${note} (recorded through the voice assistant)` });
            await globalMutate(`/api/cases/${caseId}/live`, next, { revalidate: true });
            speak(next.problem ? `नहीं हो पाया: ${next.problem}` : "केस अस्वीकार कर दिया गया। आपका नाम और कारण रिकॉर्ड में है।", { intent: "reject", action: "POST review reject" });
          },
        };
        return speak(confirm.current.ask, { intent: "confirm" });
      }
      if (has(text, "सभी भेजो", "सब भेजो", "send all", "नौ", "nine")) {
        await post("/api/cases/batch");
        return go("/", "नौ नमूना आवेदन भेज दिए हैं। डेस्क पर देखिए।", "send_all");
      }
      if (has(text, "अगला", "agla", "next", "खोलो", "kholo", "open", "पहला केस")) {
        const q = await fetcher("/api/queue");
        const first = q?.rows?.[0];
        if (!first) return speak("कोई केस आपका इंतज़ार नहीं कर रहा।", { intent: "next_case" });
        return go(`/cases/${first.case_id}`, `${first.customer_name} का केस खोल रही हूँ।`, "next_case");
      }
      if (has(text, "पेंडिंग", "pending", "कितने", "kitne", "queue", "इंतज़ार", "needs you")) {
        const q = await fetcher("/api/queue");
        const n = q?.rows?.length ?? 0;
        return go("/queue", n ? `${n} केस आपके फ़ैसले का इंतज़ार कर रहे हैं। 'अगला केस' बोलिए तो सबसे पुराना खोल दूँगी।` : "अभी कोई केस इंतज़ार में नहीं है।", "pending");
      }
      if (caseId && kase) {
        if (has(text, "कारण", "kaaran", "karan", "क्यों", "kyon", "kyun", "why", "reason", "बताओ", "summary", "सार")) {
          return speak(caseSummary(kase), { intent: "reasons" });
        }
        if (has(text, "approve", "अप्रूव", "मंज़ूर", "मंजूर", "स्वीकृत", "पास कर")) {
          if (!kase.waiting) return speak("यह केस अभी फ़ैसले के लिए इंतज़ार में नहीं है।", { intent: "approve" });
          const amt = clearAmount(text) ?? kase.review_default;
          if (!amt) {
            // No amount was proposed (a data source was missing): the underwriter names one.
            return speak(`कितनी राशि मंज़ूर करनी है? ज़्यादा से ज़्यादा ${rupeesSpoken(kase.review_max)}। जैसे, 'मंज़ूर पचास हज़ार' बोलिए।`, { intent: "approve_amount" });
          }
          confirm.current = {
            intent: "approve",
            ask: `${kase.case.customer_name} का लोन ${rupeesSpoken(amt)} के लिए मंज़ूर करूँ? 'हाँ' या 'नहीं' बोलिए।`,
            run: async () => {
              const next = await post(`/api/cases/${caseId}/review`, { action: "approve", amount: String(amt), note: "Approved through the voice assistant." });
              await globalMutate(`/api/cases/${caseId}/live`, next, { revalidate: true });
              speak(next.problem ? `नहीं हो पाया: ${next.problem}` : "मंज़ूर कर दिया। आवेदक को ऑफ़र चला गया है।", { intent: "approve", action: "POST review approve" });
            },
          };
          return speak(confirm.current.ask, { intent: "confirm" });
        }
        if (has(text, "reject", "रिजेक्ट", "अस्वीकार", "मना कर", "decline")) {
          if (!kase.waiting) return speak("यह केस अभी फ़ैसले के लिए इंतज़ार में नहीं है।", { intent: "reject" });
          awaitingNote.current = true;
          return speak("अस्वीकार करने का कारण बताइए। यह रिकॉर्ड में लिखा जाएगा।", { intent: "reject_reason" });
        }
      }
      const places: [string[], string, string][] = [
        [["डेस्क", "desk", "होम", "home"], "/", "डेस्क खोल रही हूँ।"],
        [["नियम", "rules", "प्रोडक्ट", "product"], "/rules", "प्रोडक्ट और नियम खोल रही हूँ।"],
        [["नीति", "policy", "पॉलिसी"], "/policy", "पॉलिसी लाइब्रेरी खोल रही हूँ।"],
        [["सिस्टम", "system"], "/systems", "सिस्टम पेज खोल रही हूँ।"],
        [["कंट्रोल", "control", "एजेंट", "agent"], "/controls", "एजेंट कंट्रोल खोल रही हूँ।"],
      ];
      for (const [words, to, said] of places) if (has(text, ...words)) return go(to, said, "navigate");
      return speak("मैं पेंडिंग केस बता सकती हूँ, अगला केस खोल सकती हूँ, कारण सुना सकती हूँ, और आपके 'हाँ' कहने पर मंज़ूर या अस्वीकार कर सकती हूँ। क्या करूँ?", { intent: "help" });
    },
    [caseId, kase, speak, router, caseSummary],
  );

  const handle = useCallback(
    async (text: string) => {
      if (busy.current) return;
      busy.current = true;
      setLines((l) => [...l.slice(-40), { who: "you", text }]);
      log("user", text);
      setMood("thinking");
      try {
        if (confirm.current) {
          const c = confirm.current;
          if (has(text, ...YES)) {
            confirm.current = null;
            await c.run();
            return;
          }
          if (has(text, ...NO)) {
            confirm.current = null;
            return speak("ठीक है, कुछ नहीं बदला।", { intent: `${c.intent}_cancelled` });
          }
          return speak(c.ask, { intent: "confirm" });
        }
        // The input rail (NeMo Guardrails, on the server) sees every line before Saathi acts.
        const screened = await post("/api/assistant/screen", { text, path }).catch(() => ({ ok: true }));
        if (screened && screened.ok === false) {
          setMood("speaking");
          return speak(screened.reply, { intent: `blocked_${screened.category}`, action: `guardrails:${screened.rail}` });
        }
        await (side === "applicant" ? applicant(text) : underwriter(text));
      } catch (e) {
        speak("माफ़ कीजिए, यह नहीं हो पाया। एक बार फिर बोलिए।", { intent: "error", action: e instanceof Error ? e.message.slice(0, 120) : "error" });
      } finally {
        busy.current = false;
        setMood((m) => (m === "thinking" ? "idle" : m));
      }
    },
    [side, applicant, underwriter, speak, log, path],
  );
  speakRef.current = speak;
  const handleRef = useRef(handle);
  handleRef.current = handle;

  // Greet with a wave the first time the panel opens.
  useEffect(() => {
    if (open && !greeted.current) {
      greeted.current = true;
      speak(GREETING[side], { gesture: side === "applicant" ? "namaste" : "wave", intent: "greet", thenListen: false });
    }
  }, [open, side, speak]);

  // Carry on an application by voice: answer queued items, then ask the next question.
  useEffect(() => {
    if (!open || side !== "applicant" || !chat) return;
    const q = chat.question;
    const key = chat.step === "intake" && q ? `q:${q.key}` : `s:${chat.step}`;
    if (key === lastPrompt.current) return;
    lastPrompt.current = key;
    if (chat.step === "intake" && q) {
      if (q.key === "product" && q.recommendations?.length) {
        speak(`आपके लिए मेरा सुझाव है: ${q.recommendations[0].name}। यही लेना है तो 'हाँ' बोलिए।`, { gesture: "point", intent: "ask_product" });
      } else if (ASK[q.key]) speak(ASK[q.key], { intent: `ask_${q.key}` });
      else speak(q.ask, { intent: `ask_${q.key}` });
    } else if (chat.step === "offer" && chat.offer) {
      speak(`बधाई हो! आपको ${rupeesSpoken(chat.offer.amount)} का ऑफ़र मिला है, ${chat.offer.annual_rate_pct} प्रतिशत सालाना। स्वीकार करना है तो 'स्वीकार' बोलिए।`, { gesture: "namaste", intent: "offer" });
    } else if (STEP_SAYS[chat.step]) {
      speak(STEP_SAYS[chat.step], { intent: chat.step, thenListen: chat.step !== "working" && chat.step !== "officer" });
    }
  }, [open, side, chat, speak]);

  // Read a case out when the underwriter opens it through Saathi.
  const spokenCase = useRef<string | null>(null);
  useEffect(() => {
    if (!open || side !== "underwriter" || !kase?.decision || spokenCase.current === caseId) return;
    spokenCase.current = caseId;
    speak(caseSummary(kase) + (kase.waiting ? " मंज़ूर करना है या अस्वीकार?" : ""), { intent: "case_summary" });
  }, [open, side, kase, caseId, speak, caseSummary]);

  useEffect(() => () => { window.speechSynthesis?.cancel(); recog.current?.abort?.(); }, []);

  const canListen = !!speechRecognition();

  return (
    <>
      {!open && (
        <button
          onClick={() => setOpen(true)}
          className="fixed bottom-5 right-5 z-50 flex items-center gap-3 rounded-full border border-line bg-paper py-1.5 pl-1.5 pr-5 shadow-[0_8px_30px_rgba(16,38,26,0.18)] transition-transform hover:-translate-y-0.5"
          aria-label="Saathi से हिंदी में बात करें"
        >
          <span className="grid size-14 place-items-center overflow-hidden rounded-full bg-sky"><Avatar mood="idle" gesture="none" beat={0} size={60} /></span>
          <span className="text-left leading-tight">
            <span className="block font-display font-bold">साथी से पूछिए</span>
            <span className="block text-xs text-muted">Ask Saathi, in Hindi</span>
          </span>
        </button>
      )}
      {open && (
        <section className="fixed bottom-4 right-4 z-50 flex max-h-[calc(100dvh-2rem)] w-[min(380px,calc(100vw-2rem))] flex-col overflow-hidden rounded-3xl border border-line bg-paper shadow-[0_20px_60px_rgba(16,38,26,0.25)]" aria-label="Saathi assistant">
          <header className="flex items-center gap-2 border-b border-line px-4 py-2.5">
            <span className="font-display font-bold">साथी</span>
            <span className="text-xs text-muted">{side === "applicant" ? "आवेदन में मदद" : "अंडरराइटर की मदद"}</span>
            <button className="ml-auto rounded-full p-1.5 hover:bg-surface" onClick={() => { setVoiceOn(!voiceOn); window.speechSynthesis?.cancel(); }} aria-label={voiceOn ? "आवाज़ बंद" : "आवाज़ चालू"}>
              {voiceOn ? <Volume2 className="size-4" /> : <VolumeX className="size-4" />}
            </button>
            <button className="rounded-full p-1.5 hover:bg-surface" onClick={() => { setOpen(false); window.speechSynthesis?.cancel(); recog.current?.abort?.(); handsFree.current = false; }} aria-label="बंद करें">
              <X className="size-4" />
            </button>
          </header>
          <div className="relative flex justify-center bg-gradient-to-b from-sky/60 to-paper pt-2">
            <Avatar mood={mood} gesture={gesture} beat={beat} size={170} />
            <span className={cn("absolute bottom-2 left-1/2 -translate-x-1/2 rounded-full px-3 py-0.5 text-xs font-semibold",
              mood === "listening" ? "bg-red text-white" : mood === "speaking" ? "bg-leaf text-white" : mood === "thinking" ? "bg-mustard text-ink" : "bg-surface text-muted")}>
              {mood === "listening" ? "सुन रही हूँ…" : mood === "speaking" ? "बोल रही हूँ…" : mood === "thinking" ? "कर रही हूँ…" : "आपकी बारी"}
            </span>
          </div>
          <ol className="flex-1 space-y-2 overflow-y-auto px-4 py-3 text-[15px]" aria-live="polite">
            {lines.map((l, i) => (
              <li key={i} className={cn("max-w-[88%] rounded-2xl px-3 py-2", l.who === "saathi" ? "rounded-bl-md bg-surface" : "ml-auto rounded-br-md bg-leaf text-white")}>{l.text}</li>
            ))}
          </ol>
          <form
            className="flex items-center gap-2 border-t border-line p-3"
            onSubmit={(e) => { e.preventDefault(); if (input.trim()) { handle(input.trim()); setInput(""); } }}
          >
            {canListen && (
              <button
                type="button"
                onClick={() => { handsFree.current = true; listening ? recog.current?.stop() : listen(); }}
                className={cn("relative grid size-11 shrink-0 place-items-center rounded-full", listening ? "bg-red text-white" : "bg-leaf text-white")}
                aria-label={listening ? "रुकिए" : "बोलिए"}
              >
                {listening && <span className="saathi-ring absolute inset-0 rounded-full bg-red" />}
                {listening ? <MicOff className="relative size-5" /> : <Mic className="relative size-5" />}
              </button>
            )}
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={canListen ? "बोलिए, या यहाँ लिखिए" : "यहाँ लिखिए"}
              className="h-11 min-w-0 flex-1 rounded-full border border-line px-4 text-[15px] focus:border-leaf focus:outline-none"
              aria-label="Saathi को लिखिए"
            />
            <button type="submit" className="grid size-11 shrink-0 place-items-center rounded-full border border-line" aria-label="भेजें"><Send className="size-4" /></button>
          </form>
          {!canListen && <p className="px-4 pb-3 text-xs text-muted">इस ब्राउज़र में आवाज़ पहचान नहीं है; Chrome में माइक काम करेगा। आप लिखकर बात कर सकते हैं।</p>}
        </section>
      )}
    </>
  );
}
