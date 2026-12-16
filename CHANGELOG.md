# Changelog

## 0.21.0 — 2026-12-16

### Added

- Branded Doku IDE identity and first packaged Windows release metadata.
- Local project indexing with `.gitignore` awareness, Python symbols, imports, and symbol search.
- Real Python test discovery and pytest execution service with captured output, result counts, timeout and cancellation support.
- Native PySide6 editor improvements: multi-language highlighting, QCompleter completion, bracket matching, automatic brackets/quotes, search, replace, encoding fallback and line-ending preservation.
- Windows packaging pipeline with PyInstaller, generated ICO artwork, Inno Setup metadata, shortcuts, upgrade-safe AppData storage and SHA-256 output.
- GitHub Actions Windows installer workflow with optional manually authorized release publishing.
- Right-panel Hugging Face model center with GGUF search, file inspection, download progress and cancellation.
- Right-panel media preview for common image and video formats.
- Real PowerShell terminal execution with background workers and dangerous-command confirmation.
- Safe AI file tools with project-root validation, atomic writes, backups, approval review and undo.
- English and Turkish localization coverage for the main workspace, AI controls, model center and installer screens.

### Improved

- User settings and plugins use `%APPDATA%\\Doku IDE` in packaged builds.
- Hugging Face model center opens inside the right workspace panel.
- Model controls adapt to narrow AI panels.
- Model selector controls use a two-row responsive layout in the AI panel.
- Application startup and packaged resources no longer depend on the current working directory.
- Legacy settings and plugins migrate without deleting the original files.

### Known limitations

- Full LSP, debugger UI, visual Git panel, marketplace, project creator and multi-agent orchestration are not part of this release.
- A Windows installer build requires PyInstaller, Pillow, and Inno Setup on the build machine.
- The packaged application requires the complete PyInstaller `_internal` directory; copying only the EXE is unsupported.
