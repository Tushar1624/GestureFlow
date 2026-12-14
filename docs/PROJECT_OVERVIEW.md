# Project idea & feature specification

Vision and requirements

GestureFlow is a Windows-first, open-source, multimodal desktop automation assistant inspired by JARVIS (MAKDI voice assistant). Deliver a standalone installer EXE through GitHub Releases, without requiring users to install Python. Prioritize low RAM/CPU, weak microphones, offline operation, security and reproducible builds.

Existing functionality to preserve

Gesture control — Finger pointer, pinch clicks, drag, scroll and smoothing.

Voice worker — Mouse and keyboard commands, dictation, wake/sleep and spoken feedback.

Gemini agent — Application launch, web search, system tools and assisted form filling with confirmation.

Desktop experience — Floating HUD, tutorial, emergency stop and existing Inno Setup configuration.

Approved additions

1. AI memory and contextual conversation — SQLite history, preferences, project context, relevant retrieval, editing and deletion.

2. Automation workflow builder — JSON workflows, variables, conditions, bounded loops, retries and voice/gesture/time triggers.

3. Record and replay automation — Explicit recording, UI Automation selectors, editable macros, playback and emergency stop; exclude sensitive input.

4. Intelligent file management — Search, organize, rename, duplicates, archives, conversion, summaries and preview before bulk changes.

5. Smart clipboard manager — Opt-in event-driven history, search, pin, restore, translate and summarize; retention and privacy filters.

6. AI coding assistant — Approved workspaces, code edits, diffs, restricted terminal, tests and backups.

7. Proactive system monitoring — CPU, RAM, battery, disk, network and crash alerts with cooldowns.

8. Local intelligence and offline mode — Local command registry, aliases and deterministic routing; cloud fallback for complex requests.

9. Real-time AI conversation — Streaming responses and TTS, multilingual speech, interruption, VAD and weak-microphone enhancement.

10. Presentation mode — Slide navigation, laser pointer, annotations, timer and voice controls using existing gestures.

11. Live screen translator — Selected-region capture, OCR, language detection, translation overlay, cache and read aloud.

12. Visual assistant — Screen, image and webcam questions; local OCR first, Gemini vision on demand.

13. Notification assistant — Supported Windows notifications, summaries, importance, privacy filters and Do Not Disturb.

14. Email assistant — OAuth, search, summaries, drafts, attachments and confirmed sending.

15. Command palette — Global shortcut, searchable tools, workflows, favorites and recent commands.

16. Scheduled automation — Persistent one-time, recurring and event-based tasks; optional Windows Task Scheduler.

17. Undo system — Action history, rollback for supported file/settings/code changes; disclose irreversible actions.

18. Community plugins — Manifest, SDK, permissions, version checks, on-demand loading and trusted execution or isolation.

Release acceptance

All approved features must be implemented and validated, existing functionality preserved, offline capabilities documented, permissions enforced and clean Windows installation tested. Hardware targets remain provisional until benchmarking.
