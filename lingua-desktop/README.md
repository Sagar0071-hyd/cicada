# Lingua AI Desktop — native validation build

Three independent Qt desktop tabs: document translation, live speech translation and dictation. The document and live-translation modules use Cicada's Linux Python AI client in-process on Windows/macOS; the speech modules invoke the compiled local whisper.cpp CLI. No browser hosting is required. API keys stay in process memory. Cloud translations use the configured provider; local compatible endpoint supported. Live translation processes 8-second segments, not simultaneous meeting interpreting. The system-wide Cicada meeting features are opened in the separately installed native Cicada app.

## Setup
- Install Tesseract OCR and language packs (macOS: brew install tesseract tesseract-lang; Windows: install a trusted Tesseract build and configure the executable path). In Settings, check OCR dependency; source OCR language codes are editable (eng+hin etc.). Every PDF page and supported Office raster image is OCR-scanned; flagged failures and numeric discrepancies require review.
- Download a multilingual ggml-base model in Settings or select an existing GGML model. Configure a translation provider and API key (or local compatible endpoint).
- Grant microphone access. Enable global hotkey only when desired; grant macOS Accessibility / Input Monitoring permission. Auto-paste is optional and only occurs when user starts dictation with the shortcut. Review text before sending it to anyone.
- Legacy .doc/.xls require conversion. PDF exact layout, embedded vector objects, complex Office structures and handwritten content are not guaranteed. OCR and ASR are not guaranteed error-free.

## Build
The workflow on branch lingua-ai-desktop builds native Windows x64 and macOS ARM/Intel packages; artifacts on Actions. Unsigned Windows zip / ad-hoc signed Mac DMG are validation packages, not notarized production installers. Physical microphone, OS paste, actual OCR and provider translation require user acceptance testing. Existing Cicada main and whisper.cpp default branch unchanged.

## Release validation
The second build fixes platform-independent Python imports, checks the OCR engine and language packs before extraction, detects common Tesseract installation paths, and tests real image/PDF OCR, a known speech recording with native Whisper.cpp and packaged UI startup. These tests do not substitute for physical microphone, accessibility, live provider or signing tests. Tesseract and language data remain separately installed. Windows ZIP is portable, not an MSI installer. Mac DMGs are ad-hoc signed, not Developer ID notarized. Check applicable dependencies' licenses (including PyMuPDF) before commercial distribution.
