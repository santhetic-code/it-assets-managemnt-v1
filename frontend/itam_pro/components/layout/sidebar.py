"""
Komponen Sidebar Navigasi Utama ITAM Pro (248px).
Dioptimalkan dengan rx.link (SPA Client-Side Routing) untuk perpindahan halaman instan.
"""

from typing import Any

import reflex as rx

from itam_pro.services.category_config import get_pinned_categories
from itam_pro.states.nav_state import NavState, SidebarCountsState
from itam_pro.styles import FONT_FAMILY, Color, FontSize, FontWeight, Radius, Shadow, Size

_SIDEBAR_SCROLL_CSS = f"""
.itam-sidebar-scroll::-webkit-scrollbar {{
    width: 5px;
}}
.itam-sidebar-scroll::-webkit-scrollbar-track {{
    background: transparent;
}}
.itam-sidebar-scroll::-webkit-scrollbar-button {{
    display: none;
    width: 0;
    height: 0;
}}
.itam-sidebar-scroll::-webkit-scrollbar-thumb {{
    background: transparent;
    border-radius: 9999px;
}}
.itam-sidebar-scroll:hover::-webkit-scrollbar-thumb {{
    background: {Color.WHITE_ALPHA_18};
}}
.itam-sidebar-scroll::-webkit-scrollbar-thumb:hover {{
    background: {Color.WHITE_ALPHA_22};
}}
@supports not selector(::-webkit-scrollbar) {{
    .itam-sidebar-scroll {{
        scrollbar-width: thin;
        scrollbar-color: {Color.WHITE_ALPHA_18} transparent;
    }}
}}
"""


_SIDEBAR_SCROLL_RESTORE_JS = """
(function () {
  var KEY = "itam_sidebar_scroll_top";
  function getSaved() {
    if (typeof window.__itamSidebarScrollTop === "number") {
      return window.__itamSidebarScrollTop;
    }
    try {
      var s = sessionStorage.getItem(KEY);
      return s ? parseInt(s, 10) || 0 : 0;
    } catch (e) {
      return 0;
    }
  }
  function saveVal(val) {
    window.__itamSidebarScrollTop = val;
    try {
      sessionStorage.setItem(KEY, String(val));
    } catch (e) {}
  }
  function bindAndRestore() {
    var el = document.getElementById("itam-desktop-sidebar-scroll");
    if (!el) return;
    if (!el.__itamScrollBound) {
      el.__itamScrollBound = true;
      var saved = getSaved();
      var restoring = saved > 0;
      function stopRestore() { restoring = false; }
      if (restoring) {
        el.scrollTop = saved;
        requestAnimationFrame(function () {
          if (restoring) el.scrollTop = saved;
          requestAnimationFrame(function () {
            if (restoring) el.scrollTop = saved;
            restoring = false;
          });
        });
      }
      el.addEventListener("wheel", stopRestore, { passive: true });
      el.addEventListener("touchstart", stopRestore, { passive: true });
      el.addEventListener("pointerdown", stopRestore, { passive: true });
      el.addEventListener("scroll", function () {
        if (!restoring) saveVal(el.scrollTop);
      }, { passive: true });
      el.addEventListener("mousedown", function () {
        saveVal(el.scrollTop);
      }, { passive: true });
      el.addEventListener("click", function () {
        saveVal(el.scrollTop);
      }, { passive: true });
    }
  }
  if (!window.__itamSidebarScrollGuard) {
    window.__itamSidebarScrollGuard = true;
    var mo = new MutationObserver(bindAndRestore);
    mo.observe(document.documentElement, { childList: true, subtree: true });
  }
  bindAndRestore();
})();
"""


def _nav_link_item(
    label: str,
    href: str,
    icon_tag: str | None = None,
    badge_count: Any | None = None,
    is_mobile: bool = False,
    indented: bool = False,
) -> rx.Component:
    """Render satu baris menu sidebar dengan pencocokan active_nav_target yang presisi."""
    is_active = (
        (NavState.active_path == "/assets")
        if href == "/assets"
        else (NavState.active_nav_target == href)
    )
    link_props: dict[str, Any] = {}
    if is_mobile:
        link_props["on_click"] = NavState.close_mobile_drawer

    return rx.link(
        rx.hstack(
            rx.hstack(
                rx.icon(
                    tag=icon_tag,
                    size=Size.ICON_MD,
                    color=rx.cond(is_active, Color.WHITE, Color.SIDEBAR_TEXT),
                )
                if icon_tag
                else rx.fragment(),
                rx.text(
                    label,
                    font_size=FontSize.SM if indented else FontSize.BASE,
                    font_weight=rx.cond(is_active, FontWeight.BOLD, FontWeight.MEDIUM),
                    color=rx.cond(is_active, Color.WHITE, Color.SIDEBAR_TEXT),
                ),
                spacing="3",
                align="center",
            ),
            rx.text(
                badge_count,
                font_size=FontSize.GROUP_LABEL,
                font_weight=FontWeight.BOLD,
                color=rx.cond(is_active, Color.WHITE, Color.SIDEBAR_MUTED),
                style=rx.Style(
                    {
                        "padding": "2px 8px",
                        "border_radius": Radius.FULL,
                        "background_color": rx.cond(
                            is_active,
                            Color.SIDEBAR_BADGE_ACTIVE_BG,
                            Color.SIDEBAR_BADGE_BG,
                        ),
                    }
                ),
            )
            if badge_count is not None
            else rx.fragment(),
            width="100%",
            justify="between",
            align="center",
        ),
        href=href,
        underline="none",
        custom_attrs={"prefetch": "intent"},
        style=rx.Style(
            {
                "width": "100%",
                "padding": "8px 12px 8px 28px" if indented else "10px 12px",
                "border_radius": Radius.CONTROL,
                "text_decoration": "none",
                "background": rx.cond(
                    is_active,
                    Color.SIDEBAR_HOVER if indented else Color.GRADIENT_PRIMARY,
                    "transparent",
                ),
                "box_shadow": rx.cond(
                    is_active,
                    "none" if indented else Shadow.SIDEBAR_ACTIVE,
                    "none",
                ),
                "display": "block",
                "font_family": FONT_FAMILY,
                "transition": "all 0.15s ease",
            }
        ),
        _hover=rx.Style(
            {
                "background": rx.cond(
                    is_active,
                    Color.SIDEBAR_HOVER if indented else Color.GRADIENT_PRIMARY,
                    Color.SIDEBAR_HOVER,
                ),
            }
        ),
        **link_props,
    )


def _sidebar_group(title: str, *items: rx.Component) -> rx.Component:
    return rx.vstack(
        rx.text(
            title.upper(),
            font_size=FontSize.GROUP_LABEL,
            font_weight=FontWeight.BOLD,
            color=Color.SIDEBAR_MUTED,
            letter_spacing="0.08em",
            padding_x="12px",
        ),
        rx.vstack(*items, spacing="1", width="100%"),
        spacing="2",
        align="start",
        width="100%",
    )


def _collapsible_sidebar_group(
    title: str,
    is_expanded: Any,
    on_toggle: Any,
    top_items: list[rx.Component],
    collapsible_items: list[rx.Component],
    max_height_px: str = "340px",
    badge_count: Any | None = None,
) -> rx.Component:
    """Grup menu sidebar yang sub-itemnya dapat disembunyikan/ditampilkan secara halus."""
    return rx.vstack(
        rx.el.button(
            rx.hstack(
                rx.text(
                    title.upper(),
                    font_size=FontSize.GROUP_LABEL,
                    font_weight=FontWeight.BOLD,
                    color=Color.SIDEBAR_MUTED,
                    letter_spacing="0.08em",
                ),
                rx.hstack(
                    rx.text(
                        badge_count,
                        font_size=FontSize.GROUP_LABEL,
                        font_weight=FontWeight.BOLD,
                        color=Color.SIDEBAR_MUTED,
                        style=rx.Style(
                            {
                                "padding": "1px 7px",
                                "border_radius": Radius.FULL,
                                "background_color": Color.SIDEBAR_BADGE_BG,
                            }
                        ),
                    )
                    if badge_count is not None
                    else rx.fragment(),
                    rx.icon(
                        tag="chevron-down",
                        size=14,
                        color=Color.SIDEBAR_MUTED,
                        style=rx.Style(
                            {
                                "transform": rx.cond(
                                    is_expanded, "rotate(0deg)", "rotate(-90deg)"
                                ),
                                "transition": "transform 0.22s ease",
                            }
                        ),
                    ),
                    spacing="2",
                    align="center",
                ),
                width="100%",
                justify="between",
                align="center",
            ),
            type="button",
            title=rx.cond(
                is_expanded,
                f"Sembunyikan menu {title}",
                f"Tampilkan menu {title}",
            ),
            aria_expanded=is_expanded,
            on_click=on_toggle,
            style=rx.Style(
                {
                    "width": "100%",
                    "padding": "4px 12px",
                    "background": "transparent",
                    "border": "none",
                    "border_radius": Radius.CONTROL,
                    "cursor": "pointer",
                    "font_family": FONT_FAMILY,
                    "transition": "background-color 0.15s ease",
                }
            ),
            _hover=rx.Style({"background_color": Color.SIDEBAR_HOVER}),
        ),
        rx.vstack(*top_items, spacing="1", width="100%", margin_top="8px")
        if top_items
        else rx.fragment(),
        rx.box(
            rx.vstack(*collapsible_items, spacing="1", width="100%"),
            style=rx.Style(
                {
                    "width": "100%",
                    "overflow": "hidden",
                    "margin_top": rx.cond(
                        is_expanded, "4px" if top_items else "8px", "0px"
                    ),
                    "max_height": rx.cond(is_expanded, max_height_px, "0px"),
                    "opacity": rx.cond(is_expanded, "1", "0"),
                    "pointer_events": rx.cond(is_expanded, "auto", "none"),
                    "transition": (
                        "max-height 0.28s cubic-bezier(0.22, 1, 0.36, 1), "
                        "opacity 0.2s ease, "
                        "margin-top 0.22s ease"
                    ),
                    "@media (prefers-reduced-motion: reduce)": {
                        "transition": "none",
                    },
                }
            ),
        ),
        spacing="0",
        align="start",
        width="100%",
    )


def sidebar_content(is_mobile: bool = False) -> rx.Component:
    """Isi navigasi sidebar 7 grup menu."""
    pinned_categories = get_pinned_categories()
    scroll_box_props: dict[str, Any] = {}
    if not is_mobile:
        scroll_box_props["id"] = "itam-desktop-sidebar-scroll"

    return rx.vstack(
        rx.el.style(_SIDEBAR_SCROLL_CSS),
        rx.script(_SIDEBAR_SCROLL_RESTORE_JS) if not is_mobile else rx.fragment(),
        # Header Brand Logo (Ikon cube 'box' + subjudul 'IT Assets Management')
        rx.hstack(
            rx.center(
                rx.icon(tag="box", size=20, color=Color.WHITE),
                width="36px",
                height="36px",
                background_color=Color.ACCENT_BRIGHT,
                border_radius=Radius.LOGO_BOX,
                flex_shrink="0",
            ),
            rx.vstack(
                rx.text(
                    "ITAM Pro",
                    font_size=FontSize.SUBTITLE,
                    font_weight=FontWeight.EXTRABOLD,
                    color=Color.WHITE,
                    line_height="1.1",
                ),
                rx.text(
                    "IT Assets Management",
                    font_size=FontSize.XS,
                    font_weight=FontWeight.MEDIUM,
                    color=Color.SIDEBAR_MUTED,
                    line_height="1.1",
                ),
                spacing="1",
                align="start",
            ),
            spacing="3",
            align="center",
            width="100%",
            padding="20px 16px 12px 16px",
        ),
        # Daftar Grup Menu
        rx.vstack(
            _sidebar_group(
                "Overview",
                _nav_link_item("Dashboard", "/dashboard", "layout-dashboard", is_mobile=is_mobile),
            ),
            _collapsible_sidebar_group(
                "Inventory",
                is_expanded=NavState.inventory_expanded,
                on_toggle=NavState.toggle_inventory_menu,
                top_items=[
                    _nav_link_item(
                        "Semua Aset",
                        "/assets",
                        "layout-grid",
                        badge_count=SidebarCountsState.sidebar_counts["all"],
                        is_mobile=is_mobile,
                    ),
                ],
                collapsible_items=[
                    _nav_link_item(
                        cfg["name"],
                        f"/assets?category={cfg['slug']}",
                        None,
                        badge_count=SidebarCountsState.sidebar_counts[cfg["slug"]],
                        is_mobile=is_mobile,
                        indented=True,
                    )
                    for cfg in pinned_categories[:7]  # 7 menu pertama (IT)
                ],
                max_height_px="420px",
            ),
            _collapsible_sidebar_group(
                "Aset Umum & Fasilitas",
                is_expanded=NavState.general_assets_expanded,
                on_toggle=NavState.toggle_general_assets_menu,
                top_items=[],
                collapsible_items=[
                    _nav_link_item(
                        cfg["name"],
                        f"/assets?category={cfg['slug']}",
                        None,
                        badge_count=SidebarCountsState.sidebar_counts[cfg["slug"]],
                        is_mobile=is_mobile,
                        indented=True,
                    )
                    for cfg in pinned_categories[7:]  # Sisa menu (AC, CCTV, dll)
                ],
                max_height_px="360px",
                badge_count=SidebarCountsState.general_assets_total,
            ),
            _sidebar_group(
                "Infrastructure",
                _nav_link_item(
                    "IP & Server (VM)", "/infrastructure/ip", "network", is_mobile=is_mobile
                ),
            ),
            _sidebar_group(
                "Operations",
                _nav_link_item(
                    "Jadwal Maintenance",
                    "/operations/maintenance",
                    "wrench",
                    is_mobile=is_mobile,
                ),
            ),
            _sidebar_group(
                "Laporan",
                _nav_link_item("Rekap Watt Server", "/watt-server", "zap", is_mobile=is_mobile),
            ),
            _sidebar_group(
                "Finance",
                _nav_link_item(
                    "Pembelian & Invoice",
                    "/finance/purchases",
                    "shopping-cart",
                    is_mobile=is_mobile,
                ),
            ),
            _sidebar_group(
                "Security",
                _nav_link_item(
                    "Credential Manager",
                    "/security/credentials",
                    "key-round",
                    is_mobile=is_mobile,
                ),
                _nav_link_item("Audit Log", "/audit-log", "scroll-text", is_mobile=is_mobile),
            ),
            _sidebar_group(
                "Admin",
                _nav_link_item(
                    "Pengaturan Akun", "/account-settings", "settings", is_mobile=is_mobile
                ),
            ),
            spacing="5",
            width="100%",
            padding="12px",
            class_name="itam-sidebar-scroll",
            style=rx.Style({"overflow_y": "auto", "overflow_x": "hidden", "flex": "1"}),
            **scroll_box_props,
        ),
        spacing="0",
        width=Size.SIDEBAR_W,
        height="100vh",
        style=rx.Style(
            {
                "background_color": Color.SIDEBAR,
                "position": "sticky",
                "top": "0",
                "left": "0",
                "flex_shrink": "0",
            }
        ),
    )


def sidebar() -> rx.Component:
    """Komponen sidebar desktop utama (dipanggil oleh base_layout.py)."""
    return sidebar_content(is_mobile=False)


def app_sidebar() -> rx.Component:
    """Alias kompatibilitas untuk sidebar."""
    return sidebar_content(is_mobile=False)


def mobile_sidebar_drawer() -> rx.Component:
    """Drawer navigasi sidebar untuk layar mobile (<900px)."""
    return rx.cond(
        NavState.mobile_drawer_open,
        rx.box(
            rx.box(
                on_click=NavState.close_mobile_drawer,
                style=rx.Style(
                    {
                        "position": "fixed",
                        "inset": "0",
                        "background_color": Color.SCRIM,
                        "z_index": "80",
                    }
                ),
            ),
            rx.box(
                sidebar_content(is_mobile=True),
                style=rx.Style(
                    {
                        "position": "fixed",
                        "top": "0",
                        "left": "0",
                        "bottom": "0",
                        "width": Size.SIDEBAR_W,
                        "z_index": "90",
                    }
                ),
            ),
        ),
        rx.fragment(),
    )


__all__ = [
    "app_sidebar",
    "mobile_sidebar_drawer",
    "sidebar",
    "sidebar_content",
]
