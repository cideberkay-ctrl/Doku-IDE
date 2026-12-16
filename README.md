<p align="center">
<<<<<<< HEAD
  <img src="icons/app/logo.png" width="140" alt="Doku IDE Logo">
</p>

<h1 align="center">Doku IDE</h1>

<p align="center">
  A local AI-powered development environment for Windows
</p>

<p align="center"><strong>Version 0.21.0 · PySide6 · Windows 10/11</strong></p>



# Doku IDE

Version **0.21.0** is the first packaged Doku IDE release.

**A modern, open-source Python IDE powered by local artificial intelligence.**

Doku IDE is a desktop development environment built entirely with Python and PySide6. It integrates local AI models into the coding workflow, enabling AI-assisted code generation, editing, analysis, and project management.
=======
  <img src="icons/app/logo.png" width="140" alt="DokuIDE Logo">
</p>

<h1 align="center">DokuIDE</h1>

<p align="center">
  A Local AI-Powered Python IDE
</p>



# DokuIDE

**A modern, open-source Python IDE powered by local artificial intelligence.**

DokuIDE is a desktop development environment built entirely with Python and PySide6. It integrates local AI models into the coding workflow, enabling AI-assisted code generation, editing, analysis, and project management.
>>>>>>> 6700c03e87cca0df48d753a5c94cdc5fec772a74

**Run AI locally. Code privately. Stay in control.**

---

![Main Window](screenshots/main-window.png) 


## ✨ Features

### 🖥️ Modern Development Environment
- Modern four-panel desktop interface.
- Dark and light themes.
- Turkish and English language support.
- Tab-based code editor.
- Python syntax highlighting.
- Line numbers and automatic indentation.
- File and folder management.
- Integrated project explorer.
<<<<<<< HEAD
- Activity bar for Explorer, Search, Source Control, Extensions, AI, Models, Terminal, Media, Run, Save and Settings.
- Welcome screen with recent projects and quick actions.
- Resizable workspace panels.
=======
>>>>>>> 6700c03e87cca0df48d753a5c94cdc5fec772a74

### 🤖 Local AI Integration
- Ollama support.
- llama.cpp support.
- OpenAI-compatible API support.
- GGUF model support.
- Hugging Face model discovery and downloads.
- Natural language coding instructions.
- Project-based AI chat history.
- Model and token status indicators.
<<<<<<< HEAD
- llama.cpp server discovery, start, stop and status reporting.
- Local GGUF scanning and Hugging Face GGUF downloads.
- Configurable context length, temperature, output tokens and GPU layers.
=======
>>>>>>> 6700c03e87cca0df48d753a5c94cdc5fec772a74

### 🛠️ AI Coding Assistant
- Analyze project files.
- Create new files and folders.
- Edit existing source code.
- Generate structured change plans.
- Preview proposed modifications.
- Require user approval before applying changes.
- Undo the latest modifications.
<<<<<<< HEAD
- Native OpenAI-compatible tool calls with streaming and cancellation.
- Read-only project tools for listing, reading, searching and project information.
- CustomThinker planning context.
- Project-specific chat and task history.
=======
>>>>>>> 6700c03e87cca0df48d753a5c94cdc5fec772a74

### 🔒 Security and Backup
- Safe project path validation.
- Restricted access outside the project directory.
- User approval for AI-generated file modifications.
- Automatic file backups.
- Backup storage in `.localforge/backups/`.
- One-click undo functionality.
- Protection against potentially dangerous terminal commands.
<<<<<<< HEAD
- Project-root and symlink escape protection.
- Atomic writes with read-back verification.
- Backups before destructive changes and undo support.
=======
>>>>>>> 6700c03e87cca0df48d753a5c94cdc5fec772a74

### ⚡ Integrated Terminal
- Built-in terminal and output panel.
- Run the active Python file using `F5`.
- View execution output and errors.
- Track command and execution history.
<<<<<<< HEAD
- Real PowerShell execution on Windows.
- Background execution, timeout handling and cancellation.

### Native PySide6 Editor

- QPlainTextEdit editor with line numbers and current-line highlighting.
- Syntax highlighting for Python, JavaScript, TypeScript, HTML, CSS, JSON, XML, Markdown, C, C++, Java, C#, Rust, Go, SQL, YAML, TOML, Bash and PowerShell.
- QCompleter word and keyword completion.
- Automatic brackets, quotes, indentation and bracket matching.
- Find, regex search, case-sensitive search and replace-all support.
- UTF-8/CP1252 fallback reading and CRLF/LF preservation.
- Multiple tabs and unsaved-change indicators.

### Local Project Intelligence and Tests

- Gitignore-aware local file discovery.
- Python function/class extraction and import analysis.
- Symbol search without sending project content externally.
- Python test discovery and real pytest subprocess execution.
- Captured output, return codes, timeout and cancellation handling.

### Windows Packaging

- PyInstaller one-folder build and Inno Setup x64 installer.
- Desktop and Start Menu shortcuts.
- Turkish and English installer screens.
- Settings and plugins under `%APPDATA%\\Doku IDE`.
- Projects, history and downloaded models preserved during upgrades.
- SHA-256 checksum and GitHub Actions build workflow.
=======
>>>>>>> 6700c03e87cca0df48d753a5c94cdc5fec772a74

---

## 📸 Screenshots

<!-- Add application screenshots here -->

Screenshots will be added in a future update.

<<<<<<< HEAD
## First Windows release

Download `Doku-IDE-Setup-x64.exe`, run the graphical installer, choose Desktop or Start Menu shortcuts, and launch Doku IDE. Installed users do not need Python, pip, Git or a terminal. Local AI remains usable only after configuring a compatible model server and model; the installer does not bundle or download large GGUF models.

=======
>>>>>>> 6700c03e87cca0df48d753a5c94cdc5fec772a74
---

## 💻 Requirements

- Python 3.10 or newer.
- PySide6.
- Windows or Linux desktop environment.
- A compatible local AI server for local AI features.
- Sufficient RAM or VRAM depending on the selected model.

<<<<<<< HEAD
## Data and privacy

Packaged settings and installed plugins are stored locally under `%APPDATA%\\Doku IDE`. Project history and backups remain inside each project's `.localforge` directory. The installer preserves projects, settings, extensions and downloaded models during upgrades and uninstall.

## Known limitations in 0.21.0

- Full LSP support, debugger UI, visual Git manager, marketplace and multi-agent orchestration are planned for later releases.
- Hardware metrics are shown only when the operating system and available libraries provide them.
- A local model server or compatible endpoint is required for AI generation.

=======
>>>>>>> 6700c03e87cca0df48d753a5c94cdc5fec772a74
Model performance depends on the hardware, model architecture, and server configuration.

---

## 🚀 Installation

### 1. Clone the Repository

```bash
git clone https://github.com/cideberkay-ctrl/LocalForge.git
cd LocalForge
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

**Windows:**

```powershell
.venv\Scripts\activate
```

**Linux:**

```bash
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Start Your Local AI Server

For example, using Ollama:

```bash
ollama serve
```

Download a coding model:

```bash
ollama pull qwen2.5-coder:7b
```

### 5. Launch DokuIDE

```bash
python run.py
```

---

## 🧠 Supported AI Backends

| Backend | Integration |
|---|---|
| Ollama | Local model server |
| llama.cpp | GGUF model inference |
| OpenAI-Compatible APIs | API integration |
| Hugging Face | Model discovery and downloads |

Available features depend on the selected backend and configuration.

---

<<<<<<< HEAD
## 📁 Project Structure

```text
LocalForge/
│
├
├── icons/
├── localforge/
│   ├── ai/
│   ├── core/
│   └── ui/
│
├
├
├── requirements.txt
├── run.py
├── README.md
└── .gitignore
```

=======
>>>>>>> 6700c03e87cca0df48d753a5c94cdc5fec772a74
---

## 🔐 Security

DokuIDE is designed to keep users in control of AI-generated project modifications.

Proposed changes can be reviewed before approval, and backups are created to help recover previous file versions.

Users should still review terminal commands and external AI server configurations carefully.

