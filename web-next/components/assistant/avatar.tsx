"use client";
import { useEffect, useRef, useState } from "react";

export type Mood = "idle" | "listening" | "thinking" | "speaking";
export type Gesture = "none" | "wave" | "point" | "namaste";

/* Mouth shapes for lip movement while speaking. */
const MOUTHS = {
  rest: "M88 128 Q100 135 112 128",
  small: "M89 127 Q100 133 111 127 Q100 137 89 127 Z",
  wide: "M87 126 Q100 131 113 126 Q100 143 87 126 Z",
  round: "M94 126 Q100 123 106 126 Q108 133 100 136 Q92 133 94 126 Z",
  smile: "M86 126 Q100 140 114 126 Q100 134 86 126 Z",
};
type MouthKey = keyof typeof MOUTHS;
const TALK: MouthKey[] = ["small", "wide", "round", "small", "rest", "wide", "small"];

/**
 * Saathi, the on-screen assistant: an original illustrated character. Her eyes
 * blink and follow the pointer, her brows lift while she listens, her lips move
 * while she speaks, and her hand waves, points or folds in namaste.
 */
export function Avatar({ mood, gesture, beat, size = 180 }: { mood: Mood; gesture: Gesture; beat: number; size?: number }) {
  const [blink, setBlink] = useState(false);
  const [gaze, setGaze] = useState({ x: 0, y: 0 });
  const [mouth, setMouth] = useState<MouthKey>("smile");
  const ref = useRef<SVGSVGElement>(null);
  const step = useRef(0);

  // Blink every few seconds, a little irregularly.
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const next = () => {
      timer = setTimeout(() => {
        setBlink(true);
        setTimeout(() => setBlink(false), 130);
        next();
      }, 2200 + Math.random() * 3200);
    };
    next();
    return () => clearTimeout(timer);
  }, []);

  // Eyes follow the pointer, within the eye.
  useEffect(() => {
    const move = (e: PointerEvent) => {
      if (mood === "listening" || mood === "thinking") return;
      const box = ref.current?.getBoundingClientRect();
      if (!box) return;
      const dx = e.clientX - (box.left + box.width / 2);
      const dy = e.clientY - (box.top + box.height * 0.38);
      const d = Math.max(1, Math.hypot(dx, dy));
      setGaze({ x: (dx / d) * Math.min(3.2, d / 60), y: (dy / d) * Math.min(2.4, d / 80) });
    };
    window.addEventListener("pointermove", move);
    return () => window.removeEventListener("pointermove", move);
  }, [mood]);

  useEffect(() => {
    if (mood === "thinking") setGaze({ x: 2.6, y: -2.2 });
    else if (mood === "listening") setGaze({ x: -1.5, y: -0.5 });
    else setGaze({ x: 0, y: 0 });
  }, [mood]);

  // Lips: a new shape on every word boundary (beat), and on a timer while speaking.
  useEffect(() => {
    if (mood !== "speaking") {
      setMouth(mood === "listening" ? "rest" : "smile");
      return;
    }
    const t = setInterval(() => {
      step.current = (step.current + 1) % TALK.length;
      setMouth(TALK[step.current]);
    }, 110);
    return () => clearInterval(t);
  }, [mood]);
  useEffect(() => {
    if (mood === "speaking") setMouth(TALK[Math.floor(Math.random() * TALK.length)]);
  }, [beat, mood]);

  const brow = mood === "listening" ? -3.5 : mood === "thinking" ? -2 : 0;
  const lid = blink ? 1 : mood === "thinking" ? 0.25 : 0;

  return (
    <svg ref={ref} viewBox="0 0 200 220" width={size} height={size * 1.1} role="img" aria-label="Saathi, the bank's assistant"
      className={mood === "speaking" ? "saathi-talk" : mood === "listening" ? "saathi-listen" : ""}>
      <defs>
        <clipPath id="saathi-eye-l"><ellipse cx="82" cy="98" rx="9" ry="6.2" /></clipPath>
        <clipPath id="saathi-eye-r"><ellipse cx="118" cy="98" rx="9" ry="6.2" /></clipPath>
        <radialGradient id="saathi-bg" cx="50%" cy="40%" r="65%">
          <stop offset="0" stopColor="#e3f1f8" />
          <stop offset="1" stopColor="#cfe6d2" />
        </radialGradient>
      </defs>
      <circle cx="100" cy="110" r="98" fill="url(#saathi-bg)" />

      {/* Shoulders: green kurta, mustard dupatta. */}
      <path d="M30 220 C34 172 62 156 100 156 C138 156 166 172 170 220 Z" fill="#1e6b3c" />
      <path d="M62 162 C88 186 118 200 152 220 L128 220 C106 204 82 190 56 170 Z" fill="#e9b308" />
      <path d="M86 156 L100 172 L114 156" fill="none" stroke="#14522c" strokeWidth="2" />

      {/* Arm and hand: down, waving, pointing or in namaste. */}
      <g className={`saathi-arm saathi-${gesture}`}>
        {gesture === "namaste" ? (
          <g>
            <path d="M86 214 C88 196 94 186 100 182 C106 186 112 196 114 214 Z" fill="#1e6b3c" />
            <path d="M100 150 C94 160 93 174 96 186 L104 186 C107 174 106 160 100 150 Z" fill="#b97a56" stroke="#8a5536" strokeWidth="1" />
          </g>
        ) : gesture === "point" ? (
          <g>
            <path d="M150 190 C162 176 172 166 184 158" stroke="#1e6b3c" strokeWidth="16" strokeLinecap="round" fill="none" />
            <circle cx="186" cy="156" r="7" fill="#b97a56" />
            <path d="M190 152 L200 144" stroke="#b97a56" strokeWidth="4" strokeLinecap="round" />
          </g>
        ) : gesture === "wave" ? (
          <g className="saathi-wave">
            <path d="M150 196 C160 180 164 162 162 146" stroke="#1e6b3c" strokeWidth="16" strokeLinecap="round" fill="none" />
            <g transform="translate(162 136)">
              <ellipse cx="0" cy="0" rx="9" ry="11" fill="#b97a56" />
              {[-6, -2, 2, 6].map((x) => <rect key={x} x={x - 1.6} y="-19" width="3.2" height="10" rx="1.6" fill="#b97a56" />)}
            </g>
          </g>
        ) : null}
      </g>

      {/* Neck, hair behind, face. */}
      <path d="M90 136 L90 158 Q100 166 110 158 L110 136 Z" fill="#a86a48" />
      <path d="M52 96 C50 50 82 34 104 36 C134 38 152 60 148 100 C150 128 146 146 140 156 C132 136 136 110 134 96 Z" fill="#2b1b14" />
      <path d="M52 96 C50 120 56 146 64 158 C68 136 64 112 66 96 Z" fill="#2b1b14" />
      <g className="saathi-head">
        <ellipse cx="100" cy="102" rx="40" ry="46" fill="#b97a56" />
        <ellipse cx="60" cy="104" rx="6" ry="9" fill="#a86a48" />
        <ellipse cx="140" cy="104" rx="6" ry="9" fill="#a86a48" />
        <circle cx="60" cy="116" r="3" fill="#e9b308" />
        <circle cx="140" cy="116" r="3" fill="#e9b308" />
        {/* Hair over the forehead, with a side parting. */}
        <path d="M60 92 C62 62 82 52 102 52 C124 52 140 66 140 92 C130 76 118 68 104 66 C92 72 76 80 60 92 Z" fill="#2b1b14" />
        <circle cx="100" cy="80" r="2.2" fill="#9b1c31" />

        {/* Brows. */}
        <g transform={`translate(0 ${brow})`} style={{ transition: "transform 180ms" }}>
          <path d="M71 87 Q82 82 92 86" stroke="#2b1b14" strokeWidth="2.6" strokeLinecap="round" fill="none" />
          <path d="M108 86 Q118 82 129 87" stroke="#2b1b14" strokeWidth="2.6" strokeLinecap="round" fill="none" />
        </g>

        {/* Eyes, with irises that follow and lids that blink. */}
        {(["l", "r"] as const).map((side) => {
          const cx = side === "l" ? 82 : 118;
          return (
            <g key={side} clipPath={`url(#saathi-eye-${side})`}>
              <ellipse cx={cx} cy="98" rx="9" ry="6.2" fill="#fbfaf6" />
              <g transform={`translate(${gaze.x} ${gaze.y})`} style={{ transition: "transform 120ms" }}>
                <circle cx={cx} cy="98" r="4.4" fill="#3b2416" />
                <circle cx={cx} cy="98" r="2" fill="#120a06" />
                <circle cx={cx + 1.4} cy="96.6" r="1" fill="#fff" />
              </g>
              <rect x={cx - 10} y="90" width="20" height="16" fill="#b97a56"
                style={{ transform: `scaleY(${lid})`, transformOrigin: `${cx}px 91px`, transition: "transform 70ms" }} />
            </g>
          );
        })}
        <path d="M73 98 Q82 91 91 98" stroke="#2b1b14" strokeWidth="1.6" fill="none" />
        <path d="M109 98 Q118 91 127 98" stroke="#2b1b14" strokeWidth="1.6" fill="none" />

        {/* Nose, cheeks, lips. */}
        <path d="M100 102 Q97 113 100 116 Q103 117 105 115" stroke="#8a5536" strokeWidth="1.6" fill="none" strokeLinecap="round" />
        <ellipse cx="76" cy="116" rx="7" ry="4" fill="#c9785e" opacity="0.35" />
        <ellipse cx="124" cy="116" rx="7" ry="4" fill="#c9785e" opacity="0.35" />
        <path d={MOUTHS[mouth]} fill={mouth === "rest" ? "none" : "#7a2630"} stroke="#7a2630" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        {(mouth === "wide" || mouth === "smile") && <path d="M92 128 Q100 131 108 128" stroke="#fff" strokeWidth="1.6" fill="none" />}
      </g>
    </svg>
  );
}
