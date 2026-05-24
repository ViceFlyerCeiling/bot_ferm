import sys
import subprocess
import os

def main():
    # Guarantee console stdout is UTF-8 on Windows
    if sys.platform.startswith('win'):
        try:
            sys.stdout.reconfigure(encoding='utf-8')
            sys.stderr.reconfigure(encoding='utf-8')
        except AttributeError:
            pass

    base_dir = os.path.dirname(os.path.abspath(__file__))
    python_exe = sys.executable
    bot_script = os.path.join(base_dir, "main.py")
    
    print("🚀 Starting Telegram Bot, RSS Parser & FastAPI Web Server...")
    
    try:
        # Run main.py as a subprocess
        subprocess.run([python_exe, bot_script], cwd=base_dir)
    except KeyboardInterrupt:
        print("\n👋 Process terminated by user.")
        sys.exit(0)

if __name__ == "__main__":
    main()
