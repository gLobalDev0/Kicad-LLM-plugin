# KiCad-LLM Automator Plugin (MVP)

An AI-powered integration plugin designed for KiCad to automate and optimize circuit design processes using Large Language Models (LLMs). This MVP focuses on bridging software intelligence with hardware development workflows.

## 🚀 Key Features
* **AI-Assisted Circuit Design:** Integrates LLM capabilities directly into the KiCad environment to streamline schematic and PCB design automation.
* **Automated Prompts:** Custom-engineered prompt structures to translate technical requirements into actionable circuit parameters.
* **OpenAI/Groq Integration:** Utilizes high-performance API architectures for fast, intelligent design feedback.

## 🛠️ Tech Stack
* **EDA Tool:** KiCad 8.0 (Python Scripting & Plugin API)
* **Core Language:** Python
* **AI Integration:** LLMs (Groq / OpenAI API)

## ⚙️ Installation & Setup Guide
Follow these steps to add the plugin to your KiCad environment:

1. **Download the Repository:** Clone this repository or download it as a `.zip` file and extract the folder.
2. **Locate KiCad Plugins Directory:** Copy the plugin folder into your local KiCad scripting plugins directory:
   * **Windows:** `Documents\KiCad\8.0\scripting\plugins\`
   * **Linux:** `~/.local/share/kicad/8.0/scripting/plugins/`
   * **macOS:** `~/Documents/KiCad/8.0/scripting/plugins/`
3. **Refresh Plugins in KiCad:** Open KiCad, launch the **PCB Editor**, and navigate to the top menu:
   `Tools` -> `External Plugins` -> `Refresh Plugins`
4. **Launch:** Select **KiCad-LLM Automator** from the `External Plugins` menu (or click its icon on the top toolbar) and configure your OpenAI/Groq API key to start.

## 📌 Status
This project is currently developed as a **Minimum Viable Product (MVP)** to demonstrate the feasibility of AI-driven electronics design automation.

