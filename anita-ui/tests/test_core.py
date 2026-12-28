import ast
import base64
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from core import downloader, i18n, paths, patten_sync, ping, self_update, shapes, subscription, updater, version, vpn


class TestSubscriptionParser(unittest.TestCase):
    def test_vless_tcp_reality(self):
        uri = (
            "vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443"
            "?encryption=none&flow=xtls-rprx-vision&security=reality"
            "&sni=example.com&fp=chrome&pbk=PUBKEY&sid=abcd&spx=%2F#NL%20Reality"
        )
        srv = subscription.parse_vless(uri)
        self.assertEqual(srv["type"], "vless")
        self.assertEqual(srv["tag"], "NL Reality")
        self.assertEqual(srv["flow"], "xtls-rprx-vision")
        self.assertTrue(srv["tls"]["reality"]["enabled"])
        self.assertEqual(srv["tls"]["reality"]["public_key"], "PUBKEY")
        self.assertEqual(srv["tls"]["reality"]["short_id"], "abcd")
        self.assertEqual(srv["tls"]["reality"]["spider_x"], "/")

    def test_query_preserves_plus_and_single_unquote(self):
        uri = (
            "vless://uid@1.2.3.4:443?security=reality&pbk=abc+def/ghi=&sid=01&sni=s.com"
            "&type=ws&path=%2Fws%252Ftest&insecure=1#Plus"
        )
        srv = subscription.parse_vless(uri)
        self.assertEqual(srv["tls"]["reality"]["public_key"], "abc+def/ghi=")
        self.assertEqual(srv["transport"]["path"], "/ws%2Ftest")
        self.assertTrue(srv["tls"]["insecure"])

        hy2 = subscription.parse_hysteria2(
            "hy2://p@ss@hy.example.com:20000-30000?sni=hy.example.com&obfs=salamander"
            "&obfs-password=a+b%2520c&allowInsecure=1&pinSHA256=DE:AD:BE:EF#HY2"
        )
        self.assertEqual(hy2["password"], "p@ss")
        self.assertEqual(hy2["server"], "hy.example.com")
        self.assertEqual(hy2["server_port"], 20000)
        self.assertEqual(hy2["server_ports"], ["20000:30000"])
        self.assertEqual(hy2["obfs"]["password"], "a+b%20c")
        self.assertTrue(hy2["tls"]["insecure"])
        self.assertEqual(hy2["tls"]["pin_sha256"], "DE:AD:BE:EF")

    def test_vless_ws_tls_no_forced_flow_and_patten_ciphersuites(self):
        uri = (
            "vless://11111111-1111-1111-1111-111111111111@cdn.example.com:443"
            "?type=ws&security=tls&sni=cdn.example.com&host=cdn.example.com"
            "&path=%2Fws&alpn=h2,http/1.1&cipherSuites=TLS_AES_128_GCM_SHA256#WS-Node"
        )
        srv = subscription.parse_vless(uri)
        self.assertNotIn("flow", srv)
        self.assertEqual(srv["transport"]["type"], "ws")
        self.assertEqual(srv["transport"]["path"], "/ws")
        self.assertEqual(srv["transport"]["headers"]["Host"], "cdn.example.com")
        self.assertEqual(srv["tls"]["alpn"], ["h2", "http/1.1"])
        self.assertEqual(srv["tls"]["cipher_suites"], "TLS_AES_128_GCM_SHA256")

    def test_vless_grpc_httpupgrade_xhttp(self):
        grpc = subscription.parse_vless(
            "vless://uid@host.com:443?type=grpc&security=tls&serviceName=mygrpc&mode=multi#G"
        )
        self.assertEqual(grpc["transport"]["type"], "grpc")
        self.assertEqual(grpc["transport"]["service_name"], "mygrpc")
        self.assertEqual(grpc["transport"]["mode"], "multi")

        hu = subscription.parse_vless(
            "vless://uid@host.com:443?type=httpupgrade&security=tls&path=%2Fup&host=up.host.com#H"
        )
        self.assertEqual(hu["transport"]["type"], "httpupgrade")
        self.assertEqual(hu["transport"]["path"], "/up")
        self.assertEqual(hu["transport"]["host"], "up.host.com")

        xh = subscription.parse_vless(
            "vless://uid@host.com:443?type=xhttp&security=tls&path=%2Fxh&host=xh.host.com&mode=packet-up#X"
        )
        self.assertEqual(xh["transport"]["type"], "xhttp")
        self.assertEqual(xh["transport"]["mode"], "packet-up")

    def test_vmess_ws_tls_and_trailing_slash(self):
        payload = {
            "add": "[2001:db8::1]",
            "port": 443,
            "id": "22222222-2222-2222-2222-222222222222",
            "aid": 0,
            "scy": "chacha20-poly1305",
            "net": "ws",
            "host": "vm.example.com",
            "path": "/vm",
            "tls": "tls",
            "sni": "vm.example.com",
            "ps": "VMess-WS",
        }
        b64 = base64.b64encode(json.dumps(payload).encode()).decode()
        srv = subscription.parse_vmess(f"vmess://{b64}/")
        self.assertEqual(srv["type"], "vmess")
        self.assertEqual(srv["server"], "2001:db8::1")
        self.assertEqual(srv["security"], "chacha20-poly1305")
        self.assertEqual(srv["transport"]["type"], "ws")
        self.assertTrue(srv["tls"]["enabled"])

    def test_trojan_ws_and_ss_hy2_tuic(self):
        tr = subscription.parse_trojan(
            "trojan://p@ssword@tr.example.com:443?type=ws&path=%2Ft&host=tr.example.com#TR"
        )
        self.assertEqual(tr["type"], "trojan")
        self.assertEqual(tr["password"], "p@ssword")
        self.assertEqual(tr["server"], "tr.example.com")
        self.assertEqual(tr["transport"]["type"], "ws")

        ss_b64 = base64.b64encode(b"aes-128-gcm:pass").decode().replace("=", "%3D")
        ss = subscription.parse_ss(f"ss://{ss_b64}@1.2.3.4:8388?plugin=obfs-local#SS")
        self.assertEqual(ss["type"], "shadowsocks")
        self.assertEqual(ss["method"], "aes-128-gcm")
        self.assertEqual(ss["password"], "pass")
        self.assertEqual(ss["plugin"], "obfs-local")

        ss2022 = subscription.parse_ss("ss://2022-blake3-aes-128-gcm:k1%3Ak2@1.2.3.4:8388#SS22")
        self.assertEqual(ss2022["password"], "k1:k2")

        hy2 = subscription.parse_hysteria2(
            "hy2://mypw@hy.example.com:8443?sni=hy.example.com&obfs=salamander&obfs-password=opw"
            "&mport=20000-30000,40000-50000#HY2"
        )
        self.assertEqual(hy2["type"], "hysteria2")
        self.assertEqual(hy2["obfs"]["type"], "salamander")
        self.assertEqual(hy2["obfs"]["password"], "opw")
        self.assertEqual(hy2["server_ports"], ["20000:30000", "40000:50000"])

        tuic = subscription.parse_tuic(
            "tuic://uuid123:pw123@tuic.example.com:443?sni=tuic.example.com&alpn=h3&allowInsecure=1#TUIC"
        )
        self.assertEqual(tuic["type"], "tuic")
        self.assertEqual(tuic["uuid"], "uuid123")
        self.assertEqual(tuic["tls"]["alpn"], ["h3"])
        self.assertTrue(tuic["tls"]["insecure"])

    def test_bom_and_base64_singbox_json(self):
        bom_uri = "\ufeffvless://uid@1.2.3.4:443?security=tls&sni=a.com#BOM"
        nodes = subscription.parse_raw_text(bom_uri)
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["tag"], "BOM")

        sb_json = json.dumps({
            "outbounds": [{"type": "hysteria2", "tag": "H1", "server": "h.com", "server_port": 443}]
        })
        self.assertEqual(len(subscription.parse_raw_text("\ufeff" + sb_json)), 1)
        sb_b64 = base64.b64encode(sb_json.encode()).decode()
        self.assertEqual(len(subscription.parse_raw_text(sb_b64)), 1)

    def test_clash_yaml_and_error_isolation(self):
        if subscription.yaml is None:
            self.skipTest("PyYAML not installed in headless environment")
        yaml_text = """
proxies:
  - name: Bad-Node
    type: vless
    server: 1.2.3.4
    port: null
  - name: Clash-VLESS
    type: vless
    server: 1.2.3.4
    port: 443
    uuid: u-1
    tls: true
    network: ws
    alpn: h2
    reality-opts:
      public-key: PK
      short-id: 12345678
    ws-opts:
      path: /c
      headers:
        Host: example.com
"""
        nodes = subscription.parse_raw_text(yaml_text)
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["transport"]["type"], "ws")
        self.assertEqual(nodes[0]["tls"]["alpn"], ["h2"])
        self.assertEqual(nodes[0]["tls"]["reality"]["short_id"], "12345678")

    def test_atomic_save_and_corrupt_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_file = os.path.join(tmp, "servers.json")
            with patch.object(subscription, "DATA_FILE", data_file):
                subscription.save_servers(
                    "https://example.com/sub",
                    [],
                    subscriptions=[{
                        "id": "sub_1",
                        "name": "Test",
                        "url": "https://example.com/sub",
                        "servers": [{"type": "vless", "tag": "N1", "server": "1.2.3.4", "server_port": 443}],
                        "enabled": True,
                    }],
                )
                loaded = subscription.load_servers()
                self.assertEqual(len(loaded["subscriptions"]), 1)

                with open(data_file, "w", encoding="utf-8") as f:
                    f.write("{corrupt json")
                recovered = subscription.load_servers()
                self.assertEqual(recovered["subscriptions"], [])
                backups = [n for n in os.listdir(tmp) if n.startswith("servers.json.corrupt.")]
                self.assertEqual(len(backups), 1)


class TestVPNConfigGeneration(unittest.TestCase):
    def setUp(self):
        self.mgr = vpn.VPNManager(register_atexit=False)

    def test_xray_ws_omits_flow_and_allowinsecure_keeps_ciphersuites(self):
        srv = subscription.parse_vless(
            "vless://uid@cdn.example.com:443?type=ws&security=tls&sni=cdn.example.com"
            "&path=%2Fws&host=cdn.example.com&cipherSuites=TLS_AES_128_GCM_SHA256"
        )
        cfg = self.mgr.generate_xray_config(srv, routing_mode="global", enable_fragment=True)
        out = cfg["outbounds"][0]
        settings = out["settings"]
        self.assertNotIn("vnext", settings)
        self.assertEqual(settings["address"], "cdn.example.com")
        self.assertEqual(settings["port"], 443)
        self.assertEqual(settings["id"], "uid")
        self.assertEqual(settings["encryption"], "none")
        self.assertNotIn("flow", settings)
        self.assertEqual(out["streamSettings"]["network"], "ws")
        self.assertEqual(out["streamSettings"]["wsSettings"]["path"], "/ws")
        self.assertEqual(out["streamSettings"]["wsSettings"]["host"], "cdn.example.com")
        self.assertNotIn("allowInsecure", out["streamSettings"]["tlsSettings"])
        self.assertEqual(out["streamSettings"]["tlsSettings"]["cipherSuites"], "TLS_AES_128_GCM_SHA256")
        self.assertEqual(out["streamSettings"]["sockopt"]["dialerProxy"], "fragment")
        self.assertTrue(any(o.get("tag") == "fragment" for o in cfg["outbounds"]))

    def test_xray_omits_flow_when_security_none_or_tcp_http(self):
        srv_plain = {
            "type": "vless",
            "server": "1.2.3.4",
            "server_port": 80,
            "uuid": "uid",
            "flow": "xtls-rprx-vision",
            "transport": {"type": "tcp"},
        }
        cfg_plain = self.mgr.generate_xray_config(srv_plain)
        plain_settings = cfg_plain["outbounds"][0]["settings"]
        self.assertNotIn("vnext", plain_settings)
        self.assertNotIn("flow", plain_settings)

        srv_http = {
            "type": "vless",
            "server": "1.2.3.4",
            "server_port": 443,
            "uuid": "uid",
            "flow": "xtls-rprx-vision",
            "transport": {"type": "tcp", "header_type": "http", "path": "/"},
            "tls": {"enabled": True, "server_name": "a.com"},
        }
        cfg_http = self.mgr.generate_xray_config(srv_http)
        http_settings = cfg_http["outbounds"][0]["settings"]
        self.assertNotIn("vnext", http_settings)
        self.assertNotIn("flow", http_settings)

    def test_xray_transports_grpc_httpupgrade_xhttp(self):
        for net, key in (("grpc", "grpcSettings"), ("httpupgrade", "httpupgradeSettings"), ("xhttp", "xhttpSettings")):
            srv = {
                "type": "vless",
                "server": "h.example.com",
                "server_port": 443,
                "uuid": "uid",
                "transport": {"type": net, "path": "/p", "host": "h.example.com", "service_name": "svc", "mode": "auto"},
                "tls": {"enabled": True, "server_name": "h.example.com"},
            }
            cfg = self.mgr.generate_xray_config(srv)
            ss = cfg["outbounds"][0]["streamSettings"]
            self.assertEqual(ss["network"], net)
            self.assertIn(key, ss)

    def test_xray_reality_with_vision_flow(self):
        srv = subscription.parse_vless(
            "vless://uid@1.2.3.4:443?security=reality&flow=xtls-rprx-vision&pbk=K&sid=S&sni=www.example.com"
        )
        cfg = self.mgr.generate_xray_config(srv)
        out = cfg["outbounds"][0]
        settings = out["settings"]
        self.assertNotIn("vnext", settings)
        self.assertEqual(settings["address"], "1.2.3.4")
        self.assertEqual(settings["port"], 443)
        self.assertEqual(settings["id"], "uid")
        self.assertEqual(settings["encryption"], "none")
        self.assertEqual(settings["flow"], "xtls-rprx-vision")
        self.assertEqual(out["streamSettings"]["security"], "reality")
        self.assertEqual(out["streamSettings"]["realitySettings"]["publicKey"], "K")

    def test_xray_flat_outbounds_vmess_trojan_shadowsocks(self):
        vmess = {
            "type": "vmess",
            "server": "vm.example.com",
            "server_port": 443,
            "uuid": "22222222-2222-2222-2222-222222222222",
            "alter_id": 0,
            "security": "chacha20-poly1305",
            "tls": {"enabled": True, "server_name": "vm.example.com"},
        }
        vm_out = self.mgr.generate_xray_config(vmess)["outbounds"][0]
        self.assertNotIn("vnext", vm_out["settings"])
        self.assertNotIn("servers", vm_out["settings"])
        self.assertNotIn("alterId", vm_out["settings"])
        self.assertEqual(vm_out["settings"], {
            "address": "vm.example.com",
            "port": 443,
            "id": "22222222-2222-2222-2222-222222222222",
            "security": "chacha20-poly1305",
        })

        trojan = {
            "type": "trojan",
            "server": "tr.example.com",
            "server_port": 443,
            "password": "secret",
            "tls": {"enabled": True, "server_name": "tr.example.com"},
        }
        tr_out = self.mgr.generate_xray_config(trojan)["outbounds"][0]
        self.assertNotIn("vnext", tr_out["settings"])
        self.assertNotIn("servers", tr_out["settings"])
        self.assertEqual(tr_out["settings"], {
            "address": "tr.example.com",
            "port": 443,
            "password": "secret",
        })
        self.assertIn("streamSettings", tr_out)

        ss = {
            "type": "shadowsocks",
            "server": "ss.example.com",
            "server_port": 8388,
            "method": "aes-256-gcm",
            "password": "pw",
        }
        ss_out = self.mgr.generate_xray_config(ss)["outbounds"][0]
        self.assertNotIn("vnext", ss_out["settings"])
        self.assertNotIn("servers", ss_out["settings"])
        self.assertEqual(ss_out["settings"], {
            "address": "ss.example.com",
            "port": 8388,
            "method": "aes-256-gcm",
            "password": "pw",
        })

    def test_singbox_proxy_config_for_hysteria2_and_tuic_and_metadata_strip(self):
        hy2 = subscription.parse_hysteria2(
            "hy2://pw@hy.example.com:443?sni=hy.example.com&mport=20000-30000,40000-50000&pinSHA256=ABC"
        )
        cfg = self.mgr.generate_singbox_proxy_config(hy2, routing_mode="bypass_iran")
        out = cfg["outbounds"][0]
        self.assertEqual(out["type"], "hysteria2")
        self.assertEqual(out["server_ports"], ["20000:30000", "40000:50000"])
        self.assertNotIn("server_port", out)
        self.assertEqual(out["tls"]["certificate_public_key_sha256"], ["ABC"])
        self.assertEqual(cfg["route"]["default_domain_resolver"], "dns-local")
        dns_local = next(s for s in cfg["dns"]["servers"] if s["tag"] == "dns-local")
        self.assertNotIn("detour", dns_local)
        self.assertTrue(any(r.get("server") == "dns-local" for r in cfg["dns"].get("rules", [])))

        tuic = subscription.parse_tuic("tuic://u:p@t.example.com:443?sni=t.example.com")
        cfg2 = self.mgr.generate_singbox_proxy_config(tuic)
        self.assertEqual(cfg2["outbounds"][0]["type"], "tuic")

        custom = {
            "type": "custom_proto",
            "server": "1.2.3.4",
            "sub_id": "s1",
            "sub_name": "Sub",
            "full_display_tag": "[Sub] X",
            "raw_uri": "custom://...",
        }
        cfg3 = self.mgr.generate_singbox_proxy_config(custom)
        for bad_key in ("sub_id", "sub_name", "full_display_tag", "raw_uri"):
            self.assertNotIn(bad_key, cfg3["outbounds"][0])

        with self.assertRaises(ValueError):
            self.mgr.generate_singbox_proxy_config({"type": "wireguard", "server": "1.2.3.4"})

    def test_singbox_tun_config_sniff_order_and_ipv6_bypass(self):
        cfg = self.mgr.generate_singbox_tun_config(
            server_ip=["1.2.3.4", "2001:db8::1", "..."],
            routing_mode="bypass_iran",
            server_host="vpn.example.com",
        )
        rules = cfg["route"]["rules"]
        self.assertEqual(rules[0], {"action": "sniff"})
        self.assertEqual(rules[1], {"protocol": "dns", "action": "hijack-dns"})

        dns_local = next(s for s in cfg["dns"]["servers"] if s["tag"] == "dns-local")
        self.assertNotIn("detour", dns_local)
        self.assertEqual(cfg["route"]["default_domain_resolver"], "dns-local")
        self.assertTrue(any(r.get("server") == "dns-local" for r in cfg["dns"].get("rules", [])))
        self.assertIn({"domain": ["vpn.example.com"], "server": "dns-local"}, cfg["dns"]["rules"])

        cfg_ip = self.mgr.generate_singbox_tun_config(server_ip=["1.2.3.4"], server_host="1.2.3.4")
        self.assertFalse(any("domain" in r for r in cfg_ip["dns"].get("rules", [])))

        proc_rule = next(r for r in rules if "process_name" in r)
        self.assertIn("PattN.exe", proc_rule["process_name"])
        self.assertIn("aether.exe", proc_rule["process_name"])
        self.assertNotIn("python.exe", proc_rule["process_name"])

        ip_rule = next(r for r in rules if "ip_cidr" in r)
        self.assertEqual(ip_rule["ip_cidr"], ["1.2.3.4/32", "2001:db8::1/128"])

    def test_aether_parsing_command_and_bridge_config(self):
        s_masque = subscription.parse_aether("aether://masque?scan=verified#TestMasque")
        self.assertEqual(s_masque["type"], "aether")
        self.assertEqual(s_masque["tag"], "TestMasque")
        self.assertEqual(s_masque["aether_mode"], "masque")
        self.assertEqual(s_masque["aether_scan"], "verified")
        self.assertEqual(s_masque["aether_transport"], "h3")
        self.assertEqual(s_masque["endpoint"], "")

        s_gool = subscription.parse_aether("aether://gool?scan=ironclad&peer=162.159.192.1:2408&h2=1&noize=gfw")
        self.assertEqual(s_gool["type"], "aether")
        self.assertEqual(s_gool["aether_mode"], "gool")
        self.assertEqual(s_gool["aether_scan"], "ironclad")
        self.assertEqual(s_gool["aether_transport"], "h2")
        self.assertEqual(s_gool["aether_noize"], "gfw")
        self.assertEqual(s_gool["endpoint"], "162.159.192.1:2408")
        self.assertEqual(s_gool["server"], "162.159.192.1:2408")

        s_mim = subscription.parse_aether("aether://mim?scan=turbo")
        self.assertEqual(s_mim["aether_mode"], "mim")
        s_wg = subscription.parse_aether("aether://wireguard?scan=thorough&noize=aggressive")
        self.assertEqual(s_wg["aether_mode"], "wg")
        self.assertEqual(s_wg["aether_noize"], "aggressive")

        s_ep_host = subscription.parse_aether("aether://162.159.192.1:2408?mode=gool&scan=turbo")
        self.assertEqual(s_ep_host["aether_mode"], "gool")
        self.assertEqual(s_ep_host["aether_scan"], "turbo")
        self.assertEqual(s_ep_host["endpoint"], "162.159.192.1:2408")

        parsed_list = subscription.parse_raw_text("aether://masque?scan=balanced#FromRaw")
        self.assertEqual(len(parsed_list), 1)
        self.assertEqual(parsed_list[0]["type"], "aether")

        s_default = subscription.create_aether_server(mode="unknown", scan="bogus")
        self.assertEqual(s_default["aether_mode"], "masque")
        self.assertEqual(s_default["aether_scan"], "balanced")

        cmd = self.mgr.build_aether_command(s_gool, bind_addr="127.0.0.1:10818", enable_fragment=True)
        self.assertTrue(cmd[0].lower().endswith("aether.exe"))
        self.assertEqual(
            cmd[1:],
            [
                "--bind", "127.0.0.1:10818", "--gool", "-4", "--h2",
                "--scan", "ironclad", "--peer", "162.159.192.1:2408",
                "--noize", "gfw", "--fragment",
            ],
        )

        cmd_m = self.mgr.build_aether_command(s_masque)
        self.assertIn("--masque", cmd_m)
        self.assertIn("-4", cmd_m)
        self.assertIn("--h3", cmd_m)
        self.assertIn("--scan", cmd_m)
        self.assertIn("verified", cmd_m)
        self.assertNotIn("--peer", cmd_m)
        self.assertNotIn("--endpoint", cmd_m)
        self.assertNotIn("--fragment", cmd_m)

        cmd_wg = self.mgr.build_aether_command(s_wg)
        self.assertIn("--wg", cmd_wg)
        self.assertNotIn("--h3", cmd_wg)
        self.assertNotIn("--h2", cmd_wg)

        bridge = self.mgr.generate_aether_bridge_singbox_config(aether_port=10818, routing_mode="bypass_iran")
        proxy_ob = bridge["outbounds"][0]
        self.assertEqual(proxy_ob, {"type": "socks", "tag": "proxy", "server": "127.0.0.1", "server_port": 10818})
        in_ports = {ib["listen_port"] for ib in bridge["inbounds"]}
        self.assertEqual(in_ports, {10808, 10809})
        self.assertTrue(any(r.get("domain_suffix") == [".ir"] for r in bridge["route"]["rules"]))

    def test_xray_mux_and_udp_noise_settings(self):
        ws_srv = subscription.parse_vless("vless://uid@1.2.3.4:443?security=tls&type=ws&path=/ws&sni=cdn.example.com#WS")
        vis_srv = subscription.parse_vless(
            "vless://uid@1.2.3.4:443?security=reality&flow=xtls-rprx-vision&pbk=PUB&sid=ab&sni=ex.com#Vis"
        )

        # Mux enabled on WS, skipped on Vision flow
        cfg_ws_mux = self.mgr.generate_xray_config(ws_srv, enable_mux=True)
        self.assertEqual(cfg_ws_mux["outbounds"][0]["mux"]["enabled"], True)
        self.assertEqual(cfg_ws_mux["outbounds"][0]["mux"]["xudpProxyUDP443"], "reject")

        cfg_vis_mux = self.mgr.generate_xray_config(vis_srv, enable_mux=True)
        self.assertNotIn("mux", cfg_vis_mux["outbounds"][0])

        # Noise alone creates 'noise' freedom outbound + dialerProxy='noise'
        cfg_noise = self.mgr.generate_xray_config(ws_srv, enable_noise=True)
        self.assertEqual(cfg_noise["outbounds"][0]["streamSettings"]["sockopt"]["dialerProxy"], "noise")
        noise_ob = next(o for o in cfg_noise["outbounds"] if o.get("tag") == "noise")
        self.assertEqual(noise_ob["settings"]["noises"][0]["type"], "rand")

        # Noise + Fragment embeds 'noises' inside 'fragment' outbound
        cfg_both = self.mgr.generate_xray_config(ws_srv, enable_fragment=True, enable_noise=True)
        self.assertEqual(cfg_both["outbounds"][0]["streamSettings"]["sockopt"]["dialerProxy"], "fragment")
        frag_ob = next(o for o in cfg_both["outbounds"] if o.get("tag") == "fragment")
        self.assertIn("fragment", frag_ob["settings"])
        self.assertIn("noises", frag_ob["settings"])
        self.assertFalse(any(o.get("tag") == "noise" for o in cfg_both["outbounds"]))

    def test_fragment_presets_and_xray_config_override(self):
        self.assertEqual(
            subscription.resolve_fragment_config({"fragment_preset": "standard"}),
            {"packets": "tlshello", "length": "100-200", "interval": "10-20"},
        )
        self.assertEqual(
            subscription.resolve_fragment_config({"fragment_preset": "aggressive"}),
            {"packets": "tlshello", "length": "10-20", "interval": "10-20"},
        )
        self.assertEqual(
            subscription.resolve_fragment_config({"fragment_preset": "extreme"}),
            {"packets": "1-3", "length": "10-20", "interval": "5-10"},
        )
        self.assertEqual(
            subscription.resolve_fragment_config({
                "fragment_preset": "custom",
                "fragment_packets": "1-5",
                "fragment_length": "20-40",
                "fragment_interval": "5-15",
            }),
            {"packets": "1-5", "length": "20-40", "interval": "5-15"},
        )
        self.assertEqual(
            subscription.resolve_fragment_config({"fragment_preset": "nonexistent"}),
            {"packets": "tlshello", "length": "100-200", "interval": "10-20"},
        )

        srv = subscription.parse_vless("vless://uid@1.2.3.4:443?security=tls&type=ws&path=/ws&sni=cdn.example.com#WS")
        frag_cfg = subscription.resolve_fragment_config({"fragment_preset": "extreme"})
        cfg = self.mgr.generate_xray_config(srv, enable_fragment=True, fragment_config=frag_cfg)
        frag_ob = next(o for o in cfg["outbounds"] if o.get("tag") == "fragment")
        self.assertEqual(
            frag_ob["settings"]["fragment"],
            {"packets": "1-3", "length": "10-20", "interval": "5-10"},
        )

    def test_raw_xray_json_passthrough_preserves_fragment_and_routing(self):
        raw_xray = {
            "remarks": "Shutdown-Custom",
            "inbounds": [{"tag": "old-socks", "port": 10808, "listen": "127.0.0.1", "protocol": "socks"}],
            "outbounds": [
                {
                    "tag": "proxy",
                    "protocol": "vless",
                    "settings": {"address": "203.0.113.10", "port": 8443, "id": "abc", "encryption": "none"},
                    "streamSettings": {"network": "tcp", "security": "tls", "sockopt": {"dialerProxy": "frag"}},
                },
                {
                    "tag": "frag",
                    "protocol": "freedom",
                    "settings": {"fragment": {"packets": "1-3", "length": "5-10", "interval": "5"}},
                },
            ],
            "routing": {"domainStrategy": "AsIs", "rules": [{"type": "field", "ip": ["geoip:ir"], "outboundTag": "direct"}]},
        }
        parsed = subscription.parse_raw_text(json.dumps(raw_xray))
        self.assertEqual(len(parsed), 1)
        srv = parsed[0]
        self.assertEqual(srv["type"], "xray_json")
        self.assertEqual(srv["tag"], "Shutdown-Custom")
        self.assertEqual(srv["server"], "203.0.113.10")
        self.assertEqual(srv["server_port"], 8443)

        prepared = self.mgr.prepare_raw_xray_config(srv)
        in_ports = [ib["port"] for ib in prepared["inbounds"]]
        self.assertEqual(in_ports, [10808, 10809])
        self.assertEqual(prepared["outbounds"][0]["streamSettings"]["sockopt"]["dialerProxy"], "frag")
        self.assertEqual(prepared["outbounds"][1]["settings"]["fragment"]["packets"], "1-3")
        self.assertEqual(prepared["routing"]["domainStrategy"], "AsIs")
        # Original raw_config not mutated
        self.assertEqual(len(srv["raw_config"]["inbounds"]), 1)

        with self.assertRaises(ValueError):
            self.mgr.prepare_raw_xray_config({"type": "xray_json", "raw_config": {}})

    def test_patten_db_sync_fresh_and_existing_schema(self):
        import sqlite3

        vless_srv = subscription.parse_vless(
            "vless://11111111-1111-1111-1111-111111111111@1.2.3.4:443"
            "?encryption=none&flow=xtls-rprx-vision&security=reality"
            "&sni=example.com&fp=chrome&pbk=PUBKEY&sid=abcd&spx=%2F&alpn=h2,http/1.1#NL-Reality"
        )
        vmess_srv = subscription.parse_vless(
            "vless://22222222-2222-2222-2222-222222222222@5.6.7.8:443"
            "?security=tls&type=ws&path=%2Fws&host=cdn.example.com&sni=cdn.example.com"
            "&cipherSuites=TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256#WS-CS"
        )
        vmess_srv["type"] = "vmess"
        vmess_srv["alter_id"] = 2
        vmess_srv["security"] = "aes-128-gcm"
        trojan_srv = subscription.parse_trojan("trojan://secret@9.9.9.9:443?sni=t.example.com#Tr")
        ss_srv = subscription.parse_ss("ss://YWVzLTEyOC1nY206cGFzcw==@8.8.8.8:8388#SS")
        hy2_srv = subscription.parse_hysteria2("hysteria2://hy2pw@7.7.7.7:443?sni=h.example.com&obfs=salamander&obfs-password=opw&mport=20000-30000#Hy2")
        tuic_srv = subscription.parse_tuic("tuic://33333333-3333-3333-3333-333333333333:tpw@6.6.6.6:443?sni=u.example.com&alpn=h3#Tuic")
        aether_srv = subscription.create_aether_server(mode="masque", scan="balanced")
        raw_xray = subscription.parse_raw_text(json.dumps({
            "remarks": "RawShutdown",
            "outbounds": [{"protocol": "freedom", "tag": "direct"}],
        }))[0]

        payload = {
            "subscriptions": [
                {
                    "id": "sub_1",
                    "name": "Main Sub",
                    "url": "https://example.com/sub",
                    "enabled": True,
                    "servers": [vless_srv, vmess_srv, trojan_srv, ss_srv, hy2_srv, tuic_srv, raw_xray],
                },
                {
                    "id": "aether_emergency",
                    "name": "Aether Emergency",
                    "url": "aether://masque?scan=balanced",
                    "enabled": True,
                    "servers": [aether_srv],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as tmp:
            ok, count, msg = patten_sync.sync_to_patten_db(tmp, payload)
            self.assertTrue(ok, msg)
            self.assertEqual(count, 7)  # aether skipped cleanly

            gui_dir = os.path.join(tmp, "guiConfigs")
            db_path = os.path.join(gui_dir, "guiNDB.db")
            self.assertTrue(os.path.isfile(db_path))

            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            subs = conn.execute("SELECT * FROM SubItem").fetchall()
            self.assertEqual(len(subs), 1)
            self.assertEqual(subs[0]["Remarks"], "Main Sub")

            profs = {r["Remarks"]: dict(r) for r in conn.execute("SELECT * FROM ProfileItem").fetchall()}
            self.assertEqual(len(profs), 7)

            # VLESS + Reality
            p_vless = profs["NL-Reality"]
            self.assertEqual(p_vless["ConfigType"], 5)
            self.assertEqual(p_vless["Password"], "11111111-1111-1111-1111-111111111111")
            self.assertEqual(p_vless["StreamSecurity"], "reality")
            self.assertEqual(p_vless["PublicKey"], "PUBKEY")
            self.assertEqual(p_vless["Sni"], "example.com")
            self.assertEqual(p_vless["Alpn"], "h2,http/1.1")
            self.assertEqual(json.loads(p_vless["ProtoExtra"])["Flow"], "xtls-rprx-vision")

            # VMess + WS
            p_vmess = profs["WS-CS"]
            self.assertEqual(p_vmess["ConfigType"], 1)
            self.assertEqual(p_vmess["Network"], "ws")
            self.assertEqual(json.loads(p_vmess["TransportExtra"])["Path"], "/ws")
            self.assertEqual(json.loads(p_vmess["ProtoExtra"])["VmessSecurity"], "aes-128-gcm")

            # Trojan, SS, Hy2, TUIC
            self.assertEqual(profs["Tr"]["ConfigType"], 6)
            self.assertEqual(profs["SS"]["ConfigType"], 3)
            self.assertEqual(profs["Hy2"]["ConfigType"], 7)
            self.assertEqual(json.loads(profs["Hy2"]["ProtoExtra"])["SalamanderPass"], "opw")
            self.assertEqual(profs["Tuic"]["ConfigType"], 8)
            self.assertEqual(profs["Tuic"]["Username"], "33333333-3333-3333-3333-333333333333")

            # Raw Xray JSON custom file written
            p_raw = profs["RawShutdown"]
            self.assertEqual(p_raw["ConfigType"], 2)
            self.assertEqual(p_raw["CoreType"], 2)
            self.assertTrue(os.path.isfile(os.path.join(gui_dir, p_raw["Address"])))

            # Simulate existing PattN DB with extra CipherSuites column + manual user profile
            conn.execute("ALTER TABLE ProfileItem ADD COLUMN CipherSuites TEXT")
            conn.execute(
                "INSERT INTO ProfileItem (IndexId, ConfigType, Remarks, Address, Port) "
                "VALUES ('user_manual_1', 5, 'MyManualNode', '10.0.0.1', 443)"
            )
            conn.commit()
            conn.close()

            # Re-sync with fewer servers: stale anita_srv_* removed, manual preserved, CipherSuites written
            payload2 = {
                "subscriptions": [
                    {
                        "id": "sub_1",
                        "name": "Main Sub",
                        "url": "https://example.com/sub",
                        "enabled": True,
                        "servers": [vmess_srv],
                    }
                ]
            }
            ok2, count2, msg2 = patten_sync.sync_to_patten_db(tmp, payload2)
            self.assertTrue(ok2, msg2)
            self.assertEqual(count2, 1)

            conn2 = sqlite3.connect(db_path)
            conn2.row_factory = sqlite3.Row
            profs2 = {r["Remarks"]: dict(r) for r in conn2.execute("SELECT * FROM ProfileItem").fetchall()}
            conn2.close()
            self.assertEqual(set(profs2.keys()), {"MyManualNode", "WS-CS"})
            self.assertEqual(profs2["MyManualNode"]["IndexId"], "user_manual_1")
            self.assertEqual(profs2["WS-CS"]["CipherSuites"], "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256")


class TestPingHelpers(unittest.TestCase):
    def test_empty_host_and_unique_keys_and_udp_skip(self):
        self.assertEqual(ping.tcp_ping("", 443), -1)
        self.assertEqual(ping.tcp_ping("   ", 443), -1)

        s1 = {"sub_id": "a", "tag": "Same", "type": "hysteria2", "server": "1.2.3.4", "server_port": 443}
        s2 = {"sub_id": "b", "tag": "Same", "type": "tuic", "server": "5.6.7.8", "server_port": 443}
        s3 = {"sub_id": "c", "tag": "Aether", "type": "aether", "server": "cloudflare-warp", "server_port": 443}
        s4 = {"sub_id": "d", "tag": "RawXray", "type": "xray_json", "server": "custom-xray", "server_port": 443}
        self.assertNotEqual(ping.get_server_key(s1), ping.get_server_key(s2))
        results = ping.ping_servers([s1, s2, s3, s4])
        self.assertEqual(results[ping.get_server_key(s1)], -1)
        self.assertEqual(results[ping.get_server_key(s2)], -1)
        self.assertEqual(results[ping.get_server_key(s3)], -1)
        self.assertEqual(results[ping.get_server_key(s4)], -1)


class TestUpdaterPathsAndI18n(unittest.TestCase):
    def test_updater_targets_patten_and_version_ordering(self):
        self.assertTrue(updater.CURRENT_VERSION.startswith("v"))
        self.assertEqual(updater.GITHUB_UPSTREAM_REPO, "patterniha/PattN")
        self.assertEqual(updater.PATTEN_UPSTREAM_REPO, "patterniha/PattN")
        u = updater.AutoUpdater()
        self.assertGreater(u.parse_version("8.0.6-P51"), u.parse_version("8.0.6-P50"))
        self.assertGreater(u.parse_version("v3.1.0"), u.parse_version("v3.0.1"))
        self.assertGreater(u.parse_version("v3.0.1"), u.parse_version("v3.0.1-beta.1"))
        self.assertGreater(u.parse_version("8.0.6-P51"), u.parse_version("8.0.6-P51-beta.1"))

    def test_check_app_self_update_strict_asset_match(self):
        u = updater.AutoUpdater()
        fake_rel = {
            "tag_name": "v9.9.9",
            "draft": False,
            "prerelease": False,
            "assets": [
                {"name": "v2rayN-windows-64.exe", "browser_download_url": "https://github.com/x/y/v2rayN.exe", "size": 100},
            ],
        }
        with patch.object(updater.SmartDownloader, "get_json_with_mirrors", return_value=fake_rel):
            res = u.check_app_self_update()
            self.assertFalse(res["update_available"])

        fake_rel["assets"].append({
            "name": "AnitaVPN_Setup_v9.9.9.exe",
            "browser_download_url": "https://github.com/asyralzibala-commits/v2rayN/releases/download/v9.9.9/AnitaVPN_Setup_v9.9.9.exe",
            "size": 20_000_000,
        })
        with patch.object(updater.SmartDownloader, "get_json_with_mirrors", return_value=fake_rel):
            res2 = u.check_app_self_update()
            self.assertTrue(res2["update_available"])

    def test_safe_replace_binary_rolls_back_on_replace_failure(self):
        u = updater.AutoUpdater()
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "xray.exe")
            new_bin = os.path.join(tmp, "xray_new.exe")
            with open(target, "wb") as f:
                f.write(b"old-binary")
            with open(new_bin, "wb") as f:
                f.write(b"new-binary")

            with patch("core.updater.os.replace", side_effect=OSError("locked")), \
                 patch("core.updater.time.sleep"):
                ok = u._safe_replace_binary(target, new_bin, "xray.exe")
            self.assertFalse(ok)
            self.assertTrue(os.path.exists(target))
            with open(target, "rb") as f:
                self.assertEqual(f.read(), b"old-binary")

    def test_safe_replace_binary_retries_on_transient_lock(self):
        u = updater.AutoUpdater()
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "xray.exe")
            new_bin = os.path.join(tmp, "xray_new.exe")
            with open(target, "wb") as f:
                f.write(b"old-binary")
            with open(new_bin, "wb") as f:
                f.write(b"new-binary")

            real_replace = os.replace
            calls = {"n": 0}

            def flaky_replace(src, dst):
                calls["n"] += 1
                if calls["n"] < 3:
                    raise OSError("transient lock")
                return real_replace(src, dst)

            with patch("core.updater.os.replace", side_effect=flaky_replace), \
                 patch("core.updater.time.sleep"):
                ok = u._safe_replace_binary(target, new_bin, "xray.exe")
            self.assertTrue(ok)
            self.assertEqual(calls["n"], 3)
            with open(target, "rb") as f:
                self.assertEqual(f.read(), b"new-binary")

    def test_get_json_with_mirrors_sends_no_cache_headers(self):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"tag_name": "v3.2.0", "assets": []}
        with patch.object(updater.SmartDownloader, "request_with_fallback", return_value=mock_resp) as mock_req:
            data = updater.SmartDownloader.get_json_with_mirrors("asyralzibala-commits/v2rayN", official_only=True)
        self.assertEqual(data["tag_name"], "v3.2.0")
        mock_req.assert_called_once()
        _, kwargs = mock_req.call_args
        headers = kwargs.get("headers") or {}
        self.assertEqual(headers.get("Cache-Control"), "no-cache")

    def test_launch_update_installer_generates_ps1_and_cmd_safely(self):
        u = updater.AutoUpdater()
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = os.path.join(tmp, "userdata")
            installer_path = os.path.join(tmp, "AnitaVPN_Update_Setup.exe")
            with open(installer_path, "wb") as f:
                f.write(b"MZ-fake-installer")

            with patch.object(updater, "get_data_dir", return_value=data_dir), \
                 patch("core.updater.subprocess.Popen") as mock_popen:
                ok = u.launch_update_installer(installer_path, target_version="v3.2.0")

            self.assertTrue(ok)
            ps1_path = os.path.join(tmp, "anita_updater.ps1")
            cmd_path = os.path.join(tmp, "anita_updater.cmd")
            self.assertTrue(os.path.isfile(ps1_path))
            self.assertTrue(os.path.isfile(cmd_path))

            with open(ps1_path, "r", encoding="utf-8-sig") as f:
                ps1_text = f.read()
            for needle in (
                "Start-Process",
                "-Wait",
                "ANITA_PARENT_PID",
                "ReadWrite",
                "'None'",
                "Stop-TargetProcesses",
                "ExitCode",
                "retrying once",
                "Relaunching Anita VPN",
                "ANITA_INSTALLER_PATH",
                "ANITA_CURRENT_EXE",
                "ANITA_TARGET_VERSION",
                "ANITA_TMP_DIR",
                "ANITA_LOG_FILE",
                "ANITA_INNO_LOG",
            ):
                self.assertIn(needle, ps1_text, f"Missing expected updater guard in ps1: {needle}")

            mock_popen.assert_called_once()
            args, kwargs = mock_popen.call_args
            self.assertEqual(args[0], ["cmd.exe", "/c", cmd_path])
            self.assertTrue(kwargs.get("close_fds"))
            env = kwargs.get("env") or {}
            for key in (
                "ANITA_INSTALLER_PATH",
                "ANITA_CURRENT_EXE",
                "ANITA_PARENT_PID",
                "ANITA_TARGET_VERSION",
                "ANITA_TMP_DIR",
                "ANITA_UPDATER_PS1",
                "ANITA_LOG_FILE",
                "ANITA_INNO_LOG",
            ):
                self.assertIn(key, env, f"Missing env var passed to updater: {key}")
            self.assertEqual(env["ANITA_INSTALLER_PATH"], os.path.abspath(installer_path))
            self.assertEqual(env["ANITA_TARGET_VERSION"], "v3.2.0")
            self.assertEqual(env["ANITA_TMP_DIR"], tmp)
            self.assertEqual(env["ANITA_UPDATER_PS1"], ps1_path)

    def test_smartdownloader_never_disables_system_proxy(self):
        mock_resp = MagicMock(status_code=200)
        mock_sess = MagicMock()
        mock_sess.request.return_value = mock_resp
        with patch.object(updater.SmartDownloader, "is_port_open", return_value=False), \
             patch.object(updater.SmartDownloader, "get_session", return_value=mock_sess):
            res = updater.SmartDownloader.request_with_fallback("GET", "https://example.com")
            self.assertIs(res, mock_resp)
        self.assertFalse(hasattr(updater, "set_windows_system_proxy"))

    def test_paths_prefers_patten_canonical_core_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            stale_xray = os.path.join(tmp, "patten", "xray.exe")
            patten_exe = os.path.join(tmp, "patten", "PattN.exe")
            xray_exe = os.path.join(tmp, "patten", "bin", "xray", "xray.exe")
            sb_exe = os.path.join(tmp, "patten", "bin", "sing_box", "sing-box.exe")
            aether_exe = os.path.join(tmp, "patten", "bin", "aether", "aether.exe")
            for f in (stale_xray, patten_exe, xray_exe, sb_exe, aether_exe):
                os.makedirs(os.path.dirname(f), exist_ok=True)
                open(f, "wb").close()

            with patch.object(paths, "get_base_dir", return_value=tmp), \
                 patch.object(paths, "get_data_dir", return_value=os.path.join(tmp, "userdata")):
                self.assertEqual(paths.get_bin_path("PattN.exe"), os.path.abspath(patten_exe))
                self.assertEqual(paths.get_bin_path("xray.exe"), os.path.abspath(xray_exe))
                self.assertEqual(paths.get_bin_path("sing-box.exe"), os.path.abspath(sb_exe))
                self.assertEqual(paths.get_bin_path("aether.exe"), os.path.abspath(aether_exe))

    def test_i18n_parity_and_patten_branding(self):
        en_keys = set(i18n.TRANSLATIONS["en"].keys())
        fa_keys = set(i18n.TRANSLATIONS["fa"].keys())
        self.assertEqual(en_keys, fa_keys)
        self.assertIn("PattN", i18n.TRANSLATIONS["en"]["app_title"])
        self.assertIn("PattN", i18n.TRANSLATIONS["fa"]["app_title"])
        self.assertIn("PattN", i18n.TRANSLATIONS["en"]["btn_launch_patten"])
        self.assertIn("PattN", i18n.TRANSLATIONS["fa"]["btn_launch_patten"])
        self.assertEqual(i18n.TRANSLATIONS["fa"]["all_subs_option"], "🌐 همه اشتراک‌ها")
        self.assertEqual(i18n.TRANSLATIONS["fa"]["tab_tools"], "🚀 ابزارهای حرفه‌ای")


class TestExpressiveShapes(unittest.TestCase):
    def test_scalloped_polygon_geometry(self):
        pts = shapes.scalloped_polygon_points(100, 100, 80, lobes=10, amplitude=0.11, steps=360)
        self.assertEqual(len(pts), 360)
        dists = [((x - 100) ** 2 + (y - 100) ** 2) ** 0.5 for x, y in pts]
        self.assertAlmostEqual(max(dists), 80 * 1.11, places=1)
        self.assertAlmostEqual(min(dists), 80 * 0.89, places=1)

    def test_squircle_geometry(self):
        pts = shapes.squircle_points(286, 72, n=3.8, steps=240)
        self.assertEqual(len(pts), 240)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        self.assertAlmostEqual(min(xs), 0.0, places=1)
        self.assertAlmostEqual(max(xs), 286.0, places=1)
        self.assertAlmostEqual(min(ys), 0.0, places=1)
        self.assertAlmostEqual(max(ys), 72.0, places=1)

    def test_pinched_pill_waist(self):
        pts = shapes.pinched_pill_points(204, 64, pinch=0.10, steps=240)
        self.assertEqual(len(pts), 240)
        top_center = min(pts, key=lambda p: abs(p[0] - 102.0) if p[1] < 32 else 999)
        self.assertGreater(top_center[1], 1.5)

    def test_pillow_renderers_if_available(self):
        if shapes.Image is None:
            self.skipTest("Pillow not installed in headless environment")

        def assert_transparent_corners(img):
            w, h = img.size
            for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
                self.assertEqual(img.getpixel((x, y))[3], 0, f"Corner {(x, y)} must be transparent")

        self.assertEqual(shapes.render_circle_logo(132).size, (132, 132))
        self.assertEqual(shapes.render_squircle(286, 72).size, (286, 72))
        self.assertEqual(shapes.render_starburst(192).size, (192, 192))
        self.assertEqual(shapes.render_pinched_pill(204, 64).size, (204, 64))
        self.assertEqual(shapes.render_starburst(100, output_scale=2).size, (200, 200))

        # Real logo asset medallion (idle gold + connected emerald)
        logo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "logo.png")
        med_idle = shapes.render_circle_logo(124, logo_path=logo_path, output_scale=2)
        self.assertEqual(med_idle.size, (248, 248))
        assert_transparent_corners(med_idle)
        cx, cy = med_idle.size[0] // 2, med_idle.size[1] // 2
        self.assertGreater(med_idle.getpixel((cx, cy))[3], 0)
        # Ensure center region contains non-background (bright bunny) pixels
        center_crop = med_idle.crop((cx - 40, cy - 40, cx + 40, cy + 40)).convert("RGB")
        max_luma = max(max(px) for px in center_crop.getdata())
        self.assertGreater(max_luma, 100)

        med_conn = shapes.render_circle_logo(
            124,
            logo_path=logo_path,
            ring_color="#2ECC71",
            glow_color="#2ECC71",
            output_scale=2,
        )
        self.assertEqual(med_conn.size, (248, 248))
        assert_transparent_corners(med_conn)

        # Starburst gradient/glow & connected ring_color variant
        star_idle = shapes.render_starburst(
            204,
            fill="#FFD000",
            fill_top="#FFE866",
            fill_bottom="#E0A200",
            glow_color="#FFD000",
            inner_ring=True,
            output_scale=2,
        )
        self.assertEqual(star_idle.size, (408, 408))
        assert_transparent_corners(star_idle)

        star_conn = shapes.render_starburst(
            204,
            fill="#2ECC71",
            fill_top="#4AE68B",
            fill_bottom="#1CA654",
            ring_color="#FFD000",
            ring_width=4,
            glow_color="#2ECC71",
            inner_ring=True,
            output_scale=2,
        )
        self.assertEqual(star_conn.size, (408, 408))
        assert_transparent_corners(star_conn)

        # Squircle & pinched pill with fill_bottom & highlight=True
        sq = shapes.render_squircle(
            304, 60, fill="#181511", fill_bottom="#12100D", border_color="#352E23", highlight=True, output_scale=2
        )
        self.assertEqual(sq.size, (608, 120))
        assert_transparent_corners(sq)

        pp = shapes.render_pinched_pill(
            196, 54, fill="#16130F", fill_bottom="#110F0C", border_color="#332D22", pinch=0.075, highlight=True, output_scale=2
        )
        self.assertEqual(pp.size, (392, 108))
        assert_transparent_corners(pp)

    def test_version_single_source_and_modular_exports(self):
        version_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "VERSION")
        self.assertTrue(os.path.isfile(version_file), "anita-ui/VERSION must exist")
        with open(version_file, "r", encoding="utf-8-sig") as f:
            file_ver = f.read().strip().lstrip("vV")
        self.assertTrue(file_ver)
        self.assertEqual(version.VERSION_NUMBER, file_ver)
        self.assertEqual(version.APP_VERSION, f"v{file_ver}")
        self.assertEqual(version.CURRENT_VERSION, version.APP_VERSION)
        self.assertEqual(updater.CURRENT_VERSION, version.APP_VERSION)
        self.assertIs(downloader.SmartDownloader, updater.SmartDownloader)
        self.assertIn("ANITA_TARGET_VERSION", self_update.build_updater_ps1_script())
        self.assertIn("ANITA_UPDATER_PS1", self_update.build_updater_cmd_script())

    def test_main_ast_regressions(self):
        """AST checks across main.py and ui/*.py: valid syntax, no CTkTabview, no compound='center', os._exit(0) after launch."""
        anita_dir = os.path.dirname(os.path.dirname(__file__))
        main_path = os.path.join(anita_dir, "main.py")
        ui_dir = os.path.join(anita_dir, "ui")
        ui_files = [
            os.path.join(ui_dir, name)
            for name in sorted(os.listdir(ui_dir))
            if name.endswith(".py")
        ]
        self.assertTrue(ui_files, "anita-ui/ui package must contain module files")

        main_tree = None
        for py_path in [main_path] + ui_files:
            with open(py_path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=py_path)
            if py_path == main_path:
                main_tree = tree
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func_name = ""
                    if isinstance(node.func, ast.Attribute):
                        func_name = node.func.attr
                    elif isinstance(node.func, ast.Name):
                        func_name = node.func.id
                    self.assertNotEqual(
                        func_name,
                        "CTkTabview",
                        f"CTkTabview in {os.path.basename(py_path)}:{node.lineno} must not be used (use pill nav bar)",
                    )
                    if func_name == "CTkButton":
                        for kw in node.keywords:
                            if kw.arg == "compound" and isinstance(kw.value, ast.Constant):
                                self.assertNotEqual(
                                    kw.value.value,
                                    "center",
                                    f"CTkButton in {os.path.basename(py_path)}:{node.lineno} must not use compound='center'",
                                )

        install_fn = None
        for node in ast.walk(main_tree):
            if isinstance(node, ast.FunctionDef) and node.name == "install_app_update_action":
                install_fn = node
                break

        self.assertIsNotNone(install_fn, "install_app_update_action not found in main.py")
        launch_line = None
        exit_line = None
        for node in ast.walk(install_fn):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "launch_update_installer":
                    launch_line = node.lineno
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "os"
                    and node.func.attr == "_exit"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and node.args[0].value == 0
                ):
                    exit_line = node.lineno
        self.assertIsNotNone(launch_line, "launch_update_installer not called in install_app_update_action")
        self.assertIsNotNone(exit_line, "os._exit(0) not called in install_app_update_action")
        self.assertGreater(exit_line, launch_line, "os._exit(0) must be called after launch_update_installer")

    def test_patten_running_prompt_and_helpers(self):
        mgr = vpn.VPNManager(register_atexit=False)

        with patch("core.vpn.sys.platform", "win32"), patch("core.vpn.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(stdout="PattN.exe                    1234 Console                    1     50,000 K\n")
            self.assertTrue(mgr.is_patten_running())
            mock_run.return_value = MagicMock(stdout="INFO: No tasks are running which match the specified criteria.\n")
            self.assertFalse(mgr.is_patten_running())

        with patch("core.vpn.sys.platform", "win32"), \
             patch("core.vpn.subprocess.run") as mock_run, \
             patch("core.vpn.time.sleep"), \
             patch.object(mgr, "is_patten_running", return_value=False):
            self.assertTrue(mgr.close_patten())
            mock_run.assert_called_once()
            args, _ = mock_run.call_args
            self.assertEqual(args[0], ["taskkill", "/IM", "PattN.exe", "/T", "/F"])

        for lang in ("en", "fa"):
            i18n.set_language(lang)
            for key in (
                "dialog_patten_running_title",
                "dialog_patten_running_msg",
                "dialog_patten_close_failed_msg",
            ):
                self.assertNotEqual(i18n.tr(key), key, f"Missing i18n key {key} for {lang}")

        main_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "main.py")
        with open(main_path, "r", encoding="utf-8") as f:
            src = f.read()
        tree = ast.parse(src, filename=main_path)
        toggle_fn = next(
            (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "toggle_connection"),
            None,
        )
        self.assertIsNotNone(toggle_fn, "toggle_connection not found in main.py")
        called_attrs = {
            n.func.attr
            for n in ast.walk(toggle_fn)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        }
        self.assertIn("is_patten_running", called_attrs)
        self.assertIn("close_patten", called_attrs)


if __name__ == "__main__":
    unittest.main()
