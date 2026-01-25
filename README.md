# studycoach-v0
AI-powered learning diagnosis system that remembers why you fail and helps you improve.
_____________________________________________________________

🧪 How to Use (Judge / Demo Mode)

This project is demo-ready. No setup required.

Step 1 — Open the app
👉 https://studycoach-v0-p294.vercel.app

Step 2 — Login
Click “Use Demo Mode”
(Email magic-link auth is intentionally disabled for demos to avoid OTP friction)

Step 3 — Diagnose a mistake
On the Diagnose tab:
    1.Paste a question (math / logic / CS / etc.)
    2.Paste a wrong attempt (important)
    3.(Optional) Paste the correct answer
    4.Click Diagnose

You’ll see:
    Detected mistake pattern
    Root cause explanation
    Minimal fix
    Optional micro-drill

Step 4 — View patterns
Go to Patterns:
    See recurring mistake types
    Frequency and last occurrence
    This is the core innovation

Step 5 — Practice targeted drills
Go to Drill:
    Practice only what you repeatedly get wrong
    Not random questions

Tip: Try giving plausible wrong answers to see stronger pattern detection.
_____________________________________________________________

🧠 Study Coach v0

Founder-grade diagnosis for learning mistakes

Most learning tools give answers.
Study Coach finds why you’re wrong, tracks how you repeat mistakes, and kills patterns with micro-drills.

🚀 What is Study Coach?

Study Coach is a multi-agent AI learning system that diagnoses recurring conceptual mistakes, not just incorrect answers.

Instead of flooding students with explanations, it:
    Identifies mistake patterns
    Explains the root cause
    Applies a minimal fix
    Generates targeted micro-drills
    Tracks mistakes over time as memory

This turns learning from content consumption into pattern elimination.

🧩 Core Idea (Why this matters)

Most students fail not because they don’t study —
but because they repeat the same invisible mistakes under pressure.

Study Coach answers:
    Why do I keep getting this wrong?
    What exact rule am I violating?
    How do I fix it permanently?

This is learning as debugging.

✨ Key Features
🔍 Diagnosis (Not just evaluation)
Takes:

Question
Student’s attempt
(Optional) correct answer

Detects mistake type (e.g. algebra trap, probability conditioning error, invariant blindness)

🧠 Pattern Detection
Tracks recurring mistakes across attempts
Shows:
    Frequency
    Last seen
    Pattern summary

Makes errors visible for the first time

🛠 Minimal Fix (Fast + memorable)
    Gives the smallest correction needed
    No long lectures
    Designed for exam conditions

⚡ Micro-Drill Generator
    Auto-generates 2 focused questions
    Directly attacks the detected pattern
    Stops repetition early

🧾 Memory Timeline
    Stores last attempts
    Feels like a real product, not a toy demo

🇮🇳 India-first Design

    JEE / exam context templates
    Lite mode for low-token, low-cost environments
    Built for high-pressure, time-limited learning

🧠 Multi-Agent Architecture (Core Innovation)

Study Coach is not a single prompt.

It uses a strict-JSON multi-agent orchestration pipeline:
    1.Context Retriever
        Pulls recent mistake memory
    2.Router Agent
        Decides diagnosis path
    3.Diagnosis Agent
        Outputs mistake type + root cause
    4.Tutor Agent
        Produces minimal fix
    5.Drill Agent
        Generates pattern-specific micro-drill
    6.Memory Agent
        Updates pattern counters

Each agent:
    Has a single responsibility
    Returns structured JSON
    Never breaks downstream steps

This is what makes it reliable, demo-safe, and extensible.

🖥️ Product Walkthrough (Text Demo)
1️⃣ Diagnose

User pastes:
    Question
    Their answer

System responds with:
    Pattern detected banner
    Root cause explanation
    Minimal fix
    Optional micro-drill

2️⃣ Patterns

User sees:
    Recurring mistakes
    Frequency
    Last occurrence

3️⃣ Drill

User practices only what they’re bad at
Not random questions.

🧱 Tech Stack
Frontend
Next.js (App Router)
TypeScript
Tailwind CSS
Dark, demo-ready UI

Backend :
FastAPI (Python)
Modular service architecture
Deterministic fallbacks (no hallucination risk)

AI:
Claude / LLM via orchestrated agents
Strict JSON schemas
Lite mode for token efficiency

Deployment:
Frontend: Vercel
Backend: Render

🔗 Live URLs
Frontend:
👉 https://studycoach-v0-p294.vercel.app
Backend API:
👉 https://studycoach-api.onrender.com

🧪 Example Mistake Patterns Detected
    Algebra sign inversion
    Probability conditioning error
    Domain ignorance
    Invariant blindness
    Correlation ≠ causation
    Symmetry overuse
    Proof hand-waving

🎯 Why This Is Different
  Typical Study Apps	|       Study Coach
Give answers	        |   Diagnose thinking
Generic practice	    |   Pattern-targeted drills
Forget history	        |   Persistent mistake memory
Content-heavy	        |   Minimal, exam-ready
One-shot feedback	    |   Long-term learning loop

🛣️ Roadmap (Post-v0)
    Long-term memory graphh
    Cross-subject pattern synthesis
    Multilingual (Hinglish mode)
    Personalized drill scheduling
    Second-Brain style learning companion

👤 Author
Built by Nyra Keil
Solo founder, builder, and systems thinker.

This project is part of a longer-term vision to build AI systems that reason about humans, not just answer them.

🏁 Final Note
Study Coach v0 is intentionally small, sharp, and honest.
It doesn’t try to teach everything.
It tries to fix what’s broken.
And that’s the point.