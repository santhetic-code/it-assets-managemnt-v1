"""
Komponen Dialog Konfirmasi Hapus Reusable ITAM Pro.
"""

from typing import Any

import reflex as rx

from itam_pro.styles import FONT_FAMILY, Color, FontSize, FontWeight, Radius, Shadow, Size, Space


def confirm_delete_dialog(
    is_open: Any,
    title: str,
    description: Any,
    on_cancel: Any,
    on_confirm: Any,
    error_message: Any = "",
    is_loading: Any = False,
) -> rx.Component:
    """Dialog modal konfirmasi sebelum menghapus data."""
    error_box = rx.hstack(
        rx.icon(tag="circle-alert", size=16, color=Color.DANGER_FG),
        rx.text(
            error_message,
            font_size=FontSize.SM,
            font_weight=FontWeight.SEMIBOLD,
            color=Color.DANGER_FG,
        ),
        spacing="2",
        align="center",
        width="100%",
        padding="10px 12px",
        style=rx.Style(
            {
                "background_color": Color.DANGER_BG,
                "border_radius": Radius.CONTROL,
            }
        ),
    )
    if isinstance(error_message, rx.Var):
        error_section: rx.Component = rx.cond(error_message != "", error_box, rx.fragment())
    elif error_message:
        error_section = error_box
    else:
        error_section = rx.fragment()

    confirm_label: Any = (
        rx.cond(is_loading, "Menghapus...", "Ya, Hapus")
        if isinstance(is_loading, rx.Var)
        else ("Menghapus..." if is_loading else "Ya, Hapus")
    )
    btn_cursor: Any = (
        rx.cond(is_loading, "not-allowed", "pointer")
        if isinstance(is_loading, rx.Var)
        else ("not-allowed" if is_loading else "pointer")
    )
    btn_opacity: Any = (
        rx.cond(is_loading, "0.6", "1")
        if isinstance(is_loading, rx.Var)
        else ("0.6" if is_loading else "1")
    )

    return rx.cond(
        is_open,
        rx.box(
            rx.box(
                on_click=on_cancel,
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
                rx.vstack(
                    rx.hstack(
                        rx.center(
                            rx.icon(
                                tag="triangle-alert",
                                size=Size.ICON_MD,
                                color=Color.DANGER_FG,
                            ),
                            width="40px",
                            height="40px",
                            background_color=Color.DANGER_BG,
                            border_radius=Radius.CONTROL,
                            flex_shrink="0",
                        ),
                        rx.vstack(
                            rx.text(
                                title,
                                font_size=FontSize.SUBTITLE,
                                font_weight=FontWeight.EXTRABOLD,
                                color=Color.TEXT,
                            ),
                            rx.text(
                                description,
                                font_size=FontSize.SM,
                                font_weight=FontWeight.REGULAR,
                                color=Color.MUTED,
                                line_height="1.45",
                            ),
                            spacing="1",
                            align="start",
                        ),
                        spacing="3",
                        align="start",
                        width="100%",
                    ),
                    error_section,
                    rx.hstack(
                        rx.el.button(
                            "Batal",
                            type="button",
                            disabled=is_loading,
                            on_click=on_cancel,
                            style=rx.Style(
                                {
                                    "height": Size.FILTER_CONTROL_H,
                                    "padding": "0 18px",
                                    "background_color": Color.SURFACE,
                                    "color": Color.TEXT,
                                    "border": f"1px solid {Color.INPUT_BORDER}",
                                    "border_radius": Radius.CONTROL,
                                    "font_family": FONT_FAMILY,
                                    "font_size": FontSize.SM,
                                    "font_weight": FontWeight.BOLD,
                                    "cursor": btn_cursor,
                                    "opacity": btn_opacity,
                                }
                            ),
                        ),
                        rx.el.button(
                            confirm_label,
                            type="button",
                            disabled=is_loading,
                            on_click=on_confirm,
                            style=rx.Style(
                                {
                                    "height": Size.FILTER_CONTROL_H,
                                    "padding": "0 18px",
                                    "background_color": Color.DANGER_FG,
                                    "color": Color.WHITE,
                                    "border": "none",
                                    "border_radius": Radius.CONTROL,
                                    "font_family": FONT_FAMILY,
                                    "font_size": FontSize.SM,
                                    "font_weight": FontWeight.BOLD,
                                    "cursor": btn_cursor,
                                    "opacity": btn_opacity,
                                }
                            ),
                        ),
                        spacing="3",
                        justify="end",
                        width="100%",
                        margin_top=Space.S3,
                    ),
                    spacing="4",
                    width="100%",
                ),
                role="alertdialog",
                aria_modal="true",
                style=rx.Style(
                    {
                        "position": "fixed",
                        "top": "50%",
                        "left": "50%",
                        "transform": "translate(-50%, -50%)",
                        "width": "92%",
                        "max_width": "420px",
                        "background_color": Color.SURFACE,
                        "border": f"1px solid {Color.BORDER}",
                        "border_radius": Radius.CARD,
                        "box_shadow": Shadow.POPOVER,
                        "padding": Space.S6,
                        "z_index": "90",
                    }
                ),
            ),
        ),
        rx.fragment(),
    )
