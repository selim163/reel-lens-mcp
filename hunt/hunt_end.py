"""pytest plugin: says when Python began to end and which threads were left. A crash after this line came at the end."""
import atexit
import os
import threading

def left():
    text = f"\nEND BEGINS, threads: {[(t.name, t.daemon) for t in threading.enumerate()]}\n"
    os.write(2, text.encode("ascii", "replace"))

atexit.register(left)  # before every other module's, so it runs after theirs
