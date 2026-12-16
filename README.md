# Doku IDE

**A modern, AI-powered desktop development environment built with Python and PySide6.**

Doku IDE is a desktop IDE designed to make software development more productive by combining a clean coding environment with locally running AI assistants.

The project focuses on local AI integration, intelligent coding assistance, file operations, and a modern user experience.

## ✨ Features

- **Modern Interface** — A clean, customizable desktop interface.
- **Local AI Integration** — Run AI models locally through llama.cpp and compatible local inference servers.
- **AI Coding Assistant** — Get coding help, explanations, and project-aware assistance.
- **Project Explorer** — Browse and manage project files and folders.
- **Code Editor** — Work with source files inside an integrated editor.
- **AI File Operations** — Create, read, edit, move, and manage project files through AI tools.
- **Change Review** — Review proposed AI modifications before applying them.
- **Backup & Undo** — Protect project files during AI-assisted modifications.
- **Model Management** — Select and manage locally available GGUF models.
- **System Monitoring** — Monitor CPU, RAM, GPU, and VRAM usage.
- **Customizable Themes** — Personalize the interface.
- **Multilingual Interface** — Support for English and Turkish.

## 🖥️ Technology Stack

| Technology | Purpose                    |
| ---------- | -------------------------- |
| Python     | Core application           |
| PySide6    | Desktop GUI                |
| llama.cpp  | Local AI inference         |
| GGUF       | Local model format         |
| Requests   | HTTP communication         |
| psutil     | System resource monitoring |

## 📋 Requirements

- Windows 10/11
- Python 3.10 or newer
- 8 GB RAM minimum (16 GB recommended)
- A compatible local AI model
- llama.cpp or another supported local inference server

GPU acceleration is optional. Performance depends on the selected model and available hardware.

## 🚀 Installation

### 1. Clone the repository

```bash
git clone https://github.com/cideberkay-ctrl/Doku-IDE.git
cd Doku-IDE
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

### 3. Activate the environment

**Windows PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Run Doku IDE

```bash
python run.py
```

## 🤖 Local AI Setup

Doku IDE is designed around local AI inference.

1. Install [llama.cpp](https://github.com/ggml-org/llama.cpp).
2. Download a compatible GGUF model.
3. Start a local inference server.
4. Configure the server connection in Doku IDE.
5. Select your model and start coding.

The default local server address is:

```text
http://127.0.0.1:8080
```

Actual model performance depends on available RAM, VRAM, model size, and quantization.

## 🛡️ Safety & File Operations

Doku IDE is designed to keep AI-assisted project modifications reviewable.

- Project-scoped file access.
- Safe path validation.
- Backups before supported modifications.
- Reviewable file changes.
- User approval for sensitive operations.
- Protection against unintended project modifications.

## 🌍 Languages

- English
- Turkish

## 📸 Screenshots

## 🗺️ Roadmap

- [ ] Improve AI tool execution reliability.
- [ ] Expand local model compatibility.
- [ ] Improve multi-file editing workflows.
- [ ] Add more editor features.
- [ ] Improve model download and management.
- [ ] Expand localization.
- [ ] Improve packaging and distribution.

## 🤝 Contributing

Contributions, bug reports, and feature suggestions are welcome.

Feel free to open an issue or submit a pull request.

## 📄 License

The project currently has no declared open-source license. A license will be added separately.

---

**Doku IDE** — Your code. Your models. Your environment.
