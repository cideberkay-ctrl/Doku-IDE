<p align="center">
  <img src="icons/app/logo.png" width="140" alt="LocalForge Logo">
</p>

<h1 align="center">LocalForge IDE</h1>

<p align="center">
  A Local AI-Powered Python IDE
</p>



# LocalForge IDE

**A modern, open-source Python IDE powered by local artificial intelligence.**

LocalForge IDE is a desktop development environment built entirely with Python and PySide6. It integrates local AI models into the coding workflow, enabling AI-assisted code generation, editing, analysis, and project management.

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

### 🤖 Local AI Integration
- Ollama support.
- llama.cpp support.
- OpenAI-compatible API support.
- GGUF model support.
- Hugging Face model discovery and downloads.
- Natural language coding instructions.
- Project-based AI chat history.
- Model and token status indicators.

### 🛠️ AI Coding Assistant
- Analyze project files.
- Create new files and folders.
- Edit existing source code.
- Generate structured change plans.
- Preview proposed modifications.
- Require user approval before applying changes.
- Undo the latest modifications.

### 🔒 Security and Backup
- Safe project path validation.
- Restricted access outside the project directory.
- User approval for AI-generated file modifications.
- Automatic file backups.
- Backup storage in `.localforge/backups/`.
- One-click undo functionality.
- Protection against potentially dangerous terminal commands.

### ⚡ Integrated Terminal
- Built-in terminal and output panel.
- Run the active Python file using `F5`.
- View execution output and errors.
- Track command and execution history.

---

## 📸 Screenshots

<!-- Add application screenshots here -->

Screenshots will be added in a future update.

---

## 💻 Requirements

- Python 3.10 or newer.
- PySide6.
- Windows or Linux desktop environment.
- A compatible local AI server for local AI features.
- Sufficient RAM or VRAM depending on the selected model.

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

### 5. Launch LocalForge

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

## 📁 Project Structure

```text
LocalForge/
│
├── config/
├── icons/
├── localforge/
│   ├── ai/
│   ├── core/
│   └── ui/
│
├── plugins/
├── tests/
├── requirements.txt
├── run.py
├── README.md
└── .gitignore
```

---

## 🔐 Security

LocalForge is designed to keep users in control of AI-generated project modifications.

Proposed changes can be reviewed before approval, and backups are created to help recover previous file versions.

Users should still review terminal commands and external AI server configurations carefully.

