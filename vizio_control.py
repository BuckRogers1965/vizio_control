#!/usr/bin/env python3
"""
Simple Vizio SmartCast TV Control Script
Requires: requests library (pip install requests)
"""
import warnings
import os
import time

# 1. Quiet environment warnings immediately
warnings.filterwarnings("ignore", category=UserWarning, message=".*pkg_resources.*")
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import requests
import json
import sys

CONFIG_FILE = "vizio_config.json"

class VizioTV:
    def __init__(self, ip_address, auth_token=None, ip_mac=None):
        self.ip = ip_address
        self.port = 7345
        self.mac = ip_mac
        self.base_url = f"https://{self.ip}:{self.port}"
        self.auth_token = auth_token
        self.headers = {
            "Content-Type": "application/json"
        }
        if auth_token:
            self.headers["AUTH"] = auth_token
    
    def _make_request(self, method, endpoint, data=None):
        """Make HTTP request to TV"""
        url = f"{self.base_url}{endpoint}"
        try:
            response = requests.request(
                method, 
                url, 
                headers=self.headers,
                json=data,
                verify=False,
                timeout=5
            )
            return response
        except requests.exceptions.ConnectTimeout:
            print(f"ERROR: Connection timeout to {self.ip}. Is the TV on and connected to the network?")
            return None
        except requests.exceptions.ConnectionError as e:
            print(f"ERROR: Cannot connect to {self.ip}. Check IP address and network connection.")
            print(f"Details: {e}")
            return None
        except Exception as e:
            print(f"ERROR: Unexpected error: {e}")
            return None
    
    def pair_start(self, device_name="PythonRemote"):
        """Start pairing process"""
        data = {
            "DEVICE_NAME": device_name,
            "DEVICE_ID": device_name
        }
        response = self._make_request("PUT", "/pairing/start", data)
        if response is None:
            return None
        
        if response.status_code == 200:
            result = response.json()
            # Token is in ITEM.PAIRING_REQ_TOKEN
            item = result.get('ITEM', {})
            pairing_token = item.get('PAIRING_REQ_TOKEN')
            if pairing_token:
                print(f"✓ Pairing initiated. Check your TV for a 4-digit PIN.")
                return pairing_token
            else:
                print(f"ERROR: No pairing token in response: {result}")
                return None
        else:
            print(f"ERROR: Pairing failed with status {response.status_code}")
            print(f"Response: {response.text}")
            return None
    
    def pair_finish(self, pairing_token, pin):
        """Complete pairing with PIN from TV"""
        data = {
            "DEVICE_ID": "PythonRemote",
            "PAIRING_REQ_TOKEN": int(pairing_token),
            "CHALLENGE_TYPE": 1,
            "RESPONSE_VALUE": str(pin)
        }
        response = self._make_request("PUT", "/pairing/pair", data)
        if response is None:
            return None
        
        if response.status_code == 200:
            result = response.json()
            # Token is in ITEM.AUTH_TOKEN
            item = result.get('ITEM', {})
            auth_token = item.get('AUTH_TOKEN')
            if auth_token:
                print(f"✓ Pairing successful!")
                return auth_token
            else:
                print(f"ERROR: No auth token in response: {result}")
                return None
        else:
            print(f"ERROR: Pairing failed with status {response.status_code}")
            print(f"Response: {response.text}")
            if "INVALID" in response.text:
                print("The PIN may be incorrect or expired. Try pairing again.")
            return None


    def get_power_state(self):
        """Check if TV is on or off"""
        response = self._make_request("GET", "/state/device/power_mode")
        if response is None:
            return None
        
        if response.status_code == 200:
            state = response.json()
            power_mode = state.get('ITEMS', [{}])[0].get('VALUE', 0)
            return power_mode == 1
        elif response.status_code == 401:
            print("ERROR: Authentication failed. Your auth token may be invalid or expired.")
            print("Try pairing again with: python vizio_control.py <tv_ip> pair")
            return None
        else:
            print(f"ERROR: Get power state failed with status {response.status_code}")
            print(f"Response: {response.text}")
            return None
    

    def power_on(self):
        """Turn TV on (sends WoL magic packet if MAC is known, then API power-on)"""
        if self.mac:
            print(f"Sending WoL magic packet to {self.mac}...")
            try:
                targets = send_wol(self.mac)
                print(f"WoL sent via {', '.join(targets)}")
            except Exception as e:
                print(f"WoL failed: {e}, trying API command...")

        data = {
            "KEYLIST": [{
                "CODESET": 11,
                "CODE": 1,
                "ACTION": "KEYPRESS"
            }]
        }

        # Retry briefly after WoL so the TV has time to bring up its HTTPS API
        attempts = 4 if self.mac else 1
        for attempt in range(attempts):
            response = self._make_request("PUT", "/key_command/", data)
            if response is not None:
                if response.status_code == 200:
                    return True
                elif response.status_code == 401:
                    print("ERROR: Authentication failed. Your auth token is invalid.")
                    return False
                else:
                    print(f"ERROR: Power on failed with status {response.status_code}")
                    print(f"Response: {response.text}")
                    return False
            if attempt < attempts - 1:
                time.sleep(2)
        return False

    def power_on_old(self):
        """Turn TV on"""
        data = {
            "KEYLIST": [{
                "CODESET": 11,
                "CODE": 1,
                "ACTION": "KEYPRESS"
            }]
        }
        response = self._make_request("PUT", "/key_command/", data)
        if response is None:
            return False
        
        if response.status_code == 200:
            return True
        elif response.status_code == 401:
            print("ERROR: Authentication failed. Your auth token is invalid.")
            return False
        else:
            print(f"ERROR: Power on failed with status {response.status_code}")
            print(f"Response: {response.text}")
            return False
    
    def power_off(self):
        """Turn TV off"""
        data = {
            "KEYLIST": [{
                "CODESET": 11,
                "CODE": 0,
                "ACTION": "KEYPRESS"
            }]
        }
        response = self._make_request("PUT", "/key_command/", data)
        if response is None:
            return False
        
        if response.status_code == 200:
            return True
        elif response.status_code == 401:
            print("ERROR: Authentication failed. Your auth token is invalid.")
            return False
        else:
            print(f"ERROR: Power off failed with status {response.status_code}")
            print(f"Response: {response.text}")
            return False
    
    def power_toggle(self):
        """Toggle power state"""
        is_on = self.get_power_state()
        if is_on is None:
            print("TV unreachable (likely asleep); waking with WoL + power on...")
            return self.power_on()
        
        if is_on:
            print("TV is on, turning off...")
            return self.power_off()
        else:
            print("TV is off, turning on...")
            return self.power_on()
    
    def volume_up(self):
        """Increase volume"""
        data = {
            "KEYLIST": [{
                "CODESET": 5,
                "CODE": 1,
                "ACTION": "KEYPRESS"
            }]
        }
        response = self._make_request("PUT", "/key_command/", data)
        if response is None:
            return False
        
        if response.status_code == 200:
            return True
        elif response.status_code == 401:
            print("ERROR: Authentication failed. Your auth token is invalid.")
            return False
        else:
            print(f"ERROR: Volume up failed with status {response.status_code}")
            print(f"Response: {response.text}")
            return False
    
    def volume_down(self):
        """Decrease volume"""
        data = {
            "KEYLIST": [{
                "CODESET": 5,
                "CODE": 0,
                "ACTION": "KEYPRESS"
            }]
        }
        response = self._make_request("PUT", "/key_command/", data)
        if response is None:
            return False
        
        if response.status_code == 200:
            return True
        elif response.status_code == 401:
            print("ERROR: Authentication failed. Your auth token is invalid.")
            return False
        else:
            print(f"ERROR: Volume down failed with status {response.status_code}")
            print(f"Response: {response.text}")
            return False
    
    def mute(self):
        """Toggle mute"""
        data = {
            "KEYLIST": [{
                "CODESET": 5,
                "CODE": 4,
                "ACTION": "KEYPRESS"
            }]
        }
        response = self._make_request("PUT", "/key_command/", data)
        if response is None:
            return False
        
        if response.status_code == 200:
            return True
        elif response.status_code == 401:
            print("ERROR: Authentication failed. Your auth token is invalid.")
            return False
        else:
            print(f"ERROR: Mute failed with status {response.status_code}")
            print(f"Response: {response.text}")
            return False
    
    def get_current_input(self):
        """Get current input"""
        response = self._make_request("GET", "/menu_native/dynamic/tv_settings/devices/current_input")
        if response and response.status_code == 200:
            result = response.json()
            return result.get('ITEMS', [{}])[0].get('VALUE')
        return None
    
    def get_inputs_list(self):
        """Get list of available inputs"""
        response = self._make_request("GET", "/menu_native/dynamic/tv_settings/devices/name_input")
        if response and response.status_code == 200:
            result = response.json()
            return result.get('ITEMS', [])
        return []
    
    def set_input(self, input_name):
        """
        Change to a specific input
        Args:
            input_name: Input name like "HDMI-1", "HDMI-2", "CAST", etc.
        """
        # Get current input to get HASHVAL
        current_response = self._make_request("GET", "/menu_native/dynamic/tv_settings/devices/current_input")
        if not current_response or current_response.status_code != 200:
            print("ERROR: Could not get current input state")
            return False
        
        current_data = current_response.json()
        hashval = current_data.get('ITEMS', [{}])[0].get('HASHVAL')
        
        if not hashval:
            print("ERROR: Could not get HASHVAL from current input")
            return False
        
        # Set new input
        data = {
            "REQUEST": "MODIFY",
            "VALUE": input_name,
            "HASHVAL": hashval
        }
        response = self._make_request("PUT", "/menu_native/dynamic/tv_settings/devices/current_input", data)
        
        if response is None:
            return False
        
        if response.status_code == 200:
            return True
        elif response.status_code == 401:
            print("ERROR: Authentication failed")
            return False
        else:
            print(f"ERROR: Set input failed with status {response.status_code}")
            print(f"Response: {response.text}")
            return False
    
    def send_key(self, codeset, code, action="KEYPRESS"):
        """
        Send a remote control key
        Args:
            codeset: Key codeset number
            code: Key code number
            action: KEYPRESS, KEYDOWN, or KEYUP
        """
        data = {
            "KEYLIST": [{
                "CODESET": codeset,
                "CODE": code,
                "ACTION": action
            }]
        }
        response = self._make_request("PUT", "/key_command/", data)
        if response is None:
            return False
        if response.status_code == 200:
            return True
        else:
            print(f"ERROR: Key command failed with status {response.status_code}")
            return False
    
    # Navigation keys (D-Pad)
    def key_up(self):
        """Press Up arrow"""
        return self.send_key(3, 8)
    
    def key_down(self):
        """Press Down arrow"""
        return self.send_key(3, 0)
    
    def key_left(self):
        """Press Left arrow"""
        return self.send_key(3, 1)
    
    def key_right(self):
        """Press Right arrow"""
        return self.send_key(3, 7)
    
    def key_ok(self):
        """Press OK/Select"""
        return self.send_key(3, 2)
    
    def key_back(self):
        """Press Back"""
        return self.send_key(4, 0)
    
    def key_exit(self):
        """Press Exit"""
        return self.send_key(4, 1)
    
    def key_menu(self):
        """Press Menu"""
        return self.send_key(4, 8)
    
    def key_home(self):
        """Press Home (SmartCast)"""
        return self.send_key(4, 3)
    
    def key_info(self):
        """Press Info"""
        return self.send_key(4, 6)

    def cc(self):
        """Toggle Closed Captions"""
        return self.send_key(13, 0)
    
    # Channel keys
    def channel_up(self):
        """Channel up"""
        return self.send_key(8, 1)
    
    def channel_down(self):
        """Channel down"""
        return self.send_key(8, 0)
    
    def send_channel(self, channel_number):
        """
        Send channel number
        Args:
            channel_number: Channel number as string (e.g., "5", "125")
        """
        # Send each digit
        for digit in str(channel_number):
            if not digit.isdigit():
                print(f"ERROR: Invalid channel number: {channel_number}")
                return False
            
            # ASCII codes: 0=48, 1=49, 2=50, etc.
            code = 48 + int(digit)
            if not self.send_key(0, code):
                return False
        
        return True
    
    def get_current_app_settings(self):
        """
        Queries the local TV to see exactly what app is running 
        and what settings (ID, Namespace, Message) it uses.
        """
        response = self._make_request("GET", "/app/current")
        if response and response.status_code == 200:
            data = response.json().get("ITEM", {}).get("VALUE", {})
            print(f"Captured Local Settings:")
            print(f"APP_ID: {data.get('APP_ID')}")
            print(f"NAME_SPACE: {data.get('NAME_SPACE')}")
            print(f"MESSAGE: {data.get('MESSAGE')}")
            return data
        return None

    def launch_app(self, app_name):
        """
        Corrected Launch App function for 2026 Vizio firmware.
        Ensures correct NAME_SPACE (4) and valid string MESSAGE values.
        """
        # Updated database for 2026 compatibility
        apps = {
            "netflix": {"name_space": 3, "app_id": "1", "message": None},
            "youtube": {"name_space": 5, "app_id": "1", "message": None},
            "acorn tv": {"name_space": 4, "app_id": "74", "message": "https://app.rlje.net/vizio/index.html"},
            "watchfree": {"name_space": 4, "app_id": "3014", "message": "http://127.0.0.1:12345/scfs/sctv/main.html#/watchfreeplus"},
            "tubi": {"name_space": 4, "app_id": "61", "message": "https://ott-vizio.tubitv.com/?utm_source=AppRow&tracking=AppRow"},
            "free movies": {"name_space": 4, "app_id": "331", "message": "https://fmplus.unreel.me/tv/vizio"},
            "xumo": {"name_space": 4, "app_id": "62", "message": "https://xfinity-kabletown-app.xumo.com/prod/index.html?partner=smartcast"},
            "action": {"name_space": 4, "app_id": "298", "message": "https://vizio-prod.ottstudio.plus/vizio-apps/action"},
            "the archive": {"name_space": 4, "app_id": "577", "message": "https://blueprint.matchpoint.tv/thearchive/"},
        }

        self.get_current_app_settings()
        
        app_lower = app_name.lower()
        if app_lower not in apps:
            print(f"ERROR: Unknown app '{app_name}'")
            return False
        
        app_data = apps[app_lower]
        
        # CRITICAL FIX: Every key must be a string or integer exactly as the TV expects.
        # The MESSAGE field should be the string "None" if no specific URL is used.
        data = {
            "VALUE": {
                "APP_ID": str(app_data["app_id"]),
                "NAME_SPACE": int(app_data["name_space"]),
                "MESSAGE": str(app_data["message"]) if app_data["message"] else "None"
            }
        }
        
        response = self._make_request("PUT", "/app/launch", data)

        print()
 
        # --- RAW PRINT START ---
        import json
        print("--- DEBUG: SENDING PAYLOAD ---")
        print(json.dumps(data, indent=2))
        # --- RAW PRINT END ---
        print()
        # --- RAW PRINT START ---
        print("--- DEBUG: RECEIVING RESPONSE ---")
        if response is not None:
            print(f"Status Code: {response.status_code}")
            print(f"Raw Body: {response.text}")
        else:
            print("Response is None (Request Failed)")
        # --- RAW PRINT END ---
        
        if response and response.status_code == 200:
            return True
        
        print(f"ERROR: Failed with status {getattr(response, 'status_code', 'No Response')}")
        return False

    def list_available_apps(self):
        """List apps that can be launched"""
        apps = [
            "Netflix",
            "YouTube",
            "Acorn TV",
            "WatchFree",
            "Tubi", 
            "Free Movies",
            "XUMO",
            "Action",
            "The Archive",
        ]
        return apps

###  end of class VizioTV  ###

import re
import shutil
import socket
import struct
import subprocess


def normalize_mac(mac_address):
    """Normalize a MAC address to lowercase colon-separated aa:bb:cc:dd:ee:ff."""
    if not mac_address:
        return None
    hex_only = re.sub(r'[^0-9A-Fa-f]', '', mac_address).lower()
    if len(hex_only) != 12:
        return None
    return ':'.join(hex_only[i:i+2] for i in range(0, 12, 2))


def _run_cmd(args, timeout=4):
    try:
        res = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return res.stdout if res.returncode == 0 else ""
    except Exception:
        return ""


def get_mac_from_ip(ip_address):
    """Look up a device's MAC address from its IP using `ip neigh` (fallback `arp -a`)."""
    mac_pattern = r'([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})'
    if shutil.which("ip"):
        out = _run_cmd(["ip", "neigh", "show", ip_address])
        m = re.search(mac_pattern, out)
        if m:
            return normalize_mac(m.group(0))
    if shutil.which("arp"):
        out = _run_cmd(["arp", "-a", ip_address])
        m = re.search(mac_pattern, out)
        if m:
            return normalize_mac(m.group(0))
    return None


def get_ip_from_mac(mac_address):
    """Look up a device's current IPv4 address from its MAC using `ip neigh` (fallback `arp -a`)."""
    target = normalize_mac(mac_address)
    if not target:
        return None

    if shutil.which("ip"):
        out = _run_cmd(["ip", "-4", "neigh", "show"])
        fallback_ip = None
        for line in out.splitlines():
            parts = line.split()
            if len(parts) < 5 or "lladdr" not in parts:
                continue
            ip_addr = parts[0]
            ll_idx = parts.index("lladdr")
            if ll_idx + 1 >= len(parts):
                continue
            if normalize_mac(parts[ll_idx + 1]) == target:
                state = parts[-1].upper()
                if state in ("REACHABLE", "DELAY", "PROBE", "PERMANENT"):
                    return ip_addr
                if state != "FAILED":
                    fallback_ip = ip_addr
        if fallback_ip:
            return fallback_ip

    if shutil.which("arp"):
        out = _run_cmd(["arp", "-a"])
        for line in out.splitlines():
            m_mac = re.search(r'([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}', line)
            m_ip = re.search(r'(\d{1,3}(?:\.\d{1,3}){3})', line)
            if m_mac and m_ip and normalize_mac(m_mac.group(0)) == target:
                return m_ip.group(1)

    return None


def discover_vizio_tvs(timeout=4):
    """
    Discover Vizio SmartCast TVs on the local network via mDNS (_viziocast._tcp).
    Returns a list of dicts: {name, ip, port, mac, wifi_mac, eth_mac, model}.
    """
    devices = {}

    if shutil.which("avahi-browse"):
        out = _run_cmd(["avahi-browse", "-r", "-t", "-p", "_viziocast._tcp"], timeout=timeout + 2)
        for line in out.splitlines():
            if not line.startswith("="):
                continue
            fields = line.split(";")
            if len(fields) < 9 or fields[2] != "IPv4":
                continue
            ip_addr = fields[7].strip()
            try:
                port = int(fields[8].strip())
            except ValueError:
                port = 7345
            txt_raw = fields[9] if len(fields) > 9 else ""
            txt = {}
            for pair in re.findall(r'"([^"]+)"', txt_raw):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    txt[k] = v
            wifi_mac = normalize_mac(txt.get("wifi"))
            eth_mac = normalize_mac(txt.get("eth"))
            arp_mac = get_mac_from_ip(ip_addr)
            mac = arp_mac or wifi_mac or eth_mac
            name = txt.get("name") or fields[3].replace("\\032", " ")
            devices[ip_addr] = {
                "name": name,
                "ip": ip_addr,
                "port": port,
                "mac": mac,
                "wifi_mac": wifi_mac,
                "eth_mac": eth_mac,
                "model": txt.get("mdl", ""),
            }
        if devices:
            return list(devices.values())

    try:
        from zeroconf import ServiceBrowser, Zeroconf

        class _Listener:
            def add_service(self, zc, service_type, name):
                info = zc.get_service_info(service_type, name)
                if not info or not info.addresses:
                    return
                ip_addr = socket.inet_ntoa(info.addresses[0])
                props = {
                    (k.decode() if isinstance(k, bytes) else k): (v.decode() if isinstance(v, bytes) else str(v))
                    for k, v in (info.properties or {}).items()
                }
                wifi_mac = normalize_mac(props.get("wifi"))
                eth_mac = normalize_mac(props.get("eth"))
                devices[ip_addr] = {
                    "name": props.get("name") or name.split(".")[0],
                    "ip": ip_addr,
                    "port": info.port or 7345,
                    "mac": get_mac_from_ip(ip_addr) or wifi_mac or eth_mac,
                    "wifi_mac": wifi_mac,
                    "eth_mac": eth_mac,
                    "model": props.get("mdl", ""),
                }

            def update_service(self, zc, service_type, name):
                self.add_service(zc, service_type, name)

            def remove_service(self, zc, service_type, name):
                pass

        zc = Zeroconf()
        try:
            ServiceBrowser(zc, "_viziocast._tcp.local.", _Listener())
            time.sleep(min(timeout, 3))
        finally:
            zc.close()
    except ImportError:
        pass

    return list(devices.values())


def get_broadcast_addresses():
    """Return local IPv4 subnet broadcast addresses plus 255.255.255.255."""
    addrs = []
    if shutil.which("ip"):
        out = _run_cmd(["ip", "-4", "-o", "addr", "show", "scope", "global"])
        for m in re.finditer(r'brd\s+(\d{1,3}(?:\.\d{1,3}){3})', out):
            bcast = m.group(1)
            if bcast not in addrs:
                addrs.append(bcast)
    if "255.255.255.255" not in addrs:
        addrs.append("255.255.255.255")
    return addrs


def send_wol(mac_address, broadcast_ip=None, repeats=3):
    """Send Wake-on-LAN magic packets to local subnet broadcast(s) and 255.255.255.255."""
    norm = normalize_mac(mac_address)
    if not norm:
        raise ValueError(f"Invalid MAC address: {mac_address}")

    mac_bytes = bytes.fromhex(norm.replace(':', ''))
    packet = bytes([0xFF]) * 6 + mac_bytes * 16

    targets = [broadcast_ip] if broadcast_ip else get_broadcast_addresses()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        for i in range(repeats):
            for addr in targets:
                for port in (9, 7):
                    sock.sendto(packet, (addr, port))
            if i < repeats - 1:
                time.sleep(0.1)
    finally:
        sock.close()
    return targets


def load_config():
    """Load config from file"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = os.path.join(script_dir, CONFIG_FILE)
    
    if os.path.exists(config_path):
        try:
            with open(config_path, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"WARNING: Could not load config file: {e}")
    return {}


def save_config(ip, auth_token, tv_mac):
    """Save config to file"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = os.path.join(script_dir, CONFIG_FILE)
    
    config = {
        "ip": ip,
        "auth_token": auth_token,
        "mac": normalize_mac(tv_mac) if tv_mac else None
    }
    
    try:
        with open(config_path, 'w') as f:
            json.dump(config, f, indent=2)
        print(f"✓ Configuration saved to {config_path}")
        return True
    except Exception as e:
        print(f"ERROR: Could not save config: {e}")
        return False


def resolve_tv_connection(config=None, persist=True):
    """
    Resolve the TV's current IP and MAC:
      1. Look up IP from saved MAC in the local ARP/neighbor table (`ip neigh`).
      2. If not found (or no MAC saved), discover via mDNS (`_viziocast._tcp`).
      3. Fall back to the saved IP in vizio_config.json.
    Updates vizio_config.json if the IP or MAC changed/was missing.
    """
    if config is None:
        config = load_config()

    saved_ip = config.get("ip")
    saved_mac = normalize_mac(config.get("mac"))
    auth_token = config.get("auth_token")

    resolved_ip = None
    resolved_mac = saved_mac

    if saved_mac:
        resolved_ip = get_ip_from_mac(saved_mac)

    if not resolved_ip:
        tvs = discover_vizio_tvs()
        if tvs:
            chosen = None
            if saved_mac:
                for tv in tvs:
                    if saved_mac in (tv.get("mac"), tv.get("wifi_mac"), tv.get("eth_mac")):
                        chosen = tv
                        break
            if chosen is None:
                chosen = tvs[0]
            resolved_ip = chosen.get("ip")
            if not resolved_mac:
                resolved_mac = chosen.get("mac")

    if not resolved_ip:
        resolved_ip = saved_ip

    if resolved_ip and not resolved_mac:
        resolved_mac = get_mac_from_ip(resolved_ip)

    if persist and auth_token and resolved_ip:
        if resolved_ip != saved_ip or (resolved_mac and resolved_mac != saved_mac):
            save_config(resolved_ip, auth_token, resolved_mac)

    return resolved_ip, resolved_mac


def show_help():
    """Show help message"""
    print("Vizio TV Control")
    print("\nUsage:")
    print("  python vizio_control.py <tv_ip> <command> [args]")
    print("\nBasic Commands:")
    print("  discover   - Find Vizio TVs on the local network via mDNS")
    print("  pair       - Auto-discover and pair with TV (or pass <tv_ip>)")
    print("  on         - Turn TV on")
    print("  off        - Turn TV off")
    print("  toggle     - Toggle power state")
    print("  status     - Show TV status")
    print("\nVolume Commands:")
    print("  vol_up     - Volume up")
    print("  vol_down   - Volume down")
    print("  mute       - Toggle mute")
    print("\nInput Commands:")
    print("  inputs     - List available inputs")
    print("  input <name> - Change to input (e.g., 'HDMI-1', 'Kodi')")
    print("\nNavigation Commands:")
    print("  up         - Arrow up")
    print("  down       - Arrow down")
    print("  left       - Arrow left")
    print("  right      - Arrow right")
    print("  ok         - OK/Select button")
    print("  back       - Back button")
    print("  exit       - Exit button")
    print("  menu       - Menu button")
    print("  home       - Home/SmartCast button")
    print("  info       - Info button")
    print("\nChannel Commands:")
    print("  ch_up      - Channel up")
    print("  ch_down    - Channel down")
    print("  ch <num>   - Go to channel (e.g., 'ch 5', 'ch 125')")
    print("\nExamples:")
    print("  python vizio_control.py 192.168.4.31")
    print("  python vizio_control.py on")
    print("  python vizio_control.py input HDMI-1")
    print("  python vizio_control.py input 'DISH Hopper'")
    print("  python vizio_control.py home")

def do_pairing(tv_ip):
    """Handle pairing process"""
    tv = VizioTV(tv_ip)
    
    print(f"Pairing with {tv_ip}...")
    pairing_token = tv.pair_start()
    
    if not pairing_token:
        print("\nPairing failed. Make sure:")
        print("  1. TV is on")
        print("  2. TV is connected to the network")
        print("  3. IP address is correct")
        return False
    
    pin = input("\nEnter the 4-digit PIN shown on your TV: ")
    auth_token = tv.pair_finish(pairing_token, pin)
    
    if auth_token:
        print(f"\nAuth Token: {auth_token}")

        tv_mac = get_mac_from_ip(tv_ip)
        print(f"\nMAC Address: {tv_mac}")

        save_config(tv_ip, auth_token, tv_mac)
        
        # Test the token
        print("\nTesting connection...")
        test_tv = VizioTV(tv_ip, auth_token)
        power_state = test_tv.get_power_state()
        if power_state is not None:
            print(f"✓ Connection successful! TV is {'ON' if power_state else 'OFF'}")
            return True
        else:
            print("WARNING: Pairing succeeded but couldn't verify connection")
            return False
    else:
        print("\nPairing failed.")
        return False


def main():
    """Main entry point"""
    import warnings
    warnings.filterwarnings('ignore', message='Unverified HTTPS request')
    
    config = load_config()
    
    # Determine if first arg is IP or command
    if len(sys.argv) < 2:
        if not config.get('ip'):
            show_help()
            sys.exit(1)
        # No args, just show help
        show_help()
        sys.exit(0)
    
    first_arg = sys.argv[1]
    
    if first_arg == "help":
        show_help()
        sys.exit(0)

    if first_arg == "discover":
        tvs = discover_vizio_tvs()
        if not tvs:
            print("No Vizio TVs found via mDNS (_viziocast._tcp).")
            sys.exit(1)
        print(f"Found {len(tvs)} Vizio TV(s):")
        for tv_info in tvs:
            print(f"  - {tv_info['name']} ({tv_info.get('model') or 'Vizio'}) -> {tv_info['ip']}:{tv_info['port']}  MAC={tv_info.get('mac')}")
        sys.exit(0)

    if first_arg == "pair":
        tv_ip = sys.argv[2] if len(sys.argv) > 2 else None
        if not tv_ip:
            tvs = discover_vizio_tvs()
            if not tvs:
                print("ERROR: Could not auto-discover a Vizio TV. Pass its IP: python vizio_control.py <tv_ip>")
                sys.exit(1)
            tv_ip = tvs[0]['ip']
            print(f"Discovered {tvs[0]['name']} at {tv_ip}")
        success = do_pairing(tv_ip)
        sys.exit(0 if success else 1)

    # Check if first arg looks like an IP address
    if '.' in first_arg or first_arg == 'viziocasttv.local':
        # First arg is IP
        tv_ip = first_arg
        command = sys.argv[2] if len(sys.argv) > 2 else "status"
        
        # Check if we need to pair for this IP
        if config.get('ip') != tv_ip or not config.get('auth_token'):
            print(f"No pairing found for {tv_ip}. Starting pairing process...\n")
            success = do_pairing(tv_ip)
            if not success:
                sys.exit(1)
            config = load_config()
        tv_mac = config.get('mac') or get_mac_from_ip(tv_ip)
    else:
        # First arg is command: resolve IP via saved MAC -> mDNS -> saved IP
        command = first_arg
        tv_ip, tv_mac = resolve_tv_connection(config)
        config = load_config()
        if not tv_ip or not config.get('auth_token'):
            if tv_ip and not config.get('auth_token'):
                print(f"Found TV at {tv_ip}, but no pairing token yet. Run: python vizio_control.py pair")
            else:
                print("ERROR: No saved config and could not auto-discover TV.")
                print("Usage: python vizio_control.py pair  (or python vizio_control.py <tv_ip>)")
            sys.exit(1)
    
    if command == "help":
        show_help()
        sys.exit(0)
    
    auth_token = config['auth_token']
    tv = VizioTV(tv_ip, auth_token, tv_mac)
    
    # Execute command
    if command == "on":
        success = tv.power_on()
        if success:
            print("✓ TV turned on")
        sys.exit(0 if success else 1)
    
    elif command == "off":
        success = tv.power_off()
        if success:
            print("✓ TV turned off")
        sys.exit(0 if success else 1)
    
    elif command == "toggle":
        success = tv.power_toggle()
        sys.exit(0 if success else 1)
    
    elif command == "vol_up":
        success = tv.volume_up()
        if success:
            print("✓ Volume up")
        sys.exit(0 if success else 1)
    
    elif command == "vol_down":
        success = tv.volume_down()
        if success:
            print("✓ Volume down")
        sys.exit(0 if success else 1)
    
    elif command == "mute":
        success = tv.mute()
        if success:
            print("✓ Mute toggled")
        sys.exit(0 if success else 1)
    
    elif command == "status":
        is_on = tv.get_power_state()
        if is_on is not None:
            print(f"TV is {'ON' if is_on else 'OFF'}")
            current_input = tv.get_current_input()
            if current_input:
                print(f"Current input: {current_input}")
        sys.exit(0 if is_on is not None else 1)
    
    elif command == "inputs":
        inputs = tv.get_inputs_list()
        if inputs:
            print("Available inputs:")
            for inp in inputs:
                name = inp.get('VALUE', {}).get('NAME') if isinstance(inp.get('VALUE'), dict) else inp.get('VALUE')
                cname = inp.get('CNAME', '')
                print(f"  {cname}: {name}")
        else:
            print("ERROR: Could not get inputs list")
        sys.exit(0 if inputs else 1)
    
    elif command == "input":
        if len(sys.argv) < 4:
            print("ERROR: Input name required")
            print("Usage: python vizio_control.py <tv_ip> input <input_name>")
            print("Example: python vizio_control.py 192.168.4.31 input HDMI-1")
            sys.exit(1)
        
        input_name = sys.argv[3]
        success = tv.set_input(input_name)
        if success:
            print(f"✓ Changed to input: {input_name}")
        sys.exit(0 if success else 1)
    
    # Navigation commands
    elif command == "up":
        success = tv.key_up()
        if success:
            print("✓ Up")
        sys.exit(0 if success else 1)
    
    elif command == "down":
        success = tv.key_down()
        if success:
            print("✓ Down")
        sys.exit(0 if success else 1)
    
    elif command == "left":
        success = tv.key_left()
        if success:
            print("✓ Left")
        sys.exit(0 if success else 1)
    
    elif command == "right":
        success = tv.key_right()
        if success:
            print("✓ Right")
        sys.exit(0 if success else 1)
    
    elif command == "ok":
        success = tv.key_ok()
        if success:
            print("✓ OK")
        sys.exit(0 if success else 1)
    
    elif command == "back":
        success = tv.key_back()
        if success:
            print("✓ Back")
        sys.exit(0 if success else 1)
    
    elif command == "exit":
        success = tv.key_exit()
        if success:
            print("✓ Exit")
        sys.exit(0 if success else 1)
    
    elif command == "menu":
        success = tv.key_menu()
        if success:
            print("✓ Menu")
        sys.exit(0 if success else 1)
    
    elif command == "home":
        success = tv.key_home()
        if success:
            print("✓ Home")
        sys.exit(0 if success else 1)
    
    elif command == "info":
        success = tv.key_info()
        if success:
            print("✓ Info")
        sys.exit(0 if success else 1)

    elif command == "cc":
        success = tv.cc()
        if success:
            print("✓ CC")
        sys.exit(0 if success else 1)
    
    elif command == "ch_up":
        success = tv.channel_up()
        if success:
            print("✓ Channel up")
        sys.exit(0 if success else 1)
    
    elif command == "ch_down":
        success = tv.channel_down()
        if success:
            print("✓ Channel down")
        sys.exit(0 if success else 1)
    
    elif command == "ch":
        if len(sys.argv) < 3:
            print("ERROR: Channel number required")
            print("Usage: python vizio_control.py ch <channel_number>")
            print("Example: python vizio_control.py ch 125")
            sys.exit(1)
        
        channel = sys.argv[2]
        success = tv.send_channel(channel)
        if success:
            print(f"✓ Changed to channel {channel}")
        sys.exit(0 if success else 1)
    
    elif command == "apps":
        apps = tv.list_available_apps()
        print("Available apps to launch:")
        for app in apps:
            print(f"  - {app}")
        print("\nUsage: python vizio_control.py <tv_ip> app <app_name>")
        print("Example: python vizio_control.py 192.168.4.31 app Netflix")
        sys.exit(0)
    
    elif command == "app":
        if len(sys.argv) < 4:
            print("ERROR: App name required")
            print("Usage: python vizio_control.py <tv_ip> app <app_name>")
            print("Run 'apps' command to see available apps")
            sys.exit(1)
        
        app_name = sys.argv[3]
        success = tv.launch_app(app_name)
        if success:
            print(f"✓ Launched app: {app_name}")
        sys.exit(0 if success else 1)
    
    else:
        print(f"ERROR: Unknown command '{command}'\n")
        show_help()
        sys.exit(1)

if __name__ == "__main__":
    main()
