"""
Komponen DynamicForm Modal Tambah / Edit Aset ITAM Pro (Tahap 6c-1).
Menyesuaikan seksi Spesifikasi secara otomatis berdasarkan kategori yang dipilih,
mengunci kategori saat dibuka dari `/assets/c/[slug]`, dan menampilkan peringatan
non-blocking bila SN/PID sudah digunakan oleh aset lain.
"""

from typing import Any

import reflex as rx

from itam_pro.states.asset_state import AssetState
from itam_pro.styles import (
    FONT_FAMILY,
    Color,
    FontSize,
    FontWeight,
    Radius,
    Shadow,
    Size,
    Space,
)


def _field_label(text: str, required: Any = False) -> rx.Component:
    asterisk = rx.text(
        "*",
        font_size=FontSize.SM,
        font_weight=FontWeight.BOLD,
        color=Color.DANGER_FG,
    )
    if isinstance(required, rx.Var):
        req_indicator = rx.cond(required, asterisk, rx.fragment())
    elif required:
        req_indicator = asterisk
    else:
        req_indicator = rx.fragment()

    return rx.hstack(
        rx.text(
            text,
            font_size=FontSize.SM,
            font_weight=FontWeight.SEMIBOLD,
            color=Color.TEXT,
        ),
        req_indicator,
        spacing="1",
        align="center",
    )


def _section_divider(title: str) -> rx.Component:
    return rx.vstack(
        rx.text(
            title.upper(),
            font_size=FontSize.GROUP_LABEL,
            font_weight=FontWeight.BOLD,
            color=Color.ACCENT,
            letter_spacing="0.06em",
        ),
        rx.box(
            style=rx.Style(
                {
                    "width": "100%",
                    "height": "1px",
                    "background_color": Color.BORDER,
                }
            )
        ),
        spacing="1",
        align="start",
        width="100%",
        padding_top="4px",
    )


def _text_input(
    value: Any,
    on_change: Any | None = None,
    placeholder: str = "",
    disabled: Any = False,
    input_type: str = "text",
    list_id: str | None = None,
) -> rx.Component:
    input_props: dict[str, Any] = {
        "type": input_type,
        "value": value,
        "placeholder": placeholder,
        "disabled": disabled,
        "read_only": on_change is None,
        "list": list_id,
        "style": rx.Style(
            {
                "width": "100%",
                "height": Size.FILTER_CONTROL_H,
                "padding": "0 12px",
                "background_color": rx.cond(disabled, Color.TABLE_HEADER_BG, Color.SURFACE),
                "color": rx.cond(disabled, Color.MUTED, Color.TEXT),
                "border": f"1px solid {Color.INPUT_BORDER}",
                "border_radius": Radius.CONTROL,
                "font_family": FONT_FAMILY,
                "font_size": FontSize.SM,
                "outline": "none",
            }
        ),
    }
    if on_change is not None:
        input_props["on_change"] = on_change

    return rx.el.input(**input_props)


def _select_input(
    options: Any,
    value: Any,
    on_change: Any,
    disabled: Any = False,
    placeholder: str = "",
) -> rx.Component:
    select_children: list[Any] = []
    if placeholder:
        select_children.append(rx.el.option(placeholder, value=""))
    select_children.append(rx.foreach(options, lambda opt: rx.el.option(opt, value=opt)))
    return rx.box(
        rx.el.select(
            *select_children,
            value=value,
            on_change=on_change,
            disabled=disabled,
            style=rx.Style(
                {
                    "width": "100%",
                    "height": Size.FILTER_CONTROL_H,
                    "padding": "0 32px 0 12px",
                    "background_color": rx.cond(disabled, Color.TABLE_HEADER_BG, Color.SURFACE),
                    "color": rx.cond(disabled, Color.MUTED, Color.TEXT),
                    "border": f"1px solid {Color.INPUT_BORDER}",
                    "border_radius": Radius.CONTROL,
                    "font_family": FONT_FAMILY,
                    "font_size": FontSize.SM,
                    "font_weight": FontWeight.MEDIUM,
                    "outline": "none",
                    "cursor": rx.cond(disabled, "not-allowed", "pointer"),
                    "appearance": "none",
                    "-webkit-appearance": "none",
                }
            ),
        ),
        rx.icon(
            tag="chevron-down",
            size=15,
            color=Color.MUTED,
            style=rx.Style(
                {
                    "position": "absolute",
                    "right": "10px",
                    "top": "50%",
                    "transform": "translateY(-50%)",
                    "pointer_events": "none",
                }
            ),
        ),
        style=rx.Style({"position": "relative", "width": "100%"}),
    )


def _dynamic_multiselect_chip(key: str, opt: Any) -> rx.Component:
    """Render satu opsi checkbox untuk field tipe multiselect."""
    is_checked = AssetState.form_attributes[key].to(list).contains(opt)
    return rx.el.label(
        rx.hstack(
            rx.el.input(
                type="checkbox",
                checked=is_checked,
                on_change=AssetState.toggle_form_multiselect(key, opt),
                style=rx.Style(
                    {
                        "width": "16px",
                        "height": "16px",
                        "accent_color": Color.ACCENT,
                        "cursor": "pointer",
                        "margin": "0",
                    }
                ),
            ),
            rx.text(
                opt,
                font_size=FontSize.SM,
                font_weight=FontWeight.SEMIBOLD,
                color=rx.cond(is_checked, Color.ACCENT, Color.TEXT),
            ),
            spacing="2",
            align="center",
        ),
        style=rx.Style(
            {
                "padding": "8px 14px",
                "background_color": rx.cond(
                    is_checked, Color.INFO_BG, Color.TABLE_HEADER_BG
                ),
                "border": rx.cond(
                    is_checked,
                    f"1px solid {Color.ACCENT}",
                    f"1px solid {Color.INPUT_BORDER}",
                ),
                "border_radius": Radius.CONTROL,
                "cursor": "pointer",
                "display": "inline-flex",
            }
        ),
    )


def _grid_2(left: rx.Component, right: rx.Component) -> rx.Component:
    return rx.box(
        left,
        right,
        style=rx.Style(
            {
                "width": "100%",
                "display": "grid",
                "grid_template_columns": "1fr 1fr",
                "gap": Space.S4,
            }
        ),
    )


def _lokasi_field() -> rx.Component:
    return rx.vstack(
        _field_label("Lokasi", required=True),
        _select_input(
            options=AssetState.form_lokasi_options,
            value=AssetState.form_lokasi,
            on_change=AssetState.set_form_lokasi,
            placeholder="Pilih lokasi...",
        ),
        spacing="1",
        align="start",
        width="100%",
    )


def _keterangan_field() -> rx.Component:
    return rx.vstack(
        _field_label("Keterangan (Opsional)"),
        _text_input(
            value=AssetState.form_catatan,
            on_change=AssetState.set_form_catatan,
            placeholder="Keterangan tambahan (opsional)...",
        ),
        spacing="1",
        align="start",
        width="100%",
    )


def _komputer_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    is_bkp = AssetState.form_is_komputer_backup
    is_ops = AssetState.form_is_komputer_operasional
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Kategori Komputer", required=True),
                _select_input(
                    options=["Operasional", "Server", "Backup"],
                    value=AssetState.form_sub_kategori,
                    on_change=AssetState.set_form_sub_kategori,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Nama Aset / Hostname", required=~is_bkp),
                _text_input(
                    value=AssetState.form_nama_aset,
                    on_change=AssetState.set_form_nama_aset,
                    placeholder="PC - DIREKTUR / SERVER OTOMAX H2H",
                    disabled=is_bkp,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("User / Pengguna", required=is_ops),
                _text_input(
                    value=AssetState.form_digunakan_oleh,
                    on_change=AssetState.set_form_digunakan_oleh,
                    placeholder="Nama user / pemegang PC (khusus Operasional)",
                    disabled=~is_ops,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Operasi System", required=~is_bkp),
                _text_input(
                    value=attrs["os"],
                    on_change=lambda v: AssetState.set_form_attr("os", v),
                    placeholder="Contoh: Windows 10 / Windows 11 Pro",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("RAM", required=True),
                _text_input(
                    value=attrs["ram"],
                    on_change=lambda v: AssetState.set_form_attr("ram", v),
                    placeholder="Contoh: 4x 32GB DDR4",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("VGA (Opsional)"),
                _text_input(
                    value=attrs["vga"],
                    on_change=lambda v: AssetState.set_form_attr("vga", v),
                    placeholder="Contoh: NVIDIA GeForce GT 1030",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Processor", required=True),
                _text_input(
                    value=attrs["cpu"],
                    on_change=lambda v: AssetState.set_form_attr("cpu", v),
                    placeholder="Contoh: Intel Core i7 13700",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Mainboard", required=True),
                _text_input(
                    value=attrs["mainboard"],
                    on_change=lambda v: AssetState.set_form_attr("mainboard", v),
                    placeholder="Contoh: ASUS WS X299 SAGE",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("SSD/HDD", required=~is_bkp),
                _text_input(
                    value=attrs["hdd_ssd"],
                    on_change=lambda v: AssetState.set_form_attr("hdd_ssd", v),
                    placeholder="Contoh: SSD NVMe 512 GB",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            _lokasi_field(),
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _laptop_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Pengguna", required=True),
                _text_input(
                    value=AssetState.form_digunakan_oleh,
                    on_change=AssetState.set_form_digunakan_oleh,
                    placeholder="Nama pengguna laptop",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Operasi System", required=True),
                _text_input(
                    value=attrs["os"],
                    on_change=lambda v: AssetState.set_form_attr("os", v),
                    placeholder="Contoh: Windows 11 Pro",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Merk Laptop (Opsional)"),
                _text_input(
                    value=attrs["merk"],
                    on_change=lambda v: AssetState.set_form_attr("merk", v),
                    placeholder="Contoh: Lenovo ThinkPad / ASUS",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            _lokasi_field(),
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _monitor_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    is_unused = AssetState.form_is_sub_tidak_digunakan
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Kategori", required=True),
                _select_input(
                    options=["Digunakan", "Tidak Digunakan"],
                    value=AssetState.form_sub_kategori,
                    on_change=AssetState.set_form_sub_kategori,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Pengguna", required=~is_unused),
                _text_input(
                    value=AssetState.form_digunakan_oleh,
                    on_change=AssetState.set_form_digunakan_oleh,
                    placeholder="Non-aktif jika Tidak Digunakan",
                    disabled=is_unused,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Merk Monitor", required=True),
                _text_input(
                    value=attrs["merk"],
                    on_change=lambda v: AssetState.set_form_attr("merk", v),
                    placeholder="Contoh: LG, Samsung, Dell...",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Nomor Seri (Opsional)"),
                _text_input(
                    value=AssetState.form_sn_pid,
                    on_change=AssetState.set_form_sn_pid,
                    placeholder="Nomor seri monitor",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label('Ukuran Layar (inci ")', required=True),
                _text_input(
                    value=attrs["ukuran_layar"],
                    on_change=lambda v: AssetState.set_form_attr("ukuran_layar", v),
                    placeholder="Contoh: 24 atau 21,5",
                    input_type="text",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            _lokasi_field(),
        ),
        rx.vstack(
            _field_label("Konektivitas (HDMI, VGA, DVI)", required=True),
            rx.hstack(
                _dynamic_multiselect_chip("konektivitas", "HDMI"),
                _dynamic_multiselect_chip("konektivitas", "VGA"),
                _dynamic_multiselect_chip("konektivitas", "DVI"),
                spacing="2",
                wrap="wrap",
            ),
            spacing="1",
            align="start",
            width="100%",
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _kbm_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    is_unused = AssetState.form_is_sub_tidak_digunakan
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Kategori", required=True),
                _select_input(
                    options=["Digunakan", "Tidak Digunakan"],
                    value=AssetState.form_sub_kategori,
                    on_change=AssetState.set_form_sub_kategori,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Pengguna", required=~is_unused),
                _text_input(
                    value=AssetState.form_digunakan_oleh,
                    on_change=AssetState.set_form_digunakan_oleh,
                    placeholder="Non-aktif jika Tidak Digunakan",
                    disabled=is_unused,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Merk", required=True),
                _text_input(
                    value=attrs["merk"],
                    on_change=lambda v: AssetState.set_form_attr("merk", v),
                    placeholder="Contoh: Logitech K120 + B100",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            _lokasi_field(),
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _ssd_ram_form_section(is_ram: bool = False) -> rx.Component:
    attrs: Any = AssetState.form_attributes
    is_unused = AssetState.form_is_sub_tidak_digunakan
    merk_lbl = "Merk serta Ukuran RAM" if is_ram else "Merk serta Ukuran SSD/HDD"
    tipe_lbl = "Tipe RAM (DDR3, DDR4, DDR5)" if is_ram else "Tipe SSD/HDD (SATA, M.2)"
    tipe_opts = AssetState.form_ram_tipe_options if is_ram else AssetState.form_ssd_tipe_options
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Kategori", required=True),
                _select_input(
                    options=["Digunakan", "Tidak Digunakan"],
                    value=AssetState.form_sub_kategori,
                    on_change=AssetState.set_form_sub_kategori,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Pengguna (ID Aset Komputer)", required=~is_unused),
                _select_input(
                    options=AssetState.form_computer_select_options,
                    value=AssetState.form_digunakan_oleh,
                    on_change=AssetState.set_form_digunakan_oleh,
                    disabled=is_unused,
                    placeholder="Pilih ID Komputer (PC / SRV)...",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label(merk_lbl, required=True),
                _text_input(
                    value=attrs["merk_ukuran"],
                    on_change=lambda v: AssetState.set_form_attr("merk_ukuran", v),
                    placeholder=(
                        "Contoh: Kingston 16GB"
                        if is_ram
                        else "Contoh: Samsung EVO 512GB"
                    ),
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label(tipe_lbl, required=True),
                _select_input(
                    options=tipe_opts,
                    value=attrs["tipe_memori"],
                    on_change=lambda v: AssetState.set_form_attr("tipe_memori", v),
                    placeholder="Pilih tipe...",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            _lokasi_field(),
            rx.cond(
                not is_ram,
                rx.vstack(
                    _field_label("Nomor Seri (Opsional)"),
                    _text_input(
                        value=AssetState.form_sn_pid,
                        on_change=AssetState.set_form_sn_pid,
                        placeholder="Nomor seri SSD/HDD",
                    ),
                    spacing="1",
                    align="start",
                    width="100%",
                ),
                rx.box(),
            ),
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _ups_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    is_unused = AssetState.form_is_sub_tidak_digunakan
    selected_pcs: Any = AssetState.form_ups_selected_pcs
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Kategori", required=True),
                _select_input(
                    options=["Digunakan", "Tidak Digunakan"],
                    value=AssetState.form_sub_kategori,
                    on_change=AssetState.set_form_sub_kategori,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Merk UPS", required=True),
                _text_input(
                    value=attrs["merk"],
                    on_change=lambda v: AssetState.set_form_attr("merk", v),
                    placeholder="Contoh: APC / ICA / Prolink",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Kategori Aki", required=True),
                _select_input(
                    options=AssetState.form_ups_aki_options,
                    value=attrs["jenis_aki"],
                    on_change=lambda v: AssetState.set_form_attr("jenis_aki", v),
                    placeholder="Pilih kategori aki...",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Kapasitas (Satuan Watt)", required=True),
                _text_input(
                    value=attrs["kapasitas_watt"],
                    on_change=lambda v: AssetState.set_form_attr("kapasitas_watt", v),
                    placeholder="Contoh: 650",
                    input_type="number",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("ID PC (Boleh lebih dari satu)", required=~is_unused),
                _select_input(
                    options=AssetState.form_ups_available_pc_options,
                    value=AssetState.form_ups_pc_picker,
                    on_change=AssetState.add_ups_pc,
                    disabled=is_unused,
                    placeholder="Pilih ID Komputer untuk ditambahkan...",
                ),
                rx.cond(
                    selected_pcs.length() > 0,
                    rx.hstack(
                        rx.foreach(
                            selected_pcs,
                            lambda pc_id: rx.hstack(
                                rx.text(
                                    pc_id,
                                    font_size=FontSize.XS,
                                    font_weight=FontWeight.BOLD,
                                    color=Color.ACCENT,
                                ),
                                rx.cond(
                                    ~is_unused,
                                    rx.el.button(
                                        "×",
                                        type="button",
                                        on_click=AssetState.remove_ups_pc(pc_id),
                                        style=rx.Style(
                                            {
                                                "background": "transparent",
                                                "border": "none",
                                                "color": Color.ACCENT,
                                                "font_weight": FontWeight.BOLD,
                                                "cursor": "pointer",
                                                "padding": "0 2px",
                                                "line_height": "1",
                                            }
                                        ),
                                    ),
                                    rx.fragment(),
                                ),
                                spacing="1",
                                align="center",
                                padding="4px 10px",
                                style=rx.Style(
                                    {
                                        "background_color": Color.INFO_BG,
                                        "border": f"1px solid {Color.ACCENT}",
                                        "border_radius": Radius.FULL,
                                    }
                                ),
                            ),
                        ),
                        spacing="2",
                        wrap="wrap",
                        padding_top="4px",
                    ),
                    rx.fragment(),
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            _lokasi_field(),
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _ac_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Merk AC", required=True),
                _text_input(
                    value=attrs["merk"],
                    on_change=lambda v: AssetState.set_form_attr("merk", v),
                    placeholder="Contoh: Daikin 1 PK / Panasonic",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            _lokasi_field(),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Terakhir Cleaning (Dari Maintenance)"),
                _text_input(
                    value=attrs["terakhir_cleaning"],
                    disabled=True,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Cleaning Berikutnya (Dari Maintenance)"),
                _text_input(
                    value=attrs["cleaning_berikutnya"],
                    disabled=True,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        rx.vstack(
            _field_label("Ruangan", required=True),
            _text_input(
                value=attrs["ruangan"],
                on_change=lambda v: AssetState.set_form_attr("ruangan", v),
                placeholder="Contoh: Ruangan Programmer",
            ),
            spacing="1",
            align="start",
            width="100%",
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _cctv_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Merk CCTV", required=True),
                _text_input(
                    value=attrs["merk"],
                    on_change=lambda v: AssetState.set_form_attr("merk", v),
                    placeholder="Contoh: Hikvision / Dahua",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            _lokasi_field(),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Ruangan", required=True),
                _text_input(
                    value=attrs["ruangan"],
                    on_change=lambda v: AssetState.set_form_attr("ruangan", v),
                    placeholder="Contoh: Ruangan Programmer",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Status", required=True),
                _select_input(
                    options=["Aktif", "Perbaikan", "Rusak"],
                    value=AssetState.form_status,
                    on_change=AssetState.set_form_status,
                    placeholder="Pilih status...",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _kendaraan_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Jenis Kendaraan", required=True),
                _select_input(
                    options=["Motor", "Mobil"],
                    value=attrs["jenis_kendaraan"],
                    on_change=lambda v: AssetState.set_form_attr(
                        "jenis_kendaraan", v
                    ),
                    placeholder="Pilih jenis kendaraan...",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Merk Tipe Kendaraan", required=True),
                _text_input(
                    value=attrs["merk_tipe"],
                    on_change=lambda v: AssetState.set_form_attr("merk_tipe", v),
                    placeholder="Contoh: Honda Vario 160 / Toyota Avanza",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Plat Nomor", required=True),
                _text_input(
                    value=attrs["plat_nomor"],
                    on_change=lambda v: AssetState.set_form_attr("plat_nomor", v),
                    placeholder="Contoh: R 1234 AB",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            _lokasi_field(),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Jatuh Tempo Pajak Tahunan", required=True),
                _text_input(
                    value=attrs["pajak_tahunan"],
                    on_change=lambda v: AssetState.set_form_attr(
                        "pajak_tahunan", v
                    ),
                    input_type="date",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Jatuh Tempo Pajak 5 Tahunan", required=True),
                _text_input(
                    value=attrs["pajak_5tahunan"],
                    on_change=lambda v: AssetState.set_form_attr(
                        "pajak_5tahunan", v
                    ),
                    input_type="date",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Terakhir Service (Dari Maintenance)"),
                _text_input(
                    value=attrs["terakhir_service"],
                    disabled=True,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Service Berikutnya (Dari Maintenance)"),
                _text_input(
                    value=attrs["service_berikutnya"],
                    disabled=True,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _furnitur_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    is_unused = AssetState.form_is_sub_tidak_digunakan
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Kategori", required=True),
                _select_input(
                    options=["Digunakan", "Tidak Digunakan"],
                    value=AssetState.form_sub_kategori,
                    on_change=AssetState.set_form_sub_kategori,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Jenis Furnitur", required=True),
                _select_input(
                    options=["Meja", "Kursi", "Lemari"],
                    value=attrs["jenis_furnitur"],
                    on_change=lambda v: AssetState.set_form_attr(
                        "jenis_furnitur", v
                    ),
                    placeholder="Pilih jenis furnitur...",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Digunakan (User)", required=~is_unused),
                _text_input(
                    value=AssetState.form_digunakan_oleh,
                    on_change=AssetState.set_form_digunakan_oleh,
                    placeholder="Non-aktif jika Tidak Digunakan",
                    disabled=is_unused,
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Kondisi", required=True),
                _select_input(
                    options=["Baik", "Rusak Ringan", "Rusak Berat"],
                    value=AssetState.form_kondisi,
                    on_change=AssetState.set_form_kondisi,
                    placeholder="Pilih kondisi...",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _lokasi_field(),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _jaringan_form_section() -> rx.Component:
    attrs: Any = AssetState.form_attributes
    return rx.vstack(
        _grid_2(
            rx.vstack(
                _field_label("Jenis Perangkat", required=True),
                _text_input(
                    value=attrs["jenis_perangkat"],
                    on_change=lambda v: AssetState.set_form_attr(
                        "jenis_perangkat", v
                    ),
                    placeholder="Contoh: Router / Switch / Access Point",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("Merk & Tipe Model", required=True),
                _text_input(
                    value=attrs["merk_tipe"],
                    on_change=lambda v: AssetState.set_form_attr("merk_tipe", v),
                    placeholder="Contoh: MikroTik RB4011 / UniFi U6-Pro",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            rx.vstack(
                _field_label("Nomor Seri (Opsional)"),
                _text_input(
                    value=AssetState.form_sn_pid,
                    on_change=AssetState.set_form_sn_pid,
                    placeholder="Nomor seri perangkat jaringan",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.vstack(
                _field_label("IP Address / Nama SSID (Opsional)"),
                _text_input(
                    value=attrs["ip_ssid"],
                    on_change=lambda v: AssetState.set_form_attr("ip_ssid", v),
                    placeholder="Contoh: 192.168.1.1 / WIFI-OFFICE-14",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _grid_2(
            _lokasi_field(),
            rx.vstack(
                _field_label("Ruangan / Titik Penempatan", required=True),
                _text_input(
                    value=attrs["ruangan"],
                    on_change=lambda v: AssetState.set_form_attr("ruangan", v),
                    placeholder="Contoh: Rak Server Utama, Plafon Ruang Programmer",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
        ),
        _keterangan_field(),
        spacing="3",
        width="100%",
    )


def _lainnya_custom_column_input(col: Any) -> rx.Component:
    """Render satu input kolom kustom mengikuti tipe kolom (Teks, Angka, Tanggal, Rupiah)."""
    col_key = col["key"]
    col_val = col["value"]
    return rx.vstack(
        rx.hstack(
            rx.text(
                col["label"],
                font_size=FontSize.SM,
                font_weight=FontWeight.SEMIBOLD,
                color=Color.TEXT,
            ),
            rx.box(
                rx.text(
                    col["type"],
                    font_size="10px",
                    font_weight=FontWeight.BOLD,
                    color=Color.ACCENT,
                ),
                padding="1px 7px",
                border_radius=Radius.FULL,
                background_color=Color.INFO_BG,
            ),
            spacing="2",
            align="center",
        ),
        rx.match(
            col["type"],
            (
                "Tanggal",
                _text_input(
                    value=col_val,
                    on_change=lambda v: AssetState.set_form_custom_value(col_key, v),
                    input_type="date",
                ),
            ),
            (
                "Angka",
                _text_input(
                    value=col_val,
                    on_change=lambda v: AssetState.set_form_custom_value(col_key, v),
                    input_type="number",
                ),
            ),
            (
                "Rupiah",
                _text_input(
                    value=col_val,
                    on_change=lambda v: AssetState.set_form_custom_value(col_key, v),
                    input_type="text",
                ),
            ),
            _text_input(
                value=col_val,
                on_change=lambda v: AssetState.set_form_custom_value(col_key, v),
                input_type="text",
            ),
        ),
        spacing="1",
        align="start",
        width="100%",
    )


def _lainnya_custom_form_section() -> rx.Component:
    """Menu 13 Lainnya: Form dinamis mengikuti daftar kolom tabel kustom yang dipilih."""
    return rx.cond(
        AssetState.has_custom_tables,
        rx.vstack(
            rx.vstack(
                _field_label("Tabel Kustom", required=True),
                _select_input(
                    options=AssetState.form_custom_table_name_options,
                    value=AssetState.form_selected_custom_table_name,
                    on_change=AssetState.select_form_custom_table_by_name,
                    placeholder="Pilih tabel kustom...",
                ),
                spacing="1",
                align="start",
                width="100%",
            ),
            rx.box(
                rx.foreach(
                    AssetState.form_custom_column_inputs,
                    _lainnya_custom_column_input,
                ),
                style=rx.Style(
                    {
                        "width": "100%",
                        "display": "grid",
                        "grid_template_columns": "1fr 1fr",
                        "gap": Space.S4,
                    }
                ),
            ),
            spacing="3",
            width="100%",
        ),
        rx.vstack(
            rx.text(
                "Belum ada tabel kustom pada menu Lainnya.",
                font_size=FontSize.SM,
                font_weight=FontWeight.BOLD,
                color=Color.TEXT,
            ),
            rx.text(
                "Buat tabel kustom terlebih dahulu (nama tabel & kolomnya) "
                "sebelum menambah barang.",
                font_size=FontSize.XS,
                color=Color.MUTED,
            ),
            rx.el.button(
                "+ Buat Tabel Kustom",
                type="button",
                on_click=[
                    AssetState.close_form_modal,
                    AssetState.open_create_custom_table_modal,
                ],
                style=rx.Style(
                    {
                        "height": Size.FILTER_CONTROL_H,
                        "padding": "0 16px",
                        "background_color": Color.INFO_BG,
                        "color": Color.ACCENT,
                        "border": f"1px solid {Color.ACCENT}",
                        "border_radius": Radius.CONTROL,
                        "font_family": FONT_FAMILY,
                        "font_size": FontSize.SM,
                        "font_weight": FontWeight.BOLD,
                        "cursor": "pointer",
                    }
                ),
            ),
            spacing="2",
            align="start",
            width="100%",
            padding="16px",
            style=rx.Style(
                {
                    "background_color": Color.TABLE_HEADER_BG,
                    "border": f"1px dashed {Color.BORDER}",
                    "border_radius": Radius.CARD,
                }
            ),
        ),
    )


def asset_form_modal() -> rx.Component:
    """Modal DynamicForm 13 Menu Aset sesuai konsep PEROMBAKAN MENU ASET.txt."""
    return rx.cond(
        AssetState.form_modal_open,
        rx.box(
            rx.box(
                on_click=AssetState.close_form_modal,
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
                # Header Modal
                rx.hstack(
                    rx.vstack(
                        rx.heading(
                            rx.cond(
                                AssetState.form_mode == "edit",
                                f"Edit Aset · {AssetState.form_id_aset}",
                                f"Tambah Aset · {AssetState.form_id_aset}",
                            ),
                            font_size=FontSize.LOGO,
                            font_weight=FontWeight.EXTRABOLD,
                            color=Color.TEXT,
                        ),
                        rx.text(
                            "Pilih jenis menu aset, isi formulir akan menyesuaikan otomatis.",
                            font_size=FontSize.XS,
                            color=Color.MUTED,
                        ),
                        spacing="1",
                        align="start",
                    ),
                    rx.el.button(
                        rx.icon(tag="x", size=Size.ICON_SM, color=Color.MUTED),
                        type="button",
                        on_click=AssetState.close_form_modal,
                        style=rx.Style(
                            {
                                "width": "34px",
                                "height": "34px",
                                "background_color": Color.TABLE_HEADER_BG,
                                "border": f"1px solid {Color.BORDER}",
                                "border_radius": Radius.CONTROL,
                                "display": "inline-flex",
                                "align_items": "center",
                                "justify_content": "center",
                                "cursor": "pointer",
                            }
                        ),
                    ),
                    width="100%",
                    justify="between",
                    align="start",
                    padding="18px 24px 14px 24px",
                    style=rx.Style({"border_bottom": f"1px solid {Color.BORDER}"}),
                ),
                # Body Modal
                rx.box(
                    rx.vstack(
                        rx.cond(
                            AssetState.form_error != "",
                            rx.hstack(
                                rx.icon(
                                    tag="circle-alert",
                                    size=16,
                                    color=Color.DANGER_FG,
                                ),
                                rx.text(
                                    AssetState.form_error,
                                    font_size=FontSize.SM,
                                    font_weight=FontWeight.SEMIBOLD,
                                    color=Color.DANGER_FG,
                                ),
                                spacing="2",
                                align="center",
                                width="100%",
                                padding="10px 14px",
                                style=rx.Style(
                                    {
                                        "background_color": Color.DANGER_BG,
                                        "border_radius": Radius.CONTROL,
                                    }
                                ),
                            ),
                        ),
                        rx.cond(
                            AssetState.form_warning != "",
                            rx.hstack(
                                rx.icon(
                                    tag="triangle-alert",
                                    size=16,
                                    color=Color.WARNING_FG,
                                ),
                                rx.text(
                                    AssetState.form_warning,
                                    font_size=FontSize.SM,
                                    font_weight=FontWeight.SEMIBOLD,
                                    color=Color.WARNING_FG,
                                ),
                                spacing="2",
                                align="center",
                                width="100%",
                                padding="10px 14px",
                                style=rx.Style(
                                    {
                                        "background_color": Color.WARNING_BG,
                                        "border_radius": Radius.CONTROL,
                                    }
                                ),
                            ),
                        ),
                        rx.cond(
                            AssetState.form_sn_warning != "",
                            rx.hstack(
                                rx.icon(
                                    tag="triangle-alert",
                                    size=16,
                                    color=Color.WARNING_FG,
                                ),
                                rx.text(
                                    f"{AssetState.form_sn_warning} (tetap dapat disimpan).",
                                    font_size=FontSize.SM,
                                    font_weight=FontWeight.SEMIBOLD,
                                    color=Color.WARNING_FG,
                                ),
                                spacing="2",
                                align="center",
                                width="100%",
                                padding="10px 14px",
                                style=rx.Style(
                                    {
                                        "background_color": Color.WARNING_BG,
                                        "border_radius": Radius.CONTROL,
                                    }
                                ),
                            ),
                        ),
                        _section_divider("1. Pilihan Menu Aset & ID Otomatis"),
                        _grid_2(
                            rx.vstack(
                                _field_label("Menu / Jenis Aset", required=True),
                                _select_input(
                                    options=AssetState.master_kategori_options,
                                    value=AssetState.form_kategori,
                                    on_change=AssetState.set_form_kategori,
                                    disabled=AssetState.form_category_locked,
                                ),
                                spacing="1",
                                align="start",
                                width="100%",
                            ),
                            rx.vstack(
                                _field_label("ID Aset (Otomatis)"),
                                _text_input(
                                    value=AssetState.form_id_aset,
                                    disabled=True,
                                ),
                                spacing="1",
                                align="start",
                                width="100%",
                            ),
                        ),
                        _section_divider("2. Input Data Sesuai Menu Aset"),
                        rx.match(
                            AssetState.form_kategori,
                            ("Komputer", _komputer_form_section()),
                            ("Laptop", _laptop_form_section()),
                            ("Monitor", _monitor_form_section()),
                            ("Keyboard & Mouse", _kbm_form_section()),
                            ("SSD & HDD", _ssd_ram_form_section(is_ram=False)),
                            ("RAM", _ssd_ram_form_section(is_ram=True)),
                            ("UPS", _ups_form_section()),
                            ("AC", _ac_form_section()),
                            ("CCTV", _cctv_form_section()),
                            ("Kendaraan", _kendaraan_form_section()),
                            ("Furnitur", _furnitur_form_section()),
                            ("Jaringan", _jaringan_form_section()),
                            _lainnya_custom_form_section(),
                        ),
                        spacing="3",
                        width="100%",
                    ),
                    style=rx.Style(
                        {
                            "padding": "18px 24px",
                            "overflow_y": "auto",
                            "max_height": "calc(90vh - 140px)",
                        }
                    ),
                ),
                # Footer Modal
                rx.hstack(
                    rx.el.button(
                        "Batal",
                        type="button",
                        disabled=AssetState.is_saving,
                        on_click=AssetState.close_form_modal,
                        style=rx.Style(
                            {
                                "height": Size.FILTER_CONTROL_H,
                                "padding": "0 16px",
                                "background_color": Color.SURFACE,
                                "color": Color.TEXT,
                                "border": f"1px solid {Color.INPUT_BORDER}",
                                "border_radius": Radius.CONTROL,
                                "font_family": FONT_FAMILY,
                                "font_size": FontSize.SM,
                                "font_weight": FontWeight.BOLD,
                                "cursor": rx.cond(AssetState.is_saving, "not-allowed", "pointer"),
                                "opacity": rx.cond(AssetState.is_saving, "0.6", "1"),
                            }
                        ),
                    ),
                    rx.hstack(
                        rx.cond(
                            AssetState.form_mode == "add",
                            rx.el.button(
                                rx.cond(
                                    AssetState.is_saving,
                                    "Menyimpan...",
                                    "Simpan & tambah lagi",
                                ),
                                type="button",
                                disabled=AssetState.is_saving,
                                on_click=AssetState.save_and_add_another,
                                style=rx.Style(
                                    {
                                        "height": Size.FILTER_CONTROL_H,
                                        "padding": "0 16px",
                                        "background_color": Color.INFO_BG,
                                        "color": Color.ACCENT,
                                        "border": "none",
                                        "border_radius": Radius.CONTROL,
                                        "font_family": FONT_FAMILY,
                                        "font_size": FontSize.SM,
                                        "font_weight": FontWeight.BOLD,
                                        "cursor": rx.cond(
                                            AssetState.is_saving,
                                            "not-allowed",
                                            "pointer",
                                        ),
                                        "opacity": rx.cond(AssetState.is_saving, "0.6", "1"),
                                    }
                                ),
                            ),
                            rx.fragment(),
                        ),
                        rx.el.button(
                            rx.cond(
                                AssetState.is_saving,
                                "Menyimpan...",
                                rx.cond(
                                    AssetState.form_mode == "edit",
                                    "Simpan Perubahan",
                                    "Simpan Aset",
                                ),
                            ),
                            type="button",
                            disabled=AssetState.is_saving,
                            on_click=AssetState.save_asset_form,
                            style=rx.Style(
                                {
                                    "height": Size.FILTER_CONTROL_H,
                                    "padding": "0 20px",
                                    "background_color": Color.ACCENT,
                                    "color": Color.WHITE,
                                    "border": "none",
                                    "border_radius": Radius.CONTROL,
                                    "font_family": FONT_FAMILY,
                                    "font_size": FontSize.SM,
                                    "font_weight": FontWeight.BOLD,
                                    "cursor": rx.cond(
                                        AssetState.is_saving,
                                        "not-allowed",
                                        "pointer",
                                    ),
                                    "opacity": rx.cond(AssetState.is_saving, "0.6", "1"),
                                }
                            ),
                        ),
                        spacing="2",
                        align="center",
                    ),
                    width="100%",
                    justify="between",
                    align="center",
                    padding="14px 24px",
                    style=rx.Style(
                        {
                            "border_top": f"1px solid {Color.BORDER}",
                            "background_color": Color.SURFACE,
                        }
                    ),
                ),
                role="dialog",
                aria_modal="true",
                style=rx.Style(
                    {
                        "position": "fixed",
                        "top": "50%",
                        "left": "50%",
                        "transform": "translate(-50%, -50%)",
                        "width": "95%",
                        "max_width": "740px",
                        "max_height": "90vh",
                        "background_color": Color.SURFACE,
                        "border": f"1px solid {Color.BORDER}",
                        "border_radius": Radius.CARD,
                        "box_shadow": Shadow.POPOVER,
                        "display": "flex",
                        "flex_direction": "column",
                        "overflow": "hidden",
                        "z_index": "90",
                    }
                ),
            ),
        ),
        rx.fragment(),
    )


__all__ = ["asset_form_modal"]
