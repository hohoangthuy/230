# main.py - Aerohive AP230 SSH GUI tool (fixed BooleanVar and improved UX)
import os, datetime, yaml, tkinter as tk, sys
from tkinter import messagebox, filedialog
import ttkbootstrap as ttk
from aerohive_manager import AerohiveManager, SSHError

CONFIG_FILE = "config.yaml"
LOG_FILE = "logs.txt"
APP_TITLE = "Aerohive AP230 Manager (SSH) - v3"

def log(msg):
    line = f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\\n")
    except Exception:
        pass

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception:
            return {}
    return {}

def save_config(cfg):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
    except Exception as e:
        messagebox.showwarning("Lưu config", f"Lỗi lưu config: {e}")

class App(ttk.Window):
    def __init__(self):
        super().__init__(title=APP_TITLE, themename="cosmo")
        self.geometry("940x640")
        self.manager = None
        self._build_ui()
        cfg = load_config().get("ap", {})
        self.var_host.set(cfg.get("host", ""))
        self.var_user.set(cfg.get("username", ""))
        self.var_pass.set(cfg.get("password", ""))

    def _build_ui(self):
        nb = ttk.Notebook(self); nb.pack(fill="both", expand=True, padx=8, pady=8)
        tab_conn = ttk.Frame(nb); tab_wifi = ttk.Frame(nb); tab_sys = ttk.Frame(nb); tab_logs = ttk.Frame(nb)
        nb.add(tab_conn, text="Kết nối"); nb.add(tab_wifi, text="Wi-Fi"); nb.add(tab_sys, text="System"); nb.add(tab_logs, text="Logs")

        # Connect tab
        self.var_host = tk.StringVar(); self.var_user = tk.StringVar(); self.var_pass = tk.StringVar()
        frm = ttk.Labelframe(tab_conn, text="AP Login", padding=10); frm.pack(fill="x", padx=6, pady=6)
        ttk.Label(frm, text="Host/IP").grid(row=0,column=0,sticky="w",padx=4,pady=4); ttk.Entry(frm,textvariable=self.var_host,width=30).grid(row=0,column=1)
        ttk.Label(frm, text="Username").grid(row=1,column=0,sticky="w",padx=4,pady=4); ttk.Entry(frm,textvariable=self.var_user,width=30).grid(row=1,column=1)
        ttk.Label(frm, text="Password").grid(row=2,column=0,sticky="w",padx=4,pady=4); ttk.Entry(frm,textvariable=self.var_pass,width=30,show="*").grid(row=2,column=1)
        btnf = ttk.Frame(frm); btnf.grid(row=0,column=2,rowspan=3,padx=8)
        ttk.Button(btnf, text="Connect", bootstyle="success", command=self.on_connect).pack(fill="x", pady=3)
        ttk.Button(btnf, text="Disconnect", bootstyle="secondary", command=self.on_disconnect).pack(fill="x", pady=3)
        ttk.Button(btnf, text="Save local", bootstyle="info", command=self.on_save_local).pack(fill="x", pady=3)
        self.lbl_status = ttk.Label(tab_conn, text="Status: Not connected", bootstyle="warning"); self.lbl_status.pack(anchor="w", padx=10, pady=8)

        # Wi-Fi tab -- list and edit
        ctrl = ttk.Frame(tab_wifi); ctrl.pack(fill="x", pady=6)
        ttk.Button(ctrl, text="Refresh SSIDs", bootstyle="primary", command=self.on_refresh).pack(side="left", padx=4)
        ttk.Button(ctrl, text="Edit selected", bootstyle="info", command=self.on_edit_selected).pack(side="left", padx=4)
        ttk.Button(ctrl, text="Delete selected", bootstyle="danger", command=self.on_delete_selected).pack(side="left", padx=4)

        cols = ("interface","band","ssid","key")
        self.tree = ttk.Treeview(tab_wifi, columns=cols, show="headings", height=14, bootstyle="info")
        for c in cols:
            self.tree.heading(c, text=c.capitalize())
        self.tree.column("interface", width=120); self.tree.column("band", width=120); self.tree.column("ssid", width=320); self.tree.column("key", width=260)
        self.tree.pack(fill="both", expand=True, padx=8, pady=8)

        edit = ttk.Labelframe(tab_wifi, text="Edit / Apply both bands", padding=8); edit.pack(fill="x", padx=8, pady=6)
        self.var_iface = tk.StringVar(value="wifi0")
        self.var_ssid = tk.StringVar(value="")
        self.var_key = tk.StringVar(value="")
        self.var_both = tk.BooleanVar(value=False)
        ttk.Label(edit, text="Interface").grid(row=0,column=0,padx=4,pady=4); ttk.Combobox(edit, textvariable=self.var_iface, values=["wifi0","wifi1"], state="readonly", width=10).grid(row=0,column=1)
        ttk.Label(edit, text="New SSID").grid(row=0,column=2,padx=4,pady=4); ttk.Entry(edit,textvariable=self.var_ssid,width=30).grid(row=0,column=3)
        ttk.Label(edit, text="New Key").grid(row=1,column=0,padx=4,pady=4); ttk.Entry(edit,textvariable=self.var_key,width=30,show="*").grid(row=1,column=1)
        ttk.Checkbutton(edit, text="Apply to both bands", variable=self.var_both, bootstyle="success").grid(row=1,column=2,columnspan=2,sticky="w")
        ttk.Button(edit, text="Apply", bootstyle="success", command=self.on_apply).grid(row=2,column=0,columnspan=4,sticky="ew",padx=4,pady=6)

        # System tab
        sfrm = ttk.Frame(tab_sys); sfrm.pack(fill="x", padx=8, pady=8)
        ttk.Button(sfrm, text="Backup running-config", bootstyle="primary", command=self.on_backup).pack(side="left", padx=4)
        ttk.Button(sfrm, text="Restore config file", bootstyle="info", command=self.on_restore).pack(side="left", padx=4)
        ttk.Button(sfrm, text="Save config", bootstyle="secondary", command=self.on_save_remote).pack(side="left", padx=4)
        ttk.Button(sfrm, text="Reboot AP", bootstyle="danger", command=self.on_reboot).pack(side="left", padx=4)

        # Logs tab
        self.txt = tk.Text(tab_logs); self.txt.pack(fill="both", expand=True, padx=8, pady=8)
        self._load_logs()

    def _load_logs(self):
        if os.path.exists(LOG_FILE):
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                self.txt.insert("1.0", f.read())

    def on_connect(self):
        host = self.var_host.get().strip(); user = self.var_user.get().strip(); pw = self.var_pass.get().strip()
        if not host or not user or not pw:
            messagebox.showwarning("Missing", "Please enter host/user/password")
            return
        try:
            self.manager = AerohiveManager(host, user, pw)
            self.manager.connect()
            self.lbl_status.configure(text=f"Status: Connected to {host}", bootstyle="success")
            log(f"Connected to {host}")
            # persist
            save_config({"ap":{"host":host,"username":user,"password":pw}})
        except Exception as e:
            messagebox.showerror("Connect failed", str(e))
            self.lbl_status.configure(text=f"Status: Connection error", bootstyle="danger")

    def on_disconnect(self):
        try:
            if self.manager:
                self.manager.disconnect()
                log("Disconnected")
        except Exception:
            pass
        self.manager = None
        self.lbl_status.configure(text="Status: Not connected", bootstyle="warning")

    def on_save_local(self):
        save_config({"ap":{"host":self.var_host.get(),"username":self.var_user.get(),"password":self.var_pass.get()}})
        messagebox.showinfo("Saved", "Saved local config")

    def on_refresh(self):
        try:
            if not self.manager:
                raise RuntimeError("Not connected")
            items = self.manager.get_ssid_list()
            for iid in self.tree.get_children():
                self.tree.delete(iid)
            for it in items:
                key_mask = "********" if it.get("key") else ""
                self.tree.insert("", "end", values=(it.get("interface"), it.get("band"), it.get("ssid") or "", key_mask))
            log("Refreshed SSIDs")
        except Exception as e:
            messagebox.showerror("Error", f"Cannot refresh SSIDs: {e}")

    def on_edit_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select", "Select a SSID row first")
            return
        vals = self.tree.item(sel[0], "values")
        iface = vals[0]
        self.var_iface.set(iface)
        messagebox.showinfo("Selected", f"Selected {iface}. Edit and click Apply.")

    def on_delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select", "Select a SSID row first")
            return
        vals = self.tree.item(sel[0], "values")
        iface = vals[0]
        if not messagebox.askyesno("Confirm", f"Delete SSID on {iface}?"):
            return
        try:
            if not self.manager: raise RuntimeError("Not connected")
            self.manager.delete_ssid(iface)
            log(f"Deleted SSID on {iface}")
            self.on_refresh()
            messagebox.showinfo("Done", "Deleted")
        except Exception as e:
            messagebox.showerror("Error", f"Delete failed: {e}")

    def on_apply(self):
        ssid = self.var_ssid.get().strip(); key = self.var_key.get().strip(); both = self.var_both.get(); iface = self.var_iface.get()
        if not ssid:
            messagebox.showwarning("Missing", "Enter SSID")
            return
        if not (8 <= len(key) <= 63):
            messagebox.showwarning("Key invalid", "Key must be 8-63 chars")
            return
        try:
            if not self.manager: raise RuntimeError("Not connected")
            if both:
                self.manager.set_ssid_both(ssid, key)
                log(f"Applied SSID '{ssid}' to both bands")
            else:
                self.manager.edit_ssid(iface, new_ssid=ssid, new_key=key, encryption_type="wpa2-psk")
                log(f"Applied SSID '{ssid}' to {iface}")
            self.on_refresh()
            messagebox.showinfo("Done", "Applied changes")
        except Exception as e:
            messagebox.showerror("Error", f"Apply failed: {e}")

    def on_backup(self):
        try:
            if not self.manager: raise RuntimeError("Not connected")
            path = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Text","*.txt")])
            if not path: return
            self.manager.backup_config(path)
            log(f"Backup saved to {path}")
            messagebox.showinfo("Backup", "Saved running-config")
        except Exception as e:
            messagebox.showerror("Error", f"Backup failed: {e}")

    def on_restore(self):
        try:
            if not self.manager: raise RuntimeError("Not connected")
            path = filedialog.askopenfilename(filetypes=[("Text","*.txt")])
            if not path: return
            if not messagebox.askyesno("Confirm", "Apply file to AP? Ensure file content is valid commands under configure terminal."):
                return
            self.manager.restore_config_file(path)
            log(f"Restored config from {path}")
            messagebox.showinfo("Restore", "Applied config")
        except Exception as e:
            messagebox.showerror("Error", f"Restore failed: {e}")

    def on_save_remote(self):
        try:
            if not self.manager: raise RuntimeError("Not connected")
            self.manager._send("save config", long=True)
            log("Saved config on AP")
            messagebox.showinfo("Saved", "Saved remote config")
        except Exception as e:
            messagebox.showerror("Error", f"Save failed: {e}")

    def on_reboot(self):
        try:
            if not self.manager: raise RuntimeError("Not connected")
            if not messagebox.askyesno("Confirm", "Reboot AP now? This will drop connection."):
                return
            self.manager._send("reboot", long=True)
            log("Sent reboot")
            messagebox.showinfo("Reboot", "Reboot command sent")
        except Exception as e:
            messagebox.showerror("Error", f"Reboot failed: {e}")

if __name__ == "__main__":
    App().mainloop()
