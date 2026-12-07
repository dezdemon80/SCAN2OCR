"""Graphical interface (Tkinter) for Astra Linux."""

import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .pipeline import convert_pdf, ScanError


class App:
    def __init__(self, root):
        self.root = root
        root.title("Scanned documents → DOCX")
        self.files = []
        self.out_dir = os.path.expanduser("~")
        self.messages = queue.Queue()
        self.worker = None

        body = tk.Frame(root, padx=10, pady=10)
        body.pack(fill="both", expand=True)

        self.listbox = tk.Listbox(body, height=6, exportselection=False)
        self.listbox.pack(fill="x")

        row = tk.Frame(body)
        row.pack(fill="x", pady=4)
        tk.Button(row, text="Add PDF…", command=self.add_files).pack(side="left")
        tk.Button(row, text="Remove selected", command=self.remove_selected).pack(side="left", padx=6)
        tk.Button(row, text="Output folder…", command=self.choose_out).pack(side="left")
        self.out_label = tk.Label(row, text=self.out_dir, anchor="w")
        self.out_label.pack(side="left", padx=6)

        opts = tk.Frame(body)
        opts.pack(fill="x", pady=4)
        self.dpi = tk.StringVar(value="300")
        self.deskew = tk.BooleanVar(value=True)

        tk.Label(opts, text="DPI").grid(row=0, column=0, sticky="w")
        tk.Entry(opts, textvariable=self.dpi, width=6).grid(row=0, column=1, sticky="w")
        tk.Checkbutton(opts, text="Correct skew", variable=self.deskew).grid(row=0, column=2, sticky="w")

        self.progress = ttk.Progressbar(body, mode="determinate")
        self.progress.pack(fill="x", pady=4)

        self.log = tk.Text(body, height=8, wrap="word")
        self.log.pack(fill="both", expand=True)

        actions = tk.Frame(body)
        actions.pack(fill="x", pady=6)
        self.run_btn = tk.Button(actions, text="Recognize", command=self.run)
        self.run_btn.pack(side="left")
        tk.Button(actions, text="Open output folder", command=self.open_out).pack(side="left", padx=6)

        self.root.after(200, self.poll)

    def log_line(self, text):
        self.log.insert("end", text + "\n")
        self.log.see("end")

    def poll(self):
        while not self.messages.empty():
            kind, payload = self.messages.get()
            if kind == "log":
                self.log_line(payload)
            elif kind == "progress":
                stage, done, total = payload
                self.progress["value"] = int(100 * done / max(1, total))
                self.log_line("%s: %d/%d" % (stage, done, total))
            elif kind == "done":
                self.run_btn["state"] = "normal"
                self.progress["value"] = 100
        self.root.after(200, self.poll)

    def add_files(self):
        picked = filedialog.askopenfilenames(title="Select PDF scans",
                                              filetypes=[("PDF", "*.pdf"), ("all files", "*")])
        for p in picked:
            if p not in self.files:
                self.files.append(p)
                self.listbox.insert("end", p)

    def remove_selected(self):
        sel = self.listbox.curselection()
        for i in reversed(sel):
            del self.files[i]
            self.listbox.delete(i)

    def choose_out(self):
        chosen = filedialog.askdirectory(title="Output folder")
        if chosen:
            self.out_dir = chosen
            self.out_label["text"] = chosen

    def open_out(self):
        try:
            if os.name == "nt":
                os.startfile(self.out_dir)  # Windows: open Explorer at the folder
            else:
                import subprocess
                subprocess.Popen(["xdg-open", self.out_dir])
        except Exception as exc:
            self.log_line("could not open the folder: %s" % exc)

    def run(self):
        if not self.files:
            messagebox.showwarning("No files", "Add PDF scans first.")
            return
        try:
            dpi = int(self.dpi.get())
        except ValueError:
            messagebox.showerror("Options", "DPI must be an integer.")
            return
        self.run_btn["state"] = "disabled"
        files = list(self.files)
        opts = dict(dpi=dpi, deskew_enabled=self.deskew.get())
        self.worker = threading.Thread(target=self._work, args=(files, opts), daemon=True)
        self.worker.start()

    def _work(self, files, opts):
        for pdf_path in files:
            out = os.path.join(self.out_dir, os.path.splitext(os.path.basename(pdf_path))[0] + ".docx")
            try:
                summary = convert_pdf(pdf_path, out, progress=lambda s, d, t: self.messages.put(("progress", (s, d, t))),
                                      **opts)
                self.messages.put(("log", "%s → %s (pages %d, blocks %d, tables %d)"
                                   % (pdf_path, out, summary["pages"], summary["blocks"], summary["tables"])))
            except ScanError as exc:
                self.messages.put(("log", "error %s: %s" % (pdf_path, exc)))
        self.messages.put(("done", None))


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
