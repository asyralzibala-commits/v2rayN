# core/i18n.py
"""
Internationalization (i18n) module for Anita VPN.
Provides complete dual-language support for Persian (Farsi) and English with instant UI switching.
"""

LANGUAGES = {
    "fa": "فارسی",
    "en": "English"
}

_CURRENT_LANG = "fa"

TRANSLATIONS = {
    "en": {
        "app_title": "ANITA VPN {version} (PattN Engine)",
        "adv_switch": "⚡ Advanced View",
        "update_pill": "⚡ Update",
        
        # Simple View
        "status_disconnected": "Disconnected",
        "status_connected": "Connected",
        "status_connecting": "Connecting...",
        "status_sub_ready": "Ready • Tunnel Everything active",
        "status_sub_cancelled": "Connection cancelled by user.",
        "status_sub_selecting": "Selecting fastest server...",
        "status_sub_init": "Initializing tunnel...",
        "status_sub_connecting_to": "Connecting to: {tag}...",
        "btn_connect": "CONNECT",
        "btn_disconnect": "DISCONNECT",
        "btn_cancel": "CANCEL",
        "btn_choose_config": "Choose configuration / link",
        "btn_advanced": "Advanced",
        "btn_back_simple": "← Simple View",
        "modal_config_title": "Choose Configuration or Add Link",
        "modal_quick_import_title": "Quick Import Link or Subscription",
        "modal_server_picker_title": "Server & Subscription",
        "quick_add_placeholder": "Paste subscription URL or vless:// / vmess:// / hy2:// link...",
        "btn_paste_and_add": "📋 Paste & Add",
        "btn_done": "Done",
        "status_connected_to": "Connected • {tag}",
        "mode_card_title": "🛡️ Mode: Tunnel Everything (Full System VPN)",
        "mode_card_title_proxy": "🌐 Mode: System Proxy Only",
        "mode_card_badge": "All Apps Tunneled 🟢",
        "mode_card_badge_proxy": "Browser / System Proxy 🟡",
        "sub_source_title": "Subscription Source",
        "all_subs_option": "🌐 All Subscriptions",
        "all_subs_count": "{count} Subs • {total} Total Nodes",
        "sub_servers_count": "{count} Servers in this Sub",
        "active_node_title": "Active Node",
        "auto_best_server": "⚡ Auto (Best Server)",
        "latency_text": "Latency: {ms}ms",
        "latency_none": "Latency: -- ms",
        "btn_ping": "⚡ Ping",
        "btn_refresh_all": "🔄 Refresh All",
        "info_bar_subs": "🔄 Subscriptions: Auto-Update Enabled • Ready",
        "info_bar_updated": "🔄 Subs: Auto-updated • {total} servers active 🟢",
        
        # Tabs
        "tab_servers": "📋 Servers",
        "tab_subs": "📥 Subscription",
        "tab_routing": "🛡️ Routing",
        "tab_components": "🔄 Components",
        "tab_tools": "🚀 Power Tools",
        
        # Tab 1: Servers
        "search_placeholder": "🔍 Search servers...",
        "btn_test_all": "⚡ Test All",
        "btn_clear": "🗑️ Clear",
        "btn_select": "Select",
        "no_servers_match": "No servers found matching query.",
        "timeout": "Timeout",
        
        # Tab 2: Subscriptions
        "add_sub_title": "Add New Subscription",
        "sub_name_placeholder": "Subscription Name (optional)",
        "sub_url_placeholder": "Paste Subscription URL or vless://, vmess://, ss://, trojan:// here...",
        "btn_add_sub": "➕ Add",
        "btn_paste_url": "📋 Paste",
        "btn_clipboard": "📋 Clipboard",
        "btn_file": "📂 File",
        "sub_ready": "Ready to add subscriptions",
        "sub_pasted_ready": "Link pasted from clipboard • Ready to add",
        "dialog_clipboard_empty_msg": "Clipboard is empty. Copy a link or config first.",
        "menu_cut": "Cut",
        "menu_copy": "Copy",
        "menu_paste": "Paste",
        "menu_select_all": "Select All",
        "saved_subs_title": "Saved Subscriptions",
        "btn_update_all_subs": "🔄 Update All Subs",
        "auto_sub_check": "🔄 Auto-update all subscriptions on app launch & every 6 hours",
        "no_subs_yet": "No subscriptions added yet.\nEnter a name and URL above to add your first subscription.",
        "servers_count_badge": "🟢 {count} servers",
        "updated_at": "• Updated: {date}",
        "btn_update_single": "Update",
        "btn_delete_single": "Delete",
        
        # Tab 3: Routing
        "routing_title": "Traffic Routing Rules",
        "routing_tunnel_title": "Tunnel & Anti-Censorship",
        "routing_global": "🌍 Tunnel Everything (Global VPN - All Apps & Websites)",
        "routing_bypass_iran": "🛡️ Bypass Iran & LAN (Local Iranian services connect directly)",
        "routing_tun_toggle": "🛡️ Full System VPN (TUN Mode / Wintun) — uncheck for System Proxy Only",
        "routing_fragment_toggle": "⚡ Enable TLS Fragment (Censorship bypass for restricted networks)",
        "routing_fragment_preset_lbl": "Fragment Preset:",
        "frag_preset_standard": "Standard (tlshello / 100-200)",
        "frag_preset_aggressive": "Aggressive (tlshello / 10-20)",
        "frag_preset_extreme": "Extreme (1-3 / 10-20)",
        "frag_preset_custom": "Custom",
        "frag_packets_lbl": "Packets",
        "frag_length_lbl": "Length",
        "frag_interval_lbl": "Interval (ms)",
        "routing_mux_toggle": "🔀 Enable Xray Mux (Multiplex connections; auto-skipped for Vision flow)",
        "routing_noise_toggle": "📡 Enable UDP Noise (Disrupt UDP DPI fingerprinting)",
        "aether_card_title": "⚡ Aether Emergency Core (Cloudflare WARP / MASQUE)",
        "aether_card_desc": "Run PattN's bundled Aether core directly inside Anita VPN — no need to open full PattN during heavy crackdowns.",
        "aether_mode_lbl": "Mode:",
        "aether_mode_masque": "MASQUE (HTTP/3 & H2)",
        "aether_mode_gool": "GOOL (WARP-in-WARP)",
        "aether_mode_mim": "MiM (MASQUE-in-MASQUE)",
        "aether_mode_wg": "WireGuard (WARP)",
        "aether_scan_lbl": "Edge Scanner:",
        "btn_connect_aether": "⚡ Connect with Aether",
        "btn_save_aether": "➕ Save Aether to Servers",
        "dialog_aether_saved_title": "Aether Saved",
        "dialog_aether_saved_msg": "Saved '{tag}' under the 'Aether Emergency' subscription.",
        
        # Tab 4: Components
        "components_title": "All Components & Core Auto-Updater",
        "components_desc": "Automatically keeps PattN Engine, Xray Core, Sing-box TUN, Aether Core, and GeoIP/GeoSite rules up to date.",
        "auto_comp_switch": "⚡ Full Auto-Update (Background checks on launch & every 6 hours)",
        "comp_status_ready": "Status: All components verified & ready",
        "comp_status_updated": "Status: All components verified & ready (Last updated: {time})",
        "btn_update_components": "🔄 Update All Components Now",
        "btn_updating_components": "🔄 Updating Components...",
        "app_updater_title": "Anita VPN Application Self-Updater",
        "app_updater_desc": "Check and silently upgrade the Anita VPN application directly from GitHub Releases.",
        "app_status_current": "Current: {version} • GitHub Releases Active",
        "btn_check_app_updates": "🔍 Check for App Updates",
        "btn_checking_updates": "🔍 Checking...",
        "btn_upgrade_app": "⚡ Upgrade App Now",
        "btn_downloading": "📥 Downloading...",
        "downloading_pct": "📥 Downloading {version}... ({pct}%)",
        "update_ready_restarting": "✅ Update ready! Restarting Anita VPN...",
        
        # Tab 5: Power Tools
        "tools_title": "Advanced Power-User Tools",
        "tools_desc": "Launch full bundled PattN GUI for advanced protocol inspection, Aether/cipherSuites tuning & diagnostics:",
        "btn_launch_patten": "🚀 Launch Full PattN Application",
        "btn_launch_v2rayn": "🚀 Launch Full PattN Application",
        "btn_open_logs": "📂 Open Logs & Diagnostics Folder",
        
        # Dialogs
        "dialog_update_avail_title": "Update Available",
        "dialog_update_avail_msg": "A new version of Anita VPN ({latest}) is available!\n\nChangelog:\n{changelog}\n\nWould you like to download and install this update automatically now?",
        "dialog_up_to_date_title": "Up to Date",
        "dialog_up_to_date_msg": "You are running the latest version of Anita VPN ({version}).",
        "dialog_update_ready_title": "Update Ready to Install",
        "dialog_update_ready_msg": (
            "Update download completed successfully!\n\n"
            "Anita VPN will now close briefly to install the new version.\n"
            "An update terminal window will appear for a few moments, and the app will restart automatically once finished.\n\n"
            "Please do not worry; this is normal."
        ),
        "dialog_update_failed_title": "Update Failed",
        "dialog_update_failed_msg": "Could not apply update: {error}",
        "dialog_conn_failed_title": "Connection Failed",
        "dialog_conn_failed_msg": "Could not pass internet traffic through the selected server.\n\n💡 Tip: If using on a restricted network, ensure servers are active, try TLS Fragment in Routing, or try 'Auto (Best Server)'.",
        "dialog_no_servers_title": "No Servers",
        "dialog_no_servers_msg": "No servers available to connect. Please import a subscription first.",
        "dialog_confirm_clear_title": "Confirm Clear",
        "dialog_confirm_clear_msg": "Are you sure you want to clear all subscriptions and servers?",
        "dialog_comp_result_title": "Component Update Result",
        "dialog_import_success_title": "Import Success",
        "dialog_import_success_msg": "Imported '{name}' with {count} servers from clipboard!",
        "dialog_file_success_title": "Success",
        "dialog_file_success_msg": "Loaded {count} servers from file into '{name}'!",
        "dialog_no_nodes_title": "No Nodes Found",
        "dialog_no_nodes_msg": "Clipboard does not contain valid VLESS, VMess, Trojan, or SS links.",
        "dialog_launch_error_title": "Launch Error",
        "dialog_patten_running_title": "PattN is Running",
        "dialog_patten_running_msg": "The full PattN application is currently running and conflicts with Anita VPN's connection.\n\nWould you like Anita VPN to close PattN first and connect?",
        "dialog_patten_close_failed_msg": "Could not close PattN automatically. Please close PattN manually and try connecting again.",
        "dialog_retry_upgrade": "⚡ Retry Upgrade",
        "dialog_select_first": "Please check for updates first.",
        "dialog_empty_sub_msg": "Please enter a valid subscription URL or config text.",
        "dialog_add_sub_failed_title": "Add Subscription Failed",
        "dialog_sub_refresh_failed_msg": "Could not refresh '{name}':\n{err}",
        "dialog_confirm_delete_sub_msg": "Are you sure you want to delete '{name}'?",
        "dialog_no_subs_to_update": "No subscriptions configured to update.",
        "dialog_subs_updated_title": "Update Complete",
        "dialog_subs_updated_msg": "Successfully updated subscriptions!\nTotal active nodes: {total_nodes}",
        "dialog_clipboard_err_msg": "Failed to read clipboard: {error}",
        "dialog_file_err_msg": "Failed to read file: {error}",
        "dialog_parse_err_title": "Parse Error",

        # Dynamic Status & Component Labels
        "status_switching_to": "Switching server to: {tag}...",
        "status_switching_target": "Switching server target...",
        "status_low_speed_badge": "Low-Speed Mode",
        "geo_updated": "{name} updated ({size} MB)",
        "geo_up_to_date": "{name} is up to date ({size} MB)",
        "xray_up_to_date": "Xray core is up to date ({tag})",
        "xray_updated": "Xray core updated to {tag}",
        "singbox_up_to_date": "Sing-box core is up to date ({tag})",
        "singbox_updated": "Sing-box core updated to {tag}",
        "patten_up_to_date": "PattN engine: Up to date ({tag})",
        "patten_updated": "PattN engine: Updated to {tag}",
        "v2rayn_up_to_date": "PattN engine: Up to date ({tag})",
        "v2rayn_updated": "PattN engine: Updated to {tag}",
        "comp_xray_lbl": "Xray Core",
        "comp_singbox_lbl": "Sing-box TUN Engine",
        "comp_aether_lbl": "Aether Core",
        "comp_geo_lbl": "GeoIP & GeoSite",
        "comp_patten_lbl": "PattN Engine",
        "comp_v2rayn_lbl": "PattN Engine"
    },
    
    "fa": {
        "app_title": "آنیتا وی‌پی‌ان {version} (موتور PattN)",
        "adv_switch": "⚡ تنظیمات پیشرفته",
        "update_pill": "⚡ به‌روزرسانی",
        
        # Simple View
        "status_disconnected": "قطع شده",
        "status_connected": "متصل",
        "status_connecting": "در حال اتصال...",
        "status_sub_ready": "آماده اتصال • تونل کامل تمام سیستم فعال است",
        "status_sub_cancelled": "اتصال توسط کاربر لغو شد.",
        "status_sub_selecting": "در حال انتخاب سریع‌ترین سرور...",
        "status_sub_init": "در حال راه‌اندازی تونل...",
        "status_sub_connecting_to": "در حال اتصال به: {tag}...",
        "btn_connect": "اتصال به VPN",
        "btn_disconnect": "قطع اتصال",
        "btn_cancel": "لغو اتصال",
        "btn_choose_config": "انتخاب کانفیگ / لینک",
        "btn_advanced": "پیشرفته",
        "btn_back_simple": "نمای ساده →",
        "modal_config_title": "انتخاب سرور یا افزودن لینک",
        "modal_quick_import_title": "افزودن سریع لینک یا اشتراک",
        "modal_server_picker_title": "انتخاب سرور و اشتراک",
        "quick_add_placeholder": "لینک اشتراک یا کانفیگ را اینجا بچسبانید...",
        "btn_paste_and_add": "📋 چسباندن و افزودن",
        "btn_done": "تأیید",
        "status_connected_to": "متصل • {tag}",
        "mode_card_title": "🛡️ حالت: تونل کامل (VPN کل سیستم)",
        "mode_card_title_proxy": "🌐 حالت: فقط پروکسی سیستم",
        "mode_card_badge": "تمام برنامه‌ها تونل شدند 🟢",
        "mode_card_badge_proxy": "مرورگر / پروکسی سیستم 🟡",
        "sub_source_title": "منبع اشتراک",
        "all_subs_option": "🌐 همه اشتراک‌ها",
        "all_subs_count": "{count} اشتراک • {total} سرور فعال",
        "sub_servers_count": "{count} سرور در این اشتراک",
        "active_node_title": "سرور فعال",
        "auto_best_server": "⚡ خودکار (بهترین و سریع‌ترین سرور)",
        "latency_text": "پینگ: {ms} میلی‌ثانیه",
        "latency_none": "پینگ: -- میلی‌ثانیه",
        "btn_ping": "⚡ تست پینگ",
        "btn_refresh_all": "🔄 بروزرسانی همه",
        "info_bar_subs": "🔄 اشتراک‌ها: بروزرسانی خودکار فعال • آماده",
        "info_bar_updated": "🔄 اشتراک‌ها بروز شدند • {total} سرور فعال 🟢",
        
        # Tabs
        "tab_servers": "📋 سرورها",
        "tab_subs": "📥 اشتراک‌ها",
        "tab_routing": "🛡️ روتینگ و ترافیک",
        "tab_components": "🔄 هسته‌ها و آپدیت",
        "tab_tools": "🚀 ابزارهای حرفه‌ای",
        
        # Tab 1: Servers
        "search_placeholder": "🔍 جستجوی سرورها...",
        "btn_test_all": "⚡ تست همه",
        "btn_clear": "🗑️ پاکسازی",
        "btn_select": "انتخاب",
        "no_servers_match": "سروری منطبق با عبارت مورد نظر یافت نشد.",
        "timeout": "تایم‌اوت",
        
        # Tab 2: Subscriptions
        "add_sub_title": "افزودن لینک یا اشتراک جدید",
        "sub_name_placeholder": "نام اشتراک (اختیاری)",
        "sub_url_placeholder": "لینک سابسکریپشن یا کانفیگ vless://, vmess://, ss://, trojan:// را اینجا بچسبانید...",
        "btn_add_sub": "➕ افزودن",
        "btn_paste_url": "📋 چسباندن",
        "btn_clipboard": "📋 کلیپ‌بورد",
        "btn_file": "📂 فایل",
        "sub_ready": "آماده برای افزودن اشتراک",
        "sub_pasted_ready": "لینک از کلیپ‌بورد درج شد • آماده برای افزودن",
        "dialog_clipboard_empty_msg": "حافظه کلیپ‌بورد خالی است. ابتدا یک لینک یا کانفیگ را کپی کنید.",
        "menu_cut": "برش (Cut)",
        "menu_copy": "کپی (Copy)",
        "menu_paste": "چسباندن (Paste)",
        "menu_select_all": "انتخاب همه (Select All)",
        "saved_subs_title": "اشتراک‌های ذخیره شده",
        "btn_update_all_subs": "🔄 بروزرسانی تمام اشتراک‌ها",
        "auto_sub_check": "🔄 بروزرسانی خودکار تمام اشتراک‌ها هنگام شروع برنامه و هر ۶ ساعت",
        "no_subs_yet": "هنوز اشتراکی افزوده نشده است.\nدر کادر بالا نام و آدرس سابسکریپشن خود را وارد کرده و دکمه افزودن را بزنید.",
        "servers_count_badge": "🟢 {count} سرور",
        "updated_at": "• آخرین بروزرسانی: {date}",
        "btn_update_single": "بروزرسانی",
        "btn_delete_single": "حذف",
        
        # Tab 3: Routing
        "routing_title": "قوانین مسیریابی ترافیک (Routing Rules)",
        "routing_tunnel_title": "حالت تونل و عبور از فیلترینگ",
        "routing_global": "🌍 تونل کامل (VPN سراسری - تمام برنامه‌ها و وب‌سایت‌ها)",
        "routing_bypass_iran": "🛡️ دور زدن ایران و شبکه محلی (سایت‌ها و بانک‌های ایرانی بدون VPN باز می‌شوند)",
        "routing_tun_toggle": "🛡️ تونل کامل کل سیستم (حالت TUN / Wintun) — غیرفعال برای حالت فقط پروکسی سیستم",
        "routing_fragment_toggle": "⚡ فعال‌سازی TLS Fragment (عبور از فیلترینگ شدید شبکه‌ها)",
        "routing_fragment_preset_lbl": "پروفایل Fragment:",
        "frag_preset_standard": "استاندارد (tlshello / 100-200)",
        "frag_preset_aggressive": "قوی (tlshello / 10-20)",
        "frag_preset_extreme": "شدید (1-3 / 10-20)",
        "frag_preset_custom": "سفارشی",
        "frag_packets_lbl": "پکت‌ها",
        "frag_length_lbl": "طول",
        "frag_interval_lbl": "فاصله (ms)",
        "routing_mux_toggle": "🔀 فعال‌سازی Xray Mux (تجمیع اتصالات؛ روی Vision غیرفعال می‌ماند)",
        "routing_noise_toggle": "📡 فعال‌سازی UDP Noise (اختلال در تشخیص DPI روی UDP)",
        "aether_card_title": "⚡ هسته اضطراری Aether (کلودفلر WARP / MASQUE)",
        "aether_card_desc": "اجرای مستقیم هسته Aether از موتور PattN درون آنیتا وی‌پی‌ان — بدون نیاز به باز کردن نسخه کامل PattN در شرایط فیلترینگ شدید.",
        "aether_mode_lbl": "حالت:",
        "aether_mode_masque": "MASQUE (HTTP/3 و H2)",
        "aether_mode_gool": "GOOL (WARP در WARP)",
        "aether_mode_mim": "MiM (MASQUE در MASQUE)",
        "aether_mode_wg": "WireGuard (WARP)",
        "aether_scan_lbl": "اسکنر آی‌پی:",
        "btn_connect_aether": "⚡ اتصال مستقیم با Aether",
        "btn_save_aether": "➕ ذخیره Aether در لیست سرورها",
        "dialog_aether_saved_title": "ذخیره شد",
        "dialog_aether_saved_msg": "کانفیگ '{tag}' در اشتراک 'Aether Emergency' ذخیره شد.",
        
        # Tab 4: Components
        "components_title": "بروزرسانی خودکار هسته‌ها و فایل‌های سیستم",
        "components_desc": "موتور PattN، هسته‌های Xray، Sing-box TUN، Aether و پایگاه داده GeoIP/GeoSite را همیشه بروز نگه می‌دارد.",
        "auto_comp_switch": "⚡ بروزرسانی کاملاً خودکار (بررسی خودکار در پس‌زمینه هنگام اجرا و هر ۶ ساعت)",
        "comp_status_ready": "وضعیت: تمامی کامپوننت‌ها بررسی و آماده هستند",
        "comp_status_updated": "وضعیت: تمامی کامپوننت‌ها بررسی و آماده هستند (آخرین بررسی: {time})",
        "btn_update_components": "🔄 بروزرسانی دستی تمام کامپوننت‌ها",
        "btn_updating_components": "🔄 در حال بروزرسانی کامپوننت‌ها...",
        "app_updater_title": "بروزرسانی خودکار کلاینت آنیتا وی‌پی‌ان (Anita VPN)",
        "app_updater_desc": "بررسی و ارتقای مستقیم نسخه برنامه بدون نیاز به دانلود دستی از گیت‌هاب.",
        "app_status_current": "نسخه فعلی: {version} • ارتباط با مخزن رسمی فعال",
        "btn_check_app_updates": "🔍 بررسی نسخه جدید برنامه",
        "btn_checking_updates": "🔍 در حال بررسی...",
        "btn_upgrade_app": "⚡ ارتقا به نسخه جدید",
        "btn_downloading": "📥 در حال دانلود...",
        "downloading_pct": "📥 در حال دانلود {version}... ({pct}%)",
        "update_ready_restarting": "✅ آپدیت آماده است! در حال راه‌اندازی مجدد آنیتا وی‌پی‌ان...",
        
        # Tab 5: Power Tools
        "tools_title": "ابزارهای پیشرفته برای کاربران حرفه‌ای",
        "tools_desc": "اجرای محیط کامل گرافیکی PattN برای بررسی ریز پروتکل‌ها، تنظیمات Aether/cipherSuites و عیب‌یابی عمیق:",
        "btn_launch_patten": "🚀 اجرای برنامه کامل PattN",
        "btn_launch_v2rayn": "🚀 اجرای برنامه کامل PattN",
        "btn_open_logs": "📂 باز کردن پوشه لاگ‌ها و عیب‌یابی",
        
        # Dialogs
        "dialog_update_avail_title": "نسخه جدید موجود است",
        "dialog_update_avail_msg": "نسخه جدید آنیتا وی‌پی‌ان ({latest}) منتشر شده است!\n\nلیست تغییرات:\n{changelog}\n\nآیا مایلید این به‌روزرسانی اکنون به صورت خودکار دانلود و نصب شود؟",
        "dialog_up_to_date_title": "برنامه به‌روز است",
        "dialog_up_to_date_msg": "شما از آخرین نسخه آنیتا وی‌پی‌ان ({version}) استفاده می‌کنید.",
        "dialog_update_ready_title": "دانلود تکمیل شد - آماده‌سازی نصب",
        "dialog_update_ready_msg": (
            "دانلود فایل به‌روزرسانی با موفقیت به پایان رسید!\n\n"
            "برنامه جهت نصب و اعمال نسخه جدید به صورت موقت بسته خواهد شد.\n"
            "در این مدت، پنجره ترمینال به‌روزرسانی برای چند لحظه نمایش داده می‌شود و سپس برنامه به صورت خودکار دوباره باز خواهد شد.\n\n"
            "لطفاً نگران باز شدن این پنجره نباشید و تا باز شدن مجدد برنامه شکیبا باشید."
        ),
        "dialog_update_failed_title": "خطا در به‌روزرسانی",
        "dialog_update_failed_msg": "امکان اعمال به‌روزرسانی وجود نداشت: {error}",
        "dialog_conn_failed_title": "خطا در اتصال",
        "dialog_conn_failed_msg": "امکان برقراری ترافیک اینترنت از طریق سرور انتخابی وجود نداشت.\n\n💡 نکته: از فعال بودن سرورها اطمینان حاصل کرده، گزینه TLS Fragment را در تب روتینگ امتحان کنید یا «خودکار (بهترین سرور)» را انتخاب نمایید.",
        "dialog_no_servers_title": "سروری وجود ندارد",
        "dialog_no_servers_msg": "سروری برای اتصال یافت نشد. لطفاً ابتدا لینک اشتراک خود را اضافه کنید.",
        "dialog_confirm_clear_title": "تأیید پاکسازی",
        "dialog_confirm_clear_msg": "آیا مطمئن هستید که می‌خواهید تمام اشتراک‌ها و سرورها پاک شوند؟",
        "dialog_comp_result_title": "نتیجه بررسی و به‌روزرسانی اجزا",
        "dialog_import_success_title": "ورود موفقیت‌آمیز",
        "dialog_import_success_msg": "اشتراک '{name}' با {count} سرور با موفقیت از کلیپ‌بورد اضافه شد!",
        "dialog_file_success_title": "ورود موفقیت‌آمیز",
        "dialog_file_success_msg": "{count} سرور از فایل وارد اشتراک '{name}' شد!",
        "dialog_no_nodes_title": "سروری یافت نشد",
        "dialog_no_nodes_msg": "متن کپی شده در کلیپ‌بورد شامل لینک‌های معتبر VLESS, VMess, Trojan یا SS نمی‌باشد.",
        "dialog_launch_error_title": "خطا در اجرا",
        "dialog_patten_running_title": "برنامه PattN در حال اجراست",
        "dialog_patten_running_msg": "برنامه کامل PattN هم‌اکنون در حال اجرا است و با اتصال آنیتا وی‌پی‌ان تداخل دارد.\n\nآیا مایلید آنیتا وی‌پی‌ان ابتدا PattN را ببندد و سپس متصل شود؟",
        "dialog_patten_close_failed_msg": "امکان بستن خودکار PattN وجود نداشت. لطفاً ابتدا PattN را به صورت دستی ببندید و دوباره تلاش کنید.",
        "dialog_retry_upgrade": "⚡ تلاش مجدد برای ارتقا",
        "dialog_select_first": "لطفاً ابتدا دکمه بررسی نسخه جدید را بزنید.",
        "dialog_empty_sub_msg": "لطفاً یک لینک یا متن کانفیگ معتبر وارد نمایید.",
        "dialog_add_sub_failed_title": "خطا در افزودن اشتراک",
        "dialog_sub_refresh_failed_msg": "امکان بروزرسانی اشتراک '{name}' وجود نداشت:\n{err}",
        "dialog_confirm_delete_sub_msg": "آیا از حذف اشتراک '{name}' اطمینان دارید؟",
        "dialog_no_subs_to_update": "هیچ اشتراکی برای بروزرسانی پیکربندی نشده است.",
        "dialog_subs_updated_title": "بروزرسانی تکمیل شد",
        "dialog_subs_updated_msg": "تمام اشتراک‌ها با موفقیت بروزرسانی شدند!\nمجموع سرورهای فعال: {total_nodes}",
        "dialog_clipboard_err_msg": "خطا در خواندن متن کلیپ‌بورد: {error}",
        "dialog_file_err_msg": "خطا در خواندن فایل: {error}",
        "dialog_parse_err_title": "خطا در پردازش کانفیگ",

        # Dynamic Status & Component Labels
        "status_switching_to": "در حال تعویض سرور به: {tag}...",
        "status_switching_target": "در حال تغییر سرور مقصد...",
        "status_low_speed_badge": "حالت اتصال آهسته",
        "geo_updated": "دیتابیس {name} به‌روزرسانی شد ({size} مگابایت)",
        "geo_up_to_date": "دیتابیس {name} به‌روز است ({size} مگابایت)",
        "xray_up_to_date": "هسته ارتباطی Xray به‌روز است ({tag})",
        "xray_updated": "هسته ارتباطی Xray به نسخه {tag} ارتقا یافت",
        "singbox_up_to_date": "موتور ارتباطی Sing-box به‌روز است ({tag})",
        "singbox_updated": "موتور ارتباطی Sing-box به نسخه {tag} ارتقا یافت",
        "patten_up_to_date": "موتور اصلی PattN: به‌روز است ({tag})",
        "patten_updated": "موتور اصلی PattN: به نسخه {tag} ارتقا یافت",
        "v2rayn_up_to_date": "موتور اصلی PattN: به‌روز است ({tag})",
        "v2rayn_updated": "موتور اصلی PattN: به نسخه {tag} ارتقا یافت",
        "comp_xray_lbl": "هسته ارتباطی Xray",
        "comp_singbox_lbl": "موتور ارتباطی Sing-box TUN",
        "comp_aether_lbl": "هسته Aether",
        "comp_geo_lbl": "قوانین دیتابیس GeoIP & GeoSite",
        "comp_patten_lbl": "موتور اصلی PattN",
        "comp_v2rayn_lbl": "موتور اصلی PattN"
    }
}


def set_language(lang_code: str):
    global _CURRENT_LANG
    if lang_code in TRANSLATIONS:
        _CURRENT_LANG = lang_code
    elif lang_code in ("fa", "farsi", "persian"):
        _CURRENT_LANG = "fa"
    else:
        _CURRENT_LANG = "en"


def get_language() -> str:
    return _CURRENT_LANG


def tr(key: str, **kwargs) -> str:
    """Fetches translated string for current language with fallback to English."""
    lang_dict = TRANSLATIONS.get(_CURRENT_LANG, TRANSLATIONS["en"])
    text = lang_dict.get(key)
    if text is None:
        text = TRANSLATIONS["en"].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text
