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

## 📸 Screenshots & Demo

<img width="1851" height="1052" alt="image" src="https://github.com/user-attachments/assets/b067e429-1910-413c-9cd6-172e7992cd9b" />

<img width="946" height="1048" alt="dskfsd" src="https://github.com/user-attachments/assets/2cf999a0-8403-4277-9f75-3133fb498cb9" />

<img width="1228" height="751" alt="kicad1" src="https://github.com/user-attachments/assets/caf6c129-5fd8-4a19-85b0-abe96ca6cb31" />

<img width="850" height="855" alt="proof" src="https://github.com/user-attachments/assets/3913a709-56d3-4eaf-8d66-6fb14d5118a5" />

<img width="758" height="470" alt="kicad5" src="https://github.com/user-attachments/assets/767eb2d7-9491-47aa-8b74-972c0a4ee88a" />

<img width="736" height="715" alt="kic" src="https://github.com/user-attachments/assets/df0d56c9-da45-49b1-b27f-c262ad35391f" />
