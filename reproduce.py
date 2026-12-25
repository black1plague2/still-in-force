"""Every number we publish, from one command: python reproduce.py

It uses the replies of Patram that are saved in runs/. It needs no GPU, no PDFs and no key, and takes a few minutes.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
PARTS = (("The six ways of answering, the links, and one order taken away", ["eval/run.py", "report"]),
         ("Counts behind the text", ["eval/more.py"]), ("What can be checked with no model", ["eval/evidence.py"]))

if __name__ == "__main__":
    failed = []
    for title, command in PARTS:
        print(f"\n===== {title} =====\n", flush=True)
        if subprocess.run([sys.executable, "-X", "utf8", *command], cwd=ROOT).returncode:
            failed.append(command[0])
    print("\nDone. Everything ran." if not failed else f"\nThese parts did not finish: {', '.join(failed)}")
    sys.exit(bool(failed))
