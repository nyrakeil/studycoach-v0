/** @type {import('tailwindcss').Config} */
// StudyCoach design tokens. Colour carries meaning:
//   coach (violet)    what the coach does: primary actions, interventions
//   evidence (cyan)   what comes from the student's own material: retrieval, citations
//   flag (amber)      a misconception and its recurrence
//   ok (green)        established, positive outcomes (correct answer, established mastery)
//   ink-3 / line      provisional or insufficient evidence stays neutral
module.exports = {
  darkMode: ["class"],
  content: [
    "./app/**/*.{js,ts,jsx,tsx}",
    "./components/**/*.{js,ts,jsx,tsx}",
    "./lib/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#08080B",
        surface: { 1: "#0E0E13", 2: "#14141B", 3: "#1B1B24" },
        line: { DEFAULT: "rgba(255,255,255,0.07)", strong: "rgba(255,255,255,0.13)" },
        ink: { DEFAULT: "#EDEDF2", 2: "#A3A3B2", 3: "#71717F" },
        coach: { DEFAULT: "#8B5CF6", hi: "#A78BFA", soft: "rgba(139,92,246,0.13)", line: "rgba(139,92,246,0.35)" },
        evidence: { DEFAULT: "#5CC8D7", soft: "rgba(92,200,215,0.10)", line: "rgba(92,200,215,0.30)" },
        flag: { DEFAULT: "#E0A84A", soft: "rgba(224,168,74,0.10)", line: "rgba(224,168,74,0.30)" },
        ok: { DEFAULT: "#45B88F", soft: "rgba(69,184,143,0.10)", line: "rgba(69,184,143,0.30)" },
        danger: { DEFAULT: "#E5606C", soft: "rgba(229,96,108,0.10)", line: "rgba(229,96,108,0.32)" },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      fontSize: {
        "2xs": ["11px", { lineHeight: "16px", letterSpacing: "0.04em" }],
        xs: ["12px", "16px"],
        sm: ["13px", "20px"],
        base: ["14px", "22px"],
        md: ["15px", "24px"],
        lg: ["16px", "24px"],
        xl: ["20px", "28px"],
        "2xl": ["28px", "34px"],
      },
      borderRadius: { sm: "6px", DEFAULT: "8px", md: "8px", lg: "12px" },
      boxShadow: {
        raised: "0 1px 0 rgba(255,255,255,0.03) inset, 0 8px 24px rgba(0,0,0,0.35)",
        focus: "0 0 0 3px rgba(139,92,246,0.28)",
      },
      transitionDuration: { DEFAULT: "150ms" },
      keyframes: {
        "fade-in": { from: { opacity: "0", transform: "translateY(4px)" }, to: { opacity: "1", transform: "none" } },
        shimmer: { "0%": { backgroundPosition: "-200% 0" }, "100%": { backgroundPosition: "200% 0" } },
      },
      animation: { "fade-in": "fade-in 180ms ease-out both", shimmer: "shimmer 1.6s linear infinite" },
    },
  },
  plugins: [],
};
