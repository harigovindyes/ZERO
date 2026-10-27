from fpdf import FPDF
from pathlib import Path

class PDF(FPDF):
    def header(self):
        # Arial bold 15
        self.set_font('helvetica', 'B', 15)
        # Move to the right
        self.cell(80)
        # Title
        self.cell(30, 10, 'ZERO Assistant - Full Capabilities Guide', 0, 0, 'C')
        # Line break
        self.ln(20)

    def footer(self):
        # Position at 1.5 cm from bottom
        self.set_y(-15)
        # Arial italic 8
        self.set_font('helvetica', 'I', 8)
        # Page number
        self.cell(0, 10, 'Page ' + str(self.page_no()) + '/{nb}', 0, 0, 'C')

    def chapter_title(self, title):
        # Arial 12
        self.set_font('helvetica', 'B', 12)
        # Background color
        self.set_fill_color(200, 220, 255)
        # Title
        self.cell(0, 8, title, 0, 1, 'L', 1)
        self.ln(4)

    def chapter_body(self, body):
        # Times 12
        self.set_font('helvetica', '', 11)
        # Output justified text
        self.multi_cell(0, 6, body)
        # Line break
        self.ln(2)

def generate_pdf(filepath):
    pdf = PDF()
    pdf.alias_nb_pages()
    pdf.add_page()
    
    sections = [
        ("1. Intelligent Search & Discovery",
         "- Find Files/Folders/Apps: Search across your PC intelligently with ranked results (e.g., 'find my notes', 'find app chrome').\n"
         "- Duplicate Detection: Find duplicate files by name and size to free up space (e.g., 'find my duplicate photos').\n"
         "- Largest Files Analysis: Scan and report the largest files hogging storage space (e.g., 'show me the largest files in Downloads').\n"
         "- File Info: Get detailed metadata and paths for any file or application (e.g., 'info on report.pdf')."),
        
        ("2. File & Folder Management",
         "- Open Anything: Instantly launch files, folders, and Windows applications (e.g., 'open Documents', 'open notes.txt').\n"
         "- Create Items: Rapidly create new files or folders on your Desktop (e.g., 'create a folder called Projects').\n"
         "- Rename/Move/Copy: Manage your file system with natural commands (e.g., 'move report.pdf to Documents', 'rename notes.txt to final.txt').\n"
         "- Delete Files: Move files to the recycle bin safely (e.g., 'delete old_notes.txt').\n"
         "- Archive (Zip/Unzip): Easily compress and extract files and folders (e.g., 'zip my folder', 'unzip backup.zip')."),
        
        ("3. System & Hardware Insights",
         "- Complete System Info: View detailed specs for CPU, RAM, Disk space, GPU, Battery, and Windows Version.\n"
         "- Granular Hardware Checks: Ask specifically about parts of your PC (e.g., 'what is my battery level?', 'how much RAM is used?', 'what is my CPU usage?').\n"
         "- Network Diagnostics: Check internet connectivity, active adapters, Wi-Fi SSID, and IP addresses (e.g., 'network info', 'am I connected?')."),
        
        ("4. System Control & Power Management",
         "- Power States: Shut down, restart, lock, sleep, or hibernate your PC with a simple command (e.g., 'put my computer to sleep', 'restart').\n"
         "- Volume Control: Mute, unmute, or set specific volume levels (e.g., 'set volume to 50%', 'mute my audio').\n"
         "- Instant Screenshots: Take full-screen captures and save them directly to your Desktop (e.g., 'take a screenshot').\n"
         "- Clipboard Management: Read current clipboard contents, clear it, or copy new text directly (e.g., 'clear clipboard')."),
        
        ("5. Process Management",
         "- List Running Apps: See all active processes and applications with their memory footprint (e.g., 'what is running?').\n"
         "- Resource Hogs: Identify which apps are consuming the most CPU or Memory (e.g., 'what is using the most CPU?').\n"
         "- Kill Processes: Forcibly close unresponsive or unwanted applications (e.g., 'close chrome')."),
        
        ("6. Advanced AI Features (The Brain)",
         "- Natural Language Parsing: Understands over 100+ variations of commands without requiring rigid syntax.\n"
         "- Multi-Step Safety Layer: Categorizes actions by risk. Any destructive action (like deleting or shutting down) requires explicit user confirmation.\n"
         "- AI Fallback Engine: Ready to connect to Large Language Models (LLMs) to interpret entirely ambiguous commands and autonomously plan actions.\n"
         "- Contextual Memory: Tracks conversation history, user preferences, and session context to keep interactions natural and aware."),
         
        ("7. UI & Accessibility",
         "- Global Hotkey: Press Ctrl + Space anywhere in Windows to instantly summon ZERO.\n"
         "- Backward Compatibility: Supports all legacy ZERO v0.4 rigid commands (e.g., 'find folder 99') alongside new natural language intents.\n"
         "- Unified Terminal Interface: Clean, fast, native console interface with smart display formatting.")
    ]
    
    # Overview
    pdf.set_font('helvetica', '', 11)
    overview = "ZERO is a fully autonomous, natural-language-driven AI desktop assistant for Windows. It has evolved from a simple terminal utility into a robust tool orchestrator capable of managing your file system, diagnosing hardware, controlling system state, and executing complex workflows."
    pdf.multi_cell(0, 6, overview)
    pdf.ln(5)

    for title, body in sections:
        pdf.chapter_title(title)
        pdf.chapter_body(body)
        
    pdf.output(filepath)

if __name__ == "__main__":
    out_path = str(Path.home() / "Desktop" / "ZERO_Capabilities.pdf")
    generate_pdf(out_path)
    print(f"PDF generated successfully at {out_path}")
