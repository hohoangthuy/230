# aerohive_manager.py (improved auth fallback)
import paramiko
import time
import re
from typing import List, Dict, Optional, Tuple

class SSHError(Exception):
    pass

class AerohiveManager:
    def __init__(self, host: str, username: str, password: str, port: int = 22, timeout: float = 10.0):
        self.host = host
        self.username = username
        self.password = password
        self.port = port
        self.timeout = timeout
        self.client: Optional[paramiko.SSHClient] = None
        self.shell = None
        self.connected = False
        self.default_wait = 0.3
        self.long_wait = 1.2

    def _read_all(self, max_idle: float = 0.5, max_total: float = 5.0) -> str:
        if not self.shell:
            return ""
        out = []
        start = time.time()
        last = time.time()
        while time.time() - start < max_total:
            if hasattr(self.shell, 'recv_ready') and self.shell.recv_ready():
                data = self.shell.recv(65535).decode(errors="ignore")
                out.append(data)
                last = time.time()
            else:
                if time.time() - last >= max_idle:
                    break
                time.sleep(0.05)
        return "".join(out)

    def _send(self, cmd: str, wait: float = None, long: bool=False) -> str:
        if not self.shell:
            raise SSHError("Shell not open. Call connect() first.")
        self.shell.send(cmd + "\n")
        if wait is None:
            time.sleep(self.long_wait if long else self.default_wait)
        else:
            time.sleep(wait)
        return self._read_all(max_idle=0.25 if long else 0.15, max_total=5.0 if long else 2.0)

    def connect(self, allow_interactive_fallback: bool = True):
        """
        Robust connect:
        1) Try SSHClient.connect with password (look_for_keys False, allow_agent False)
        2) If AuthenticationException or BadAuthenticationType, try Transport.auth_password
        3) If that fails and interactive fallback allowed, try auth_interactive
        """
        if self.connected:
            return
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        # first try standard connect (this is simplest and often works)
        try:
            client.connect(self.host, port=self.port, username=self.username, password=self.password,
                           look_for_keys=False, allow_agent=False, timeout=self.timeout, banner_timeout=200)
            chan = client.invoke_shell(width=200, height=200)
            self.client = client
            self.shell = chan
        except paramiko.ssh_exception.AuthenticationException as auth_ex:
            # password auth failed via SSHClient; try lower-level Transport methods
            try:
                transport = paramiko.Transport((self.host, self.port))
                transport.start_client(timeout=self.timeout)
                # Try explicit password auth first
                try:
                    transport.auth_password(self.username, self.password)
                except Exception as e_pw:
                    # If password method refused, try keyboard-interactive if allowed
                    if allow_interactive_fallback:
                        try:
                            def handler(title, instructions, prompts):
                                return [self.password for _ in prompts]
                            transport.auth_interactive(self.username, handler)
                        except Exception as e_int:
                            transport.close()
                            raise SSHError(f"Auth failed: password error {e_pw!r}; interactive error {e_int!r}")
                    else:
                        transport.close()
                        raise SSHError(f"Auth failed via password: {e_pw!r}")
                # if authenticated, open a channel and pty
                chan = transport.open_session()
                chan.get_pty(width=200, height=200)
                chan.invoke_shell()
                # attach transport to a client wrapper for easier close
                client._transport = transport
                self.client = client
                self.shell = chan
            except Exception as trans_e:
                raise SSHError(f"Transport-based auth failed: {trans_e!r}")
        except paramiko.ssh_exception.BadAuthenticationType as bat:
            # Server explicitly refused attempted auth types; try transport-based methods
            try:
                transport = paramiko.Transport((self.host, self.port))
                transport.start_client(timeout=self.timeout)
                # Try password if supported
                try:
                    transport.auth_password(self.username, self.password)
                except Exception as e_pw:
                    if allow_interactive_fallback:
                        try:
                            def handler(title, instructions, prompts):
                                return [self.password for _ in prompts]
                            transport.auth_interactive(self.username, handler)
                        except Exception as e_int:
                            transport.close()
                            raise SSHError(f"Auth failed: {bat!r}; password err {e_pw!r}; interactive err {e_int!r}")
                    else:
                        transport.close()
                        raise SSHError(f"BadAuthenticationType: {bat!r}; password err {e_pw!r}")
                chan = transport.open_session()
                chan.get_pty(width=200, height=200)
                chan.invoke_shell()
                client._transport = transport
                self.client = client
                self.shell = chan
            except Exception as e2:
                raise SSHError(f"BadAuthenticationType handling failed: {e2!r}")
        except Exception as e:
            raise SSHError(f"SSH connection error: {e!r}")

        # small delay and flush banner
        time.sleep(self.default_wait)
        _ = self._read_all()
        self.connected = True
        # try to disable paging
        try:
            self._send("no page", wait=0.1)
            self._send("terminal length 0", wait=0.1)
        except Exception:
            pass

    def disconnect(self):
        try:
            if self.shell and hasattr(self.shell, "close"):
                self.shell.close()
        except Exception:
            pass
        try:
            if self.client:
                self.client.close()
        except Exception:
            pass
        self.connected = False

    def get_running_config(self) -> str:
        if not self.connected:
            raise SSHError("Not connected")
        return self._send("show running-config", long=True)

    @staticmethod
    def _parse_interfaces(config_text: str) -> Dict[str, str]:
        blocks = {}
        pattern = re.compile(r'(?ms)^\s*interface\s+(\S+)\s*\n(.*?)(?=^\s*interface\s+\S+|\Z)')
        for m in pattern.finditer(config_text):
            iface = m.group(1)
            body = m.group(2)
            blocks[iface] = body
        return blocks

    @staticmethod
    def _parse_ssid_block(block_text: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        ssid = None; enc = None; key = None
        m = re.search(r'(?m)^\s*ssid\s+"([^"]+)"', block_text)
        if m: ssid = m.group(1)
        m = re.search(r'(?m)^\s*encryption-type\s+([A-Za-z0-9\-]+)', block_text)
        if m: enc = m.group(1)
        m = re.search(r'(?m)^\s*encryption-key\s+"([^"]+)"', block_text)
        if m: key = m.group(1)
        return ssid, enc, key

    def get_ssid_list(self) -> List[Dict[str, Optional[str]]]:
        cfg = self.get_running_config()
        blocks = self._parse_interfaces(cfg)
        items = []
        for iface, body in blocks.items():
            if not iface.lower().startswith("wifi"):
                continue
            ssid, enc, key = self._parse_ssid_block(body)
            items.append({
                "interface": iface,
                "band": "2.4GHz" if iface.lower()=="wifi0" else ("5GHz" if iface.lower()=="wifi1" else "unknown"),
                "ssid": ssid,
                "encryption": enc,
                "key": key
            })
        return items

    def edit_ssid(self, interface: str, new_ssid: Optional[str] = None,
                  new_key: Optional[str] = None, encryption_type: Optional[str] = None) -> str:
        if interface.lower() not in ("wifi0","wifi1"):
            raise ValueError("interface must be wifi0 or wifi1")
        if new_ssid is not None and not (1 <= len(new_ssid) <= 32):
            raise ValueError("SSID must be 1..32 chars")
        if new_key is not None and not (8 <= len(new_key) <= 63):
            raise ValueError("WPA2-PSK key must be 8..63 chars")
        out = []
        out.append(self._send("configure terminal"))
        out.append(self._send(f"interface {interface}"))
        if new_ssid is not None:
            out.append(self._send(f'ssid "{new_ssid}"'))
        if encryption_type is not None:
            out.append(self._send(f"encryption-type {encryption_type}"))
        if new_key is not None:
            out.append(self._send(f'encryption-key "{new_key}"'))
        out.append(self._send("exit"))
        out.append(self._send("exit"))
        out.append(self._send("save config", long=True))
        return "\\n".join(out)

    def delete_ssid(self, interface: str) -> str:
        if interface.lower() not in ("wifi0","wifi1"):
            raise ValueError("interface must be wifi0 or wifi1")
        out = []
        out.append(self._send("configure terminal"))
        out.append(self._send(f"interface {interface}"))
        out.append(self._send("no ssid"))
        out.append(self._send("exit"))
        out.append(self._send("exit"))
        out.append(self._send("save config", long=True))
        return "\\n".join(out)

    def set_ssid_both(self, ssid: str, key: str, encryption_type: str = "wpa2-psk") -> str:
        out = []
        out.append(self.edit_ssid("wifi0", new_ssid=ssid, new_key=key, encryption_type=encryption_type))
        out.append(self.edit_ssid("wifi1", new_ssid=ssid, new_key=key, encryption_type=encryption_type))
        return "\\n".join(out)

    def backup_config(self, filepath: str):
        cfg = self.get_running_config()
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(cfg)

    def restore_config_file(self, filepath: str) -> str:
        with open(filepath, "r", encoding="utf-8") as f:
            lines = [ln.rstrip("\\n") for ln in f]
        out = []
        out.append(self._send("configure terminal", long=True))
        for ln in lines:
            ln_stripped = ln.strip()
            if not ln_stripped or ln_stripped.startswith("!"):
                continue
            if ln_stripped.lower().startswith(("reboot", "reload")):
                continue
            out.append(self._send(ln_stripped))
        out.append(self._send("exit"))
        out.append(self._send("save config", long=True))
        return "\\n".join(out)
