Review the affected surface in read-only mode. Small changes get a focused component pass. For a new flow, cover the whole task including empty, error, loading, focus and submit states. For a redesign, compare hierarchy, identity, all themes and responsive layouts across affected pages. Use a single shared set of rendered evidence. Do not start nested reviewers or edit an allowlist.

1. Trace the existing tokens and components to rendered elements. Cite actual contracts and contradictions. Apply the local improve-ui methodology through its findings step.
2. Apply ui-quality review mode to affected controls, loading and recovery, validation, touch areas, safe areas, double submission and motion. Test keyboard operation, focus order and visibility, names, contrast, zoom and reduced motion.
3. Review the filtered scanner report and judge each heuristic in context. Record a concrete EXCEPTIONS: reason with locations for confirmed false positives. Do not excuse real open hard findings. Apply the configured soft budget per page. For native, deleted or asset-only surfaces inspect the actual rendered result manually. If full coverage is needed run the bundled scanner on the selected scope as well.
4. Use local isolated builds of the base and candidate with deterministic test data. Capture screenshots before and after the same flow, with no sensitive content. For a web flow use node capture.cjs BEFORE_URL AFTER_URL IMAGES light with the supplied absolute paths from the project. Compare at 1440 and 390 CSS pixels, inspect the images and actual flow. For dark mode repeat in a separate subdirectory. Save before-desktop.png, after-desktop.png, before-mobile.png and after-mobile.png in IMAGES. For native use the appropriate simulator and save before-native.png and after-native.png. Only for a genuinely new screen without a previous representation may the first URL be new and before images omitted. Explain with BASELINE: NEW and give the reason. Never fabricate evidence or substitute a placeholder. Missing browser, missing baseline for an existing screen or incomplete coverage means FAIL.
5. Deduplicate findings by cause and location. Accessibility and broken behavior take priority. Return actionable severity, file or selector, fix and remaining gaps. Include one line per dimension, changing PASS to FAIL when needed, and a comparison describing expected and unexpected changes. Each of the five dimension lines must be exactly `LABEL: PASS` or `LABEL: FAIL` with nothing after it on that line; the checker rejects any trailing text. Put explanations in your findings or on the COMPARISON and EVIDENCE lines instead.

SYSTEM: PASS
INTERACTION: PASS
ACCESSIBILITY: PASS
SLOP: PASS
VISUAL: PASS
COMPARISON: <actual before/after differences and responsive results>
