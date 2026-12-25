import base64
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from core import i18n, paths, shapes, subscription, updater, vpn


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

    def test_vmess_ws_tls(self):
        payload = {
            "add": "vm.example.com",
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
        srv = subscription.parse_vmess(f"vmess://{b64}")
        self.assertEqual(srv["type"], "vmess")
        self.assertEqual(srv["security"], "chacha20-poly1305")
        self.assertEqual(srv["transport"]["type"], "ws")
        self.assertTrue(srv["tls"]["enabled"])

    def test_trojan_ws_and_ss_hy2_tuic(self):
        tr = subscription.parse_trojan(
            "trojan://secret@tr.example.com:443?type=ws&path=%2Ft&host=tr.example.com#TR"
        )
        self.assertEqual(tr["type"], "trojan")
        self.assertEqual(tr["transport"]["type"], "ws")

        ss = subscription.parse_ss(
            "ss://" + base64.b64encode(b"aes-128-gcm:pass").decode() + "@1.2.3.4:8388#SS"
        )
        self.assertEqual(ss["type"], "shadowsocks")
        self.assertEqual(ss["method"], "aes-128-gcm")

        hy2 = subscription.parse_hysteria2(
            "hy2://mypw@hy.example.com:8443?sni=hy.example.com&obfs=salamander&obfs-password=opw#HY2"
        )
        self.assertEqual(hy2["type"], "hysteria2")
        self.assertEqual(hy2["obfs"]["type"], "salamander")
        self.assertEqual(hy2["obfs"]["password"], "opw")

        tuic = subscription.parse_tuic(
            "tuic://uuid123:pw123@tuic.example.com:443?sni=tuic.example.com&alpn=h3#TUIC"
        )
        self.assertEqual(tuic["type"], "tuic")
        self.assertEqual(tuic["uuid"], "uuid123")
        self.assertEqual(tuic["tls"]["alpn"], ["h3"])

    def test_clash_yaml_and_singbox_json(self):
        yaml_text = """
proxies:
  - name: Clash-VLESS
    type: vless
    server: 1.2.3.4
    port: 443
    uuid: u-1
    tls: true
    network: ws
    ws-opts:
      path: /c
      headers:
        Host: example.com
"""
        nodes = subscription.parse_raw_text(yaml_text)
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["transport"]["type"], "ws")

        sb_json = json.dumps({
            "outbounds": [{"type": "hysteria2", "tag": "H1", "server": "h.com", "server_port": 443}]
        })
        nodes2 = subscription.parse_raw_text(sb_json)
        self.assertEqual(len(nodes2), 1)
        self.assertEqual(nodes2[0]["type"], "hysteria2")


class TestVPNConfigGeneration(unittest.TestCase):
    def setUp(self):
        self.mgr = vpn.VPNManager()

    def test_xray_ws_omits_flow_and_keeps_ciphersuites(self):
        srv = subscription.parse_vless(
            "vless://uid@cdn.example.com:443?type=ws&security=tls&sni=cdn.example.com"
            "&path=%2Fws&host=cdn.example.com&cipherSuites=TLS_AES_128_GCM_SHA256"
        )
        cfg = self.mgr.generate_xray_config(srv, routing_mode="global", enable_fragment=True)
        out = cfg["outbounds"][0]
        user = out["settings"]["vnext"][0]["users"][0]
        self.assertNotIn("flow", user)
        self.assertEqual(out["streamSettings"]["network"], "ws")
        self.assertEqual(out["streamSettings"]["wsSettings"]["path"], "/ws")
        self.assertEqual(out["streamSettings"]["tlsSettings"]["cipherSuites"], "TLS_AES_128_GCM_SHA256")
        self.assertEqual(out["streamSettings"]["sockopt"]["dialerProxy"], "fragment")
        self.assertTrue(any(o.get("tag") == "fragment" for o in cfg["outbounds"]))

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
        self.assertEqual(out["settings"]["vnext"][0]["users"][0]["flow"], "xtls-rprx-vision")
        self.assertEqual(out["streamSettings"]["security"], "reality")
        self.assertEqual(out["streamSettings"]["realitySettings"]["publicKey"], "K")

    def test_singbox_proxy_config_for_hysteria2_and_tuic(self):
        hy2 = subscription.parse_hysteria2("hy2://pw@hy.example.com:443?sni=hy.example.com")
        cfg = self.mgr.generate_singbox_proxy_config(hy2, routing_mode="bypass_iran")
        self.assertEqual(cfg["outbounds"][0]["type"], "hysteria2")
        self.assertEqual(cfg["route"]["default_domain_resolver"], "dns-local")
        dns_local = next(s for s in cfg["dns"]["servers"] if s["tag"] == "dns-local")
        self.assertNotIn("detour", dns_local)

        tuic = subscription.parse_tuic("tuic://u:p@t.example.com:443?sni=t.example.com")
        cfg2 = self.mgr.generate_singbox_proxy_config(tuic)
        self.assertEqual(cfg2["outbounds"][0]["type"], "tuic")

    def test_singbox_tun_config_modern_dns_schema(self):
        cfg = self.mgr.generate_singbox_tun_config(server_ip="1.2.3.4")
        dns_local = next(s for s in cfg["dns"]["servers"] if s["tag"] == "dns-local")
        self.assertNotIn("detour", dns_local)
        self.assertEqual(cfg["route"]["default_domain_resolver"], "dns-local")
        proc_rule = next(r for r in cfg["route"]["rules"] if "process_name" in r)
        self.assertIn("PattN.exe", proc_rule["process_name"])
        self.assertIn("aether.exe", proc_rule["process_name"])
        ip_rule = next(r for r in cfg["route"]["rules"] if "ip_cidr" in r)
        self.assertEqual(ip_rule["ip_cidr"], ["1.2.3.4/32"])


class TestUpdaterPathsAndI18n(unittest.TestCase):
    def test_updater_targets_patten_and_v301(self):
        self.assertEqual(updater.CURRENT_VERSION, "v3.0.1")
        self.assertEqual(updater.GITHUB_UPSTREAM_REPO, "patterniha/PattN")
        self.assertEqual(updater.PATTEN_UPSTREAM_REPO, "patterniha/PattN")
        u = updater.AutoUpdater()
        self.assertGreater(u.parse_version("8.0.6-P51"), u.parse_version("8.0.6-P50"))
        self.assertGreater(u.parse_version("v3.1.0"), u.parse_version("v3.0.1"))

    def test_paths_prefers_patten_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            patten_exe = os.path.join(tmp, "patten", "PattN.exe")
            xray_exe = os.path.join(tmp, "patten", "bin", "xray", "xray.exe")
            sb_exe = os.path.join(tmp, "patten", "bin", "sing_box", "sing-box.exe")
            aether_exe = os.path.join(tmp, "patten", "bin", "aether", "aether.exe")
            for f in (patten_exe, xray_exe, sb_exe, aether_exe):
                os.makedirs(os.path.dirname(f), exist_ok=True)
                open(f, "wb").close()

            with patch.object(paths, "get_base_dir", return_value=tmp):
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
        self.assertIn("btn_choose_config", i18n.TRANSLATIONS["en"])
        self.assertIn("btn_advanced", i18n.TRANSLATIONS["fa"])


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
        self.assertGreater(top_center[1], 1.5)  # visible pinch inset at top center

    def test_pillow_renderers_if_available(self):
        if shapes.Image is None:
            self.skipTest("Pillow not installed in headless environment")
        self.assertEqual(shapes.render_circle_logo(132).size, (132, 132))
        self.assertEqual(shapes.render_squircle(286, 72).size, (286, 72))
        self.assertEqual(shapes.render_starburst(192).size, (192, 192))
        self.assertEqual(shapes.render_pinched_pill(204, 64).size, (204, 64))

    def test_no_ctkbutton_compound_center_in_main(self):
        """Regression guard: CustomTkinter CTkButton silently hides widgets when compound='center'."""
        import re
        main_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "main.py")
        with open(main_path, "r", encoding="utf-8") as f:
            src = f.read()
        for match in re.finditer(r"CTkButton\([^)]*\)", src, flags=re.DOTALL):
            self.assertNotIn(
                'compound="center"',
                match.group(0),
                f"CTkButton must not use compound='center': {match.group(0)[:80]}",
            )


if __name__ == "__main__":
    unittest.main()
