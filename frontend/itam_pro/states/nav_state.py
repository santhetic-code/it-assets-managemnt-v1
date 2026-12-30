"""
State Navigasi & Layout Responsif ITAM Pro.
Memastikan item sidebar hanya menyorot route yang benar-benar aktif.
"""

from typing import Any

import reflex as rx

from itam_pro.services.router_utils import get_current_params, get_current_raw_path

DEFAULT_SIDEBAR_COUNTS: dict[str, int] = {
    "all": 0,
    "komputer": 0,
    "laptop": 0,
    "monitor": 0,
    "keyboard-mouse": 0,
    "ssd-hdd": 0,
    "ram": 0,
    "ups": 0,
    "ac": 0,
    "cctv": 0,
    "kendaraan": 0,
    "furnitur": 0,
    "jaringan": 0,
    "lainnya": 0,
}


class SidebarCountsState(rx.State):
    """State ringan khusus angka badge kategori pada Sidebar di semua halaman."""

    sidebar_counts: dict[str, int] = dict(DEFAULT_SIDEBAR_COUNTS)

    @rx.var(cache=True)
    def general_assets_total(self) -> int:
        """Total unit kategori Aset Umum & Fasilitas."""
        sc = self.sidebar_counts
        return sum(
            sc.get(slug, 0)
            for slug in ("ac", "cctv", "kendaraan", "furnitur", "jaringan", "lainnya")
        )


class NavState(rx.State):
    """State untuk drawer navigasi mobile, lipat menu aset, dan deteksi path aktif."""

    mobile_drawer_open: bool = False
    mobile_sidebar_open: bool = False
    inventory_expanded: bool = False
    general_assets_expanded: bool = False
    active_menu: str = "Dashboard"
    breadcrumb_group: str = "Overview"
    breadcrumb_page: str = "Dashboard"
    global_search_query: str = ""

    @rx.var(cache=True)
    def active_path(self) -> str:
        """Kembalikan path URL aktual tanpa query string atau trailing slash."""
        raw = get_current_raw_path(self.router).strip()
        if not raw:
            raw = "/dashboard"
        clean = raw.split("?", 1)[0].split("#", 1)[0].rstrip("/")
        return clean if clean else "/dashboard"

    @rx.var(cache=True)
    def active_nav_target(self) -> str:
        """Kembalikan target navigasi spesifik termasuk ?category=... saat berada di /assets."""
        path = self.active_path
        params = get_current_params(self.router)
        cat = str(params.get("category") or params.get("slug") or "").strip().lower()
        if path.startswith("/assets/c/"):
            cat = path.split("/assets/c/", 1)[1].strip("/").lower()
            path = "/assets"

        # Cek apakah kategori ada di 13 slug kita
        valid_slugs = [
            "komputer", "laptop", "monitor", "keyboard-mouse", "ssd-hdd",
            "ram", "ups", "ac", "cctv", "kendaraan", "furnitur", "jaringan", "lainnya"
        ]
        if path == "/assets" and cat in valid_slugs:
            return f"/assets?category={cat}"
        return path

    @rx.event
    def toggle_inventory_menu(self) -> None:
        """Tampilkan atau sembunyikan subkategori IT pada grup Inventory."""
        self.inventory_expanded = not self.inventory_expanded

    @rx.event
    def toggle_general_assets_menu(self) -> None:
        """Tampilkan atau sembunyikan subkategori pada grup Aset Umum & Fasilitas."""
        self.general_assets_expanded = not self.general_assets_expanded

    @rx.event
    def toggle_mobile_drawer(self) -> None:
        self.mobile_drawer_open = not self.mobile_drawer_open
        self.mobile_sidebar_open = self.mobile_drawer_open

    @rx.event
    def close_mobile_drawer(self) -> None:
        if self.mobile_drawer_open or self.mobile_sidebar_open:
            self.mobile_drawer_open = False
            self.mobile_sidebar_open = False

    @rx.event
    def toggle_mobile_sidebar(self) -> None:
        self.toggle_mobile_drawer()

    @rx.event
    def close_mobile_sidebar(self) -> None:
        self.close_mobile_drawer()

    @rx.event
    def set_global_search_query(self, value: str) -> None:
        if self.global_search_query != value:
            self.global_search_query = value

    @rx.event
    def set_page_context(self, group: str, page: str) -> None:
        if self.breadcrumb_group != group:
            self.breadcrumb_group = group
        if self.breadcrumb_page != page:
            self.breadcrumb_page = page
        if self.active_menu != page:
            self.active_menu = page
        self.close_mobile_drawer()

    @rx.event
    def select_menu(
        self,
        group: str,
        label: str,
        route: str,
        is_ready: bool,
    ) -> Any:
        self.close_mobile_drawer()
        if is_ready:
            self.breadcrumb_group = group
            self.breadcrumb_page = label
            self.active_menu = label
            return rx.redirect(route)

        return rx.toast.info(
            f"Halaman '{label}' ({group}) akan segera tersedia pada tahap berikutnya.",
            position="top-right",
        )


__all__ = ["DEFAULT_SIDEBAR_COUNTS", "NavState", "SidebarCountsState"]
